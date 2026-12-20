"""Bounded CSV/XLSX profiling for importer development.

DuckDB scans the complete artifact inside the local process, while the returned profile contains
only schema metadata, aggregates, and a few bounded non-sensitive values. Source rows are never
printed or copied into model context.
"""

from __future__ import annotations

import csv
import hashlib
import re
import tempfile
import warnings as python_warnings
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import duckdb
from openpyxl import load_workbook
from pydantic import BaseModel, ConfigDict, Field

SUPPORTED_SUFFIXES = {".csv", ".xlsx"}
DEFAULT_SUPPRESSION_VALUES = ("*", "**", "<10", "--", "N/A", "NA")
MAX_PROFILE_COLUMNS = 500
MAX_TOP_VALUES = 20
MAX_VALUE_CHARACTERS = 200

_SENSITIVE_PATTERNS = (
    re.compile(r"(^|_)(student|pupil).*(id|identifier|name|number)($|_)"),
    re.compile(r"(^|_)(first|middle|last|full)_?name($|_)"),
    re.compile(r"(^|_)(email|e_mail|dob|birth|ssn|phone|telephone)($|_)"),
    re.compile(r"(^|_)(street|home)_?address($|_)"),
)
_IDENTIFIER_PATTERNS = (
    re.compile(r"(^|_)(id|identifier|code|zip|postal)_?(code|id|number)?($|_)"),
    re.compile(r"(^|_)(school|district|building|isd)_?(code|id|number)($|_)"),
    re.compile(r"(^|_)school_?year($|_)"),
)
_MEMORY_LIMIT_PATTERN = re.compile(r"^[1-9][0-9]*(MB|GB)$", re.IGNORECASE)


class DatasetProfileError(RuntimeError):
    """Raised when a dataset cannot be safely profiled."""


class TopValue(BaseModel):
    """A bounded frequent value and its exact count."""

    model_config = ConfigDict(extra="forbid")

    value: str
    count: int


class ColumnProfile(BaseModel):
    """Importer-relevant aggregate metadata for one source column."""

    model_config = ConfigDict(extra="forbid")

    name: str
    source_type: str
    suggested_type: str
    null_count: int
    suppression_count: int
    approximate_distinct_count: int
    minimum: str | None = None
    maximum: str | None = None
    sensitive: bool = False
    top_values: list[TopValue] = Field(default_factory=list)


class ProfileLimits(BaseModel):
    """Bounds applied while producing a dataset profile."""

    model_config = ConfigDict(extra="forbid")

    max_columns: int
    max_top_values_per_column: int
    max_value_characters: int
    memory_limit: str
    threads: int


class DatasetProfile(BaseModel):
    """Compact description of a source artifact suitable for importer development."""

    model_config = ConfigDict(extra="forbid")

    profile_version: str = "1"
    generated_at: datetime
    dataset: str | None
    file_name: str
    file_type: str
    file_size_bytes: int
    sha256: str
    sheet: str | None
    row_count: int
    column_count: int
    profiled_column_count: int
    omitted_column_count: int
    schema_fingerprint: str
    columns: list[ColumnProfile]
    warnings: list[str] = Field(default_factory=list)
    limits: ProfileLimits
    engine: str


def profile_dataset(
    path: Path,
    *,
    dataset: str | None = None,
    sheet: str | None = None,
    max_columns: int = 200,
    top_values: int = 5,
    max_value_characters: int = 120,
    memory_limit: str = "1GB",
    threads: int = 2,
    suppression_values: tuple[str, ...] = DEFAULT_SUPPRESSION_VALUES,
    sensitive_columns: frozenset[str] = frozenset(),
) -> DatasetProfile:
    """Scan a CSV/XLSX artifact and return bounded aggregate metadata.

    Args:
        path: Local archived source artifact to inspect.
        dataset: Optional normalized dataset label, such as ``mstep``.
        sheet: XLSX worksheet name. The first worksheet is used when omitted.
        max_columns: Maximum columns included in the returned profile.
        top_values: Maximum frequent values returned for each non-sensitive column.
        max_value_characters: Maximum characters retained for any displayed value.
        memory_limit: DuckDB buffer-manager limit, expressed in MB or GB.
        threads: Maximum DuckDB worker threads.
        suppression_values: Raw markers that represent source-suppressed values.
        sensitive_columns: Additional exact column names whose values must be omitted.

    Returns:
        A deterministic, JSON-serializable profile with no unbounded row output.

    Example:
        ``profile_dataset(Path("raw_data/mstep/2026.csv"), dataset="mstep")``
    """
    source_path = path.expanduser().resolve(strict=True)
    suffix = source_path.suffix.lower()
    _validate_options(
        suffix=suffix,
        max_columns=max_columns,
        top_values=top_values,
        max_value_characters=max_value_characters,
        memory_limit=memory_limit,
        threads=threads,
    )

    checksum = _sha256(source_path)
    warnings: list[str] = []
    selected_sheet = sheet

    with tempfile.TemporaryDirectory(prefix="benchmark-duckdb-") as temporary_directory:
        temporary_path = Path(temporary_directory)
        connection = duckdb.connect(":memory:")
        try:
            _configure_connection(
                connection,
                memory_limit=memory_limit,
                threads=threads,
                temporary_directory=temporary_path,
            )
            source_expression = _source_expression(connection, source_path, suffix, sheet)
            try:
                connection.execute(f"CREATE TEMP TABLE source AS SELECT * FROM {source_expression}")
            except duckdb.Error:
                if suffix != ".xlsx":
                    raise
                fallback_csv = temporary_path / "xlsx-stream.csv"
                selected_sheet, workbook_warning, stopped_at_empty = _stream_xlsx_to_csv(
                    source_path, fallback_csv, sheet
                )
                if workbook_warning:
                    warnings.append(
                        "The workbook has invalid or missing style metadata; cell values were "
                        "read with openpyxl's streaming fallback."
                    )
                else:
                    warnings.append(
                        "DuckDB could not read the workbook directly; openpyxl's streaming "
                        "fallback was used."
                    )
                if stopped_at_empty:
                    warnings.append(
                        "The streaming fallback stopped at the first fully empty row; trailing "
                        "worksheet notes were not treated as data."
                    )
                fallback_expression = _csv_source_expression(fallback_csv, strict=False)
                connection.execute(
                    f"CREATE TEMP TABLE source AS SELECT * FROM {fallback_expression}"
                )
            described_columns = connection.execute("DESCRIBE source").fetchall()
            row_count_result = connection.execute("SELECT count(*) FROM source").fetchone()
            if row_count_result is None:
                raise DatasetProfileError("DuckDB did not return a row count.")
            row_count = int(row_count_result[0])
            all_columns = [(str(row[0]), str(row[1])) for row in described_columns]
            selected_columns = all_columns[:max_columns]
            omitted_count = len(all_columns) - len(selected_columns)
            if omitted_count:
                warnings.append(
                    f"{omitted_count} columns omitted by the max_columns={max_columns} bound."
                )

            explicit_sensitive = {name.casefold() for name in sensitive_columns}
            column_profiles = [
                _profile_column(
                    connection,
                    name=name,
                    source_type=source_type,
                    top_values=top_values,
                    max_value_characters=max_value_characters,
                    suppression_values=suppression_values,
                    explicitly_sensitive=name.casefold() in explicit_sensitive,
                )
                for name, source_type in selected_columns
            ]
        except duckdb.Error as error:
            message = _bounded_error(str(error))
            raise DatasetProfileError(
                f"DuckDB could not profile {source_path.name}: {message}"
            ) from error
        finally:
            connection.close()

    return DatasetProfile(
        generated_at=datetime.now(UTC),
        dataset=dataset,
        file_name=source_path.name,
        file_type=suffix.removeprefix("."),
        file_size_bytes=source_path.stat().st_size,
        sha256=checksum,
        sheet=selected_sheet if suffix == ".xlsx" else None,
        row_count=row_count,
        column_count=len(all_columns),
        profiled_column_count=len(column_profiles),
        omitted_column_count=omitted_count,
        schema_fingerprint=_schema_fingerprint(all_columns),
        columns=column_profiles,
        warnings=warnings,
        limits=ProfileLimits(
            max_columns=max_columns,
            max_top_values_per_column=top_values,
            max_value_characters=max_value_characters,
            memory_limit=memory_limit.upper(),
            threads=threads,
        ),
        engine=f"duckdb {duckdb.__version__}",
    )


def write_profile(profile: DatasetProfile, output_path: Path) -> Path:
    """Atomically write a bounded profile as formatted JSON.

    Args:
        profile: Profile returned by :func:`profile_dataset`.
        output_path: Destination JSON path.

    Returns:
        The resolved path of the completed profile file.

    Example:
        ``write_profile(profile, Path("processed_data/profiles/mstep.json"))``
    """
    destination = output_path.expanduser().resolve()
    destination.parent.mkdir(parents=True, exist_ok=True)
    temporary_path = destination.with_suffix(f"{destination.suffix}.tmp")
    temporary_path.write_text(profile.model_dump_json(indent=2), encoding="utf-8")
    temporary_path.replace(destination)
    return destination


def default_profile_path(profile: DatasetProfile, root: Path | None = None) -> Path:
    """Return a stable, collision-resistant path for a generated profile.

    Args:
        profile: Profile whose filename and checksum identify the output.
        root: Root directory for generated profiles.

    Returns:
        A path containing the dataset label (when present) and checksum prefix.

    Example:
        ``default_profile_path(profile)``
    """
    from packages.configuration import get_runtime_paths

    root = root if root is not None else get_runtime_paths().cache / "profiles"
    dataset_directory = _safe_path_component(profile.dataset or "unclassified")
    source_stem = _safe_path_component(Path(profile.file_name).stem)
    return root / dataset_directory / f"{source_stem}.{profile.sha256[:12]}.profile.json"


def _validate_options(
    *,
    suffix: str,
    max_columns: int,
    top_values: int,
    max_value_characters: int,
    memory_limit: str,
    threads: int,
) -> None:
    if suffix not in SUPPORTED_SUFFIXES:
        supported = ", ".join(sorted(SUPPORTED_SUFFIXES))
        raise DatasetProfileError(
            f"Unsupported file type {suffix or '[none]'}. Expected: {supported}."
        )
    if not 1 <= max_columns <= MAX_PROFILE_COLUMNS:
        raise DatasetProfileError(f"max_columns must be between 1 and {MAX_PROFILE_COLUMNS}.")
    if not 0 <= top_values <= MAX_TOP_VALUES:
        raise DatasetProfileError(f"top_values must be between 0 and {MAX_TOP_VALUES}.")
    if not 16 <= max_value_characters <= MAX_VALUE_CHARACTERS:
        raise DatasetProfileError(
            f"max_value_characters must be between 16 and {MAX_VALUE_CHARACTERS}."
        )
    if not _MEMORY_LIMIT_PATTERN.fullmatch(memory_limit):
        raise DatasetProfileError("memory_limit must look like 512MB or 2GB.")
    if not 1 <= threads <= 16:
        raise DatasetProfileError("threads must be between 1 and 16.")


def _configure_connection(
    connection: duckdb.DuckDBPyConnection,
    *,
    memory_limit: str,
    threads: int,
    temporary_directory: Path,
) -> None:
    connection.execute(f"SET memory_limit = '{memory_limit.upper()}'")
    connection.execute(f"SET threads = {threads}")
    connection.execute("SET preserve_insertion_order = false")
    connection.execute(f"SET temp_directory = {_sql_literal(str(temporary_directory))}")


def _source_expression(
    connection: duckdb.DuckDBPyConnection,
    path: Path,
    suffix: str,
    sheet: str | None,
) -> str:
    path_literal = _sql_literal(str(path))
    if suffix == ".csv":
        return _csv_source_expression(path)

    try:
        connection.execute("LOAD excel")
    except duckdb.Error:
        try:
            connection.execute("INSTALL excel")
            connection.execute("LOAD excel")
        except duckdb.Error as error:
            raise DatasetProfileError(
                "The official DuckDB excel extension is required for .xlsx files. "
                'Install it once while online with: uv run python -c "import duckdb; '
                "duckdb.connect().execute('INSTALL excel')\""
            ) from error

    sheet_argument = f", sheet = {_sql_literal(sheet)}" if sheet else ""
    return f"read_xlsx({path_literal}, header = true, all_varchar = true{sheet_argument})"


def _csv_source_expression(path: Path, *, strict: bool = True) -> str:
    path_literal = _sql_literal(str(path))
    strict_sql = "true" if strict else "false"
    return (
        f"read_csv({path_literal}, header = true, all_varchar = true, "
        f"strict_mode = {strict_sql}, max_line_size = 10485760)"
    )


def _stream_xlsx_to_csv(
    source: Path, destination: Path, sheet: str | None
) -> tuple[str, bool, bool]:
    workbook = None
    try:
        with python_warnings.catch_warnings(record=True) as caught_warnings:
            python_warnings.simplefilter("always")
            workbook = load_workbook(source, read_only=True, data_only=True)
        available_sheets = workbook.sheetnames
        if not available_sheets:
            raise DatasetProfileError(f"Workbook {source.name} does not contain a worksheet.")
        if sheet is not None and sheet not in available_sheets:
            bounded_sheets = ", ".join(available_sheets[:20])
            suffix = " …" if len(available_sheets) > 20 else ""
            raise DatasetProfileError(
                f"Worksheet {sheet!r} was not found. Available sheets: {bounded_sheets}{suffix}"
            )
        selected_sheet = sheet or available_sheets[0]
        worksheet = workbook[selected_sheet]
        rows = worksheet.iter_rows(values_only=True)

        with destination.open("w", encoding="utf-8", newline="") as output:
            writer = csv.writer(output)
            wrote_header = False
            header_width = 0
            stopped_at_empty = False
            for row in rows:
                has_values = any(value not in (None, "") for value in row)
                if not wrote_header:
                    if not has_values:
                        continue
                    writer.writerow(row)
                    header_width = len(row)
                    wrote_header = True
                    continue
                if not has_values:
                    stopped_at_empty = True
                    break
                if len(row) > header_width and any(
                    value not in (None, "") for value in row[header_width:]
                ):
                    raise DatasetProfileError(
                        f"Worksheet {selected_sheet!r} contains a row wider than its header."
                    )
                normalized_row = tuple(row[:header_width]) + (None,) * max(
                    header_width - len(row), 0
                )
                writer.writerow(normalized_row)

        if not wrote_header:
            raise DatasetProfileError(
                f"Worksheet {selected_sheet!r} in {source.name} does not contain data."
            )
        return selected_sheet, bool(caught_warnings), stopped_at_empty
    except DatasetProfileError:
        raise
    except Exception as error:
        message = _bounded_error(str(error))
        raise DatasetProfileError(
            f"The streaming XLSX fallback could not read {source.name}: {message}"
        ) from error
    finally:
        if workbook is not None:
            workbook.close()


def _profile_column(
    connection: duckdb.DuckDBPyConnection,
    *,
    name: str,
    source_type: str,
    top_values: int,
    max_value_characters: int,
    suppression_values: tuple[str, ...],
    explicitly_sensitive: bool,
) -> ColumnProfile:
    identifier = _quote_identifier(name)
    normalized_value = f"upper(trim(cast({identifier} AS varchar)))"
    suppression_sql = ", ".join(_sql_literal(value.upper()) for value in suppression_values)
    suppression_predicate = f"{normalized_value} IN ({suppression_sql})"
    stats = connection.execute(f"""
        SELECT
            count(*) FILTER (
                WHERE {identifier} IS NULL OR trim(cast({identifier} AS varchar)) = ''
            ) AS null_count,
            count(*) FILTER (WHERE {suppression_predicate}) AS suppression_count,
            approx_count_distinct({identifier}) AS approximate_distinct_count
        FROM source
        """).fetchone()
    if stats is None:
        raise DatasetProfileError(f"Could not aggregate column {name}.")

    sensitive = explicitly_sensitive or _matches_any(name, _SENSITIVE_PATTERNS)
    suggested_type, minimum, maximum = _suggest_type_and_range(
        connection,
        name=name,
        source_type=source_type,
        suppression_predicate=suppression_predicate,
    )
    if sensitive:
        minimum = None
        maximum = None
    frequent_values: list[TopValue] = []
    if top_values and not sensitive:
        value_rows = connection.execute(f"""
            SELECT cast({identifier} AS varchar) AS value, count(*) AS value_count
            FROM source
            WHERE {identifier} IS NOT NULL
              AND trim(cast({identifier} AS varchar)) <> ''
              AND NOT ({suppression_predicate})
            GROUP BY value
            ORDER BY value_count DESC, value ASC
            LIMIT {top_values}
            """).fetchall()
        frequent_values = [
            TopValue(value=_bounded_value(row[0], max_value_characters), count=int(row[1]))
            for row in value_rows
        ]

    return ColumnProfile(
        name=name,
        source_type=source_type,
        suggested_type=suggested_type,
        null_count=int(stats[0]),
        suppression_count=int(stats[1]),
        approximate_distinct_count=int(stats[2]),
        minimum=minimum,
        maximum=maximum,
        sensitive=sensitive,
        top_values=frequent_values,
    )


def _suggest_type_and_range(
    connection: duckdb.DuckDBPyConnection,
    *,
    name: str,
    source_type: str,
    suppression_predicate: str,
) -> tuple[str, str | None, str | None]:
    if _matches_any(name, _IDENTIFIER_PATTERNS):
        return "string_identifier", None, None
    if source_type.upper() != "VARCHAR":
        return source_type.lower(), None, None

    identifier = _quote_identifier(name)
    usable = (
        f"{identifier} IS NOT NULL AND trim(cast({identifier} AS varchar)) <> '' "
        f"AND NOT ({suppression_predicate})"
    )
    counts = connection.execute(f"""
        SELECT
            count(*) FILTER (WHERE {usable}) AS usable_count,
            count(*) FILTER (
                WHERE {usable}
                  AND regexp_full_match(trim(cast({identifier} AS varchar)), '[+-]?[0-9]+')
            ),
            count(*) FILTER (
                WHERE {usable}
                  AND try_cast({identifier} AS decimal(38, 10)) IS NOT NULL
            ),
            count(*) FILTER (WHERE {usable} AND try_cast({identifier} AS date) IS NOT NULL),
            count(*) FILTER (
                WHERE {usable}
                  AND lower(trim(cast({identifier} AS varchar)))
                      IN ('true', 'false', 'yes', 'no', 'y', 'n')
            )
        FROM source
        """).fetchone()
    if counts is None or int(counts[0]) == 0:
        return "unknown", None, None

    usable_count = int(counts[0])
    if int(counts[1]) == usable_count:
        target_type = "bigint"
        suggested = "integer"
    elif int(counts[2]) == usable_count:
        target_type = "decimal(38, 10)"
        suggested = "decimal"
    elif int(counts[3]) == usable_count:
        target_type = "date"
        suggested = "date"
    elif int(counts[4]) == usable_count:
        return "boolean", None, None
    else:
        return "string", None, None

    range_row = connection.execute(f"""
        SELECT
            min(try_cast({identifier} AS {target_type})),
            max(try_cast({identifier} AS {target_type}))
        FROM source
        WHERE {usable}
        """).fetchone()
    if range_row is None:
        return suggested, None, None
    return suggested, _optional_string(range_row[0]), _optional_string(range_row[1])


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as source:
        while chunk := source.read(1024 * 1024):
            digest.update(chunk)
    return digest.hexdigest()


def _schema_fingerprint(columns: list[tuple[str, str]]) -> str:
    serialized = "\n".join(f"{name}\0{source_type}" for name, source_type in columns)
    return hashlib.sha256(serialized.encode("utf-8")).hexdigest()


def _quote_identifier(value: str) -> str:
    return f'"{value.replace(chr(34), chr(34) * 2)}"'


def _sql_literal(value: str) -> str:
    return "'" + value.replace("'", "''") + "'"


def _matches_any(column_name: str, patterns: tuple[re.Pattern[str], ...]) -> bool:
    normalized = re.sub(r"[^a-z0-9]+", "_", column_name.casefold()).strip("_")
    return any(pattern.search(normalized) for pattern in patterns)


def _bounded_value(value: Any, max_characters: int) -> str:
    rendered = str(value).replace("\r", "\\r").replace("\n", "\\n")
    if len(rendered) <= max_characters:
        return rendered
    return rendered[: max_characters - 1] + "…"


def _optional_string(value: Any) -> str | None:
    return None if value is None else str(value)


def _bounded_error(value: str, max_characters: int = 1000) -> str:
    first_line = next(
        (line.strip() for line in value.splitlines() if line.strip()), "Unknown error"
    )
    return _bounded_value(first_line, max_characters)


def _safe_path_component(value: str) -> str:
    normalized = re.sub(r"[^A-Za-z0-9._-]+", "-", value).strip(".-")
    return normalized or "dataset"

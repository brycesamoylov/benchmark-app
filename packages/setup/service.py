"""Validate and restore a complete aggregate backup into a new private workspace.

No formulas are recalculated. No active database/configuration is overwritten.
Errors and previews deliberately exclude uploaded values and arbitrary filenames.
"""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import sqlite3
import stat
import tempfile
import zipfile
from datetime import UTC, datetime
from pathlib import Path, PurePosixPath
from uuid import UUID, uuid4

from sqlalchemy import JSON

from database.base import Base
from database import models  # noqa: F401 — register the aggregate schema
from packages.configuration import load_evidence_links, load_organization
from packages.goals import load_goal_catalog, load_goal_rules
from packages.importers.aggregate_boundary import reject_student_fields
from packages.importers.demo_snapshot import DEMO_DATASET, load_portfolio
from packages.nwea_results.schema import Result

CONFIG_FILES = {
    "demo_portfolio.local.csv": "portfolio.csv",
    "2026_MICIP_Charter_Goal_Context.md": "goals/catalog.md",
    "2026_goal_evaluations.json": "goals/rules.json",
    "authorizer_evidence_links.json": "goals/evidence-links.json",
    "organization.json": "organization.json",
}
FOLDERS = (
    "01-core-k12", "02-school-index", "03-assessment-trends-mstep",
    "04-assessment-trends", "05-assessment-trends", "06-assessment-trends",
    "07-mi-school-data",
)
MAX_UPLOAD = 512 * 1024 * 1024
MAX_EXPANDED = 1024 * 1024 * 1024
MAX_WORKBOOK = 64 * 1024 * 1024
MAX_CONFIG = 4 * 1024 * 1024


class SetupError(ValueError):
    """Bounded, non-sensitive message suitable for the user interface."""


def digest(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as source:
        for block in iter(lambda: source.read(1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()


def read_json(path: Path):
    if path.stat().st_size > MAX_CONFIG:
        raise SetupError("A configuration file exceeds the 4 MB limit.")
    return json.loads(path.read_text(encoding="utf-8-sig"))


def json_guard(value, depth=0):
    if depth > 30:
        raise SetupError("A JSON document is too deeply nested.")
    if isinstance(value, dict):
        reject_student_fields(value.keys())
        if any(k.casefold() in {"students", "studentrecords", "individualrecords", "individualscores"} for k in value):
            raise SetupError("Individual student records are not supported.")
        for child in value.values():
            json_guard(child, depth + 1)
    elif isinstance(value, list):
        for child in value:
            json_guard(child, depth + 1)


def unpack(package: Path, destination: Path, *, synthetic_only: bool):
    """Write only approved members, never extractall or user-selected filesystem paths."""
    if package.stat().st_size > MAX_UPLOAD:
        raise SetupError("The ZIP exceeds the 512 MB upload limit.")
    with zipfile.ZipFile(package) as archive:
        infos = archive.infolist()
        if len(infos) > 128:
            raise SetupError("The ZIP contains too many entries (maximum 128).")
        files = []
        seen = set()
        expanded = 0
        for info in infos:
            raw = info.filename
            path = PurePosixPath(raw)
            if (not raw or path.is_absolute() or ".." in path.parts or "\\" in raw
                    or ":" in raw or "\x00" in raw
                    or str(path) != raw.rstrip("/")):
                raise SetupError("The ZIP contains an unsafe path.")
            mode = info.external_attr >> 16
            if stat.S_ISLNK(mode) or (stat.S_IFMT(mode) and not (stat.S_ISREG(mode) or stat.S_ISDIR(mode))):
                raise SetupError("Linked or special files are not accepted.")
            if info.flag_bits & 1:
                raise SetupError("Use an unencrypted ZIP downloaded from the shared folder.")
            if info.is_dir() or "__MACOSX" in path.parts or path.name == ".DS_Store":
                continue
            if raw.casefold() in seen:
                raise SetupError("The ZIP contains duplicate file paths.")
            seen.add(raw.casefold())
            expanded += info.file_size
            if expanded > MAX_EXPANDED or info.file_size > max(1024 * 1024, info.compress_size * 1000):
                raise SetupError("The ZIP exceeds safe decompression limits.")
            files.append((info, path))
        if not files:
            raise SetupError("The ZIP is empty.")
        # Google Drive may add one enclosing folder. Accept the same structure either way.
        first = {p.parts[0] for _, p in files}
        wrapper = len(first) == 1 and all(len(p.parts) > 1 for _, p in files)
        members = {}
        for info, path in files:
            rel = PurePosixPath(*path.parts[1:]) if wrapper else path
            name = rel.as_posix()
            if name.casefold() in {x.casefold() for x in members}:
                raise SetupError("The ZIP contains ambiguous file paths.")
            allowed = name in {*CONFIG_FILES, "benchmark.sqlite", "synthetic-package.json"}
            if not allowed:
                allowed = (len(rel.parts) == 2 and rel.parts[0] in FOLDERS
                           and rel.suffix.lower() in {".xlsx", ".csv"})
            if not allowed:
                raise SetupError("Unexpected files found. Use only the listed configuration, database and workbook folders.")
            limit = 768 * 1024 * 1024 if name == "benchmark.sqlite" else MAX_WORKBOOK if len(rel.parts) == 2 else MAX_CONFIG
            if info.file_size > limit:
                raise SetupError("A package member exceeds its supported size.")
            members[name] = info
        if synthetic_only and "synthetic-package.json" not in members:
            raise SetupError("This development instance accepts fictional demo packages only. Use Download fictional example ZIP.")
        required = {*CONFIG_FILES, "benchmark.sqlite"}
        missing = sorted(required - set(members))
        if missing:
            raise SetupError("Missing required files: " + ", ".join(missing))
        missing_folders = [f for f in FOLDERS if not any(n.startswith(f + "/") for n in members)]
        if missing_folders:
            raise SetupError("Missing workbook folders: " + ", ".join(missing_folders))
        for name, info in members.items():
            target = destination / name
            target.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
            with archive.open(info) as original, target.open("xb") as output:
                # Enforce actual bytes as well as the archive's declared sizes.
                total = 0
                while block := original.read(1024 * 1024):
                    total += len(block)
                    if total > info.file_size:
                        raise SetupError("The ZIP has inconsistent member sizes.")
                    output.write(block)
    if synthetic_only and read_json(destination / "synthetic-package.json") != {"synthetic": True}:
        raise SetupError("Use the fictional example ZIP provided by this instance.")


def check_workbook(path: Path):
    """Header guard, including hidden sheets; no source rows returned or logged."""
    if path.suffix.lower() == ".csv":
        import csv
        with path.open(encoding="utf-8-sig", newline="") as stream:
            headers = next(csv.reader(stream), ())
            if not headers:
                raise SetupError("A workbook has no headers.")
            reject_student_fields(headers)
    else:
        from openpyxl import load_workbook
        with zipfile.ZipFile(path) as book_zip:
            info = book_zip.infolist()
            if len(info) > 2048 or sum(x.file_size for x in info) > 256 * 1024 * 1024:
                raise SetupError("An Excel workbook exceeds safe expansion limits.")
        book = load_workbook(path, read_only=True, data_only=True)
        try:
            for sheet in book.worksheets:
                headers = next(sheet.iter_rows(min_row=1, max_row=1, values_only=True), ())
                if not any(h is not None for h in headers):
                    raise SetupError("An Excel worksheet has no headers.")
                reject_student_fields(headers)
        finally:
            book.close()


def open_readonly(path: Path):
    connection = sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)
    connection.execute("PRAGMA trusted_schema=OFF")
    connection.execute("PRAGMA query_only=ON")
    connection.setlimit(sqlite3.SQLITE_LIMIT_LENGTH, 16 * 1024 * 1024)
    return connection


def inspect_package(package: Path, workspace: Path, *, synthetic_only: bool):
    """Validate in a temporary directory. Callers discard it after preview/failure."""
    unpack(package, workspace, synthetic_only=synthetic_only)
    organization = load_organization(workspace / "organization.json", required=True)
    mappings = load_evidence_links(workspace / "authorizer_evidence_links.json", required=True)
    for name in ("organization.json", "authorizer_evidence_links.json", "2026_goal_evaluations.json"):
        json_guard(read_json(workspace / name))
    membership_path = workspace / "demo_portfolio.local.csv"
    check_workbook(membership_path)
    portfolio = load_portfolio(membership_path)
    if not portfolio:
        raise SetupError("The portfolio file has no configured buildings.")
    catalog = load_goal_catalog(workspace / "2026_MICIP_Charter_Goal_Context.md",
                                expected_counts=organization.catalog_counts or {})
    rules = load_goal_rules(workspace / "2026_goal_evaluations.json")
    goal_ids = {goal.id for school in catalog.schools for group in
                (school.authorizer_goals, school.supporting_targets, school.micip_goals) for goal in group}
    if (any(p.goal_school_key and p.goal_school_key not in catalog.by_key for p in portfolio)
            or any(rule.goal_id not in goal_ids for rule in rules.rules)
            or any(plan["goal_id"] not in goal_ids for plan in mappings.mappings)):
        raise SetupError("Portfolio, goals, rules and evidence mappings do not refer to the same catalog.")
    if synthetic_only:
        names = [p.portfolio_school_name for p in portfolio] + [s.name for s in catalog.schools]
        if not all(n.startswith(("Synthetic ", "Fictional ")) for n in names):
            raise SetupError("This development instance accepts explicitly fictional identities only.")
    workbooks = [p for folder in FOLDERS for p in sorted((workspace / folder).iterdir()) if p.is_file()]
    by_hash = {}
    for path in workbooks:
        check_workbook(path)
        by_hash[digest(path)] = path
    database = workspace / "benchmark.sqlite"
    with database.open("rb") as stream:
        header = stream.read(16)
    if header != b"SQLite format 3\x00":
        raise SetupError("benchmark.sqlite must be a consistent SQLite backup.")
    with open_readonly(database) as connection:
        objects = connection.execute("SELECT type,name,sql FROM sqlite_master").fetchall()
        allowed = set(Base.metadata.tables) | {"alembic_version", "sqlite_sequence"}
        tables = {name for kind, name, _ in objects if kind == "table"}
        if (tables - allowed or any(kind in {"view", "trigger"} or "virtual table" in (sql or "").lower()
                                    for kind, _, sql in objects)):
            raise SetupError("The backup contains an unsupported schema or executable database objects.")
        required = {"dataset_versions", "historical_imports", "schools", "districts",
                    "goal_catalog_revisions", "nwea_calculator_results", "nwea_aggregates"}
        if not required.issubset(tables):
            raise SetupError("The backup is missing required Benchmark tables. Supply a current complete backup.")
        for name in tables & set(Base.metadata.tables):
            columns = {x[1] for x in connection.execute(f'PRAGMA table_info("{name}")')}
            reject_student_fields(columns)
            expected = set(Base.metadata.tables[name].columns.keys())
            if columns != expected:
                raise SetupError("The backup schema does not match this Benchmark version. No migration was attempted.")
        if connection.execute("PRAGMA quick_check").fetchone() != ("ok",):
            raise SetupError("The database integrity check failed. Create a new consistent backup.")
        if connection.execute("PRAGMA foreign_key_check").fetchone() is not None:
            raise SetupError("The database contains broken references.")
        for name in tables & set(Base.metadata.tables):
            for column in Base.metadata.tables[name].columns:
                if isinstance(column.type, JSON):
                    for (raw,) in connection.execute(f'SELECT "{column.name}" FROM "{name}" WHERE "{column.name}" IS NOT NULL'):
                        value = json.loads(raw)
                        json_guard(value)
                        if name == "nwea_calculator_results" and column.name == "data":
                            row = Result.model_validate(value)
                            if row.status == "available" and (row.n is not None and row.n < 10 or row.denominator is not None and row.denominator < 10):
                                raise SetupError("NWEA results violate the minimum reporting size.")
                            if synthetic_only and not row.district_name.startswith(("Synthetic ", "Fictional ")):
                                raise SetupError("Only fictional NWEA results are accepted in this development instance.")
        if synthetic_only:
            for name in ("districts", "schools"):
                if any(not value.startswith(("Synthetic ", "Fictional "))
                       for (value,) in connection.execute(f'SELECT name FROM "{name}"')):
                    raise SetupError("Only fictional school identities are accepted in this development instance.")
        row = connection.execute('SELECT metadata FROM dataset_versions WHERE dataset=? ORDER BY imported_at DESC LIMIT 1', (DEMO_DATASET,)).fetchone()
        if row is None:
            raise SetupError("The backup has no portfolio snapshot.")
        stored_portfolio = json.loads(row[0]).get("portfolio", [])
        def keys(rows):
            return {(p["district_code"], p["building_code"], p.get("goal_school_key")) for p in rows}
        if keys(stored_portfolio) != {(p.district_code, p.building_code, p.goal_school_key) for p in portfolio}:
            raise SetupError("The portfolio CSV does not match the database membership.")
        archives = connection.execute("SELECT id,checksum FROM historical_imports").fetchall()
        if any(checksum not in by_hash for _, checksum in archives):
            raise SetupError("A database source archive is missing or changed. Include the exact original workbooks in the seven folders.")
        for ident, _ in archives:
            UUID(str(ident))
        counts = {name: connection.execute(f'SELECT count(*) FROM "{name}"').fetchone()[0]
                  for name in ("nwea_calculator_results", "nwea_aggregates", "goal_catalog_revisions")}
    return {
        "config": list(CONFIG_FILES),
        "folders": [{"name": f, "files": sum(p.is_file() for p in (workspace / f).iterdir())} for f in FOLDERS],
        "workbooks": len(workbooks), "archive_references": len(archives),
        "schools": len({p.portfolio_school_id for p in portfolio}),
        "nwea_results": counts["nwea_calculator_results"], "legacy_nwea": counts["nwea_aggregates"],
        "goal_revisions": counts["goal_catalog_revisions"],
        "synthetic_only": synthetic_only,
    }, archives, by_hash


def installation_environment(workspace: Path):
    config = workspace / "config"
    return {
        "BENCHMARK_CONFIG_DIR": str(config), "BENCHMARK_SETTINGS_FILE": str(config / "settings.env"),
        "BENCHMARK_DATA_DIR": str(workspace / "data"), "BENCHMARK_STATE_DIR": str(workspace / "state"),
        "BENCHMARK_CACHE_DIR": str(workspace / "cache"),
        "BENCHMARK_PORTFOLIO_PATH": str(config / "portfolio.csv"),
        "BENCHMARK_ORGANIZATION_PATH": str(config / "organization.json"),
        "BENCHMARK_GOAL_CATALOG_PATH": str(config / "goals/catalog.md"),
        "BENCHMARK_GOAL_RULES_PATH": str(config / "goals/rules.json"),
        "BENCHMARK_EVIDENCE_LINKS_PATH": str(config / "goals/evidence-links.json"),
    }


class SetupManager:
    def __init__(self, database: Path, *, synthetic_only=True):
        self.root = database.resolve().parent / "setup"
        self.synthetic_only = synthetic_only

    def selected(self):
        pointer = self.root / "active.json"
        if not pointer.is_file():
            return None
        try:
            ident = UUID(read_json(pointer)["workspace_id"]).hex
            path = self.root / "workspaces" / ident
            if (path.is_symlink() or not path.resolve().is_relative_to(self.root.resolve())
                    or not (path / "data/data/benchmark.sqlite").is_file()):
                raise ValueError
            return path
        except Exception:
            raise SetupError("The saved installation is unavailable. Ask your administrator to check private runtime storage.") from None

    def token(self, package: Path):
        selected = self.selected()
        return hashlib.sha256((digest(package) + ":" + (selected.name if selected else "new")).encode()).hexdigest()

    def preview(self, package: Path):
        if self.selected() is not None:
            raise SetupError("Setup is already complete. Use the individual import screens for updates.")
        self.root.mkdir(parents=True, exist_ok=True, mode=0o700)
        try:
            with tempfile.TemporaryDirectory(prefix="preview-", dir=self.root) as temp:
                summary, _, _ = inspect_package(package, Path(temp), synthetic_only=self.synthetic_only)
                return {**summary, "confirmation_token": self.token(package)}
        except SetupError:
            raise
        except Exception:
            raise SetupError("The package could not be validated. Check its formats, aggregate-only contents and consistent database backup.") from None

    def install(self, package: Path, token: str):
        self.root.mkdir(parents=True, exist_ok=True, mode=0o700)
        lock = self.root / ".installing"
        try:
            lock.mkdir(mode=0o700)
        except FileExistsError:
            raise SetupError("Another setup is in progress. Wait before trying again.") from None
        workspace = None
        committed = False
        try:
            if self.selected() is not None:
                raise SetupError("Setup is already complete. Existing installations are never overwritten.")
            if not token or token != self.token(package):
                raise SetupError("The ZIP changed or has no valid preview. Preview it again before installing.")
            with tempfile.TemporaryDirectory(prefix="install-", dir=self.root) as temp:
                unpacked = Path(temp)
                summary, archives, by_hash = inspect_package(package, unpacked, synthetic_only=self.synthetic_only)
                workspace = self.root / "workspaces" / uuid4().hex
                workspace.mkdir(parents=True, mode=0o700)
                for old, new in CONFIG_FILES.items():
                    dst = workspace / "config" / new
                    dst.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
                    shutil.copyfile(unpacked / old, dst)
                for path in by_hash.values():
                    dst = workspace / "data/import-workbooks" / path.relative_to(unpacked)
                    dst.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
                    shutil.copyfile(path, dst)
                database = workspace / "data/data/benchmark.sqlite"
                database.parent.mkdir(parents=True, mode=0o700)
                with open_readonly(unpacked / "benchmark.sqlite") as original, sqlite3.connect(database) as copied:
                    original.backup(copied)
                # Only the newly restored copy changes. Goal/revision/result values stay intact.
                with sqlite3.connect(database) as connection:
                    for ident, checksum in archives:
                        source = by_hash[checksum]
                        dst = workspace / "data/sources" / UUID(str(ident)).hex / ("source" + source.suffix.lower())
                        dst.parent.mkdir(parents=True, mode=0o700)
                        shutil.copyfile(source, dst)
                        connection.execute("UPDATE historical_imports SET storage_path=? WHERE id=?", (str(dst), ident))
                receipt = {"workspace_id": workspace.name, "installed_at": datetime.now(UTC).isoformat(),
                           "package_sha256": digest(package), "synthetic": self.synthetic_only}
                (workspace / "receipt.json").write_text(json.dumps(receipt))
                pointer = self.root / ("selection-" + uuid4().hex + ".json")
                pointer.write_text(json.dumps(receipt))
                os.replace(pointer, self.root / "active.json")
                committed = True
                return {"installed": True, "summary": summary}
        except SetupError:
            raise
        except Exception:
            raise SetupError("Installation was not completed. The previous database is unchanged. Review the package and try again.") from None
        finally:
            if workspace is not None and not committed:
                shutil.rmtree(workspace, ignore_errors=True)
            lock.rmdir()

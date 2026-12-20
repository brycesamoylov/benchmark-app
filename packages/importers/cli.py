"""Command-line entry points for bounded importer-development tools."""

from __future__ import annotations

import argparse
import sys
from collections.abc import Sequence
from pathlib import Path

from packages.importers.demo_snapshot import build_demo_snapshot
from packages.configuration import resource_path, get_runtime_paths
from packages.importers.k12_data import (
    default_k12_preview_path,
    preview_k12_import,
    write_k12_preview,
)
from packages.importers.profiling import (
    DatasetProfileError,
    default_profile_path,
    profile_dataset,
    write_profile,
)


def build_parser() -> argparse.ArgumentParser:
    """Build the importer tool command-line parser.

    Returns:
        Configured parser with bounded profiling and normalization-preview options.

    Example:
        ``build_parser().parse_args(["profile", "source.csv"])``
    """
    parser = argparse.ArgumentParser(
        prog="benchmark-importers",
        description="Inspect large education files without printing source rows.",
    )
    subparsers = parser.add_subparsers(dest="command", required=True)
    profile_parser = subparsers.add_parser(
        "profile", help="Write a bounded JSON profile for a CSV or XLSX artifact."
    )
    profile_parser.add_argument("path", type=Path)
    profile_parser.add_argument("--dataset", help="Normalized dataset label, for example mstep.")
    profile_parser.add_argument("--sheet", help="XLSX worksheet name; defaults to the first sheet.")
    profile_parser.add_argument("--output", type=Path, help="Destination JSON profile path.")
    profile_parser.add_argument("--max-columns", type=int, default=200)
    profile_parser.add_argument("--top-values", type=int, default=5)
    profile_parser.add_argument("--max-value-characters", type=int, default=120)
    profile_parser.add_argument("--memory-limit", default="1GB")
    profile_parser.add_argument("--threads", type=int, default=2)
    profile_parser.add_argument(
        "--sensitive-column",
        action="append",
        default=[],
        help="Exact additional column name whose values must be omitted; repeat as needed.",
    )
    preview_parser = subparsers.add_parser(
        "preview-k12",
        help="Validate and normalize a K-12 export while writing only bounded aggregate results.",
    )
    preview_parser.add_argument("path", type=Path)
    preview_parser.add_argument("--sheet", help="XLSX worksheet name; defaults to the first sheet.")
    preview_parser.add_argument("--output", type=Path, help="Destination JSON preview path.")
    demo_parser = subparsers.add_parser(
        "build-demo",
        help="Build the compact dashboard SQLite snapshot from a portfolio CSV.",
    )
    demo_parser.add_argument("path", type=Path, help="K-12 CSV or XLSX source artifact.")
    demo_parser.add_argument(
        "--portfolio",
        type=Path,
        default=resource_path("portfolio"),
    )
    demo_parser.add_argument(
        "--database",
        type=Path,
        default=get_runtime_paths().database,
    )
    demo_parser.add_argument(
        "--goals",
        type=Path,
        default=resource_path("catalog"),
    )
    demo_parser.add_argument(
        "--goal-rules",
        type=Path,
        default=resource_path("rules"),
    )
    demo_parser.add_argument("--sheet", help="XLSX worksheet name; defaults to the first sheet.")
    demo_parser.add_argument("--rebuild", action="store_true")
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    """Run a bounded importer-development command.

    Args:
        argv: Optional command arguments excluding the program name.

    Returns:
        Process exit code: zero on success and two for a safe command failure.

    Example:
        ``main(["profile", "raw_data/mstep/2026.csv", "--dataset", "mstep"])``
    """
    args = build_parser().parse_args(argv)
    if args.command == "profile":
        return _run_profile(args)
    if args.command == "preview-k12":
        return _run_k12_preview(args)
    return _run_demo_snapshot(args)


def _run_demo_snapshot(args: argparse.Namespace) -> int:
    try:
        if not args.goals.is_file() or not args.goal_rules.is_file():
            raise ValueError(
                "External goal catalog and rules are required for build-demo; use init for an empty portfolio"
            )
        summary = build_demo_snapshot(
            args.path,
            args.portfolio,
            args.database,
            sheet=args.sheet,
            rebuild=args.rebuild,
            goals_path=args.goals if args.goals.is_file() else None,
            goal_rules_path=args.goal_rules if args.goal_rules.is_file() else None,
        )
    except (OSError, ValueError) as error:
        print(f"Demo snapshot failed: {error}", file=sys.stderr)
        return 2
    print(f"Database: {summary.database_path}")
    print(f"Status: {summary.status}")
    print(f"Source rows streamed: {summary.source_rows_read}")
    print(f"Portfolio schools: {summary.portfolio_schools}")
    print(f"Portfolio buildings: {summary.portfolio_buildings}")
    print(f"Facts: {summary.facts_written}")
    print(f"Statewide facts: {summary.statewide_facts}")
    print(f"District facts: {summary.district_facts}")
    print(f"Goal schools: {summary.goal_schools}")
    print(f"Goals: {summary.goals}")
    print(f"Invalid records: {summary.invalid_records}")
    return 0


def _run_profile(args: argparse.Namespace) -> int:
    try:
        profile = profile_dataset(
            args.path,
            dataset=args.dataset,
            sheet=args.sheet,
            max_columns=args.max_columns,
            top_values=args.top_values,
            max_value_characters=args.max_value_characters,
            memory_limit=args.memory_limit,
            threads=args.threads,
            sensitive_columns=frozenset(args.sensitive_column),
        )
        output_path = args.output or default_profile_path(profile)
        destination = write_profile(profile, output_path)
    except (DatasetProfileError, FileNotFoundError) as error:
        print(f"Profile failed: {error}", file=sys.stderr)
        return 2

    sensitive_count = sum(column.sensitive for column in profile.columns)
    print(f"Dataset: {profile.dataset or 'unclassified'}")
    print(f"File: {profile.file_name}")
    print(f"Rows: {profile.row_count}")
    print(f"Columns: {profile.column_count} ({profile.profiled_column_count} profiled)")
    print(f"Sensitive columns redacted: {sensitive_count}")
    print(f"Schema fingerprint: {profile.schema_fingerprint}")
    print(f"Profile: {destination}")
    return 0


def _run_k12_preview(args: argparse.Namespace) -> int:
    try:
        preview = preview_k12_import(args.path, sheet=args.sheet)
        output_path = args.output or default_k12_preview_path(preview)
        destination = write_k12_preview(preview, output_path)
    except (OSError, ValueError) as error:
        print(f"K-12 preview failed: {error}", file=sys.stderr)
        return 2

    print(f"File: {preview.file_name}")
    print(f"Sheet: {preview.sheet or '[CSV]'}")
    print(f"Source rows: {preview.rows_read}")
    print(f"Measure columns: {preview.measure_columns}")
    print(f"Normalized records: {preview.records_emitted}")
    print(f"Invalid records: {preview.invalid_records}")
    print(f"Preview: {destination}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

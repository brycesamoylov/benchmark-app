"""Generate a new fictional aggregate-only development workspace without overwrites."""

from __future__ import annotations
import argparse
import csv
import json
import os
import shlex
import shutil
from contextlib import contextmanager
from pathlib import Path

PROJECT = Path(__file__).resolve().parents[2]
SYNTHETIC_CONFIG = PROJECT / "examples/synthetic/config"


@contextmanager
def configuration_scope(config: Path, data: Path, state: Path, cache: Path):
    values = {
        "BENCHMARK_CONFIG_DIR": str(config),
        "BENCHMARK_DATA_DIR": str(data),
        "BENCHMARK_STATE_DIR": str(state),
        "BENCHMARK_CACHE_DIR": str(cache),
        "BENCHMARK_SETTINGS_FILE": str(config / "settings.env"),
        "BENCHMARK_ORGANIZATION_PATH": str(config / "organization.json"),
        "BENCHMARK_PORTFOLIO_PATH": str(config / "portfolio.csv"),
        "BENCHMARK_GOAL_CATALOG_PATH": str(config / "goals/catalog.md"),
        "BENCHMARK_GOAL_RULES_PATH": str(config / "goals/rules.json"),
        "BENCHMARK_EVIDENCE_LINKS_PATH": str(config / "goals/evidence-links.json"),
        "DASHBOARD_DATABASE_PATH": str(data / "data/benchmark.sqlite"),
        "DATABASE_URL": "sqlite+pysqlite:///:memory:",
    }
    previous = {key: os.environ.get(key) for key in values}
    os.environ.update(values)
    from apps.api.core.config import get_settings

    get_settings.cache_clear()
    try:
        yield values
    finally:
        for key, value in previous.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value
        get_settings.cache_clear()


def write_aggregate_source(path: Path):
    dimensions = [
        "Location",
        "School Year",
        "Report Category",
        "Entity Type",
        "School Level",
        "Locale",
        "County Name",
        "Building Code",
        "District Name",
        "District Code",
        "ISD Name",
        "ISD Code",
    ]
    measures = [
        "Base Count Attendance (All Grades)",
        "Attendance Rate",
        "% Chronically Absent (All Grades)",
        "% Met Benchmark M-STEP - Math (All Grades)",
        "% Met Benchmark M-STEP - ELA (All Grades)",
        "Student Count (All Grades)",
        "% Met Benchmark PSAT - ELA (8th Grade)",
        "% Met Benchmark PSAT - Math (8th Grade)",
        "% Met Benchmark SAT - ELA (11th Grade)",
        "% Met Benchmark SAT - Math (11th Grade)",
    ]
    entries = [
        ("Synthetic Cirrus Elementary", "00101", "10001", 93, 12, 57),
        ("Synthetic Umber Learning", "00201", "10002", 90, 24, 48),
        ("Synthetic Solstice Elementary", "00301", "10003", 71, 15, 62),
        ("Synthetic Solstice Secondary", "00302", "10003", 95, 17, 28),
        ("Synthetic Lyra Secondary", "00401", "10004", 89, 19, 35),
        ("Synthetic Cirrus District", "", "10001", 94, 13, 53),
        ("Synthetic Umber District", "", "10002", 88, 28, 41),
        ("Synthetic Solstice District", "", "10003", 88, 20, 46),
        ("Synthetic Lyra District", "", "10004", 91, 16, "*"),
        ("Statewide", "", "", 95, 21, 58),
    ]
    with path.open("w", newline="", encoding="utf-8") as output:
        writer = csv.writer(output)
        writer.writerow(dimensions + measures)
        for offset, year in enumerate(["2023-24", "2024-25"]):
            for name, building, district, attendance, absence, math in entries:
                writer.writerow(
                    [
                        name,
                        year,
                        "All Students/Staff",
                        "LEA School" if building else "LEA District" if district else "Statewide",
                        "Secondary" if "Secondary" in name else "Elementary",
                        "City",
                        "Synthetic County",
                        building,
                        "Synthetic District " + district if district else "",
                        district,
                        "Synthetic ISD" if district else "",
                        "07" if district else "",
                        120 + offset * 20,
                        attendance,
                        absence,
                        math,
                        49 + offset * 3,
                        120 + offset * 20,
                        56 + offset * 2
                        if building == "00301" or not building and district in {"", "10003"}
                        else "",
                        44 + offset * 3
                        if building == "00301" or not building and district in {"", "10003"}
                        else "",
                        59 + offset * 2
                        if building in {"00302", "00401"}
                        or not building
                        and district in {"", "10003", "10004"}
                        else "",
                        46 + offset * 2
                        if building in {"00302", "00401"}
                        or not building
                        and district in {"", "10003", "10004"}
                        else "",
                    ]
                )


def nwea_result(
    district,
    metric="average_test_percentile",
    *,
    n=11,
    status="available",
    subject="Language Arts",
    **changes,
):
    percent = "percent_" in metric
    row = {
        "district_name": district,
        "school_name": None,
        "level": "district",
        "term": "Spring 2025-2026",
        "school_year": "2025-2026",
        "season": "Spring",
        "subject": subject,
        "metric": metric,
        "value": round(7 / n * 100, 2) if percent else 47.25,
        "n": n,
        "numerator": 7 if percent else None,
        "denominator": n if percent else None,
        "population": "All tested students",
        "target_source": None,
        "notes": "Entirely synthetic aggregate. Calculator version synthetic-1.",
        "status": status,
        "suppressed_below_n": None,
    }
    if metric == "percent_meeting_contract_rit_target":
        row["target_source"] = "charter_contract"
    if status != "available":
        row.update(
            value=None,
            n=None,
            numerator=None,
            denominator=None,
            suppressed_below_n=10 if status == "suppressed_small_group" else None,
        )
    return {**row, **changes}


def nwea_export(rows, *, kind="full"):
    return {
        "schema_version": "1.1",
        "source": "Entirely synthetic aggregate generator",
        "export_type": kind,
        "term": "Spring 2025-2026",
        "school_year": "2025-2026",
        "season": "Spring",
        "affected_districts": sorted({r["district_name"] for r in rows}),
        "privacy": {
            "contains_student_level_records": False,
            "small_group_suppression_enabled": True,
            "minimum_n": 10,
        },
        "results": rows,
    }


def school_index_workbook(year="2024-2025"):
    from io import BytesIO
    from openpyxl import Workbook
    from packages.school_index.service import REQUIRED_COLUMNS

    book = Workbook()
    sheet = book.active
    sheet.title = "Synthetic index"
    headers = sorted(REQUIRED_COLUMNS)
    sheet.append(headers)
    for i, (building, district) in enumerate(
        [
            ("00101", "10001"),
            ("00201", "10002"),
            ("00301", "10003"),
            ("00302", "10003"),
            ("00401", "10004"),
        ]
    ):
        values = dict.fromkeys(headers, "--")
        values.update(
            SchoolYear=year,
            ISDCode="00007",
            ISDName="Synthetic ISD",
            DistrictCode=district,
            DistrictName="Synthetic District " + district,
            BuildingCode=building,
            BuildingName="Synthetic Building " + building,
            SchoolStatus="Open Active",
            CloseDate=None,
            SupportCategoryName="Universal Support",
            SupportCategoryReason="Synthetic demonstration",
            SupportCategoryNewOrRepeated="New",
            ActualGradeListSearchable="9,10,11,12"
            if i >= 3
            else "KG,1,2,3,4,5,6,7,8"
            if i == 2
            else "KG,1,2,3,4,5",
            OverallIndex=round(43.7 + i * 6.3, 2),
            GrowthIndex=round(39.2 + i * 4.7, 2),
        )
        sheet.append([values[h] for h in headers])
    output = BytesIO()
    book.save(output)
    book.close()
    return output.getvalue()


def create_synthetic_workspace(destination: Path):
    destination = destination.expanduser().resolve()
    destination.mkdir(parents=True, exist_ok=False)
    config = destination / "config"
    shutil.copytree(SYNTHETIC_CONFIG, config)
    data = destination / "data"
    state = destination / "state"
    cache = destination / "cache"
    sources = data / "sources"
    sources.mkdir(parents=True)
    for path in [
        state / "logs",
        cache / "profiles",
        cache / "temporary",
        data / "reports",
        data / "exports",
        data / "backups",
    ]:
        path.mkdir(parents=True)
    source = sources / "synthetic-k12.csv"
    write_aggregate_source(source)
    with configuration_scope(config, data, state, cache) as environment:
        from packages.importers.demo_snapshot import build_demo_snapshot

        database = data / "data/benchmark.sqlite"
        build_demo_snapshot(
            source,
            config / "portfolio.csv",
            database,
            goals_path=config / "goals/catalog.md",
            goal_rules_path=config / "goals/rules.json",
        )
        from fastapi.testclient import TestClient
        from apps.api.main import create_app

        with TestClient(
            create_app(
                dashboard_database_path=database, dashboard_static_path=destination / "no-static"
            )
        ) as client:
            for year in ["2023-2024", "2024-2025"]:
                content = school_index_workbook(year)
                preview = client.post(
                    "/api/school-index/admin/import/preview",
                    files={"file": ("synthetic-index.xlsx", content)},
                )
                if preview.status_code != 200:
                    raise RuntimeError("Synthetic School Index preview failed")
                applied = client.post(
                    "/api/school-index/admin/import/apply",
                    files={"file": ("synthetic-index.xlsx", content)},
                    data={"checksum": preview.json()["checksum"]},
                )
                if applied.status_code != 200:
                    raise RuntimeError("Synthetic School Index import failed")
            rows = []
            for district in [
                "Synthetic Cirrus Elementary",
                "Synthetic Umber Learning",
                "Synthetic Solstice District",
                "Synthetic Lyra Secondary",
            ]:
                for subject in ["Language Arts", "Mathematics"]:
                    for metric in [
                        "average_test_percentile",
                        "percent_meeting_contract_rit_target",
                        "falltospring_percent_meeting_projected_growth",
                        "average_contract_achievement_margin",
                        "falltospring_average_growth_margin",
                    ]:
                        row = nwea_result(
                            district,
                            metric,
                            subject=subject,
                            n=10 if "Cirrus" in district else 11,
                            status="suppressed_small_group" if "Lyra" in district else "available",
                        )
                        if metric.endswith("_margin") and row["status"] == "available":
                            row.update(
                                value=1.7 if subject == "Language Arts" else -0.6,
                                numerator=None,
                                denominator=None,
                            )
                        rows.append(row)
            rows.append(nwea_result("Synthetic Umber Learning", "median_rit", status="no_data"))
            payload = nwea_export(rows)
            (sources / "synthetic-nwea-schema-1.1.json").write_text(json.dumps(payload, indent=2))
            preview = client.post("/api/nwea-results/preview", json=payload)
            if preview.status_code != 200:
                raise RuntimeError("Synthetic NWEA preview failed")
            applied = client.post(
                "/api/nwea-results/import",
                params={
                    "confirmation_token": preview.json()["confirmation_token"],
                    "filename": "synthetic-nwea-schema-1.1.json",
                },
                json=payload,
            )
            if applied.status_code != 200:
                raise RuntimeError("Synthetic NWEA import failed")
            paste = "00101\t53\t64\t48\t00101\t57\t69\t52"
            for year in [2024, 2025]:
                preview = client.post(
                    "/api/nwea/admin/import/preview",
                    json={"year": year, "season": "spring", "paste": paste},
                )
                applied = client.post(
                    "/api/nwea/admin/import/apply",
                    json={"year": year, "season": "spring", "paste": paste},
                )
                if preview.status_code != 200 or applied.status_code != 200:
                    raise RuntimeError("Synthetic legacy NWEA import failed")
        environment = {k: v for k, v in environment.items() if k != "DATABASE_URL"}
        environment["DASHBOARD_STATIC_PATH"] = str(PROJECT / "apps/dashboard/out")
        (destination / "runtime.env").write_text(
            "".join(f"{key}={shlex.quote(value)}\n" for key, value in environment.items())
        )
    return destination


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workspace", required=True, type=Path)
    args = parser.parse_args()
    path = create_synthetic_workspace(args.workspace)
    print("Created entirely synthetic workspace:", path)
    print("Source runtime.env explicitly, then start uvicorn on 127.0.0.1.")


if __name__ == "__main__":
    main()

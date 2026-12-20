"""Seed a School Index source into the local demo without replacing existing records."""

import argparse
import json
from pathlib import Path

from packages.school_index.bootstrap import seed_workbook
from packages.configuration import get_runtime_paths

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("--database", type=Path, default=get_runtime_paths().database)
    args = parser.parse_args()
    result = seed_workbook(args.database.resolve(strict=True), args.source.resolve(strict=True))
    print(json.dumps({key: value for key, value in result.items() if key != "portfolio"}))
    if "portfolio" in result:
        coverage = result["portfolio"]
        print(
            f"Portfolio: {coverage['matched_buildings']}/{coverage['expected_buildings']} buildings, "
            f"{coverage['groups']} groups, {len(coverage['closed'])} closed warnings"
        )

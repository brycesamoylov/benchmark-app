"""Explicit local initialization; no startup migration or operational data copy."""

import argparse
from pathlib import Path
from packages.configuration import resource_path, get_runtime_paths
from packages.configuration.initialization import initialize_database


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=["init"])
    parser.add_argument("--database", type=Path)
    parser.add_argument("--portfolio", type=Path)
    parser.add_argument("--goals", type=Path)
    parser.add_argument("--goal-rules", type=Path)
    args = parser.parse_args()
    portfolio = args.portfolio or (
        resource_path("portfolio") if resource_path("portfolio").is_file() else None
    )
    catalog = args.goals or (
        resource_path("catalog") if resource_path("catalog").is_file() else None
    )
    rules = args.goal_rules or (
        resource_path("rules") if resource_path("rules").is_file() else None
    )
    try:
        path = initialize_database(args.database, portfolio=portfolio, catalog=catalog, rules=rules)
    except (OSError, ValueError):
        parser.exit(
            2,
            "Initialization refused: database exists or configuration is unavailable/invalid. No existing database was replaced.\n",
        )
    print(f"Initialized new local database: {path}")


if __name__ == "__main__":
    main()

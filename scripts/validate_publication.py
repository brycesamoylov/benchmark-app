"""Validate or stage an exact reviewed source-file allowlist, without Git or network writes."""

from __future__ import annotations
import argparse
import hashlib
import json
import shutil
from pathlib import Path, PurePosixPath

ROOT = Path(__file__).resolve().parents[1]
ALLOWLIST = "publication/allowlist.txt"
CHECKSUMS = "publication/SHA256.json"
FORBIDDEN_ROOTS = {
    ".git",
    "raw_data",
    "processed_data",
    "data",
    "sources",
    "reports",
    "exports",
    "backups",
    "build",
    "dist",
    "outputs",
    "tmp",
    ".venv",
    "node_modules",
    "logs",
    "cache",
    "state",
}
FORBIDDEN_SUFFIXES = {".sqlite", ".sqlite3", ".db", ".xlsx", ".xls", ".log", ".bak", ".zip"}


class PublicationError(ValueError):
    pass


def digest(path):
    h = hashlib.sha256()
    with path.open("rb") as source:
        for block in iter(lambda: source.read(1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()


def read_allowlist(root: Path):
    paths = [
        line.strip()
        for line in (root / ALLOWLIST).read_text().splitlines()
        if line.strip() and not line.startswith("#")
    ]
    if len(paths) != len(set(paths)):
        raise PublicationError("Duplicate allowlist entries")
    for raw in paths:
        path = PurePosixPath(raw)
        if (
            path.is_absolute()
            or ".." in path.parts
            or str(path) != raw
            or "\\" in raw
            or not path.parts
            or path.parts[0] in FORBIDDEN_ROOTS
            or ".git" in path.parts
        ):
            raise PublicationError("Unsafe allowlist path")
        if (
            path.suffix.lower() in FORBIDDEN_SUFFIXES
            or path.name.startswith(".env")
            and raw != ".env.example"
        ):
            raise PublicationError("Operational/generated file type in allowlist")
        if path.suffix.lower() == ".csv" and raw != "examples/synthetic/config/portfolio.csv":
            raise PublicationError("Unreviewed CSV input")
        if path.suffix.lower() == ".png" and raw not in {
            "apps/dashboard/public/branding/cs-partners.png",
            "packages/reports/assets/cs-partners.png",
        }:
            raise PublicationError("Unreviewed image")
    return paths


def validate(root: Path, *, strict=False):
    root = root.resolve()
    paths = read_allowlist(root)
    expected = json.loads((root / CHECKSUMS).read_text())
    if set(expected) != set(paths) - {CHECKSUMS}:
        raise PublicationError("Checksum manifest and allowlist disagree")
    for raw in paths:
        file = root / raw
        if file.is_symlink() or not file.resolve().is_relative_to(root) or not file.is_file():
            raise PublicationError("Missing or linked source file")
        if raw in expected and digest(file) != expected[raw]:
            raise PublicationError("Unreviewed source modification")
    if (root / ".git").exists():
        raise PublicationError("Old Git objects/configuration must not enter a publishing copy")
    if strict:
        actual = {p.relative_to(root).as_posix() for p in root.rglob("*") if p.is_file()}
        if actual != set(paths) or any(p.is_symlink() for p in root.rglob("*")):
            raise PublicationError("Publishing copy contains unapproved files or links")
    return paths


def stage(root: Path, destination: Path):
    root = root.resolve()
    destination = destination.expanduser().resolve()
    if destination == root or destination.is_relative_to(root):
        raise PublicationError("Stage outside the source tree")
    paths = validate(root)
    destination.mkdir(parents=True, exist_ok=False)
    for raw in paths:
        target = destination / raw
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(root / raw, target)
    validate(destination, strict=True)
    return len(paths)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=ROOT)
    parser.add_argument("--stage", type=Path)
    parser.add_argument("--strict", action="store_true")
    args = parser.parse_args()
    try:
        count = (
            stage(args.root, args.stage)
            if args.stage
            else len(validate(args.root, strict=args.strict))
        )
    except (OSError, ValueError):
        parser.exit(
            2,
            "Publication validation failed; review allowlist, checksums, paths and generated/operational files.\n",
        )
    print(
        json.dumps(
            {
                "approved_source_files": count,
                "old_git_directory_copied": False,
                "validation": "passed",
            }
        )
    )


if __name__ == "__main__":
    main()

"""Check a Docker-filtered context against the reviewed source checksums."""

import argparse
import hashlib
import json
from pathlib import Path

EXAMPLES = {
    "examples/synthetic/README.md", "examples/synthetic/nwea-schema-1.1.json",
    "examples/synthetic/config/portfolio.csv", "examples/synthetic/config/organization.json",
    "examples/synthetic/config/goals/catalog.md", "examples/synthetic/config/goals/rules.json",
    "examples/synthetic/config/goals/evidence-links.json",
}
EXACT = {
    ".dockerignore", "Dockerfile", "pyproject.toml", "uv.lock",
    "publication/allowlist.txt", "publication/SHA256.json",
    "scripts/validate_container_source.py", "docker/entrypoint.sh",
    "packages/reports/assets/cs-partners.png", "apps/dashboard/public/branding/cs-partners.png",
    "apps/dashboard/package.json", "apps/dashboard/pnpm-lock.yaml",
    "apps/dashboard/pnpm-workspace.yaml", "apps/dashboard/next.config.ts",
    "apps/dashboard/next-env.d.ts", "apps/dashboard/tsconfig.json", "apps/dashboard/postcss.config.mjs",
    "apps/dashboard/lib/import-reference.json", "apps/dashboard/app/globals.css",
} | EXAMPLES
REQUIRED = EXACT | {"apps/api/main.py", "packages/container_runtime.py", "database/base.py"}


def source_path(name):
    p = Path(name)
    if name in EXACT:
        return True
    if name.startswith(("apps/api/", "packages/", "database/")):
        return p.suffix == ".py"
    if name.startswith(("apps/dashboard/app/", "apps/dashboard/components/", "apps/dashboard/lib/")):
        return p.suffix in {".ts", ".tsx"}
    return False


def render_ignore(paths):
    """Explicit directory boundaries work consistently in Docker and Podman."""
    selected = sorted(p for p in paths if source_path(p))
    lines = ["# Generated source-only allowlist; regenerate with validate_container_source.py --write-ignore.", "**"]

    def directory(prefix):
        if prefix:
            lines.extend(["!" + prefix + "/", prefix + "/*"])
        children = set()
        for name in selected:
            if prefix and not name.startswith(prefix + "/"):
                continue
            remaining = name[len(prefix) + 1:] if prefix else name
            if "/" in remaining:
                children.add(remaining.split("/")[0])
            else:
                lines.append("!" + name)
        for child in sorted(children):
            directory(prefix + "/" + child if prefix else child)

    directory("")
    return "\n".join(lines) + "\n"


def validate(root):
    root = root.resolve()
    paths = [line.strip() for line in (root / "publication/allowlist.txt").read_text().splitlines()
             if line.strip() and not line.startswith("#")]
    expected = json.loads((root / "publication/SHA256.json").read_text())
    if len(paths) != len(set(paths)) or set(expected) != set(paths) - {"publication/SHA256.json"}:
        raise ValueError("Invalid reviewed manifest")
    actual = set()
    for p in root.rglob("*"):
        if p.is_symlink():
            raise ValueError("Links are forbidden")
        if not p.is_file():
            continue
        name = p.relative_to(root).as_posix()
        if not source_path(name) or name not in paths:
            raise ValueError("Unapproved context file")
        content = p.read_bytes()
        if name != "publication/SHA256.json" and hashlib.sha256(content).hexdigest() != expected[name]:
            raise ValueError("Source checksum mismatch")
        if p.suffix != ".png" and b"\0" in content:
            raise ValueError("Unexpected binary data")
        actual.add(name)
    if not REQUIRED.issubset(actual):
        raise ValueError("Missing build inputs")
    return len(actual)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, required=True)
    parser.add_argument("--write-ignore", action="store_true", help="Deliberately regenerate the source .dockerignore, then refresh reviewed checksums.")
    args = parser.parse_args()
    if args.write_ignore:
        paths = [s for s in (args.root / "publication/allowlist.txt").read_text().splitlines() if s and not s.startswith("#")]
        (args.root / ".dockerignore").write_text(render_ignore(paths))
        print("Source .dockerignore regenerated; review it and refresh publication checksums before building.")
        raise SystemExit(0)
    try:
        count = validate(args.root)
    except (OSError, ValueError):
        parser.exit(2, "Container context validation failed: review approved inputs and checksums.\n")
    print(json.dumps({"reviewed_container_inputs": count, "validation": "passed"}))

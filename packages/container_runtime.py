"""Container lifecycle and offline volume backups. No calculation or migration logic.

Private runtimes execute this mechanically; AI development uses fictional volumes only.
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import sys
import tarfile
from contextlib import contextmanager
from pathlib import Path, PurePosixPath
from uuid import uuid4

BACKUP_TREES = ("config", "data", "state", "demo")
MAX_RESTORE_BYTES = 8 * 1024 * 1024 * 1024


def runtime_root():
    root = Path(os.environ.get("BENCHMARK_RUNTIME_DIR", "/var/lib/benchmark")).absolute()
    if root == root.parent or root.is_symlink():
        raise ValueError("Use a dedicated mounted runtime directory.")
    return root


@contextmanager
def runtime_lock(root: Path):
    # Containers run Linux. Keep this import local so other platform tooling can import the module.
    import fcntl
    root.mkdir(parents=True, exist_ok=True, mode=0o700)
    state = root / "state"
    state.mkdir(exist_ok=True, mode=0o700)
    with (state / "runtime.lock").open("a+b") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise ValueError("Stop the Benchmark service before backup/restore. A process is using this volume.") from None
        yield lock


def configure(root: Path, *, demo: bool):
    """Fixed in-container paths keep archive references valid on other machines."""
    from packages.setup.service import installation_environment
    values = installation_environment(root)
    # Standard volume layout has data/benchmark.sqlite; restored setup workspaces live beside it.
    values["DASHBOARD_DATABASE_PATH"] = str(root / "data/benchmark.sqlite")
    values["DATABASE_URL"] = "sqlite+pysqlite:///:memory:"
    os.environ.update(values)
    for name in ("config", "data", "state", "cache"):
        (root / name).mkdir(exist_ok=True, mode=0o700)
    (root / "cache/temporary").mkdir(exist_ok=True, mode=0o700)
    os.environ["TMPDIR"] = str(root / "cache/temporary")
    if demo:
        os.environ.update(APP_ENV="development", SETUP_ALLOW_OPERATIONAL="false")
        destination = root / "demo"
        marker = destination / "data-kind.json"
        if not destination.exists():
            from packages.development.synthetic import create_synthetic_workspace
            create_synthetic_workspace(destination)
            marker.write_text(json.dumps({"synthetic": True}))
        if (not marker.is_file() or marker.read_text() != json.dumps({"synthetic": True})
                or not (destination / "data/data/benchmark.sqlite").is_file()):
            raise ValueError("Demo initialization is incomplete or unmarked; no existing data was replaced. Use a new demo volume.")
        os.environ.update(installation_environment(destination))
        os.environ["DASHBOARD_DATABASE_PATH"] = str(destination / "data/data/benchmark.sqlite")


def backup(root: Path, output):
    """Service must be stopped; stream an archive without printing payloads or names."""
    with runtime_lock(root):
        files = []
        for name in BACKUP_TREES:
            top = root / name
            if top.is_symlink():
                raise ValueError("Linked runtime files are not supported in backups.")
            if top.exists():
                for path in sorted(top.rglob("*")):
                    if path == root / "state/runtime.lock":
                        continue
                    if path.is_symlink() or not (path.is_dir() or path.is_file()):
                        raise ValueError("Linked or special runtime files are not supported in backups.")
                    files.append(path)
        if not files:
            raise ValueError("There is no runtime data to back up.")
        with tarfile.open(fileobj=output, mode="w|gz") as archive:
            for path in files:
                archive.add(path, arcname=path.relative_to(root).as_posix(), recursive=False)


def restore(root: Path, source):
    """Restore to a fresh volume only. Ignore archive owners; reject paths/links/devices."""
    with runtime_lock(root):
        existing = [p for p in root.rglob("*") if not p.is_dir() and p != root / "state/runtime.lock"]
        if existing or any(p.is_symlink() for p in root.rglob("*")):
            raise ValueError("Restore requires a new empty volume; existing data is never overwritten.")
        staging = root / (".restore-" + uuid4().hex)
        staging.mkdir(mode=0o700)
        seen = set()
        total = 0
        try:
            with tarfile.open(fileobj=source, mode="r|gz") as archive:
                for member in archive:
                    path = PurePosixPath(member.name)
                    if (path.is_absolute() or ".." in path.parts or not path.parts
                            or "\\" in member.name or ":" in member.name
                            or str(path) != member.name.rstrip("/")
                            or path.parts[0] not in BACKUP_TREES
                            or member.name == "state/runtime.lock"
                            or not (member.isdir() or member.isfile())):
                        raise ValueError("Unsafe or unsupported backup entry.")
                    key = path.as_posix().casefold()
                    total += member.size
                    if key in seen or len(seen) >= 100000 or total > MAX_RESTORE_BYTES:
                        raise ValueError("Duplicate entries or backup limits exceeded.")
                    seen.add(key)
                    destination = staging.joinpath(*path.parts)
                    if member.isdir():
                        destination.mkdir(parents=True, exist_ok=True, mode=0o700)
                    else:
                        destination.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
                        stream = archive.extractfile(member)
                        if stream is None:
                            raise ValueError("Unreadable backup entry.")
                        with stream, destination.open("xb") as result:
                            shutil.copyfileobj(stream, result, length=1024 * 1024)
                        destination.chmod(0o600)
            if not seen:
                raise ValueError("The backup is empty.")
            # Only empty initial directories and our own lock may already exist.
            for name in BACKUP_TREES:
                incoming = staging / name
                target = root / name
                if incoming.exists():
                    if name == "state":
                        for child in incoming.iterdir():
                            os.replace(child, target / child.name)
                    else:
                        if target.exists():
                            target.rmdir()
                        os.replace(incoming, target)
        finally:
            shutil.rmtree(staging, ignore_errors=True)


def serve(root: Path):
    os.umask(0o077)
    port = int(os.environ.get("PORT", "8000"))
    if not 1 <= port <= 65535:
        raise ValueError("PORT must be between 1 and 65535.")
    with runtime_lock(root) as lock:
        configure(root, demo=os.environ.get("BENCHMARK_DEMO", "false").lower() == "true")
        static = Path(os.environ.get("DASHBOARD_STATIC_PATH", "/app/apps/dashboard/out"))
        if not (static / "setup/index.html").is_file():
            raise ValueError("Built dashboard is missing. Rebuild the image.")
        # Preserve the volume lock across exec; uvicorn remains PID 1 for graceful shutdown.
        os.set_inheritable(lock.fileno(), True)
        os.execvp("uvicorn", ["uvicorn", "apps.api.main:app", "--host",
                             os.environ.get("BENCHMARK_BIND_HOST", "0.0.0.0"),
                             "--port", str(port), "--workers", "1", "--no-access-log"])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=("serve", "health", "backup", "restore"))
    args = parser.parse_args()
    try:
        if args.command == "health":
            from urllib.request import urlopen
            port = int(os.environ.get("PORT", "8000"))
            with urlopen(f"http://127.0.0.1:{port}/health", timeout=3) as response:
                if response.status != 200:
                    raise ValueError("Health check failed.")
        elif args.command == "backup":
            backup(runtime_root(), sys.stdout.buffer)
        elif args.command == "restore":
            restore(runtime_root(), sys.stdin.buffer)
            print("Backup restored into the empty runtime volume.")
        else:
            serve(runtime_root())
    except (OSError, ValueError, EOFError, tarfile.TarError):
        # No uploaded values, paths, archive members, credentials or DB records in errors.
        print("Benchmark container operation failed. Check storage permissions, stop the service for backup/restore, and use an empty volume for restore. No automatic reset or migration was attempted.", file=sys.stderr)
        raise SystemExit(1) from None


if __name__ == "__main__":
    main()

"""Build/export a source-only local Docker image. No push or runtime-volume access."""

from __future__ import annotations

import argparse
import gzip
import hashlib
import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from scripts.validate_container_source import source_path, validate  # noqa: E402


def digest(path):
    h = hashlib.sha256()
    with path.open("rb") as source:
        for block in iter(lambda: source.read(1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()


def stage_context(root, destination):
    paths = [s for s in (root / "publication/allowlist.txt").read_text().splitlines() if s and not s.startswith("#")]
    checksums = json.loads((root / "publication/SHA256.json").read_text())
    if len(paths) != len(set(paths)) or set(checksums) != set(paths) - {"publication/SHA256.json"}:
        raise ValueError("Review the publication manifest before packaging.")
    for name in ("docker-compose.yml",):
        file = root / name
        if (file.is_symlink() or not file.resolve().is_relative_to(root.resolve())
                or not file.is_file() or digest(file) != checksums.get(name)):
            raise ValueError("The transfer Compose file is missing or changed since review.")
    for name in (p for p in paths if source_path(p)):
        original = root / name
        if (original.is_symlink() or not original.resolve().is_relative_to(root.resolve())
                or not original.is_file()):
            raise ValueError("A required source input is missing or linked.")
        if name in checksums and digest(original) != checksums[name]:
            raise ValueError("A build input has changed since source review. Refresh reviewed checksums deliberately.")
        target = destination / name
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(original, target)
    return validate(destination)


def review_image(image):
    config = image["Config"]
    # Docker nests this in Config; Podman exposes it at the inspection top level.
    health = config.get("Healthcheck") or image.get("Healthcheck") or {}
    expected = ["CMD", "python", "-m", "packages.container_runtime", "health"]
    if health.get("Test") != expected:
        raise ValueError("Image health-check metadata is missing; no transfer package was accepted.")
    if str(config.get("User", "")).split(":")[0] != "10001":
        raise ValueError("Image must run as the reviewed nonroot user.")


def build_package(root, *, engine, output, tag="docker.io/library/benchmark:local", command=None, env=None):
    output = output.absolute()
    receipt = output.with_name(output.name + ".json")
    compose = output.parent / "docker-compose.yml"
    instructions = output.parent / "START-HERE.md"
    for path in (output, receipt, compose, instructions):
        if path.exists():
            raise ValueError("Package destination already contains output files; choose a new folder.")
    command = command or [engine]
    created = []
    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="benchmark-image-source-") as temp:
        context = Path(temp) / "source"
        context.mkdir()
        count = stage_context(root, context)
        build = command + ["build"]
        if engine == "podman":
            build += ["--format", "docker", "--layers=false"]
        subprocess.run(build + ["--tag", tag, str(context)], check=True, env=env)
        result = subprocess.run(command + ["image", "inspect", tag], check=True, env=env, stdout=subprocess.PIPE)
        image = json.loads(result.stdout)[0]
        review_image(image)
        save = command + (["save", "--format", "docker-archive"] if engine == "podman" else ["save"]) + [tag]
        try:
            with (Path(temp) / "save.log").open("wb") as errors:
                process = subprocess.Popen(save, env=env, stdout=subprocess.PIPE, stderr=errors)
                try:
                    with output.open("xb") as raw:
                        created.append(output)
                        with gzip.GzipFile(fileobj=raw, mode="wb", mtime=0, compresslevel=3) as compressed:
                            shutil.copyfileobj(process.stdout, compressed, length=1024 * 1024)
                    process.stdout.close()
                    if process.wait() != 0:
                        raise ValueError("Local image export failed; incomplete output was removed.")
                finally:
                    if process.poll() is None:
                        process.kill()
                        process.wait()
            info = {
                "image": tag, "image_id": image.get("Id", image.get("ID")),
                "os": image["Os"], "architecture": image["Architecture"],
                "archive": output.name, "archive_sha256": digest(output),
                "source_manifest_sha256": digest(root / "publication/SHA256.json"),
                "reviewed_build_inputs": count, "image_healthcheck": True,
                "operational_data_bundled": False, "published": False,
            }
            with receipt.open("x") as file:
                created.append(receipt)
                file.write(json.dumps(info, indent=2) + "\n")
            with compose.open("xb") as file:
                created.append(compose)
                file.write((root / "docker-compose.yml").read_bytes())
            with instructions.open("x") as file:
                created.append(instructions)
                file.write(f"""# Benchmark local image package

Application and fictional examples only; no company database/files are bundled.
Built for **{info['os']}/{info['architecture']}**. Use the same CPU architecture,
or rebuild from source for a different platform.

Transfer this entire folder. Install Docker with Compose v2. Verify the archive's
SHA-256 against `{receipt.name}` before loading. From this folder:

```bash
docker load -i {output.name}
docker compose up --no-build --pull never -d api
```

Open http://127.0.0.1:8080/setup/ . Try the fictional example ZIP.
Stop using `docker compose stop api`; its named volume preserves data.
Do not use `down -v` unless deliberately deleting that volume.

For a ready-made sample portfolio:

```bash
docker compose --profile demo up --no-build --pull never -d demo
```

Open http://127.0.0.1:8081/ . The demo uses a separate volume.
Default setup accepts fictional packages only. Company imports belong in a
private hosted runtime outside AI access. Authentication/hosting remain separate work.
""")
        except Exception:
            for path in created:
                path.unlink(missing_ok=True)
            raise
    return info


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--engine", choices=("docker", "podman"), default="docker")
    parser.add_argument("--output", type=Path, default=ROOT / "dist/container/benchmark-image.tar.gz")
    args = parser.parse_args()
    try:
        info = build_package(ROOT, engine=args.engine, output=args.output)
    except (OSError, ValueError, subprocess.CalledProcessError) as error:
        parser.exit(1, f"Container packaging failed: {error}\n")
    print(json.dumps(info, indent=2))


if __name__ == "__main__":
    main()

"""Transfer packaging stages source only and refuses existing outputs."""

import hashlib
import json

import pytest

from scripts.package_container import build_package, stage_context, review_image
from scripts.validate_container_source import REQUIRED


def reviewed_source(root):
    names = REQUIRED | {"docker-compose.yml"}
    for name in names:
        p = root / name
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text("# fictional reviewed source\n")
    (root / "publication/allowlist.txt").write_text("\n".join(sorted(names)) + "\n")
    (root / "publication/SHA256.json").write_text(json.dumps({
        name: hashlib.sha256((root / name).read_bytes()).hexdigest()
        for name in names if name != "publication/SHA256.json"
    }))
    return root


def test_package_context_excludes_unlisted_runtime_and_credentials(tmp_path):
    source = reviewed_source(tmp_path / "source")
    for name in ["data/fictional.sqlite", ".env", "packages/unreviewed.py"]:
        p = source / name
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text("EXPLICITLY_FICTIONAL_UNSELECTED_MARKER")
    staged = tmp_path / "staged"
    staged.mkdir()
    assert stage_context(source, staged) == len(REQUIRED)
    assert not (staged / ".env").exists()
    assert not (staged / "data").exists()
    assert not (staged / "packages/unreviewed.py").exists()


def test_changed_transfer_compose_is_rejected(tmp_path):
    source = reviewed_source(tmp_path / "source")
    (source / "docker-compose.yml").write_text("changed")
    with pytest.raises(ValueError, match="Compose"):
        stage_context(source, tmp_path / "stage")


def test_packager_never_overwrites_an_existing_archive(tmp_path):
    archive = tmp_path / "image.tar.gz"
    archive.write_bytes(b"existing-fictional-artifact")
    with pytest.raises(ValueError, match="already contains"):
        build_package(tmp_path, engine="docker", output=archive)
    assert archive.read_bytes() == b"existing-fictional-artifact"


@pytest.mark.parametrize("engine", ["docker", "podman"])
def test_image_review_supports_engine_health_metadata_layouts(engine):
    image = {"Config": {"User": "10001:10001"}}
    health = {"Test": ["CMD", "python", "-m", "packages.container_runtime", "health"]}
    (image["Config"] if engine == "docker" else image)["Healthcheck"] = health
    review_image(image)


def test_missing_health_metadata_is_not_accepted():
    with pytest.raises(ValueError, match="health-check"):
        review_image({"Config": {"User": "10001:10001"}})

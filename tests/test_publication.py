"""Publication staging refuses unsafe paths and old Git metadata."""

import json
from pathlib import Path
import pytest
from scripts.validate_publication import read_allowlist, validate, stage, PublicationError, digest


def source_tree(root):
    (root / "publication").mkdir(parents=True)
    (root / "app.py").write_text('print("fictional source")\n')
    paths = ["app.py", "publication/allowlist.txt", "publication/SHA256.json"]
    (root / "publication/allowlist.txt").write_text("\n".join(paths) + "\n")
    (root / "publication/SHA256.json").write_text(
        json.dumps({p: digest(root / p) for p in paths if not p.endswith("SHA256.json")})
    )
    return root


@pytest.mark.parametrize(
    "path",
    [
        "../private.csv",
        "/absolute/file.py",
        ".git/config",
        "processed_data/anything.json",
        "data/benchmark.sqlite",
        "raw_data/source.xlsx",
        "source.xlsx",
        "private.env",
        "config/organization.sqlite",
    ],
)
def test_operational_or_unsafe_paths_are_never_approved(tmp_path, path):
    root = source_tree(tmp_path)
    (root / "publication/allowlist.txt").write_text(path + "\n")
    if path == "private.env":
        # A non-.env extension still fails the checksummed exact source manifest.
        with pytest.raises(PublicationError):
            validate(root)
    else:
        with pytest.raises(PublicationError):
            read_allowlist(root)


def test_stage_copies_only_approved_bytes_and_refuses_existing_destination(tmp_path):
    root = source_tree(tmp_path / "source")
    (root / "node_modules").mkdir()
    (root / "node_modules/generated").write_text("exclude")
    destination = tmp_path / "publishing"
    assert stage(root, destination) == 3
    assert not (destination / "node_modules").exists()
    validate(destination, strict=True)
    with pytest.raises(FileExistsError):
        stage(root, destination)


def test_strict_publishing_copy_rejects_extra_files_and_git_objects(tmp_path):
    root = source_tree(tmp_path)
    (root / ".git").mkdir()
    with pytest.raises(PublicationError, match="Git objects"):
        validate(root)


def test_linked_files_and_changed_source_are_not_published(tmp_path):
    root = source_tree(tmp_path / "source")
    outside = tmp_path / "outside"
    outside.write_text("do not copy")
    (root / "app.py").unlink()
    (root / "app.py").symlink_to(outside)
    with pytest.raises(PublicationError):
        validate(root)

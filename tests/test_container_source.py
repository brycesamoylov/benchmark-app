"""Container build context admits only exact reviewed source inputs."""

import hashlib
import json
from pathlib import Path

import pytest
import yaml

from scripts.validate_container_source import REQUIRED, validate, render_ignore


def context(root):
    for name in REQUIRED:
        p = root / name
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text("# independently fictional source\n")
    names = sorted(REQUIRED)
    (root / "publication/allowlist.txt").write_text("\n".join(names) + "\n")
    (root / "publication/SHA256.json").write_text(json.dumps({
        name: hashlib.sha256((root / name).read_bytes()).hexdigest()
        for name in names if name != "publication/SHA256.json"
    }))
    return root


def test_exact_context_and_changed_source(tmp_path):
    root = context(tmp_path)
    assert validate(root) == len(REQUIRED)
    (root / "pyproject.toml").write_text("changed")
    with pytest.raises(ValueError):
        validate(root)


@pytest.mark.parametrize("name", [".env", "data/benchmark.sqlite", "raw_data/source.xlsx", "packages/private.json", "packages/unreviewed.py"])
def test_accidental_context_files_are_rejected(tmp_path, name):
    root = context(tmp_path)
    p = root / name
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_bytes(b"fictional test marker")
    with pytest.raises(ValueError):
        validate(root)


def test_main_compose_needs_no_private_paths_or_postgres_password():
    root = Path(__file__).resolve().parents[1]
    document = yaml.safe_load((root / "docker-compose.yml").read_text())
    assert set(document["services"]) == {"api", "demo"}
    for service in document["services"].values():
        assert service["read_only"] is True
        assert service["ports"][0].startswith("127.0.0.1:")
        assert service["volumes"][0].endswith(":/var/lib/benchmark")
    assert document["services"]["api"]["environment"]["SETUP_ALLOW_OPERATIONAL"] == "false"
    assert document["services"]["demo"]["volumes"] != document["services"]["api"]["volumes"]
    assert "${POSTGRES_PASSWORD" not in (root / "docker-compose.yml").read_text()


def test_context_rules_are_exact_and_current():
    root = Path(__file__).resolve().parents[1]
    paths = [s for s in (root / "publication/allowlist.txt").read_text().splitlines() if s and not s.startswith("#")]
    rules = (root / ".dockerignore").read_text()
    assert rules == render_ignore(paths)
    assert "!packages/container_runtime.py\n" in rules
    assert "!processed_data/" not in rules
    assert "!.env" not in rules

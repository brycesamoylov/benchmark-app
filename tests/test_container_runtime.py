"""Container helpers use freshly generated fictional files only."""

import io
import os
import tarfile

import pytest

from packages.container_runtime import backup, configure, restore, runtime_lock


@pytest.fixture(autouse=True)
def restore_container_environment():
    keys = ("BENCHMARK_CONFIG_DIR", "BENCHMARK_SETTINGS_FILE", "BENCHMARK_DATA_DIR",
            "BENCHMARK_STATE_DIR", "BENCHMARK_CACHE_DIR", "BENCHMARK_PORTFOLIO_PATH",
            "BENCHMARK_ORGANIZATION_PATH", "BENCHMARK_GOAL_CATALOG_PATH",
            "BENCHMARK_GOAL_RULES_PATH", "BENCHMARK_EVIDENCE_LINKS_PATH",
            "DASHBOARD_DATABASE_PATH", "DATABASE_URL", "TMPDIR", "APP_ENV", "SETUP_ALLOW_OPERATIONAL")
    before = {key: os.environ.get(key) for key in keys}
    yield
    for key, value in before.items():
        if value is None:
            os.environ.pop(key, None)
        else:
            os.environ[key] = value


def fake_runtime(root):
    (root / "config").mkdir(parents=True)
    (root / "config/organization.json").write_text('{"portfolio_title":"Synthetic Container Portfolio"}')
    (root / "data").mkdir()
    (root / "data/fictional.txt").write_text("independently fictional test bytes")


def test_volume_backup_restore_is_exact_and_refuses_overwrite(tmp_path):
    first, second = tmp_path / "first", tmp_path / "second"
    fake_runtime(first)
    stream = io.BytesIO()
    backup(first, stream)
    restore(second, io.BytesIO(stream.getvalue()))
    assert (first / "config/organization.json").read_bytes() == (second / "config/organization.json").read_bytes()
    assert (first / "data/fictional.txt").read_bytes() == (second / "data/fictional.txt").read_bytes()
    with pytest.raises(ValueError, match="empty volume"):
        restore(second, io.BytesIO(stream.getvalue()))
    assert (second / "data/fictional.txt").read_text() == "independently fictional test bytes"


def test_running_service_lock_blocks_backup_and_restore(tmp_path):
    fake_runtime(tmp_path)
    with runtime_lock(tmp_path):
        for fn in (backup, restore):
            with pytest.raises(ValueError, match="Stop the Benchmark service"):
                fn(tmp_path, io.BytesIO())


@pytest.mark.parametrize("name,kind", [
    ("../escape", "file"), ("/absolute", "file"), ("data/../../escape", "file"),
    ("data/link", "symlink"), ("data/hard", "hardlink"), ("data/device", "device"),
    (".env", "file"), ("state/runtime.lock", "file"), ("data\\escape", "file"),
])
def test_unsafe_archive_entries_do_not_escape_or_commit(tmp_path, name, kind):
    stream = io.BytesIO()
    with tarfile.open(fileobj=stream, mode="w:gz") as archive:
        item = tarfile.TarInfo(name)
        if kind == "symlink":
            item.type = tarfile.SYMTYPE
            item.linkname = "/unselected"
        elif kind == "hardlink":
            item.type = tarfile.LNKTYPE
            item.linkname = "/unselected"
        elif kind == "device":
            item.type = tarfile.CHRTYPE
        else:
            item.size = 4
        archive.addfile(item, io.BytesIO(b"fake") if kind == "file" else None)
    with pytest.raises(ValueError):
        restore(tmp_path / "runtime", io.BytesIO(stream.getvalue()))
    assert not (tmp_path / "escape").exists()
    assert not list((tmp_path / "runtime").glob(".restore-*"))


def test_backup_rejects_links_without_reading_target(tmp_path):
    fake_runtime(tmp_path)
    (tmp_path / "data/link").symlink_to(tmp_path / "unselected")
    with pytest.raises(ValueError, match="Linked"):
        backup(tmp_path, io.BytesIO())


def test_blank_startup_sets_paths_without_initializing_database(monkeypatch, tmp_path):
    configure(tmp_path, demo=False)
    assert not (tmp_path / "data/benchmark.sqlite").exists()
    assert all((tmp_path / name).is_dir() for name in ("config", "data", "state", "cache/temporary"))


def test_demo_is_explicit_idempotent_and_does_not_replace_unmarked_directory(monkeypatch, tmp_path):
    from packages.development import synthetic
    count = []
    def fake_generator(path):
        count.append(path)
        (path / "data/data").mkdir(parents=True)
        (path / "data/data/benchmark.sqlite").write_bytes(b"synthetic-only-test-marker")
    monkeypatch.setattr(synthetic, "create_synthetic_workspace", fake_generator)
    configure(tmp_path, demo=True)
    configure(tmp_path, demo=True)
    assert len(count) == 1
    other = tmp_path / "unmarked"
    (other / "demo").mkdir(parents=True)
    (other / "demo/preserve.txt").write_text("fictional local change")
    with pytest.raises(ValueError, match="unmarked"):
        configure(other, demo=True)
    assert (other / "demo/preserve.txt").read_text() == "fictional local change"

"""Only independently fictional packages are used in setup/restore tests."""

import json
import sqlite3
import stat
import zipfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from apps.api.main import create_app
from packages.configuration import load_organization
from packages.configuration.runtime import runtime_environment
from packages.setup.example import build_example
from packages.setup.service import CONFIG_FILES, FOLDERS, SetupError, SetupManager, digest


@pytest.fixture(scope="module")
def fictional_package(tmp_path_factory):
    return build_example(tmp_path_factory.mktemp("fictional-setup-package"))


def changed(package, tmp_path, transform):
    with zipfile.ZipFile(package) as archive:
        members = {n: archive.read(n) for n in archive.namelist()}
    members = transform(members)
    target = tmp_path / "changed.zip"
    with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED) as output:
        for name, body in members.items():
            output.writestr(name, body)
    return target


def test_restore_preserves_results_revisions_and_reconnects_every_archive(fictional_package, tmp_path):
    current = tmp_path / "current.sqlite"
    current.write_bytes(b"EXISTING_DATABASE_MUST_STAY_UNCHANGED")
    manager = SetupManager(current)
    before = digest(current)
    preview = manager.preview(fictional_package)
    assert preview["schools"] == 4
    assert preview["nwea_results"] > 0
    assert preview["goal_revisions"] > 0
    assert {f["name"] for f in preview["folders"]} == set(FOLDERS)
    assert manager.selected() is None
    result = manager.install(fictional_package, preview["confirmation_token"])
    assert result["installed"]
    selected = manager.selected()
    assert selected is not None
    assert digest(current) == before
    assert set(CONFIG_FILES.values()) == {p.relative_to(selected / "config").as_posix() for p in (selected / "config").rglob("*") if p.is_file()}
    with zipfile.ZipFile(fictional_package) as z:
        original = tmp_path / "original.sqlite"
        original.write_bytes(z.read("Benchmark setup/benchmark.sqlite"))
    with sqlite3.connect(original) as source, sqlite3.connect(selected / "data/data/benchmark.sqlite") as restored:
        for table in ["nwea_calculator_results", "nwea_aggregates", "goal_catalog_revisions", "dataset_versions"]:
            assert source.execute(f'SELECT * FROM "{table}" ORDER BY id').fetchall() == restored.execute(f'SELECT * FROM "{table}" ORDER BY id').fetchall()
        for path, checksum in restored.execute("SELECT storage_path,checksum FROM historical_imports"):
            assert Path(path).is_relative_to(selected)
            assert digest(Path(path)) == checksum
    with pytest.raises(SetupError, match="already complete"):
        manager.install(fictional_package, preview["confirmation_token"])
    assert manager.selected() == selected
    assert not (manager.root / ".installing").exists()


def test_api_setup_bootstraps_empty_installation_and_survives_app_restart(fictional_package, tmp_path):
    database = tmp_path / "first-run.sqlite"
    with TestClient(create_app(dashboard_database_path=database, dashboard_static_path=tmp_path / "static")) as client:
        status = client.get("/api/setup/status").json()
        assert status["synthetic_only"] and not status["installed"]
        content = fictional_package.read_bytes()
        headers = {"content-type": "application/zip"}
        preview = client.post("/api/setup/preview", content=content, headers=headers)
        assert preview.status_code == 200, preview.text
        assert client.post("/api/setup/install", content=content, headers=headers).status_code == 422
        headers.update({"x-benchmark-preview": preview.json()["confirmation_token"], "x-benchmark-aggregate-confirmed": "yes"})
        response = client.post("/api/setup/install", content=content, headers=headers)
        assert response.status_code == 200, response.text
        assert client.get("/api/setup/status").json()["installed"]
        for route in ["/api/dashboard/context", "/api/dashboard/goals?kind=authorizer", "/api/dashboard/goals?kind=micip", "/api/nwea-results/context", "/api/school-index/context"]:
            assert client.get(route).status_code == 200
        assert client.post("/api/setup/preview", content=content, headers=headers).status_code == 409
    assert not database.exists()
    with TestClient(create_app(dashboard_database_path=database, dashboard_static_path=tmp_path / "static")) as restarted:
        assert restarted.get("/api/dashboard/context").status_code == 200


@pytest.mark.parametrize("name", ["../escape", "/absolute", "bad\\path", "folder/../escape", "C:/secret", ".env"])
def test_unsafe_or_unexpected_zip_members_are_rejected(fictional_package, tmp_path, name):
    package = changed(fictional_package, tmp_path, lambda files: {**files, name: b"synthetic"})
    manager = SetupManager(tmp_path / "current.sqlite")
    with pytest.raises(SetupError):
        manager.preview(package)
    assert manager.selected() is None
    assert not (tmp_path / "escape").exists()
    assert not list(manager.root.glob("preview-*"))


def test_symlink_and_duplicate_zip_entries_are_rejected(fictional_package, tmp_path):
    for linked in [True, False]:
        package = tmp_path / f"unsafe-{linked}.zip"
        package.write_bytes(fictional_package.read_bytes())
        with zipfile.ZipFile(package, "a") as output:
            if linked:
                info = zipfile.ZipInfo("Benchmark setup/link")
                info.create_system = 3
                info.external_attr = (stat.S_IFLNK | 0o777) << 16
                output.writestr(info, "/unselected")
            else:
                output.writestr("Benchmark setup/ORGANIZATION.JSON", "{}")
        with pytest.raises(SetupError):
            SetupManager(tmp_path / "current.sqlite").preview(package)


@pytest.mark.parametrize("missing", ["organization.json", "benchmark.sqlite", "02-school-index/"])
def test_missing_required_files_or_workbooks_fail_without_install(fictional_package, tmp_path, missing):
    package = changed(fictional_package, tmp_path, lambda files: {k: v for k, v in files.items() if not (k.endswith(missing) or missing in k)})
    with pytest.raises(SetupError, match="Missing"):
        SetupManager(tmp_path / "current.sqlite").preview(package)


def test_development_rejects_unmarked_packages_before_reading_payloads(fictional_package, tmp_path):
    package = changed(fictional_package, tmp_path, lambda files: {k: v for k, v in files.items() if not k.endswith("synthetic-package.json")})
    with pytest.raises(SetupError, match="fictional"):
        SetupManager(tmp_path / "current.sqlite").preview(package)


def test_changed_file_and_concurrent_install_do_not_overwrite(fictional_package, tmp_path):
    manager = SetupManager(tmp_path / "current.sqlite")
    preview = manager.preview(fictional_package)
    altered = tmp_path / "altered.zip"
    altered.write_bytes(fictional_package.read_bytes() + b"changed")
    with pytest.raises(SetupError, match="changed"):
        manager.install(altered, preview["confirmation_token"])
    assert manager.selected() is None
    (manager.root / ".installing").mkdir()
    with pytest.raises(SetupError, match="in progress"):
        manager.install(fictional_package, preview["confirmation_token"])
    assert manager.selected() is None


def test_invalid_schema_and_trigger_cannot_be_installed(fictional_package, tmp_path):
    def corrupt(files):
        original = tmp_path / "schema.sqlite"
        original.write_bytes(files["Benchmark setup/benchmark.sqlite"])
        with sqlite3.connect(original) as db:
            db.execute("CREATE TABLE student_records (student_id TEXT)")
        return {**files, "Benchmark setup/benchmark.sqlite": original.read_bytes()}
    package = changed(fictional_package, tmp_path, corrupt)
    with pytest.raises(SetupError, match="unsupported schema"):
        SetupManager(tmp_path / "current.sqlite").preview(package)


def test_changed_workbook_does_not_match_stored_archive_checksum(fictional_package, tmp_path):
    def corrupt(files):
        return {k: (body + b"\n" if k.endswith(".csv") else body) for k, body in files.items()}
    package = changed(fictional_package, tmp_path, corrupt)
    with pytest.raises(SetupError, match="archive is missing or changed"):
        SetupManager(tmp_path / "current.sqlite").preview(package)


def test_admin_and_same_origin_guards_run_before_upload_read(tmp_path):
    with TestClient(create_app(dashboard_database_path=tmp_path / "missing.sqlite", local_admin_enabled=False)) as client:
        assert client.post("/api/setup/preview", content=b"not-read").status_code == 403
        assert client.get("/api/setup/example.zip").status_code == 403
    with TestClient(create_app(dashboard_database_path=tmp_path / "missing.sqlite")) as client:
        response = client.post("/api/setup/preview", content=b"not-read", headers={"origin": "https://untrusted.example"})
        assert response.status_code == 403


def test_request_configuration_does_not_leak_between_threads(tmp_path):
    def title(name):
        config = tmp_path / name
        config.mkdir()
        (config / "organization.json").write_text(json.dumps({"portfolio_title": name}))
        with runtime_environment({"BENCHMARK_ORGANIZATION_PATH": str(config / "organization.json")}):
            return load_organization().portfolio_title
    original = load_organization().portfolio_title
    with ThreadPoolExecutor(max_workers=2) as pool:
        assert list(pool.map(title, ["Synthetic A", "Synthetic B"])) == ["Synthetic A", "Synthetic B"]
    assert load_organization().portfolio_title == original


def test_status_accepts_only_official_drive_links(monkeypatch, tmp_path):
    with TestClient(create_app(dashboard_database_path=tmp_path / "missing.sqlite")) as client:
        for value in ["javascript:alert(1)", "https://untrusted.example/folder", "https://drive.google.com:bad/folder"]:
            monkeypatch.setenv("BENCHMARK_SHARED_DRIVE_URL", value)
            assert client.get("/api/setup/status").json()["drive_url"] is None
        monkeypatch.setenv("BENCHMARK_SHARED_DRIVE_URL", "https://drive.google.com/drive/folders/fictional-example")
        assert client.get("/api/setup/status").json()["drive_url"].endswith("fictional-example")


def test_oversized_upload_rejected_without_writing_payload(tmp_path):
    from packages.setup.service import MAX_UPLOAD
    database = tmp_path / "missing.sqlite"
    with TestClient(create_app(dashboard_database_path=database)) as client:
        response = client.post("/api/setup/preview", content=b"unused", headers={
            "content-type": "application/zip", "content-length": str(MAX_UPLOAD + 1),
        })
        assert response.status_code == 413
    assert not SetupManager(database).root.exists()


def test_unsafe_database_objects_and_suppression_are_rejected(fictional_package, tmp_path):
    for index, kind in enumerate(["trigger", "private_json", "small_group"]):
        folder = tmp_path / str(index)
        folder.mkdir()
        def corrupt(files):
            original = folder / "unsafe.sqlite"
            original.write_bytes(files["Benchmark setup/benchmark.sqlite"])
            with sqlite3.connect(original) as db:
                if kind == "trigger":
                    db.execute("CREATE TRIGGER unsafe AFTER UPDATE ON historical_imports BEGIN SELECT 1; END")
                else:
                    ident, raw = db.execute("SELECT id,data FROM nwea_calculator_results WHERE json_extract(data,'$.status')='available' LIMIT 1").fetchone()
                    data = json.loads(raw)
                    if kind == "private_json":
                        data["student_id"] = "EXPLICITLY_FICTIONAL_MARKER"
                    else:
                        data.update(n=9, numerator=None, denominator=None)
                    db.execute("UPDATE nwea_calculator_results SET data=? WHERE id=?", (json.dumps(data), ident))
            return {**files, "Benchmark setup/benchmark.sqlite": original.read_bytes()}
        package = changed(fictional_package, folder, corrupt)
        manager = SetupManager(folder / "current.sqlite")
        with pytest.raises(SetupError) as error:
            manager.preview(package)
        assert "EXPLICITLY_FICTIONAL_MARKER" not in str(error.value)
        assert manager.selected() is None


def test_failed_configuration_validation_cleans_up_and_hides_values(fictional_package, tmp_path):
    package = changed(fictional_package, tmp_path, lambda files: {
        **files, "Benchmark setup/organization.json": b'{"invalid":"FICTIONAL_PRIVATE_MARKER"}',
    })
    manager = SetupManager(tmp_path / "current.sqlite")
    # Confirmation hash is not authorization: even a correctly constructed token
    # must rerun validation at install time and leave the previous state intact.
    with pytest.raises(SetupError) as error:
        manager.install(package, manager.token(package))
    assert "FICTIONAL_PRIVATE_MARKER" not in str(error.value)
    assert manager.selected() is None
    assert not list(manager.root.glob("install-*"))
    assert not (manager.root / ".installing").exists()


def test_zip_without_outer_folder_is_supported(fictional_package, tmp_path):
    package = changed(fictional_package, tmp_path, lambda files: {k.removeprefix("Benchmark setup/"): v for k, v in files.items()})
    assert SetupManager(tmp_path / "current.sqlite").preview(package)["schools"] == 4

from pathlib import Path
from types import SimpleNamespace
import pytest
from mymulme import config, storage
from test_web import isolated_app


def test_explicit_folder_and_status_do_not_mutate_config(tmp_path, monkeypatch):
    original = config.EXTERNAL_PHOTO_DIR
    monkeypatch.setenv("MYMULME_PHOTO_DIR", str(tmp_path))
    assert storage.drive_status()["path"] == str(tmp_path)
    assert storage.drive_status()["mounted"]
    assert config.EXTERNAL_PHOTO_DIR == original


def test_missing_original_rebased_to_new_volume(tmp_path, monkeypatch):
    new = tmp_path / "new"
    new.mkdir()
    photo = new / "portrait.jpg"
    photo.touch()
    monkeypatch.setenv("MYMULME_PHOTO_DIR", str(new))
    assert storage.resolve_photo_path(config.EXTERNAL_PHOTO_DIR / "portrait.jpg") == photo
    assert storage.resolve_photo_path(tmp_path / "unrelated.jpg") == tmp_path / "unrelated.jpg"


def test_configured_uuid_cannot_escape_device_directory(monkeypatch):
    monkeypatch.setenv("MYMULME_DRIVE_UUID", "../sda1")
    with pytest.raises(ValueError):
        storage.configured_device()


def test_mount_only_uses_configured_volume(tmp_path, monkeypatch):
    import shutil
    import subprocess
    device = tmp_path / "known-volume"
    device.touch()
    monkeypatch.setattr(storage, "configured_device", lambda: device)
    monkeypatch.setattr(config, "is_external_drive_mounted", lambda: False)
    monkeypatch.setattr(shutil, "which", lambda _: "/usr/bin/udisksctl")
    calls = []
    def run(args, **kwargs):
        calls.append(args)
        return SimpleNamespace(returncode=1, stdout="", stderr="Permission denied")
    monkeypatch.setattr(subprocess, "run", run)
    success, message = config.mount_external_drive()
    assert not success and "Permission denied" in message
    assert calls == [["/usr/bin/udisksctl", "mount", "--no-user-interaction", "-b", str(device)]]


def test_mounted_folder_never_requests_mount(tmp_path, monkeypatch):
    import subprocess
    monkeypatch.setenv("MYMULME_PHOTO_DIR", str(tmp_path))
    monkeypatch.setattr(subprocess, "run", lambda *a, **k: pytest.fail("Must not mount"))
    assert config.mount_external_drive()[0]


def test_drive_api_requires_admin(isolated_app, monkeypatch):
    from mymulme import web_backend as wb
    client, db, _, _ = isolated_app
    assert client.get("/api/drive/status").status_code in (401, 403)
    assert client.post("/api/drive/mount").status_code in (401, 403)
    assert db.create_user("drive_admin", "safe-long-password", role="admin")
    login = client.post("/api/auth/login", json={"username": "drive_admin", "password": "safe-long-password"})
    assert login.status_code == 200
    monkeypatch.setattr(config, "mount_external_drive", lambda: (True, "Ready"))
    monkeypatch.setattr(wb, "drive_status", lambda: {"mounted": True, "path": "/mock/MyMulMe"})
    assert client.get("/api/drive/status").json()["mounted"]
    mounted = client.post("/api/drive/mount")
    assert mounted.status_code == 200
    assert mounted.json()["path"] == "/mock/MyMulMe"

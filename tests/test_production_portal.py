from __future__ import annotations

import io
from types import SimpleNamespace
from pathlib import Path

import numpy as np
from PIL import Image

import mymulme.production_portal as portal
from test_web import isolated_app  # re-use the isolated database/application fixture


def _frame(color: tuple[int, int, int]) -> bytes:
    output = io.BytesIO()
    Image.new("RGB", (160, 120), color).save(output, "JPEG")
    return output.getvalue()


def _capture_form(challenge: dict, colors=None):
    colors = colors or [(90, 80, 70), (130, 80, 70), (90, 130, 70)]
    data = {"challenge_id": challenge["challenge_id"]}
    files = {
        name: (f"{name}.jpg", _frame(color), "image/jpeg")
        for name, color in zip(("forward", "right", "left"), colors)
    }
    portal._challenges[challenge["challenge_id"]]["verified_poses"] = ["forward", "right", "left"]
    return data, files


def test_approval_scans_all_photos_not_fixed_top_five_thousand(monkeypatch):
    saved = []
    class FakeDb:
        conn = SimpleNamespace(execute=lambda *_: SimpleNamespace(fetchone=lambda: [6001]))
        def biometric_profiles(self, unused):
            return [{"user_id": 4}]
        def replace_user_matches(self, user_id, matches):
            saved.extend(matches)
    class FakeSearch:
        def face_search(self, vector, k):
            assert k == 6001
            return [(6001, .81), (1, .40)]
    monkeypatch.setattr(portal, "_db", lambda: FakeDb())
    monkeypatch.setattr(portal, "_wb", lambda: SimpleNamespace(get_searcher=lambda: FakeSearch()))
    monkeypatch.setattr(portal, "_decrypt_embedding", lambda profile: np.array([1, 0], dtype=np.float32))
    assert portal._build_matches(4) == 1
    assert saved == [(6001, .81)]


def test_private_registration_approval_face_login_and_gallery(isolated_app, monkeypatch):
    client, db, photo_ids, _ = isolated_app
    portal._challenges.clear()
    portal._attempts.clear()
    monkeypatch.setattr(portal, "_encryption_key", lambda: b"E" * 32)
    monkeypatch.setattr(portal, "_media_key", lambda: b"M" * 32)
    monkeypatch.setattr(
        portal.COORDINATOR,
        "detect_faces",
        lambda _path: [{"embedding": np.array([1.0, 0.0], dtype=np.float32), "bbox": [20, 10, 140, 110], "det_score": 0.99,
                        "kps": [[55, 45], [105, 45], [80, 68], [62, 88], [98, 88]]}],
    )

    # Registration never creates a reusable participant password and requires email verification.
    started = client.post("/api/v1/registration/start", json={
        "full_name": "Pilot Person", "email": "pilot@example.com", "consent": True,
    })
    assert started.status_code == 200
    token = started.json()["local_verification_token"]
    challenge = client.post("/api/v1/registration/verify", data={"token": token}).json()
    data, files = _capture_form(challenge)
    completed = client.post("/api/v1/registration/complete", data=data, files=files)
    assert completed.status_code == 200
    assert completed.json() == {"status": "pending_approval"}

    identity = db.pending_identities()[0]
    assert identity["email"] == "pilot@example.com"
    assert identity["status"] == "pending"

    admin = db.create_user("secure_admin", "correct horse battery staple", role="admin", full_name="Admin")
    login = client.post("/api/auth/login", json={"username": "secure_admin", "password": "correct horse battery staple"})
    assert login.status_code == 200
    approved = client.post(f"/api/v1/admin/registrations/{identity['id']}/approve")
    assert approved.status_code == 200
    assert approved.json()["photo_count"] >= 1
    client.post("/api/auth/logout")

    face_challenge = client.post("/api/v1/auth/face/start").json()
    data, files = _capture_form(face_challenge)
    face_login = client.post("/api/v1/auth/face/complete", data=data, files=files)
    assert face_login.status_code == 200

    gallery = client.get("/api/v1/me/photos")
    assert gallery.status_code == 200
    photos = gallery.json()["photos"]
    assert photos
    first_page = client.get('/api/v1/me/photos?page_size=1').json()
    assert len(first_page['photos']) == 1
    assert first_page['total'] == len(photos)
    if len(photos) > 1:
        assert first_page['next_offset'] == 1
        second_page = client.get('/api/v1/me/photos?page_size=1&offset=1').json()
        assert second_page['photos'][0] != first_page['photos'][0]
    assert client.get('/api/v1/me/photos?offset=-1').status_code == 422
    assert client.get('/api/v1/me/photos?page_size=201').status_code == 422
    assert set(photos[0]) == {"thumbnail", "view"}
    serialized = str(photos[0]).lower()
    for forbidden in ("filename", "folder", "score", "photo_id", "tags", "notes"):
        assert forbidden not in serialized

    media = client.get(photos[0]["thumbnail"])
    assert media.status_code == 200
    assert media.headers["cache-control"] == "private, no-store"

    # The external originals may be disconnected after login. Both gallery
    # thumbnails and the photo viewer must still serve the cached copy.
    for photo_id in photo_ids:
        Path(db.photo(photo_id)["path"]).unlink()
    assert client.get(photos[0]["thumbnail"]).status_code == 200
    assert client.get(photos[0]["view"]).status_code == 200

    # Membership is rechecked after a link was issued; a revoked match cannot
    # remain accessible until the signed URL expires.
    db.replace_user_matches(int(identity['id']), [])
    assert client.get(photos[0]['thumbnail']).status_code == 403


def test_portal_media_requires_approved_face_session(isolated_app):
    client, _db, _ids, _ = isolated_app
    response = client.get("/api/v1/me/photos")
    assert response.status_code == 401


def test_registration_requires_consent_and_hides_email_existence(isolated_app):
    client, _db, _ids, _ = isolated_app
    denied = client.post("/api/v1/registration/start", json={
        "full_name": "No Consent", "email": "person@example.com", "consent": False,
    })
    assert denied.status_code == 400
    recovery = client.post("/api/v1/auth/recovery/start", json={"email": "missing@example.com"})
    assert recovery.status_code == 200
    assert recovery.json() == {"status": "verification_sent"}


def test_camera_pose_checks_advance_automatically(isolated_app, monkeypatch):
    client, _db, _ids, _ = isolated_app
    portal._challenges.clear()
    poses = iter((80, 94, 65))  # forward, first side, opposite side

    def detect(_path):
        nose_x = next(poses)
        return [{"embedding": np.array([1.0, 0.0], dtype=np.float32),
                 "bbox": [20, 10, 140, 110], "det_score": 0.99,
                 "kps": [[55, 45], [105, 45], [nose_x, 68], [62, 88], [98, 88]]}]

    monkeypatch.setattr(portal.COORDINATOR, "detect_faces", detect)
    created = portal._new_challenge("login")
    challenge = {"challenge_id": created["id"]}
    for index, step in enumerate(("forward", "right", "left")):
        response = client.post(
            "/api/v1/camera/pose",
            data={"challenge_id": challenge["challenge_id"], "step": step},
            files={"frame": (f"{step}.jpg", _frame((80 + index * 30, 90, 100)), "image/jpeg")},
        )
        assert response.status_code == 200
        assert response.json()["verified"] is True
    assert response.json()["done"] is True


def test_face_login_is_not_started_without_an_approved_profile(isolated_app):
    client, _db, _ids, _ = isolated_app
    response = client.post("/api/v1/auth/face/start")
    assert response.status_code == 409
    assert "Complete registration" in response.json()["detail"]


def test_interrupted_registration_can_resume(isolated_app):
    client, _db, _ids, _ = isolated_app
    payload = {"full_name": "Resume Person", "email": "resume@example.com", "consent": True}
    first = client.post("/api/v1/registration/start", json=payload)
    second = client.post("/api/v1/registration/start", json=payload)
    assert first.status_code == 200
    assert second.status_code == 200
    assert second.json().get("local_verification_token")

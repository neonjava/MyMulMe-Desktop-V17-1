from __future__ import annotations

import io

import numpy as np
from PIL import Image

import mymulme.production_portal as portal
from test_web import isolated_app  # re-use the isolated database/application fixture


def _frame(color: tuple[int, int, int]) -> bytes:
    output = io.BytesIO()
    Image.new("RGB", (160, 120), color).save(output, "JPEG")
    return output.getvalue()


def _capture_form(challenge: dict, colors=None):
    colors = colors or [(90, 80, 70), (130, 80, 70), (90, 130, 70), (90, 80, 130)]
    data = {"challenge_id": challenge["challenge_id"], "spoken_phrase": challenge["phrase"]}
    files = {
        name: (f"{name}.jpg", _frame(color), "image/jpeg")
        for name, color in zip(("neutral", "blink", "turn", "speak"), colors)
    }
    files["audio"] = ("challenge.webm", b"temporary-audio", "audio/webm")
    return data, files


def test_private_registration_approval_face_login_and_gallery(isolated_app, monkeypatch):
    client, db, photo_ids, _ = isolated_app
    portal._challenges.clear()
    portal._attempts.clear()
    monkeypatch.setattr(portal, "_encryption_key", lambda: b"E" * 32)
    monkeypatch.setattr(portal, "_media_key", lambda: b"M" * 32)
    monkeypatch.setattr(portal, "_verify_speech", lambda _audio, _phrase: None)
    monkeypatch.setattr(portal, "_verify_active_video", lambda _video: None)
    monkeypatch.setattr(
        portal.COORDINATOR,
        "detect_faces",
        lambda _path: [{"embedding": np.array([1.0, 0.0], dtype=np.float32), "bbox": [20, 10, 140, 110], "det_score": 0.99}],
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
    assert set(photos[0]) == {"thumbnail", "view"}
    serialized = str(photos[0]).lower()
    for forbidden in ("filename", "folder", "score", "photo_id", "tags", "notes"):
        assert forbidden not in serialized

    media = client.get(photos[0]["thumbnail"])
    assert media.status_code == 200
    assert media.headers["cache-control"] == "private, no-store"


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

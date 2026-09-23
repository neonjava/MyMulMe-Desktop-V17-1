"""Isolated integration test suite for MyMulMe Web Application.

Uses a temporary isolated database and mock images to thoroughly test API endpoints
without depending on or mutating the production database.
"""
from __future__ import annotations

import io
import json
from pathlib import Path
import numpy as np
import pytest
from fastapi.testclient import TestClient
from PIL import Image

import mymulme.web_backend as wb
from mymulme.db import DB
from mymulme.search import SearchEngine


@pytest.fixture
def isolated_app(tmp_path, monkeypatch):
    """Fixture providing a FastAPI TestClient backed by an isolated temporary database."""
    test_db_path = tmp_path / "test_api.db"
    test_db = DB(test_db_path)
    test_searcher = SearchEngine(test_db)

    # Create 3 test image files
    img_dir = tmp_path / "images"
    img_dir.mkdir()
    photo_ids = []
    for i, color in enumerate([(255, 0, 0), (0, 255, 0), (0, 0, 255)]):
        img_path = img_dir / f"test_{i}.jpg"
        im = Image.new("RGB", (64, 48), color=color)
        im.save(img_path)
        pid = test_db.add_photo(str(img_path), 64, 48)
        photo_ids.append(pid)

    # Setup initial metadata
    test_db.save_semantic(photo_ids[0], [1.0, 0.0, 0.0])
    test_db.save_semantic(photo_ids[1], [0.0, 1.0, 0.0])
    test_db.save_semantic(photo_ids[2], [0.5, 0.5, 0.0])

    test_db.replace_faces(photo_ids[0], [{"embedding": [1.0, 0.0], "bbox": [10, 10, 30, 30], "det_score": 0.95}])
    test_db.replace_faces(photo_ids[1], [{"embedding": [0.0, 1.0], "bbox": [15, 15, 35, 35], "det_score": 0.90}])

    test_db.replace_tags(photo_ids[0], ["Landscape", "Red"])
    test_db.replace_tags(photo_ids[1], ["Portrait", "Green"])
    test_db.set_notes(photo_ids[0], "Sample red test image")

    # Patch global instances in web_backend
    monkeypatch.setattr(wb, "get_db", lambda: test_db)
    monkeypatch.setattr(wb, "get_searcher", lambda: test_searcher)
    monkeypatch.setattr(wb, "DB_PATH", test_db_path)
    monkeypatch.setattr(wb, "THUMB_DIR", tmp_path / "thumbs")
    (tmp_path / "thumbs").mkdir(exist_ok=True)
    monkeypatch.setattr(wb, "UPLOAD_DIR", tmp_path / "uploads")
    (tmp_path / "uploads").mkdir(exist_ok=True)

    client = TestClient(wb.app)
    return client, test_db, photo_ids, img_dir


def test_api_status_isolated(isolated_app):
    client, db, ids, _ = isolated_app
    res = client.get("/api/status")
    assert res.status_code == 200
    data = res.json()
    assert data["database"]["total_photos"] == 3
    assert data["database"]["semantic_vectors"] == 3
    assert data["database"]["detected_faces"] == 2
    assert "diagnostics" in data


def test_api_photos_pagination_and_filters(isolated_app):
    client, db, ids, _ = isolated_app
    
    # 1. Basic pagination
    res = client.get("/api/photos?page=1&page_size=2")
    assert res.status_code == 200
    data = res.json()
    assert data["total"] == 3
    assert data["page"] == 1
    assert len(data["items"]) == 2

    # 2. Tag filter
    res_tag = client.get("/api/photos?tag=Red")
    assert res_tag.status_code == 200
    assert res_tag.json()["total"] == 1
    assert res_tag.json()["items"][0]["id"] == ids[0]

    # 3. Notes filter
    res_notes = client.get("/api/photos?has_notes=true")
    assert res_notes.status_code == 200
    assert res_notes.json()["total"] == 1
    assert res_notes.json()["items"][0]["id"] == ids[0]

    # 4. Text search filter
    res_search = client.get("/api/photos?search=Sample")
    assert res_search.status_code == 200
    assert res_search.json()["total"] == 1


def test_api_photo_detail_and_thumbnail_creation(isolated_app):
    client, db, ids, _ = isolated_app
    
    # Photo detail
    res = client.get(f"/api/photos/{ids[0]}")
    assert res.status_code == 200
    data = res.json()
    assert data["id"] == ids[0]
    assert data["notes"] == "Sample red test image"
    assert "Landscape" in data["tags"]
    assert len(data["faces"]) == 1
    assert data["faces"][0]["det_score"] == 0.95

    # Thumbnail endpoint (generates on-demand thumbnail)
    thumb_res = client.get(f"/api/photos/{ids[0]}/thumbnail")
    assert thumb_res.status_code == 200
    assert thumb_res.headers["content-type"] == "image/jpeg"

    # Full-file serving
    file_res = client.get(f"/api/photos/{ids[0]}/file")
    assert file_res.status_code == 200
    assert file_res.headers["content-type"] == "image/jpeg"


def test_metadata_mutations_via_api(isolated_app):
    client, db, ids, _ = isolated_app
    target_id = ids[1]

    # 1. Replace tags
    res = client.post(f"/api/photos/{target_id}/tags", json={"tags": ["UpdatedTag", "Verified"]})
    assert res.status_code == 200
    assert set(res.json()["tags"]) == {"UpdatedTag", "Verified"}
    assert set(db.tags_for(target_id)) == {"UpdatedTag", "Verified"}

    # 2. Update notes
    res_notes = client.post(f"/api/photos/{target_id}/notes", json={"notes": "Updated note via API"})
    assert res_notes.status_code == 200
    assert res_notes.json()["notes"] == "Updated note via API"
    assert db.photo(target_id)["notes"] == "Updated note via API"

    # 3. Bulk add tags
    res_bulk = client.post("/api/photos/bulk-tags", json={"photo_ids": [ids[0], ids[1]], "tags": ["Batch2026"]})
    assert res_bulk.status_code == 200
    assert "Batch2026" in db.tags_for(ids[0])
    assert "Batch2026" in db.tags_for(ids[1])

    # 4. Bulk remove tag
    res_remove = client.post("/api/photos/bulk-remove-tag", json={"photo_ids": [ids[0], ids[1]], "tag": "Batch2026"})
    assert res_remove.status_code == 200
    assert "Batch2026" not in db.tags_for(ids[0])


def test_api_upload_validation(isolated_app):
    client, db, ids, _ = isolated_app

    # 1. Empty file upload
    res = client.post("/api/search/face-upload", files={"file": ("empty.jpg", b"", "image/jpeg")}, data={"k": "10"})
    assert res.status_code == 400
    assert "Empty upload" in res.text

    # 2. Invalid non-image content
    res_corrupt = client.post(
        "/api/search/face-upload",
        files={"file": ("corrupt.jpg", b"NOT_AN_IMAGE_DATA_BYTES_12345", "image/jpeg")},
        data={"k": "10"}
    )
    assert res_corrupt.status_code == 400
    assert "Invalid image format" in res_corrupt.text

    # 3. Out of bounds k parameter
    res_k = client.post(
        "/api/search/face-upload",
        files={"file": ("test.jpg", b"dummy", "image/jpeg")},
        data={"k": "999"}
    )
    assert res_k.status_code == 400
    assert "must be between 1 and 200" in res_k.text

    # 4. Oversized upload rejection with incremental read bound (413 Payload Too Large)
    oversized_data = b"X" * (20 * 1024 * 1024 + 1024)
    res_large = client.post(
        "/api/search/face-upload",
        files={"file": ("large.jpg", oversized_data, "image/jpeg")},
        data={"k": "10"}
    )
    assert res_large.status_code == 413
    assert "File too large" in res_large.text
    # Verify no leaked files in UPLOAD_DIR
    assert len(list(wb.UPLOAD_DIR.glob("upload_*.tmp"))) == 0


def test_hybrid_search_contract_and_validation(isolated_app):
    client, db, ids, _ = isolated_app

    # 1. Empty text query rejection
    res = client.post("/api/search/hybrid", json={"query": "   ", "photo_id": ids[0], "beta": 1.0})
    assert res.status_code == 422 or res.status_code == 400

    # 2. Missing face reference rejection
    res_noface = client.post("/api/search/hybrid", json={"query": "nature", "beta": 1.0})
    assert res_noface.status_code == 400


def test_legacy_face_and_hybrid_api_pages_all_qualifying_photos(isolated_app, monkeypatch):
    client, db, ids, img_dir = isolated_app
    for index in range(121):
        photo_id = db.add_photo(str(img_dir / f"virtual_{index}.jpg"), 64, 48,
            mtime=100 + index, mtime_ns=100000 + index, file_size=100)
        db.save_semantic(photo_id, [1.0, 0.0, 0.0])
        db.replace_faces(photo_id, [{"embedding": [1.0, 0.0],
            "bbox": [10, 10, 30, 30], "det_score": .9}])
    monkeypatch.setattr(wb.COORDINATOR, "encode_text", lambda query: np.array([1, 0, 0], dtype=np.float32))
    face_id = db.faces_for(ids[0])[0]["id"]
    for endpoint, payload in (
        ("/api/search/face", {"face_id": face_id, "k": 60}),
        ("/api/search/hybrid", {"face_id": face_id, "query": "portrait", "k": 60}),
    ):
        first = client.post(endpoint, json={**payload, "page": 1})
        third = client.post(endpoint, json={**payload, "page": 3})
        assert first.status_code == third.status_code == 200
        assert first.json()["total"] == third.json()["total"] == 122
        assert len(first.json()["results"]) == 60
        assert len(third.json()["results"]) == 2
        assert all(item["matched_faces"] for item in third.json()["results"])

    monkeypatch.setattr(wb.COORDINATOR, "best_face_embedding", lambda path: np.array([1, 0], dtype=np.float32))
    content = io.BytesIO()
    Image.new("RGB", (32, 32), "white").save(content, "JPEG")
    for endpoint, form in (
        ("/api/search/face-upload", {"k": "60", "page": "3"}),
        ("/api/search/hybrid-upload", {"k": "60", "page": "3", "query": "portrait"}),
    ):
        response = client.post(endpoint, data=form,
            files={"file": ("person.jpg", content.getvalue(), "image/jpeg")})
        assert response.status_code == 200, response.text
        assert response.json()["total"] == 122
        assert len(response.json()["results"]) == 2


def test_cross_origin_protection(isolated_app):
    client, db, ids, _ = isolated_app

    # Mutation request with external malicious origin header must be blocked with 403 Forbidden
    res = client.post(
        f"/api/photos/{ids[0]}/tags",
        json={"tags": ["Malicious"]},
        headers={"Origin": "https://attacker.evil.com"}
    )
    assert res.status_code == 403
    assert "forbidden" in res.text.lower()


def test_missing_model_dependency_returns_json(isolated_app, monkeypatch):
    client, db, ids, _ = isolated_app
    def missing(query):
        raise ModuleNotFoundError("No module named 'einops'", name='einops')
    monkeypatch.setattr(wb.COORDINATOR, 'encode_text', missing)
    with TestClient(wb.app, raise_server_exceptions=False) as safe_client:
        response = safe_client.post('/api/search/semantic', json={'query': 'meeting', 'k': 3})
    assert response.status_code == 500
    assert 'einops' in response.json()['detail']
    assert response.headers['content-type'].startswith('application/json')


def test_user_auth_lifecycle_and_role_protection(isolated_app):
    client, db, ids, _ = isolated_app

    # 1. Check initial /api/auth/me; production no longer creates a default admin.
    res_me = client.get("/api/auth/me")
    assert res_me.status_code == 200
    assert res_me.json()["authenticated"] is False

    # 2. Provision and login as an explicit administrator.
    assert db.create_user("admin_test", "secure-admin-password", role="admin", full_name="Administrator")
    res_admin_login = client.post("/api/auth/login", json={"username": "admin_test", "password": "secure-admin-password"})
    assert res_admin_login.status_code == 200
    admin_token = res_admin_login.json()["token"]
    assert res_admin_login.json()["user"]["role"] == "admin"

    # 3. Admin can list users
    admin_headers = {"Authorization": f"Bearer {admin_token}"}
    res_users = client.get("/api/admin/users", headers=admin_headers)
    assert res_users.status_code == 200
    assert len(res_users.json()["users"]) >= 1

    # 4. Register standard user
    res_reg = client.post("/api/auth/register", json={
        "username": "event_guest",
        "password": "guestpass123",
        "full_name": "Event Guest",
    })
    assert res_reg.status_code == 200
    assert res_reg.json()["user"]["role"] == "user"

    # 5. Login as regular user
    res_user_login = client.post("/api/auth/login", json={"username": "event_guest", "password": "guestpass123"})
    assert res_user_login.status_code == 200
    user_token = res_user_login.json()["token"]
    user_headers = {"Authorization": f"Bearer {user_token}"}

    # 6. Regular user is forbidden from admin endpoints
    res_admin_forbidden = client.get("/api/admin/users", headers=user_headers)
    assert res_admin_forbidden.status_code == 403

    res_indexing_forbidden = client.post("/api/indexing/start", json={"folder": "/tmp", "kind": "both"}, headers=user_headers)
    assert res_indexing_forbidden.status_code == 403

    # 7. Regular user can access /api/user/photos
    res_my_photos = client.get("/api/user/photos", headers=user_headers)
    assert res_my_photos.status_code == 200
    assert res_my_photos.json()["count"] == 0

    # 8. User logout
    res_logout = client.post("/api/auth/logout", headers=user_headers)
    assert res_logout.status_code == 200

    # Token is now invalidated
    res_after_logout = client.get("/api/user/photos", headers=user_headers)
    assert res_after_logout.status_code == 401


def test_user_photo_upload_and_face_matching(isolated_app, monkeypatch):
    """Test standard user photo upload and face matching search workflow."""
    client, test_db, ids, _ = isolated_app

    # 1. Register and login as user
    res_reg = client.post("/api/auth/register", json={
        "username": "photographer1",
        "password": "pass1234photographer",
        "full_name": "Photo Grapher",
    })
    assert res_reg.status_code == 200
    token = client.post("/api/auth/login", json={"username": "photographer1", "password": "pass1234photographer"}).json()["token"]
    headers = {"Authorization": f"Bearer {token}"}

    # 2. Upload photo via /api/user/photos/upload
    # Mock COORDINATOR detect and encode_image to avoid requiring heavy neural weights in unit test
    def mock_detect(path):
        return [{"embedding": [0.8, 0.6], "bbox": [10, 10, 50, 50], "det_score": 0.98}]
    def mock_encode_image(path):
        return [0.5, 0.5]

    monkeypatch.setattr(wb.COORDINATOR, "detect_faces", mock_detect)
    monkeypatch.setattr(wb.COORDINATOR, "encode_image", mock_encode_image)

    buf = io.BytesIO()
    Image.new("RGB", (100, 100), color=(120, 150, 200)).save(buf, format="JPEG")
    buf.seek(0)

    upload_res = client.post(
        "/api/user/photos/upload",
        files={"file": ("my_portrait.jpg", buf.getvalue(), "image/jpeg")},
        headers=headers,
    )
    assert upload_res.status_code == 200
    photo_data = upload_res.json()
    assert photo_data["success"] is True
    assert "photo_id" in photo_data
    uploaded_id = photo_data["photo_id"]

    # 3. Retrieve user photos via GET /api/user/photos
    photos_res = client.get("/api/user/photos", headers=headers)
    assert photos_res.status_code == 200
    user_photos = photos_res.json()["photos"]
    assert len(user_photos) == 1
    assert user_photos[0]["id"] == uploaded_id

    # 4. Find My Photos via POST /api/user/find-my-photos
    searcher = wb.get_searcher()
    searcher.invalidate_cache()

    ref_buf = io.BytesIO()
    Image.new("RGB", (80, 80), color=(200, 100, 50)).save(ref_buf, format="JPEG")
    ref_buf.seek(0)

    match_res = client.post(
        "/api/user/find-my-photos",
        files={"file": ("reference_selfie.jpg", ref_buf.getvalue(), "image/jpeg")},
        data={"k": 10},
        headers=headers,
    )
    assert match_res.status_code == 200
    match_data = match_res.json()
    assert "matched_count" in match_data
    assert "results" in match_data
    assert match_data["matched_count"] >= 1

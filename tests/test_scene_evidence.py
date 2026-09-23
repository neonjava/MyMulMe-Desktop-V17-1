"""Tests for SceneEvidenceService and scene evidence API endpoints."""
import json
import pytest
from pathlib import Path
from fastapi import HTTPException
from starlette.testclient import TestClient

from mymulme.db import DB
from mymulme.scene_evidence import SceneEvidenceService, create_scene_evidence_router
import mymulme.web_backend as wb


def mock_extractor(path):
    return {
        "text": "Stanford University Commencement 2026",
        "words": [
            {"text": "Stanford", "confidence": 0.95, "bbox": [10, 10, 100, 30]},
            {"text": "University", "confidence": 0.93, "bbox": [110, 10, 220, 30]},
            {"text": "Commencement", "confidence": 0.88, "bbox": [10, 40, 180, 60]},
            {"text": "2026", "confidence": 0.99, "bbox": [190, 40, 250, 60]},
        ],
        "width": 800,
        "height": 600,
        "coordinate_space": "exif_oriented_original",
        "person_action_verified": False,
        "logo_verified": False,
    }


@pytest.fixture
def evidence_setup(tmp_path):
    db_path = tmp_path / "test.db"
    db = DB(db_path)
    
    # Create sample image file on disk
    img_file = tmp_path / "photo1.jpg"
    img_file.write_bytes(b"\xff\xd8\xff\xe0\x00\x10JFIF" + b"\x00" * 100)
    
    # Add photo to database
    with db._lock:
        cur = db.conn.execute(
            """INSERT INTO photos (path, filename, folder, width, height, mtime, mtime_ns, file_size)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
            (str(img_file), "photo1.jpg", str(tmp_path), 800, 600,
             img_file.stat().st_mtime, img_file.stat().st_mtime_ns, img_file.stat().st_size)
        )
        photo_id = cur.lastrowid

    service = SceneEvidenceService(db, extractor=mock_extractor, capacity=5, autostart=False)
    yield service, db, photo_id, img_file
    service.close()


def test_enqueue_and_process_job(evidence_setup):
    service, db, photo_id, _ = evidence_setup
    
    job = service.enqueue(photo_id, interactive=True)
    assert job["state"] == "queued"
    assert job["photo_id"] == photo_id
    assert job["progress"] == 0

    # Idempotent re-enqueue returns existing job
    re_job = service.enqueue(photo_id, interactive=True)
    assert re_job["id"] == job["id"]

    # Process job synchronously
    processed = service.process_next()
    assert processed is True

    updated_job = service.get(job["id"])
    assert updated_job["state"] == "completed"
    assert updated_job["progress"] == 1
    assert updated_job["evidence"]["text"] == "Stanford University Commencement 2026"
    assert len(updated_job["evidence"]["words"]) == 4


def test_search_scoped_to_candidate_ids(evidence_setup):
    service, db, photo_id, _ = evidence_setup
    service.enqueue(photo_id)
    service.process_next()

    # Query matching Stanford within candidate_ids
    results = service.search("Stanford", candidate_ids=[photo_id])
    assert len(results) == 1
    assert results[0]["photo_id"] == photo_id
    assert results[0]["evidence"]["words"][0]["text"] == "Stanford"

    # Query not in candidates
    results = service.search("Stanford", candidate_ids=[999])
    assert len(results) == 0

    # Search term not in evidence text
    results = service.search("Harvard", candidate_ids=[photo_id])
    assert len(results) == 0

    # Case insensitive multi-word search
    results = service.search("stanford 2026", candidate_ids=[photo_id])
    assert len(results) == 1


def test_cancel_job(evidence_setup):
    service, db, photo_id, _ = evidence_setup
    job = service.enqueue(photo_id)
    assert job["state"] == "queued"

    cancelled = service.cancel(job["id"])
    assert cancelled["state"] == "cancelled"

    # Processing next should find nothing to do
    assert service.process_next() is False


def test_capacity_limit(evidence_setup):
    service, db, photo_id, img_file = evidence_setup
    service.capacity = 1
    service.enqueue(photo_id)

    # Create another photo
    img2 = img_file.parent / "photo2.jpg"
    img2.write_bytes(b"\xff\xd8\xff\xe0" + b"\x00" * 50)
    with db._lock:
        cur = db.conn.execute(
            """INSERT INTO photos (path, filename, folder, width, height, mtime, mtime_ns, file_size)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
            (str(img2), "photo2.jpg", str(img2.parent), 400, 300,
             img2.stat().st_mtime, img2.stat().st_mtime_ns, img2.stat().st_size)
        )
        pid2 = cur.lastrowid

    with pytest.raises(HTTPException) as excinfo:
        service.enqueue(pid2)
    assert excinfo.value.status_code == 429


def test_missing_or_modified_photo(evidence_setup):
    service, db, photo_id, img_file = evidence_setup
    job = service.enqueue(photo_id)

    # Touch file to change mtime
    img_file.write_bytes(b"\xff\xd8\xff\xe0" + b"\x01" * 200)

    # process_next should detect modified source stamp and fail/retry
    service.process_next()
    job_after = service.get(job["id"])
    assert "Photo changed" in (job_after["error"] or "")


def test_scene_evidence_api_endpoints(evidence_setup, monkeypatch):
    service, db, photo_id, _ = evidence_setup
    # Route handlers must use the temporary database and synchronous service.
    # Merely overriding authentication would start OCR on the user's library.
    monkeypatch.setattr(wb, "get_db", lambda: db)
    monkeypatch.setattr("mymulme.scene_evidence.SceneEvidenceService", lambda *args, **kwargs: service)
    admin_user = {"id": 1, "username": "admin", "role": "admin"}
    
    wb.app.dependency_overrides[wb.require_admin] = lambda: admin_user
    client = TestClient(wb.app)
    try:
        # Enqueue job via API
        resp = client.post("/api/scene-evidence/jobs", json={"photo_id": photo_id, "interactive": True})
        assert resp.status_code == 200
        job_id = resp.json()["id"]

        # Check job status via API
        resp = client.get(f"/api/scene-evidence/jobs/{job_id}")
        assert resp.status_code == 200
        assert resp.json()["state"] in ("queued", "running", "completed")

        # Search via API
        resp = client.post("/api/scene-evidence/search", json={"query": "stanford", "candidate_ids": [photo_id]})
        assert resp.status_code == 200
        data = resp.json()
        assert data["scope"] == "visible_text"
        assert data["person_action_verified"] is False
    finally:
        wb.app.dependency_overrides.pop(wb.require_admin, None)


def test_search_ignores_stale_evidence(evidence_setup):
    service, _, photo_id, path = evidence_setup
    service.enqueue(photo_id)
    service.process_next()
    assert service.search("Stanford", [photo_id])
    path.write_bytes(b"replacement photo")
    assert service.search("Stanford", [photo_id]) == []


def test_cancel_during_extraction_does_not_publish(evidence_setup):
    service, _, photo_id, _ = evidence_setup
    job = service.enqueue(photo_id)
    def extract(path):
        service.cancel(job["id"])
        return mock_extractor(path)
    service.extractor = extract
    service.process_next()
    assert service.get(job["id"])["state"] == "cancelled"
    assert service.search("Stanford", [photo_id]) == []


def test_change_during_extraction_does_not_publish(evidence_setup):
    service, _, photo_id, _ = evidence_setup
    job = service.enqueue(photo_id)
    def extract(path):
        path.write_bytes(b"changed during extraction")
        return mock_extractor(path)
    service.extractor = extract
    service.process_next()
    assert service.get(job["id"])["state"] != "completed"
    assert service.search("Stanford", [photo_id]) == []


def test_batch_indexes_only_selected_person_candidates(evidence_setup, monkeypatch):
    import numpy as np
    service, db, photo_id, _ = evidence_setup
    with db._lock:
        face_id = db.conn.execute("INSERT INTO faces(photo_id,face_no,embedding,dim) VALUES(?,?,?,?)",
            (photo_id, 0, np.ones(2, dtype=np.float32).tobytes(), 2)).lastrowid

    class CandidateSearch:
        def people_search(self, references, *, page, page_size):
            assert len(references) == 1
            assert page_size == 200
            return {"results": [{"id": photo_id}], "total": 1}

    monkeypatch.setattr(wb, "get_db", lambda: db)
    monkeypatch.setattr(wb, "get_searcher", lambda: CandidateSearch())
    monkeypatch.setattr("mymulme.scene_evidence.SceneEvidenceService", lambda *args, **kwargs: service)
    wb.app.dependency_overrides[wb.require_admin] = lambda: {"id": 1, "role": "admin"}
    try:
        client = TestClient(wb.app)
        response = client.post("/api/scene-evidence/batch", json={"face_ids": [face_id], "limit": 25})
        assert response.status_code == 200
        batch = response.json()
        assert batch["complete"] is True
        assert batch["next_offset"] == 1
        assert len(batch["jobs"]) == 1
        job_id = batch["jobs"][0]["id"]
        status = client.post("/api/scene-evidence/batch/status", json={"job_ids": [job_id]})
        assert status.status_code == 200
        cancelled = client.post("/api/scene-evidence/batch/cancel", json={"job_ids": [job_id]})
        assert cancelled.json()["jobs"][0]["state"] == "cancelled"
        assert client.post("/api/scene-evidence/batch", json={"face_ids": [face_id, face_id]}).status_code == 422
        assert client.post("/api/scene-evidence/batch", json={"face_ids": [999]}).status_code == 404
    finally:
        wb.app.dependency_overrides.pop(wb.require_admin, None)

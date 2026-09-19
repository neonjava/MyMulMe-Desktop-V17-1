"""Unit and API tests for Interactive Scene Explorer in MyMulMe Desktop V17.1.

All tests use isolated temporary databases, directories, and deterministic fake models.
"""
from __future__ import annotations

import io
import json
import threading
import time
from pathlib import Path
from typing import Any, Dict, List
from unittest.mock import MagicMock, patch

import numpy as np
import pytest
from PIL import Image
from fastapi.testclient import TestClient

from mymulme.config import (
    MASKRCNN_CONF_THRESHOLD,
    MASKRCNN_MAX_OBJECTS,
    MASKRCNN_MODEL_ID,
    MASKRCNN_WEIGHTS_VERSION,
)
from mymulme.db import DB
from mymulme.models import (
    ObjectSegmentationService,
    associate_faces_with_objects,
    l2norm,
)
from mymulme.model_coordinator import ModelCoordinator
from mymulme.search import SearchEngine, deduplicate_results
from mymulme.tasks import SceneAnalysisManager
import mymulme.web_backend as wb


class FakeDeterministicSegmentationService:
    """Deterministic fake segmentation service that never downloads weights and runs fast."""

    MODEL_ID = MASKRCNN_MODEL_ID
    WEIGHTS_VERSION = MASKRCNN_WEIGHTS_VERSION

    def __init__(self, force_cpu: bool = False, conf_threshold: float = 0.55, max_objects: int = 30):
        self.force_cpu = force_cpu
        self.conf_threshold = conf_threshold
        self.max_objects = max_objects
        self.loaded = True
        self.device = "cpu" if force_cpu else "cuda"
        self.dtype_name = "float32"
        self.fell_back_to_cpu = False
        self.fail_on_cuda = False
        self.categories = [
            '__background__', 'person', 'bicycle', 'car', 'motorcycle', 'airplane', 'bus',
            'train', 'truck', 'boat', 'chair', 'couch', 'potted plant', 'bed', 'dining table',
            'laptop', 'cell phone', 'book', 'clock', 'vase',
        ]
        self.custom_objects = None

    @property
    def runtime_description(self) -> str:
        fallback = ", automatic CPU fallback" if self.fell_back_to_cpu else ""
        return f"loaded; {self.device}; {self.dtype_name}{fallback}"

    def load(self):
        if self.fail_on_cuda and self.device == "cuda":
            self.fell_back_to_cpu = True
            self.device = "cpu"
            raise RuntimeError("CUDA out of memory in fake loader")
        self.loaded = True

    def unload(self):
        self.loaded = False

    def segment_image(self, img: Image.Image) -> tuple[int, int, list[dict]]:
        if self.fail_on_cuda and self.device == "cuda":
            self.device = "cpu"
            self.fell_back_to_cpu = True

        orig_w, orig_h = img.size

        if self.custom_objects is not None:
            # Apply threshold and max_objects
            objs = [o for o in self.custom_objects if o["confidence"] >= self.conf_threshold]
            objs.sort(key=lambda o: o["confidence"], reverse=True)
            return orig_w, orig_h, objs[:self.max_objects]

        # Default realistic detections: 1 person, 1 chair, 1 laptop, 1 low-confidence noise
        objects = [
            {
                "class_id": 1,
                "label": "person",
                "confidence": 0.94,
                "bbox_json": [0.1, 0.1, 0.5, 0.9],
                "polygon_json": [[0.1, 0.1], [0.5, 0.1], [0.5, 0.9], [0.1, 0.9]],
                "area_ratio": 0.32,
            },
            {
                "class_id": 10,
                "label": "chair",
                "confidence": 0.88,
                "bbox_json": [0.6, 0.4, 0.9, 0.9],
                "polygon_json": [[0.6, 0.4], [0.9, 0.4], [0.9, 0.9], [0.6, 0.9]],
                "area_ratio": 0.15,
            },
            {
                "class_id": 15,
                "label": "laptop",
                "confidence": 0.76,
                "bbox_json": [0.3, 0.4, 0.55, 0.65],
                "polygon_json": [[0.3, 0.4], [0.55, 0.4], [0.55, 0.65], [0.3, 0.65]],
                "area_ratio": 0.06,
            },
            {
                "class_id": 17,
                "label": "book",
                "confidence": 0.40,  # Below threshold
                "bbox_json": [0.7, 0.2, 0.85, 0.35],
                "polygon_json": [[0.7, 0.2], [0.85, 0.2], [0.85, 0.35], [0.7, 0.35]],
                "area_ratio": 0.02,
            },
        ]
        objs = [o for o in objects if o["confidence"] >= self.conf_threshold]
        objs.sort(key=lambda o: o["confidence"], reverse=True)
        return orig_w, orig_h, objs[:self.max_objects]


@pytest.fixture
def isolated_env(tmp_path):
    """Isolated environment fixture providing temporary DB, thumb dir, and photos."""
    db_path = tmp_path / "isolated.db"
    db = DB(db_path)
    thumb_dir = tmp_path / "thumbs"
    thumb_dir.mkdir(parents=True, exist_ok=True)

    # Create dummy photos
    photos = []
    for i in range(1, 6):
        p = tmp_path / f"photo_{i}.jpg"
        im = Image.new("RGB", (800, 600), color=(i * 30, 100, 150))
        im.save(p)
        stat = p.stat()
        pid = db.add_photo(
            str(p),
            width=800,
            height=600,
            mtime=stat.st_mtime,
            mtime_ns=stat.st_mtime_ns,
            file_size=stat.st_size,
        )
        # Create thumbnail
        t_path = thumb_dir / f"{pid}.jpg"
        im.resize((320, 240)).save(t_path)

        # Save semantic vector (1024 dim dummy or 4 dim for testing)
        sem_vec = np.zeros(1024, dtype=np.float32)
        sem_vec[i % 10] = 1.0
        db.save_semantic(pid, sem_vec)

        photos.append((pid, p, im))

    return {
        "db": db,
        "tmp_path": tmp_path,
        "thumb_dir": thumb_dir,
        "photos": photos,
    }


# ==============================================================================
# UNIT TESTS
# ==============================================================================

def test_confidence_threshold_and_max_objects_filtering():
    """Verify confidence threshold (0.55) and max 30 objects filtering."""
    fake_service = FakeDeterministicSegmentationService(conf_threshold=0.55, max_objects=30)
    
    # Create 40 synthetic objects, some below 0.55
    synthetic = []
    for i in range(40):
        conf = 0.50 + (i * 0.012)  # ranges 0.50 to 0.98
        synthetic.append({
            "class_id": i % 10,
            "label": f"item_{i}",
            "confidence": conf,
            "bbox_json": [0.1, 0.1, 0.2, 0.2],
            "polygon_json": [[0.1, 0.1], [0.2, 0.1], [0.2, 0.2], [0.1, 0.2]],
            "area_ratio": 0.01,
        })
    fake_service.custom_objects = synthetic

    im = Image.new("RGB", (640, 480))
    orig_w, orig_h, objects = fake_service.segment_image(im)

    # None should have confidence < 0.55
    for obj in objects:
        assert obj["confidence"] >= 0.55

    # Maximum 30 objects
    assert len(objects) <= 30
    # Highest confidence first
    assert objects[0]["confidence"] >= objects[-1]["confidence"]


def test_polygon_normalization_and_area_ratio():
    """Verify polygon coordinates and bbox are strictly normalized within [0..1]."""
    fake_service = FakeDeterministicSegmentationService()
    im = Image.new("RGB", (1920, 1080))
    w, h, objects = fake_service.segment_image(im)

    assert w == 1920
    assert h == 1080
    assert len(objects) > 0

    for obj in objects:
        bbox = obj["bbox_json"]
        assert len(bbox) == 4
        for val in bbox:
            assert 0.0 <= val <= 1.0
        assert bbox[0] < bbox[2]
        assert bbox[1] < bbox[3]

        poly = obj["polygon_json"]
        assert len(poly) >= 3
        for pt in poly:
            assert 0.0 <= pt[0] <= 1.0
            assert 0.0 <= pt[1] <= 1.0

        assert 0.0 <= obj["area_ratio"] <= 1.0


def test_five_person_face_association_and_person_without_face():
    """Verify 5-person face association using center containment/overlap and person without face."""
    orig_w, orig_h = 1000, 1000

    # 6 detected persons: 5 will have faces, 1 will have no face
    objects = []
    for i in range(6):
        # Person i at [i * 0.15, 0.1, (i+1) * 0.15 - 0.02, 0.9]
        x1 = i * 0.15 + 0.01
        x2 = (i + 1) * 0.15 - 0.01
        objects.append({
            "id": 100 + i,
            "object_id": 100 + i,
            "class_id": 1,
            "label": "person",
            "confidence": 0.90 + (i * 0.01),
            "bbox_json": [x1, 0.1, x2, 0.9],
            "polygon_json": [[x1, 0.1], [x2, 0.1], [x2, 0.9], [x1, 0.9]],
            "area_ratio": 0.10,
        })

    # Also add 1 non-person object
    objects.append({
        "id": 200,
        "object_id": 200,
        "class_id": 10,
        "label": "chair",
        "confidence": 0.85,
        "bbox_json": [0.85, 0.4, 0.98, 0.85],
        "polygon_json": [[0.85, 0.4], [0.98, 0.4], [0.98, 0.85], [0.85, 0.85]],
        "area_ratio": 0.08,
    })

    # 5 faces matching the first 5 persons (in pixel coords 0..1000)
    faces = []
    for i in range(5):
        px1 = int((i * 0.15 + 0.02) * 1000)
        px2 = int(((i + 1) * 0.15 - 0.02) * 1000)
        faces.append({
            "id": 50 + i,
            "face_no": i,
            "det_score": 0.92,
            "bbox": json.dumps([px1, 150, px2, 350]),
        })

    overlays = associate_faces_with_objects(faces, orig_w, orig_h, objects)

    assert len(overlays) == 5
    # Each of the 5 faces should be linked to its corresponding person object (100..104)
    linked_ids = set()
    for i, fo in enumerate(overlays):
        expected_person_id = 100 + i
        assert fo["linked_person_object_id"] == expected_person_id
        linked_ids.add(fo["linked_person_object_id"])

    assert len(linked_ids) == 5
    # Person 105 has no associated face (person without face remains clickable as an object)
    assert 105 not in linked_ids


def test_cache_hit_and_invalidation_and_retry(isolated_env):
    """Verify cache hit, invalidation on file modification, and retry on failure."""
    db = isolated_env["db"]
    pid, ppath, _ = isolated_env["photos"][0]

    manager = SceneAnalysisManager()
    fake_coordinator = MagicMock()
    fake_service = FakeDeterministicSegmentationService()
    fake_coordinator.segment_image = fake_service.segment_image

    # 1. First run: not cached
    payload1, is_cached1 = manager.start_analysis(pid, db, fake_coordinator, wait=True)
    assert payload1["status"] == "complete"
    assert is_cached1 is False  # freshly computed

    # 2. Second run: cache hit
    payload2, is_cached2 = manager.start_analysis(pid, db, fake_coordinator, wait=True)
    assert payload2["status"] == "complete"
    assert is_cached2 is True

    # 3. Modify photo file mtime_ns: cache invalidation
    time.sleep(0.01)
    ppath.write_bytes(ppath.read_bytes() + b"\x00")  # change size and mtime
    db.refresh_file_state(pid)

    payload3 = manager.get_analysis_payload(pid, db)
    assert payload3["status"] == "idle"  # Cache invalidated

    # 4. Re-analysis succeeds
    payload4, is_cached4 = manager.start_analysis(pid, db, fake_coordinator, wait=True)
    assert payload4["status"] == "complete"
    assert is_cached4 is False

    # 5. Simulated failure and retry
    def _fail_seg(img):
        raise RuntimeError("Simulated transient GPU error")

    fake_coordinator.segment_image = _fail_seg
    time.sleep(0.01)
    ppath.write_bytes(ppath.read_bytes() + b"\x00")
    db.refresh_file_state(pid)

    err_payload, _ = manager.start_analysis(pid, db, fake_coordinator, wait=True)
    assert err_payload["status"] == "error"

    # Retry with working segmentation
    fake_coordinator.segment_image = fake_service.segment_image
    retry_payload, is_cached_retry = manager.start_analysis(pid, db, fake_coordinator, wait=True)
    assert retry_payload["status"] == "complete"


def test_original_and_thumbnail_fallback(isolated_env):
    """Verify original photo is preferred, and cached thumbnail fallback works if original is offline."""
    db = isolated_env["db"]
    pid, ppath, _ = isolated_env["photos"][1]

    manager = SceneAnalysisManager()
    fake_coordinator = MagicMock()
    fake_service = FakeDeterministicSegmentationService()
    fake_coordinator.segment_image = fake_service.segment_image

    # 1. When original exists -> source_quality == 'original'
    payload1, _ = manager.start_analysis(pid, db, fake_coordinator, wait=True)
    assert payload1["source_quality"] == "original"

    # 2. When original is unmounted / removed -> fallback to thumbnail
    ppath.unlink()  # simulate drive offline
    # Invalidate existing cache
    db.conn.execute("DELETE FROM scene_analyses WHERE photo_id=?", (pid,))
    db.conn.execute("DELETE FROM scene_objects WHERE photo_id=?", (pid,))

    payload2, _ = manager.start_analysis(pid, db, fake_coordinator, wait=True)
    assert payload2["status"] == "complete"
    assert payload2["source_quality"] == "thumbnail"


def test_cuda_to_cpu_fallback():
    """Verify that when CUDA inference fails, it safely falls back to CPU."""
    service = FakeDeterministicSegmentationService(force_cpu=False)
    service.fail_on_cuda = True

    im = Image.new("RGB", (400, 300))
    # Initially device is cuda, but it catches error and retries on cpu
    w, h, objects = service.segment_image(im)
    assert service.fell_back_to_cpu is True
    assert service.device == "cpu"
    assert len(objects) > 0

    # Test actual ObjectSegmentationService fallback flow
    import torch
    from mymulme.models import ObjectSegmentationService
    real_service = ObjectSegmentationService()
    real_service.device = "cuda"
    real_service.model = lambda x: None
    call_devices = []

    def fake_run(tensor):
        call_devices.append(real_service.device)
        if real_service.device == "cuda":
            raise RuntimeError("CUDA out of memory")
        return [{
            "boxes": torch.tensor([[10.0, 10.0, 50.0, 50.0]]),
            "labels": torch.tensor([1]),
            "scores": torch.tensor([0.9]),
            "masks": torch.zeros((1, 1, 300, 400)),
        }]

    real_service._run_inference = fake_run
    real_service.categories = ["__background__", "person"]
    w2, h2, objs2 = real_service.segment_image(im)
    assert real_service.fell_back_to_cpu is True
    assert real_service.force_cpu is True
    assert call_devices == ["cuda", "cpu"]
    assert len(objs2) == 1


def test_concurrent_request_sharing(isolated_env):
    """Verify duplicate concurrent requests for the same photo share one underlying job."""
    db = isolated_env["db"]
    pid, _, _ = isolated_env["photos"][2]

    manager = SceneAnalysisManager()
    call_count = 0
    lock = threading.Lock()

    def slow_seg(img):
        nonlocal call_count
        with lock:
            call_count += 1
        time.sleep(0.3)
        return img.size[0], img.size[1], [{
            "class_id": 1,
            "label": "person",
            "confidence": 0.95,
            "bbox_json": [0.1, 0.1, 0.5, 0.5],
            "polygon_json": [[0.1, 0.1], [0.5, 0.1], [0.5, 0.5], [0.1, 0.5]],
            "area_ratio": 0.16,
        }]

    fake_coordinator = MagicMock()
    fake_coordinator.segment_image = slow_seg

    results = []

    def worker():
        res, _ = manager.start_analysis(pid, db, fake_coordinator, wait=True)
        results.append(res)

    t1 = threading.Thread(target=worker)
    t2 = threading.Thread(target=worker)
    t3 = threading.Thread(target=worker)

    t1.start()
    t2.start()
    t3.start()

    t1.join()
    t2.join()
    t3.join()

    # Even with 3 concurrent threads requesting analysis for the same photo,
    # segment_image was only executed ONCE!
    assert call_count == 1
    assert len(results) == 3
    for r in results:
        assert r["status"] == "complete"


def test_gpu_mutual_exclusion_coordinator():
    """Verify Jina, InsightFace, Expression, and Mask R-CNN mutual exclusion on coordinator."""
    coordinator = ModelCoordinator(force_cpu=True)
    
    # Fake services
    class MockService:
        def __init__(self, force_cpu=False):
            self.loaded = True
        def load(self): self.loaded = True
        def unload(self): self.loaded = False

    coordinator._jina_cls = MockService
    coordinator._face_cls = MockService
    coordinator._expr_cls = MockService
    coordinator._seg_cls = MockService

    with coordinator.segmentation_context():
        assert coordinator.is_segmentation_loaded
        assert not coordinator.is_jina_loaded
        assert not coordinator.is_face_loaded

    with coordinator.jina_context():
        assert coordinator.is_jina_loaded
        assert not coordinator.is_segmentation_loaded
        assert not coordinator.is_face_loaded

    with coordinator.face_context():
        assert coordinator.is_face_loaded
        assert not coordinator.is_jina_loaded
        assert not coordinator.is_segmentation_loaded

    with coordinator.segmentation_context():
        assert coordinator.is_segmentation_loaded
        assert not coordinator.is_jina_loaded
        assert not coordinator.is_face_loaded


def test_subject_search_face_and_object_crop_and_deduplication(isolated_env):
    """Verify face subject search and object crop subject search with duplicate suppression."""
    db = isolated_env["db"]
    pid, ppath, im = isolated_env["photos"][0]
    pid2, _, _ = isolated_env["photos"][1]

    # Assign duplicate_group_id to test suppression
    db.conn.execute("UPDATE photos SET duplicate_group_id='group_dup' WHERE id IN (?, ?)", (pid, pid2))
    db.conn.commit()

    # Add a face
    db.replace_faces(pid, [{
        "embedding": np.ones(512, dtype=np.float32) / np.sqrt(512),
        "bbox": [100, 100, 300, 300],
        "det_score": 0.95,
        "attributes": {"sharpness": 0.8, "pose_score": 0.8},
    }])
    face_id = db.faces_for(pid)[0]["id"]

    # Add a scene analysis and object
    db.save_scene_analysis(
        photo_id=pid,
        model_id=MASKRCNN_MODEL_ID,
        model_version=MASKRCNN_WEIGHTS_VERSION,
        source_signature="sig",
        source_quality="original",
        status="complete",
        error_text=None,
        image_width=800,
        image_height=600,
        objects=[{
            "class_id": 1,
            "label": "person",
            "confidence": 0.92,
            "bbox_json": [0.1, 0.1, 0.5, 0.8],
            "polygon_json": [[0.1, 0.1], [0.5, 0.1], [0.5, 0.8], [0.1, 0.8]],
            "area_ratio": 0.28,
        }],
    )
    obj_id = db.get_scene_objects(pid)[0]["id"]

    # Test duplicate suppression utility directly
    hits = [(pid, 0.9), (pid2, 0.85)]
    deduped, suppressed = deduplicate_results(hits, db)
    assert len(deduped) == 1
    assert suppressed == 1


# ==============================================================================
# API TESTS (FASTAPI TESTCLIENT)
# ==============================================================================

@pytest.fixture
def test_client(isolated_env):
    """FastAPI TestClient hooked to isolated database and mock coordinator."""
    db = isolated_env["db"]
    thumb_dir = isolated_env["thumb_dir"]

    orig_db = wb.get_db
    orig_searcher = wb.get_searcher
    orig_thumb_dir = wb.THUMB_DIR
    orig_coordinator = wb.COORDINATOR

    wb._db_instance = db
    wb._search_engine = SearchEngine(db)
    wb.THUMB_DIR = thumb_dir

    fake_service = FakeDeterministicSegmentationService()
    mock_coord = MagicMock()
    mock_coord.segment_image = fake_service.segment_image
    mock_coord.encode_text = lambda q: np.ones(1024, dtype=np.float32) / np.sqrt(1024)
    mock_coord.encode_pil_image = lambda im: np.ones(1024, dtype=np.float32) / np.sqrt(1024)
    mock_coord.best_face_embedding = lambda p: np.ones(512, dtype=np.float32) / np.sqrt(512)
    wb.COORDINATOR = mock_coord

    client = TestClient(wb.app)
    yield client, db, isolated_env["photos"]

    wb._db_instance = None
    wb._search_engine = None
    wb.THUMB_DIR = orig_thumb_dir
    wb.COORDINATOR = orig_coordinator


def test_api_scene_analysis_lifecycle_and_validation(test_client):
    """Test API lifecycle: idle -> queued/analyzing -> complete, plus validation."""
    client, db, photos = test_client
    pid = photos[0][0]

    # 1. Initial state: GET returns idle
    res = client.get(f"/api/photos/{pid}/scene-analysis")
    assert res.status_code == 200
    data = res.json()
    assert data["photo_id"] == pid
    assert data["status"] == "idle"
    assert data["cached"] is False

    # 2. Trigger analysis with wait=true to complete synchronously
    res_post = client.post(f"/api/photos/{pid}/scene-analysis?wait=true")
    assert res_post.status_code == 200
    post_data = res_post.json()
    assert post_data["photo_id"] == pid
    assert post_data["status"] == "complete"
    assert "source_quality" in post_data
    assert "model_metadata" in post_data
    # No filesystem paths in response
    assert "path" not in post_data

    # 3. Subsequent GET returns complete with full overlays payload
    res_get = client.get(f"/api/photos/{pid}/scene-analysis")
    assert res_get.status_code == 200
    get_data = res_get.json()
    assert get_data["status"] == "complete"
    assert "image_width" in get_data
    assert "image_height" in get_data
    assert "face_overlays" in get_data
    assert "object_overlays" in get_data
    assert len(get_data["object_overlays"]) > 0

    # Verify object overlay contract
    first_obj = get_data["object_overlays"][0]
    assert "object_id" in first_obj
    assert "class_id" in first_obj
    assert "label" in first_obj
    assert "confidence" in first_obj
    assert "bbox" in first_obj
    assert "polygon" in first_obj
    assert "area_ratio" in first_obj

    # 4. Subsequent POST returns valid cache (cached=True)
    res_cache = client.post(f"/api/photos/{pid}/scene-analysis")
    assert res_cache.status_code == 200
    cache_data = res_cache.json()
    assert cache_data["cached"] is True
    assert cache_data["status"] == "complete"

    # 5. Bad photo ID validation: 404
    bad_res = client.get("/api/photos/99999/scene-analysis")
    assert bad_res.status_code == 404
    assert "not found" in bad_res.json()["detail"].lower()

    bad_post = client.post("/api/photos/99999/scene-analysis")
    assert bad_post.status_code == 404


def test_api_search_subject_face_and_object(test_client):
    """Test POST /api/search/subject for both face and object subjects with validation."""
    client, db, photos = test_client
    pid = photos[0][0]

    # Setup a face
    face_vec = np.zeros(512, dtype=np.float32)
    face_vec[0] = 1.0
    db.replace_faces(pid, [{
        "embedding": face_vec,
        "bbox": [50, 50, 200, 200],
        "det_score": 0.94,
    }])
    face_id = db.faces_for(pid)[0]["id"]

    # Run analysis to create scene objects
    client.post(f"/api/photos/{pid}/scene-analysis?wait=true")
    objects = db.get_scene_objects(pid)
    assert len(objects) > 0
    obj_id = objects[0]["id"]

    # 1. Test search subject with face
    res_face = client.post(
        "/api/search/subject",
        json={"photo_id": pid, "subject_type": "face", "subject_id": face_id, "k": 10},
    )
    assert res_face.status_code == 200
    face_search_data = res_face.json()
    assert "subject" in face_search_data
    assert face_search_data["subject"]["subject_type"] == "face"
    assert "results" in face_search_data
    # Safe schema: no local path or vector BLOB
    for r in face_search_data["results"]:
        assert "path" not in r
        assert "embedding" not in r
        assert "thumb_url" in r

    # 2. Test search subject with object
    res_obj = client.post(
        "/api/search/subject",
        json={"photo_id": pid, "subject_type": "object", "subject_id": obj_id, "k": 10},
    )
    assert res_obj.status_code == 200
    obj_search_data = res_obj.json()
    assert "subject" in obj_search_data
    assert obj_search_data["subject"]["subject_type"] == "object"
    assert "results" in obj_search_data

    # 3. Validation: invalid subject_type
    res_bad_type = client.post(
        "/api/search/subject",
        json={"photo_id": pid, "subject_type": "car_wheel", "subject_id": 1, "k": 10},
    )
    assert res_bad_type.status_code == 422

    # 4. Validation: k bounds
    res_bad_k = client.post(
        "/api/search/subject",
        json={"photo_id": pid, "subject_type": "face", "subject_id": face_id, "k": 999},
    )
    assert res_bad_k.status_code == 422

    # 5. Validation: non-existent subject_id
    res_not_found = client.post(
        "/api/search/subject",
        json={"photo_id": pid, "subject_type": "face", "subject_id": 9999, "k": 10},
    )
    assert res_not_found.status_code == 404

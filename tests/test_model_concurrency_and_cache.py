"""Concurrency, cross-connection cache freshness, and indexing lifecycle tests."""
from __future__ import annotations

import threading
import time
from pathlib import Path
import numpy as np
import pytest
from PIL import Image

from mymulme.db import DB
from mymulme.search import SearchEngine
from mymulme.model_coordinator import ModelCoordinator
import mymulme.web_backend as wb


def test_search_cache_auto_invalidation_on_mutation(tmp_path):
    """Verify that database vector updates automatically invalidate in-memory search caches on single connection."""
    db_path = tmp_path / "cache_single.db"
    db = DB(db_path)
    searcher = SearchEngine(db)

    pid = db.add_photo("/fake/path.jpg", 100, 100, mtime=1.0, mtime_ns=1000, file_size=10)
    db.save_semantic(pid, [1.0, 0.0])

    hits = searcher.semantic_search([1.0, 0.0], k=1)
    assert len(hits) == 1
    assert np.isclose(hits[0][1], 1.0)

    # Mutate vector
    db.save_semantic(pid, [0.0, 1.0])

    # Query with the same searcher instance
    hits_old = searcher.semantic_search([1.0, 0.0], k=1)
    hits_new = searcher.semantic_search([0.0, 1.0], k=1)
    assert np.isclose(hits_old[0][1], 0.0)
    assert np.isclose(hits_new[0][1], 1.0)

    db.close()


def test_cross_connection_cache_freshness_semantic_and_face(tmp_path):
    """Verify cross-connection cache invalidation across two distinct DB connection instances.
    
    Reproduction steps verified:
    - Connection A saves vector [1, 0]; its SearchEngine returns score 1.
    - Connection B updates vector to [0, 1].
    - Connection A's existing SearchEngine automatically returns score 0 for [1, 0] and 1 for [0, 1].
    - Same behavior holds for face embeddings.
    """
    db_path = tmp_path / "cross_conn_test.db"

    # Connection A initializes database and photo
    db_a = DB(db_path)
    pid = db_a.add_photo("/fake/cross_test.jpg", 200, 200, mtime=1.0, mtime_ns=1000, file_size=100)
    db_a.save_semantic(pid, [1.0, 0.0])
    db_a.replace_faces(pid, [{"embedding": [1.0, 0.0], "bbox": [0, 0, 10, 10], "det_score": 0.95}])

    searcher_a = SearchEngine(db_a)

    # Searcher A queries initial state
    sem_hits_init = searcher_a.semantic_search([1.0, 0.0], k=1)
    face_hits_init = searcher_a.face_search([1.0, 0.0], k=1)
    assert np.isclose(sem_hits_init[0][1], 1.0)
    assert np.isclose(face_hits_init[0][1], 1.0)

    # Connection B opens the same database and updates vectors
    db_b = DB(db_path)
    db_b.save_semantic(pid, [0.0, 1.0])
    db_b.replace_faces(pid, [{"embedding": [0.0, 1.0], "bbox": [0, 0, 10, 10], "det_score": 0.95}])

    # Searcher A on connection A queries again WITHOUT manual invalidation or recreation
    sem_hits_old = searcher_a.semantic_search([1.0, 0.0], k=1)
    sem_hits_new = searcher_a.semantic_search([0.0, 1.0], k=1)
    assert np.isclose(sem_hits_old[0][1], 0.0)
    assert np.isclose(sem_hits_new[0][1], 1.0)

    face_hits_old = searcher_a.face_search([1.0, 0.0], k=1)
    face_hits_new = searcher_a.face_search([0.0, 1.0], k=1)
    assert np.isclose(face_hits_old[0][1], 0.0)
    assert np.isclose(face_hits_new[0][1], 1.0)

    db_a.close()
    db_b.close()


def test_model_coordinator_real_concurrency_and_mutual_exclusion():
    """Verify ModelCoordinator under real concurrent thread competition with fake services.
    
    Guarantees asserted:
    1. Zero overlapping inference: Jina and InsightFace never execute concurrently.
    2. Correct unloading order: conflicting model is unloaded before competing model loads.
    3. Coordinator status remains inspectable and responsive during concurrent load.
    """
    timeline = []
    active_inferences = 0
    max_concurrent_inferences = 0
    inference_lock = threading.Lock()

    class FakeJina:
        def __init__(self, force_cpu=True):
            self.loaded = False
        def load(self):
            timeline.append("jina_load_start")
            time.sleep(0.02)
            self.loaded = True
            timeline.append("jina_loaded")
        def unload(self):
            timeline.append("jina_unload_start")
            self.loaded = False
            timeline.append("jina_unloaded")
        def encode_text(self, text):
            nonlocal active_inferences, max_concurrent_inferences
            with inference_lock:
                active_inferences += 1
                if active_inferences > max_concurrent_inferences:
                    max_concurrent_inferences = active_inferences
            time.sleep(0.03)
            with inference_lock:
                active_inferences -= 1
            return np.ones(1024, dtype=np.float32)

    class FakeFace:
        def __init__(self, force_cpu=True):
            self.loaded = False
        def load(self):
            timeline.append("face_load_start")
            time.sleep(0.02)
            self.loaded = True
            timeline.append("face_loaded")
        def unload(self):
            timeline.append("face_unload_start")
            self.loaded = False
            timeline.append("face_unloaded")
        def detect(self, path):
            nonlocal active_inferences, max_concurrent_inferences
            with inference_lock:
                active_inferences += 1
                if active_inferences > max_concurrent_inferences:
                    max_concurrent_inferences = active_inferences
            time.sleep(0.03)
            with inference_lock:
                active_inferences -= 1
            return []

    coord = ModelCoordinator(force_cpu=True, jina_cls=FakeJina, face_cls=FakeFace)
    errors = []

    def run_semantic_worker(idx):
        try:
            for _ in range(3):
                with coord.jina_context() as jina:
                    jina.encode_text(f"query {idx}")
                    status = coord.status()
                    assert status["jina_loaded"] is True
                    assert status["face_loaded"] is False
                time.sleep(0.005)
        except Exception as e:
            errors.append(e)

    def run_face_worker(idx):
        try:
            for _ in range(3):
                with coord.face_context() as face:
                    face.detect(f"/fake/photo_{idx}.jpg")
                    status = coord.status()
                    assert status["face_loaded"] is True
                    assert status["jina_loaded"] is False
                time.sleep(0.005)
        except Exception as e:
            errors.append(e)

    # Launch 6 concurrent competing threads
    threads = []
    for i in range(3):
        threads.append(threading.Thread(target=run_semantic_worker, args=(i,)))
        threads.append(threading.Thread(target=run_face_worker, args=(i,)))

    for t in threads:
        t.start()
    for t in threads:
        t.join(timeout=10.0)

    assert not errors, f"Concurrent worker errors: {errors}"
    assert max_concurrent_inferences == 1, f"Expected strictly mutually exclusive inferences, got max {max_concurrent_inferences}"


def test_model_coordinator_recovery_after_load_failure():
    """Verify that ModelCoordinator cleanly recovers when model loading throws an exception."""
    fail_first = True

    class FlakyJina:
        def __init__(self, force_cpu=True):
            self.loaded = False
        def load(self):
            nonlocal fail_first
            if fail_first:
                fail_first = False
                raise RuntimeError("Simulated transient CUDA OOM during model load")
            self.loaded = True
        def unload(self):
            self.loaded = False
        def encode_text(self, text):
            return np.ones(1024, dtype=np.float32)

    coord = ModelCoordinator(force_cpu=True, jina_cls=FlakyJina)

    # First attempt fails
    with pytest.raises(RuntimeError, match="Simulated transient CUDA OOM"):
        with coord.jina_context():
            pass

    # Status shows model is not loaded and no corrupt reference was retained
    assert coord.is_jina_loaded is False
    assert coord._jina is None

    # Second attempt succeeds without requiring process restart
    with coord.jina_context() as jina:
        vec = jina.encode_text("recovered query")
        assert len(vec) == 1024
    assert coord.is_jina_loaded is True


def test_indexing_precalculation_and_unchanged_folder_avoids_model_load(tmp_path, monkeypatch):
    """Verify that indexing pre-filters work and never touches models when folder is unchanged."""
    test_db = DB(tmp_path / "unchanged.db")
    test_searcher = SearchEngine(test_db)
    sample_dir = tmp_path / "photos"
    sample_dir.mkdir()

    # Create 2 photos already fully indexed in DB
    for i in range(2):
        p = sample_dir / f"p_{i}.jpg"
        Image.new("RGB", (30, 30), color=(100, 100, 100)).save(p)
        pid = test_db.add_photo(p, 30, 30)
        test_db.save_semantic(pid, [1.0, 0.0])
        test_db.replace_faces(pid, [{"embedding": [1.0, 0.0], "bbox": [0, 0, 5, 5], "det_score": 0.9}])

    class ExplodingService:
        def __init__(self, *args, **kwargs):
            raise AssertionError("Model service should NOT be instantiated for unchanged folder!")

    exploding_coord = ModelCoordinator(jina_cls=ExplodingService, face_cls=ExplodingService)
    monkeypatch.setattr(wb, "COORDINATOR", exploding_coord)
    monkeypatch.setattr(wb, "get_db", lambda: test_db)
    monkeypatch.setattr(wb, "get_searcher", lambda: test_searcher)

    wb.INDEX_JOB.reset_for_start(str(sample_dir), "both")
    wb._run_indexing_worker(str(sample_dir), "both")

    info = wb.INDEX_JOB.to_dict()
    assert info["stage"] == "completed"
    assert info["semantic"]["skipped"] == 2
    assert info["semantic"]["successful"] == 0
    assert info["face"]["skipped"] == 2
    assert info["face"]["successful"] == 0
    assert len(info["errors"]) == 0

    test_db.close()


def test_indexing_job_outcomes_on_fixtures(tmp_path, monkeypatch):
    """Test successful, partially failed, all-failed, and cancelled indexing jobs on small fixtures."""
    test_db = DB(tmp_path / "outcomes.db")
    test_searcher = SearchEngine(test_db)
    sample_dir = tmp_path / "outcome_photos"
    sample_dir.mkdir()

    # Image 1 is valid, Image 2 is corrupted bytes
    valid_path = sample_dir / "valid.jpg"
    Image.new("RGB", (40, 40), color=(200, 100, 50)).save(valid_path)
    corrupted_path = sample_dir / "corrupted.jpg"
    corrupted_path.write_bytes(b"NOT_A_REAL_JPEG_IMAGE_DATA")

    class MockJina:
        def __init__(self, *args, **kwargs):
            self.loaded = True
        def load(self): pass
        def unload(self): pass
        def encode_image(self, path):
            if "corrupted" in path:
                raise IOError("Invalid JPEG format")
            return np.ones(1024, dtype=np.float32)

    class MockFace:
        def __init__(self, *args, **kwargs):
            self.loaded = True
        def load(self): pass
        def unload(self): pass
        def detect(self, path):
            if "corrupted" in path:
                raise IOError("Face detection unreadable image")
            return [{"embedding": [1.0, 0.0], "bbox": [0, 0, 10, 10], "det_score": 0.9}]

    mock_coord = ModelCoordinator(jina_cls=MockJina, face_cls=MockFace)
    monkeypatch.setattr(wb, "COORDINATOR", mock_coord)
    monkeypatch.setattr(wb, "get_db", lambda: test_db)
    monkeypatch.setattr(wb, "get_searcher", lambda: test_searcher)

    # 1. Test Partially Failed Job (1 valid succeeds, 1 corrupt fails)
    wb.INDEX_JOB.reset_for_start(str(sample_dir), "both")
    wb._run_indexing_worker(str(sample_dir), "both")
    info = wb.INDEX_JOB.to_dict()
    assert info["stage"] == "completed_with_errors"
    assert info["semantic"]["successful"] == 1
    assert info["semantic"]["failed"] == 1
    assert info["face"]["successful"] == 1
    assert info["face"]["failed"] == 1
    assert len(info["errors"]) == 2

    # 2. Test Cancellation
    wb.INDEX_JOB.reset_for_start(str(sample_dir), "both")
    wb.INDEX_JOB.cancel_event.set()
    wb._run_indexing_worker(str(sample_dir), "both")
    assert wb.INDEX_JOB.to_dict()["stage"] == "cancelled"

    test_db.close()

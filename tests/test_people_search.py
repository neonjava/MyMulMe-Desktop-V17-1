import json
import numpy as np
import pytest
from mymulme.search import SearchEngine


class FaceDB:
    face_version = 1
    def __init__(self, rows):
        self.rows = rows
    def face_rows(self):
        return self.rows


def face(face_id, photo_id, vector):
    vector = np.asarray(vector, dtype=np.float32)
    return dict(id=face_id, photo_id=photo_id, embedding=vector.tobytes(), dim=len(vector), bbox=json.dumps([1, 2, 3, 4]))


def test_all_results_are_paginated_without_top_100_limit():
    engine = SearchEngine(FaceDB([face(i, i, [2, 0]) for i in range(1, 152)]))
    first = engine.people_search([[[1, 0]]], page_size=100)
    second = engine.people_search([[[1, 0]]], page_size=100, page=2)
    assert first["total"] == second["total"] == 151
    assert len(first["results"]) == 100
    assert len(second["results"]) == 51
    assert first["results"][0]["matched_faces"][0]["bbox"] == [1, 2, 3, 4]
    assert first["results"][0]["score"] == pytest.approx(1)


def test_evidence_filter_runs_before_pagination_and_counting():
    engine = SearchEngine(FaceDB([face(i, i, [1, 0]) for i in range(1, 152)]))
    result = engine.people_search([[[1, 0]]], page_size=10,
                                 photo_filter=lambda ids: [i for i in ids if i > 140])
    assert result["total"] == 11
    assert result["pages"] == 2
    assert result["results"][0]["id"] == 141


def test_multi_person_requires_distinct_faces_and_finds_augmenting_assignment():
    engine = SearchEngine(FaceDB([face(1, 1, [1, 1]), face(2, 2, [1, 1]), face(3, 2, [1, 0])]))
    result = engine.people_search([[[1, 0]], [[0, 1]]], minimum=.6, high=.65)
    assert [r["id"] for r in result["results"]] == [2]
    assert [f["face_id"] for f in result["results"][0]["matched_faces"]] == [3, 2]


def test_possible_matches_appear_after_high_and_unrelated_are_excluded():
    engine = SearchEngine(FaceDB([face(1, 1, [.5, .866]), face(2, 2, [1, 0]), face(3, 3, [0, 1])]))
    result = engine.people_search([[[1, 0]]])
    assert [(r["id"], r["tier"]) for r in result["results"]] == [(2, "high_confidence"), (1, "possible")]


def test_empty_and_invalid_vectors():
    assert SearchEngine(FaceDB([])).people_search([[[1, 0]]])["total"] == 0
    engine = SearchEngine(FaceDB([face(1, 1, [1, 0])]))
    with pytest.raises(ValueError):
        engine.people_search([[[0, 0]]])
    with pytest.raises(ValueError):
        engine.people_search([[[1, 0, 0]]])


def test_face_evidence_refreshes_with_index_version():
    db = FaceDB([face(1, 1, [1, 0])])
    engine = SearchEngine(db)
    assert engine.people_search([[[1, 0]]])["total"] == 1
    db.rows.append(face(2, 2, [1, 0]))
    db.face_version += 1
    assert engine.people_search([[[1, 0]]])["total"] == 2


def test_manual_corrections_override_membership_without_faking_similarity():
    engine = SearchEngine(FaceDB([face(1, 1, [0, 1]), face(2, 2, [1, 0])]))
    result = engine.people_search([[[1, 0]]], decisions=[{1: True, 2: False}])
    assert result["total"] == 1
    assert result["results"][0]["tier"] == "confirmed"
    assert result["results"][0]["score"] == 0


def test_saved_reference_survives_missing_detection_and_reports_stale(tmp_path):
    import sqlite3
    import threading
    from mymulme.people_search import ensure_people_schema, save_correction
    class Store:
        _lock = threading.RLock()
        conn = sqlite3.connect(tmp_path / "people.sqlite")
    db = Store()
    db.conn.row_factory = sqlite3.Row
    db.conn.execute("CREATE TABLE faces(id INTEGER PRIMARY KEY,photo_id INTEGER,bbox TEXT,embedding BLOB,dim INTEGER)")
    db.conn.execute("INSERT INTO faces VALUES (1,2,'[]',?,2)", (np.asarray([1,0], dtype=np.float32).tobytes(),))
    ensure_people_schema(db)
    db.conn.execute("INSERT INTO search_people(id,name) VALUES (1,'Test')")
    save_correction(db, 1, 1, True)
    db.conn.execute("DELETE FROM faces")
    row = db.conn.execute("SELECT * FROM search_person_faces").fetchone()
    assert row["accepted"] == 1
    assert np.frombuffer(row["embedding"], dtype=np.float32).tolist() == [1, 0]
    db.conn.close()


def test_reused_face_id_does_not_reuse_old_correction(tmp_path):
    import sqlite3
    import threading
    from mymulme.people_search import ensure_people_schema, save_correction, correction_is_current
    class Store:
        _lock = threading.RLock()
        conn = sqlite3.connect(tmp_path / "reuse.sqlite")
    db = Store()
    db.conn.row_factory = sqlite3.Row
    db.conn.execute("CREATE TABLE faces(id INTEGER PRIMARY KEY,photo_id INTEGER,bbox TEXT,embedding BLOB,dim INTEGER)")
    first = np.asarray([1, 0], dtype=np.float32).tobytes()
    second = np.asarray([0, 1], dtype=np.float32).tobytes()
    db.conn.execute("INSERT INTO faces VALUES (1,2,'[1,2,3,4]',?,2)", (first,))
    ensure_people_schema(db)
    db.conn.execute("INSERT INTO search_people(id,name) VALUES (1,'Test')")
    save_correction(db, 1, 1, False)
    saved = db.conn.execute("SELECT * FROM search_person_faces").fetchone()
    db.conn.execute("DELETE FROM faces")
    db.conn.execute("INSERT INTO faces VALUES (1,3,'[8,9,10,11]',?,2)", (second,))
    reused = db.conn.execute("SELECT * FROM faces").fetchone()
    assert not correction_is_current(saved, reused)
    save_correction(db, 1, 1, True)
    refreshed = db.conn.execute("SELECT * FROM search_person_faces").fetchone()
    assert correction_is_current(refreshed, reused)
    db.conn.close()

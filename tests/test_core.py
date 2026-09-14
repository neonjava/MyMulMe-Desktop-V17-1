from __future__ import annotations

import os
import time
from pathlib import Path

import numpy as np
from PIL import Image

from mymulme.db import DB
from mymulme.search import SearchEngine


def make_image(path: Path, color):
    Image.new("RGB", (32, 24), color).save(path)


def face(vector, score=0.99):
    return {
        "embedding": np.asarray(vector, dtype=np.float32),
        "bbox": [1, 2, 20, 22],
        "det_score": score,
    }


def test_metadata_search_and_restart_persistence(tmp_path):
    first = tmp_path / "first.jpg"
    second = tmp_path / "second.jpg"
    make_image(first, "red")
    make_image(second, "blue")
    database = tmp_path / "mymulme.db"
    db = DB(database)
    first_id = db.add_photo(str(first), 32, 24)
    second_id = db.add_photo(str(second), 32, 24)

    db.replace_tags(first_id, ["conference", "presentation"])
    db.add_tags([first_id, second_id], ["GMU", "faculty"])
    db.set_notes(first_id, "Founder’s Day stage photograph")
    db.save_semantic(first_id, [1, 0, 0])
    db.save_semantic(second_id, [0, 1, 0])
    db.replace_faces(first_id, [face([1, 0, 0])])
    db.replace_faces(second_id, [face([0, 1, 0])])
    assert [r["id"] for r in db.tag_search("Founder")] == [first_id]
    assert "conference" in db.tags_for(first_id)
    db.close()

    reopened = DB(database)
    assert reopened.photo(first_id)["notes"] == "Founder’s Day stage photograph"
    assert set(reopened.tags_for(second_id)) == {"faculty", "GMU"}
    stats = reopened.stats()
    assert stats["semantic_vectors"] == 2
    assert stats["faces"] == 2
    reopened.close()


def test_semantic_face_and_hybrid_search(tmp_path):
    paths = [tmp_path / f"{name}.jpg" for name in ("a", "b", "c")]
    for index, path in enumerate(paths):
        make_image(path, (index * 70, 10, 10))
    db = DB(tmp_path / "search.db")
    ids = [db.add_photo(str(path), 32, 24) for path in paths]
    semantic = ([1, 0, 0], [0, 1, 0], [0.8, 0.2, 0])
    identities = ([1, 0, 0], [0, 1, 0], [0.9, 0.1, 0])
    for photo_id, sem, identity in zip(ids, semantic, identities):
        db.save_semantic(photo_id, sem)
        db.replace_faces(photo_id, [face(identity)])

    search = SearchEngine(db)
    assert search.semantic_search([1, 0, 0], 1)[0][0] == ids[0]
    assert search.face_search([0, 1, 0], 1)[0][0] == ids[1]
    hybrid = search.hybrid([1, 0, 0], [1, 0, 0], k=3, beta=10, face_candidates=3)
    assert hybrid[0][0] == ids[0]
    assert len(hybrid[0]) == 4
    db.close()


def test_unchanged_photo_is_skipped_and_changed_photo_is_invalidated(tmp_path):
    image = tmp_path / "tracked.bmp"
    make_image(image, "green")
    db = DB(tmp_path / "incremental.db")
    photo_id = db.add_photo(str(image), 32, 24)
    db.save_semantic(photo_id, [1, 0])
    db.replace_faces(photo_id, [face([1, 0])])
    assert db.needs_index(photo_id, "semantic") is False
    assert db.needs_index(photo_id, "face") is False

    time.sleep(0.01)
    Image.new("RGB", (40, 24), "yellow").save(image)
    os.utime(image, None)
    assert db.needs_index(photo_id, "semantic") is True
    row = db.photo(photo_id)
    assert row["indexed_semantic"] == 0
    assert row["indexed_face"] == 0
    assert db.stats()["faces"] == 0
    db.close()

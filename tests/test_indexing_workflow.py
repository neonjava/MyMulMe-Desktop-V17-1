from __future__ import annotations

import threading
from types import SimpleNamespace

import numpy as np
from PIL import Image

from mymulme.db import DB
from mymulme.ui import MainWindow


class FakeJina:
    def __init__(self):
        self.unloads = 0

    def encode_image(self, path):
        return np.asarray([1, 0, 0], dtype=np.float32)

    def unload(self):
        self.unloads += 1


class FakeFace:
    def __init__(self):
        self.unloads = 0

    def detect(self, path):
        return [{
            "embedding": np.asarray([1, 0, 0], dtype=np.float32),
            "bbox": [0, 0, 10, 10],
            "det_score": 0.9,
        }]

    def unload(self):
        self.unloads += 1


def test_index_both_skips_unchanged_and_honours_cancellation(tmp_path):
    image = tmp_path / "one.jpg"
    Image.new("RGB", (20, 20), "purple").save(image)
    db = DB(tmp_path / "workflow.db")
    photo_id = db.add_photo(str(image), 20, 20)
    holder = SimpleNamespace(db=db, jina=FakeJina(), face=FakeFace())
    progress = []

    result = MainWindow._index_job(
        holder, lambda *items: progress.append(items), threading.Event(),
        [photo_id], "both",
    )
    assert result == "Indexing complete: 2 indexed, 0 unchanged"
    assert len(progress) == 2
    assert db.stats()["semantic_vectors"] == 1
    assert db.stats()["faces"] == 1
    assert holder.jina.unloads > 0 and holder.face.unloads > 0

    result = MainWindow._index_job(
        holder, lambda *items: None, threading.Event(), [photo_id], "both",
    )
    assert result == "Indexing complete: 0 indexed, 2 unchanged"

    cancelled = threading.Event()
    cancelled.set()
    result = MainWindow._index_job(
        holder, lambda *items: None, cancelled, [photo_id], "both",
    )
    assert result.startswith("Indexing cancelled:")
    db.close()

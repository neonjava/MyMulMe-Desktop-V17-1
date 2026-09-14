r"""Optional real-model end-to-end smoke test.

This downloads the pinned Jina and InsightFace models on first execution.
Run from the project root:
    .\.venv\Scripts\python.exe tools\model_smoke_test.py --all
"""
from __future__ import annotations

import argparse
import math
import sys
import tempfile
from pathlib import Path

import numpy as np
from PIL import Image

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from mymulme.db import DB
from mymulme.models import InsightFaceService, JinaService
from mymulme.search import SearchEngine


def write_samples(folder: Path):
    from skimage import data

    astronaut = folder / "astronaut.jpg"
    coffee = folder / "coffee.jpg"
    Image.fromarray(data.astronaut()).save(astronaut, quality=92)
    Image.fromarray(data.coffee()).save(coffee, quality=92)
    return astronaut, coffee


def assert_vector(name, vector, expected_dim):
    vector = np.asarray(vector)
    assert vector.shape == (expected_dim,), f"{name} shape was {vector.shape}"
    assert np.isfinite(vector).all(), f"{name} contains non-finite values"
    assert math.isclose(float(np.linalg.norm(vector)), 1.0, rel_tol=1e-4, abs_tol=1e-4)


def run_jina(astronaut: Path):
    jina = JinaService()
    image_vector = jina.encode_image(str(astronaut))
    text_vector = jina.encode_text("an astronaut wearing a space suit")
    assert_vector("Jina image", image_vector, 1024)
    assert_vector("Jina text", text_vector, 1024)
    score = float(text_vector @ image_vector)
    print(f"PASS Jina image embedding: 1024-D ({jina.runtime_description})")
    print(f"PASS Jina text embedding: 1024-D; cross-modal score={score:.4f}")
    jina.unload()


def run_face(astronaut: Path):
    service = InsightFaceService()
    faces = service.detect(str(astronaut))
    assert faces, "InsightFace detected no face in the standard astronaut image"
    assert_vector("InsightFace", faces[0]["embedding"], 512)
    print(f"PASS InsightFace indexing: {len(faces)} face(s), provider={service.provider}")
    service.unload()


def run_all(folder: Path, astronaut: Path, coffee: Path):
    database = folder / "smoke.db"
    db = DB(database)
    image_paths = [astronaut, coffee]
    ids = [db.add_photo(str(path), *Image.open(path).size) for path in image_paths]
    jina = JinaService()
    face = InsightFaceService()
    for photo_id, path in zip(ids, image_paths):
        db.save_semantic(photo_id, jina.encode_image(str(path)))
    jina.unload()
    for photo_id, path in zip(ids, image_paths):
        db.replace_faces(photo_id, face.detect(str(path)))
    face.unload()

    query_vector = jina.encode_text("an astronaut in a space suit")
    jina.unload()
    reference = face.best_face_embedding(str(astronaut))
    face.unload()
    search = SearchEngine(db)
    semantic = search.semantic_search(query_vector, 2)
    face_hits = search.face_search(reference, 2)
    hybrid = search.hybrid(query_vector, reference, 2, beta=10, face_candidates=2)
    assert semantic and semantic[0][0] == ids[0]
    assert face_hits and face_hits[0][0] == ids[0]
    assert hybrid and hybrid[0][0] == ids[0]
    print("PASS semantic search, face search, and hybrid identity + semantic search")

    db.replace_tags(ids[0], ["astronaut", "reference"])
    db.add_tags(ids, ["smoke-test"])
    db.set_notes(ids[0], "Persistence verification note")
    db.close()
    reopened = DB(database)
    assert reopened.photo(ids[0])["notes"] == "Persistence verification note"
    assert "astronaut" in reopened.tags_for(ids[0])
    assert all("smoke-test" in reopened.tags_for(photo_id) for photo_id in ids)
    print("PASS individual tags, bulk tags, notes, and restart persistence")
    reopened.close()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--jina", action="store_true")
    parser.add_argument("--face", action="store_true")
    parser.add_argument("--all", action="store_true")
    args = parser.parse_args()
    if not (args.jina or args.face or args.all):
        parser.error("select --jina, --face, or --all")
    with tempfile.TemporaryDirectory(prefix="mymulme-smoke-") as temp:
        folder = Path(temp)
        astronaut, coffee = write_samples(folder)
        if args.all:
            run_all(folder, astronaut, coffee)
        else:
            if args.jina:
                run_jina(astronaut)
            if args.face:
                run_face(astronaut)


if __name__ == "__main__":
    main()

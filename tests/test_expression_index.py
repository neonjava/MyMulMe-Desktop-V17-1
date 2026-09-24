import json

from PIL import Image

from mymulme.db import DB
from mymulme.expression_index import index_face_expression


def test_expression_index_uses_exact_face_crop_and_preserves_attributes(tmp_path):
    path = tmp_path / "group.jpg"
    image = Image.new("RGB", (100, 50), "red")
    image.paste("blue", (0, 0, 30, 30))
    image.save(path)
    db = DB(tmp_path / "photos.sqlite")
    photo_id = db.add_photo(str(path), width=100, height=50,
                            mtime=1, mtime_ns=1, file_size=path.stat().st_size)
    db.replace_faces(photo_id, [{"embedding": [1, 0], "bbox": [0, 0, 30, 30],
                                 "attributes": {"source": "test"}}])
    face_id = db.faces_for(photo_id)[0]["id"]

    class Coordinator:
        calls = 0
        def detect_expressions(self, crop):
            self.calls += 1
            assert crop.size == (30, 30)
            assert crop.getpixel((10, 10))[2] > 200
            return {"happy": .9, "neutral": .1}

    coordinator = Coordinator()
    assert index_face_expression(db, face_id, coordinator) == "indexed"
    assert index_face_expression(db, face_id, coordinator) == "already_indexed"
    assert coordinator.calls == 1
    attributes = json.loads(db.faces_for(photo_id)[0]["attributes"])
    assert attributes["source"] == "test"
    assert attributes["expressions"]["happy"] == .9
    db.conn.close()

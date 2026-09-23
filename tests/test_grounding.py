from contextlib import contextmanager

import numpy as np
import pytest
from PIL import Image

from mymulme.grounding import ground_person_query, selected_person_region


def test_region_evidence_api_is_admin_only_and_binds_face_to_photo(tmp_path, monkeypatch):
    import json
    from fastapi.testclient import TestClient
    from mymulme.db import DB
    import mymulme.web_backend as wb

    db = DB(tmp_path / "grounding.sqlite")
    image = tmp_path / "source.jpg"
    Image.new("RGB", (100, 100), "white").save(image)
    with db._lock:
        photo_id = db.conn.execute("""INSERT INTO photos
            (path,filename,folder,width,height,mtime,mtime_ns,file_size)
            VALUES (?,?,?,?,?,?,?,?)""", (str(image), image.name, str(tmp_path),
            100, 100, 0, 0, image.stat().st_size)).lastrowid
        face_id = db.conn.execute("""INSERT INTO faces
            (photo_id,face_no,bbox,embedding,dim,det_score)
            VALUES (?,?,?,?,?,?)""", (photo_id, 0, json.dumps([20,20,30,30]),
            np.asarray([1,0], dtype=np.float32).tobytes(), 2, .9)).lastrowid
    monkeypatch.setattr(wb, "get_db", lambda: db)
    monkeypatch.setattr(wb, "COORDINATOR", FakeCoordinator())
    with TestClient(wb.app) as client:
        request = {"photo_id": photo_id, "face_id": face_id, "query": "giving an award"}
        assert client.post("/api/people/region-evidence", json=request).status_code in (401, 403)
        wb.app.dependency_overrides[wb.require_admin] = lambda: {"id": 1, "role": "admin"}
        try:
            response = client.post("/api/people/region-evidence", json=request)
            assert response.status_code == 200, response.text
            assert response.json()["action_verified"] is False
            assert response.json()["ambiguous_region"] is True
            request["photo_id"] = photo_id + 1
            assert client.post("/api/people/region-evidence", json=request).status_code == 404
        finally:
            wb.app.dependency_overrides.pop(wb.require_admin, None)
    db.close()


class FakeCoordinator:
    @contextmanager
    def jina_context(self):
        class Model:
            def encode_pil_image(self, image):
                return np.array([1.0, 0.0])
            def encode_text(self, text):
                return np.array([0.75, 0.25])
        yield Model()

    @contextmanager
    def expression_context(self):
        class Model:
            def predict(self, image):
                return {"happy": 0.8}
        yield Model()


def test_region_requires_unambiguous_face_to_person_association():
    face = [20, 20, 30, 30]
    single = selected_person_region((100, 100), face, [[10, 10, 50, 80]])
    assert single == {"bbox": (10.0, 10.0, 50.0, 80.0),
                      "source": "person_segmentation", "ambiguous": False}
    overlapping = selected_person_region((100, 100), face,
                                         [[10, 10, 50, 80], [15, 15, 60, 90]])
    assert overlapping["ambiguous"] is True
    assert overlapping["source"] == "face_expansion"


def test_person_query_keeps_uncertainty_and_selected_face_expression(tmp_path):
    path = tmp_path / "two_people.jpg"
    Image.new("RGB", (100, 100), "white").save(path)
    result = ground_person_query(path, face_id=4, face_box=[20, 20, 30, 30],
                                 person_boxes=[[10, 10, 50, 80]], query="giving an award",
                                 expression="laughing", coordinator=FakeCoordinator())
    assert result["face_id"] == 4
    assert result["scene_similarity"] == pytest.approx(0.75)
    assert result["expression"] == {"label": "happy", "score": 0.8,
                                    "source": "selected_face_crop"}
    assert result["action_verified"] is False
    assert result["logo_verified"] is False


@pytest.mark.parametrize("box", [[0, 0, 0, 1], [float("nan"), 0, 1, 1], [110, 0, 120, 10]])
def test_invalid_face_box_rejected(box):
    with pytest.raises(ValueError):
        selected_person_region((100, 100), box)

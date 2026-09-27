from contextlib import contextmanager

import numpy as np
from PIL import Image

from mymulme.db import DB
from mymulme.expression_search import filter_expression_candidates, parse_expression_query


def test_laughing_is_parsed_as_face_expression():
    assert parse_expression_query('laughing') == ('laughing', '')
    assert parse_expression_query('person laughing at a party') == ('laughing', 'person at a party')
    assert parse_expression_query('giving a speech') == (None, 'giving a speech')


def test_laughing_excludes_closed_mouth_smile_and_uncertain_face(tmp_path):
    db = DB(tmp_path / 'expressions.db')
    candidates = []
    for index, color in enumerate(('red', 'blue', 'green')):
        path = tmp_path / f'{color}.png'
        Image.new('RGB', (40, 40), color).save(path)
        photo_id = db.add_photo(str(path), width=40, height=40,
            mtime=path.stat().st_mtime, mtime_ns=path.stat().st_mtime_ns,
            file_size=path.stat().st_size)
        db.replace_faces(photo_id, [{'embedding': [1, 0], 'bbox': [0, 0, 40, 40]}])
        face = dict(db.faces_for(photo_id)[0])
        candidates.append({'photo_id': photo_id, 'matched_face': face,
                           'final_score': 1 - index * .1})

    class Emotion:
        def predict(self, image):
            if image.getpixel((0, 0))[1] > 100:
                return {'happy': .3, 'neutral': .7}
            return {'happy': .9, 'neutral': .1}

    class Landmarks:
        def get(self, image, face):
            points = np.zeros((68, 3), dtype=np.float32)
            points[48, :2], points[54, :2] = (5, 20), (35, 20)
            points[62, :2] = (20, 18)
            points[66, :2] = (20, 26 if image[0, 0, 2] > image[0, 0, 0] else 19)
            return points

    class Coordinator:
        @contextmanager
        def expression_context(self):
            yield Emotion()
        @contextmanager
        def face_context(self):
            yield type('FaceService', (), {'app': type('App', (), {'models': {'landmark_3d_68': Landmarks()}})()})()

    result = filter_expression_candidates(candidates, db, Coordinator(), 'laughing')
    assert [row['photo_id'] for row in result] == [candidates[0]['photo_id']]
    assert result[0]['expression_label'] == 'likely laughing'
    assert result[0]['mouth_open_ratio'] > .16
    db.close()


def test_hybrid_laughing_routes_to_matched_face_filter(tmp_path, monkeypatch):
    from fastapi.testclient import TestClient
    import mymulme.web_backend as wb
    import mymulme.expression_search as expression_search

    db = DB(tmp_path / 'api.db')
    path = tmp_path / 'person.png'
    Image.new('RGB', (40, 40), 'red').save(path)
    photo_id = db.add_photo(str(path), width=40, height=40,
        mtime=path.stat().st_mtime, mtime_ns=path.stat().st_mtime_ns,
        file_size=path.stat().st_size)
    db.replace_faces(photo_id, [{'embedding': [1, 0], 'bbox': [0, 0, 40, 40]}])
    seen = {}

    class Searcher:
        def multi_search(self, **kwargs):
            seen.update(kwargs)
            face = dict(db.faces_for(photo_id)[0])
            face.pop('embedding')
            return [{'photo_id': photo_id, 'final_score': .9,
                     'matched_face': face}]

    def fake_filter(rows, db_arg, coordinator, expression):
        assert expression == 'laughing'
        assert db_arg is db
        rows[0].update(expression_label='likely laughing', expression_score=.9,
                       mouth_open_ratio=.25)
        return rows

    monkeypatch.setattr(wb, 'get_db', lambda: db)
    monkeypatch.setattr(wb, 'get_searcher', lambda: Searcher())
    monkeypatch.setattr(expression_search, 'filter_expression_candidates', fake_filter)
    with TestClient(wb.app) as client:
        response = client.post('/api/search/multi', data={'face_photo_id': photo_id,
                              'query': 'laughing', 'k': 10})
    assert response.status_code == 200, response.text
    data = response.json()
    assert seen['query_vec'] is None
    assert data['expression_scope'] == 'matched_face'
    assert data['results'][0]['id'] == photo_id
    assert data['results'][0]['expression_label'] == 'likely laughing'
    db.close()

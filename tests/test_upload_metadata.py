"""Upload contracts tested against isolated data, with inference stubbed only."""
import io
import json

import pytest
from PIL import Image

import mymulme.production_portal as portal
import mymulme.photo_metadata as photo_metadata
import mymulme.web_backend as wb
from test_web import isolated_app


def image_bytes():
    out = io.BytesIO()
    Image.new('RGB', (40, 30), 'navy').save(out, 'JPEG')
    return out.getvalue()


@pytest.fixture
def participant(isolated_app, monkeypatch):
    client, db, _, _ = isolated_app
    user = db.create_user('upload-person', 'test-passphrase', role='user')
    # These tests cover post-login upload authorization, not face recognition.
    wb.app.dependency_overrides[photo_metadata._portal_user_dep] = lambda: user
    wb.app.dependency_overrides[portal._portal_user] = lambda: user
    monkeypatch.setattr(portal, '_media_key', lambda: b'm' * 32)
    monkeypatch.setattr(wb.COORDINATOR, 'detect_faces', lambda path: [])
    monkeypatch.setattr(wb.COORDINATOR, 'encode_image', lambda path: [1., 0., 0.])
    try:
        yield client, db, user
    finally:
        wb.app.dependency_overrides.pop(photo_metadata._portal_user_dep, None)
        wb.app.dependency_overrides.pop(portal._portal_user, None)


def upload(client, metadata):
    return client.post('/api/v1/me/uploads', data={'metadata': json.dumps(metadata)},
                       files={'file': ('event.jpg', image_bytes(), 'image/jpeg')})


def test_upload_metadata_and_owned_media(participant):
    client, db, user = participant
    response = upload(client, {'event_name': ' Awards ', 'notes': 'My note',
        'tags': ['speech', ' speech '], 'captured_at': '2026-09-20T10:00:00+05:30'})
    assert response.status_code == 200, response.text
    listed = client.get('/api/v1/me/uploads').json()
    assert listed['total'] == 1
    photo = listed['photos'][0]
    assert photo['event_name'] == 'Awards'
    assert photo['notes'] == 'My note'
    assert photo['tags'] == ['speech']
    assert photo['date_source'] == 'user'
    assert photo['location'] is None
    assert client.get(photo['thumbnail']).status_code == 200
    assert client.get(photo['view']).status_code == 200
    assert client.get('/api/v1/me/photos').json()['total'] == 0
    outsider = db.create_user('other-person', 'test-passphrase', role='user')
    wb.app.dependency_overrides[photo_metadata._portal_user_dep] = lambda: outsider
    wb.app.dependency_overrides[portal._portal_user] = lambda: outsider
    assert client.get('/api/v1/me/uploads').json()['total'] == 0
    assert client.get(photo['view']).status_code == 403
    forged_for_other_user = portal._media_token(outsider['id'], photo['id'], 'view')
    assert client.get('/api/v1/media/' + forged_for_other_user).status_code == 403


def test_location_requires_consent_and_remains_optional(participant):
    client, _, _ = participant
    location = {'latitude': 13.0, 'longitude': 80.0, 'accuracy': 12,
                'captured_at': '2026-09-22T12:00:00Z', 'consent': False}
    assert upload(client, {'location': location}).status_code == 422
    assert client.get('/api/v1/me/uploads').json()['total'] == 0
    location['consent'] = True
    assert upload(client, {'location': location}).status_code == 200
    saved = client.get('/api/v1/me/uploads').json()['photos'][0]
    assert saved['location']['accuracy'] == 12
    assert saved['date_source'] == 'upload'
    assert upload(client, {'location': None}).status_code == 200
    listed = client.get('/api/v1/me/uploads?page_size=1').json()
    assert listed['total'] == 2 and listed['next_offset'] == 1
    assert client.get('/api/v1/me/uploads?offset=1&page_size=1').json()['next_offset'] is None


def test_upload_requires_approved_session(isolated_app):
    client, _, _, _ = isolated_app
    assert upload(client, {}).status_code == 401
    assert client.get('/api/v1/me/uploads').status_code == 401


def test_location_consent_rejects_boolean_coercion(participant):
    client, _, _ = participant
    location = {'latitude': 13, 'longitude': 80, 'accuracy': 12,
                'captured_at': '2026-09-22T12:00:00Z'}
    for consent in (1, 'true', False):
        assert upload(client, {'location': {**location, 'consent': consent}}).status_code == 422
    assert client.get('/api/v1/me/uploads').json()['total'] == 0


def test_metadata_edit_preserves_date_until_explicitly_cleared(participant):
    client, db, _ = participant
    photo_id = upload(client, {}).json()['photo_id']
    photo_metadata.save_upload_metadata(db, photo_id, photo_metadata.PhotoMetadata(),
                                       exif_date='2026-09-20T10:00:00')
    wb.app.dependency_overrides[wb.require_admin] = lambda: {'id': 999, 'role': 'admin'}
    try:
        response = client.put(f'/api/photos/{photo_id}/metadata', json={'event_name': 'Awards'})
        assert response.status_code == 200
        assert response.json()['captured_at'] == '2026-09-20T10:00:00'
        assert response.json()['date_source'] == 'exif'
        response = client.put(f'/api/photos/{photo_id}/metadata', json={'captured_at': None})
        assert response.status_code == 200
        assert response.json()['captured_at'] is None
        assert response.json()['date_source'] == 'upload'
    finally:
        wb.app.dependency_overrides.pop(wb.require_admin, None)


def test_exact_duplicate_uploads_share_group_and_preserve_originals(participant):
    from pathlib import Path
    client, db, _ = participant
    ids = [upload(client, {}).json()['photo_id'] for _ in range(3)]
    rows = [db.photo(pid) for pid in ids]
    groups = {row['duplicate_group_id'] for row in rows}
    assert len(groups) == 1
    assert next(iter(groups)).startswith('sha_')
    assert len({row['path'] for row in rows}) == 3
    assert all(Path(row['path']).read_bytes() == image_bytes() for row in rows)


def test_upload_dependency_honors_auth_dependency_and_rejects_unapproved(isolated_app):
    client, db, _, _ = isolated_app
    user = db.create_user('pending-upload-person', 'test-passphrase', role='user')
    wb.app.dependency_overrides[wb.get_current_user] = lambda: user
    try:
        assert upload(client, {}).status_code == 401
    finally:
        wb.app.dependency_overrides.pop(wb.get_current_user, None)

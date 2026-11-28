"""Photo queries preserve per-person uncertainty and never enroll query images."""
from dataclasses import replace
from io import BytesIO
import threading

import numpy as np
import pytest
from fastapi.testclient import TestClient
from PIL import Image

from relay.config import DomainError
from relay.engine import FaceEngine
from relay.main import create_app


def query(client, content=b"group"):
    return client.post('/api/recognize/photo', files={'file': ('group.jpg', content, 'image/jpeg')})


def test_group_results_are_independent_and_read_only(client, engine, monkeypatch):
    client.post('/api/people', data={'name': '人员甲'}, files={'file': ('a.jpg', b'A', 'image/jpeg')})
    before = client.get('/api/status').json()
    monkeypatch.setattr(engine, 'extract_photo', lambda _: [
        {'bounds': [.1, .1, .2, .3], 'sample': engine.extract(b'A')},
        {'bounds': [.4, .1, .2, .3], 'sample': engine.extract(b'unknown')},
        {'bounds': [.8, .1, .05, .05], 'sample': None, 'issue': 'face_too_small', 'message': '请使用更清晰的照片。'},
    ], raising=False)
    response = query(client)
    assert response.status_code == 200
    data = response.json()
    assert data['face_count'] == 3
    assert [face['status'] for face in data['faces']] == ['matched', 'unknown', 'quality_issue']
    assert data['faces'][0]['person']['name'] == '人员甲'
    assert all(face['person'] is None for face in data['faces'][1:])
    assert len({face['id'] for face in data['faces']}) == 3
    assert all('embedding' not in face and 'thumbnail' not in face for face in data['faces'])
    after = client.get('/api/status').json()
    assert (before['sample_count'], before['people_count']) == (after['sample_count'], after['people_count'])


def test_photo_empty_gallery_ambiguity_and_blank(client, engine, monkeypatch):
    monkeypatch.setattr(engine, 'extract_photo', lambda _: [{'bounds': [.1, .1, .2, .3], 'sample': engine.extract(b'mix')}], raising=False)
    assert query(client).json()['faces'][0]['status'] == 'empty_gallery'
    for content in (b'A', b'B'):
        client.post('/api/people', data={'name': content.decode()}, files={'file': ('a.jpg', content, 'image/jpeg')})
    face = query(client).json()['faces'][0]
    assert face['status'] == 'ambiguous' and face['person'] is None
    monkeypatch.setattr(engine, 'extract_photo', lambda _: [])
    assert query(client).json()['faces'] == []


def test_photo_endpoint_inherits_auth_and_csrf(settings, engine):
    secret = 'photo-test-credential-at-least-24'
    with TestClient(create_app(replace(settings, access_token=secret), engine)) as client:
        assert query(client).status_code == 401
        client.headers['Authorization'] = f'Bearer {secret}'
        assert query(client).status_code == 403


def test_photo_coordinates_follow_exif_and_reject_excess_faces(settings, engine, monkeypatch):
    model = FaceEngine(settings); model.ready = True; model.lock = threading.Lock()
    frame_shapes = []
    faces = np.array([[-4, 8, 32, 40, *([0] * 10), .99]], dtype=np.float32)
    class Detector:
        def setInputSize(self, size):
            frame_shapes.append(size)
        def detect(self, frame):
            return None, faces
    model.detector = Detector()
    monkeypatch.setattr(model, '_sample', lambda *args: engine.extract(b'A'))
    image = Image.new('RGB', (120, 80)); exif = image.getexif(); exif[274] = 6
    out = BytesIO(); image.save(out, 'JPEG', exif=exif)
    observation = model.extract_photo(out.getvalue())[0]
    assert frame_shapes[-1] == (80, 120)
    assert observation['bounds'] == pytest.approx([0, 8 / 120, 28 / 80, 40 / 120])
    faces = np.repeat(faces, 33, axis=0)
    with pytest.raises(DomainError, match='32'):
        model.extract_photo(out.getvalue())

from dataclasses import replace
from io import BytesIO
import importlib.util
from pathlib import Path
import sqlite3
import zipfile
import numpy as np
import pytest
from fastapi.testclient import TestClient
from relay.main import create_app
from relay.database import Database
from relay.engine import alignment_matrix, REFERENCE


def enroll(client, data=b"A", name="测试甲", **fields):
    return client.post("/api/people", data={"name": name, **fields}, files={"file": ("face.jpg", data, "image/jpeg")})


def recognize(client, data):
    return client.post("/api/recognize", files={"file": ("face.jpg", data, "image/jpeg")})


def archive(manifest, entries=None):
    out = BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("manifest.csv", manifest)
        for name, value in (entries or {}).items():
            z.writestr(name, value)
    return out.getvalue()


def import_zip(client, content):
    return client.post("/api/import", files={"file": ("people.zip", content, "application/zip")})


def test_health_static_and_schema(client):
    assert client.get("/healthz").json() == {"status": "ok"}
    response = client.get("/")
    assert response.status_code == 200 and "人脸识别工作台" in response.text
    assert "frame-ancestors 'none'" in response.headers["content-security-policy"]
    assert client.get("/static/app.js").status_code == 200
    assert "/api/recognize" in client.get("/api/openapi.json").json()["paths"]


def test_full_lifecycle_and_persistence(client, settings):
    assert recognize(client, b"A").json()["status"] == "empty_gallery"
    created = enroll(client).json()
    person_id = created["person_id"]
    assert recognize(client, b"A-alternative").json()["person"]["name"] == "测试甲"
    assert recognize(client, b"unknown").json()["status"] == "unknown"
    assert enroll(client, b"A-second", person_id=person_id).status_code == 200
    assert enroll(client, b"A-second", person_id=person_id).json()["status"] == "skipped"
    assert len(Database(settings.data_dir / "facerecall.sqlite3").person(person_id)["samples"]) == 2
    assert client.patch(f"/api/people/{person_id}", json={"name": "新姓名", "notes": "研究方向"}).status_code == 200
    assert recognize(client, b"A-query").json()["person"]["name"] == "新姓名"
    assert client.get(f"/api/samples/{created['sample_id']}/thumbnail").content == b"jpeg-fixture"
    assert client.delete(f"/api/samples/{created['sample_id']}").status_code == 200
    assert client.delete(f"/api/people/{person_id}").status_code == 200
    assert client.get("/api/people").json()["items"] == []
    with sqlite3.connect(settings.data_dir / "facerecall.sqlite3") as db:
        assert db.execute("SELECT COUNT(*) FROM samples").fetchone()[0] == 0


def test_duplicate_cannot_create_orphan_or_wrong_identity(client):
    enroll(client)
    assert enroll(client, name="另一人").status_code == 409
    assert len(client.get("/api/people").json()["items"]) == 1
    assert enroll(client, b"bad").status_code == 422
    assert len(client.get("/api/people").json()["items"]) == 1


def test_same_name_people_have_separate_ids(client):
    first = enroll(client, b"A").json()
    second = enroll(client, b"B").json()
    assert first["person_id"] != second["person_id"]
    assert len(client.get("/api/people").json()["items"]) == 2


def test_ambiguity_uses_distinct_people_not_photos(client):
    first = enroll(client, b"A").json()
    enroll(client, b"A-second", person_id=first["person_id"])
    assert recognize(client, b"A").json()["status"] == "matched"
    enroll(client, b"B", "测试乙")
    response = recognize(client, b"mix").json()
    assert response["status"] == "ambiguous" and response["person"] is None


def test_model_version_excludes_old_features(client, engine):
    enroll(client)
    engine.model_id = "test-model:v2"
    status = client.get("/api/status").json()
    assert status["sample_count"] == 1 and status["active_sample_count"] == 0
    assert recognize(client, b"A").json()["status"] == "empty_gallery"


def test_model_unavailable_is_explicit(client, engine):
    engine.ready = False
    assert client.get("/healthz").status_code == 200
    assert client.get("/readyz").status_code == 503
    assert recognize(client, b"A").json()["error"]["code"] == "model_not_ready"


def test_import_partial_success_idempotency_and_identity_conflict(client):
    manifest = "person_key,name,photo,notes\nP1,老师甲,a.jpg,备注\nP1,老师甲,a2.jpg,备注\nP2,老师乙,missing.jpg,\nP3,老师丙,bad.jpg,\n"
    data = archive(manifest, {"a.jpg": b"A", "a2.jpg": b"A2", "bad.jpg": b"bad"})
    response = import_zip(client, data).json()
    assert (response["created"], response["failed"]) == (2, 2)
    assert import_zip(client, data).json()["skipped"] == 2
    assert len(client.get("/api/people").json()["items"]) == 1
    conflict = import_zip(client, archive("person_key,name,photo\nP1,别人,b.jpg\n", {"b.jpg": b"B"})).json()
    assert conflict["items"][0]["code"] == "person_key_conflict"


@pytest.mark.parametrize("content", [b"not-a-zip", archive("name,photo\nA,a.jpg\n"), archive("person_key,name,photo\n"), archive("person_key,name,photo\nP1,A,a.jpg\n", {"../outside.jpg": b"A"})])
def test_invalid_import_is_rejected(client, content):
    assert import_zip(client, content).status_code == 422
    assert client.get("/api/people").json()["items"] == []


def test_bad_field_and_missing_person(client):
    assert enroll(client, name="   ").status_code == 422
    assert enroll(client, person_id="missing").status_code == 404
    assert client.patch("/api/people/missing", json={"name": ""}).status_code == 422
    assert client.delete("/api/people/missing").status_code == 404


def test_authentication_all_private_endpoints(settings, engine):
    secret = "test-only-credential-at-least-24"
    app = create_app(replace(settings, access_token=secret), engine)
    with TestClient(app) as session:
        for path in ["/api/status", "/api/people", "/api/backup", "/api/openapi.json", "/readyz", "/api/samples/no/thumbnail"]:
            assert session.get(path).status_code == 401
        assert session.get("/").status_code == 200
        assert session.get("/api/status", headers={"Authorization": f"Bearer {secret}"}).status_code == 200
        assert session.delete("/api/people/no", headers={"Authorization": f"Bearer {secret}"}).status_code == 403


def test_csrf_host_and_remote_defaults(settings, engine):
    with TestClient(create_app(settings, engine)) as session:
        assert session.delete("/api/people/no").status_code == 403
        assert session.get("/api/people", headers={"Host": "attacker.invalid"}).status_code == 400
    with TestClient(create_app(settings, engine), client=("192.0.2.10", 1234)) as remote:
        assert remote.get("/api/people").status_code == 403


def test_body_limit_including_stream_without_content_length(settings, engine):
    with TestClient(create_app(replace(settings, max_request_bytes=100), engine)) as session:
        response = session.post("/api/import", content=iter([b"x" * 60, b"y" * 60]))
        assert response.status_code == 413


def test_backup_restore_preserves_gallery(client, tmp_path):
    created = enroll(client).json()
    backup = tmp_path / "backup.sqlite3"
    backup.write_bytes(client.get("/api/backup").content)
    spec = importlib.util.spec_from_file_location("restore", Path(__file__).parents[1] / "scripts/restore_backup.py")
    module = importlib.util.module_from_spec(spec); spec.loader.exec_module(module)
    restored = module.restore(backup, tmp_path / "restored")
    assert Database(restored).person(created["person_id"])["name"] == "测试甲"
    with pytest.raises(ValueError):
        module.restore(backup, tmp_path / "restored")


def test_alignment_known_similarity_transform():
    angle = .3
    rotation = np.array([[np.cos(angle), -np.sin(angle)], [np.sin(angle), np.cos(angle)]])
    source = REFERENCE @ rotation.T * 1.6 + [23, 18]
    affine = alignment_matrix(source)
    aligned = np.column_stack([source, np.ones(5)]) @ affine.T
    np.testing.assert_allclose(aligned, REFERENCE, atol=1e-4)


def test_two_different_people_cannot_share_exact_photo(client):
    first = enroll(client, b"A").json()
    second = enroll(client, b"B", "测试乙").json()
    response = enroll(client, b"A", "测试乙", person_id=second["person_id"])
    assert response.status_code == 409
    assert len(client.get(f"/api/people/{first['person_id']}").json()["samples"]) == 1


def test_corrupt_gallery_returns_actionable_error(client, settings):
    enroll(client)
    with sqlite3.connect(settings.data_dir / "facerecall.sqlite3") as db:
        db.execute("UPDATE samples SET embedding=?", (np.zeros(4, dtype=np.float32).tobytes(),))
    response = recognize(client, b"A")
    assert response.status_code == 503 and response.json()["error"]["code"] == "gallery_corrupt"

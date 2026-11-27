import importlib.util
from pathlib import Path
import pytest
from relay.database import Database
from relay.config import DomainError


def module_from_file(name, relative):
    spec = importlib.util.spec_from_file_location(name, Path(__file__).parents[1] / relative)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.fixture
def evaluator(settings, engine, monkeypatch):
    module = module_from_file("evaluation", "scripts/evaluation/evaluate.py")
    monkeypatch.setattr(module, "Settings", lambda: settings)
    monkeypatch.setattr(module, "FaceEngine", lambda _: engine)
    database = Database(settings.data_dir / "facerecall.sqlite3")
    database.enroll("样例甲", "", engine.extract(b"A-gallery"), engine.model_id, person_key="P1")
    return module


def test_evaluation_metrics_and_bad_images(evaluator, settings, tmp_path):
    images = tmp_path / "queries"; images.mkdir()
    for name, data in [("known.jpg", b"A-query"), ("unknown.jpg", b"other-query"), ("bad.jpg", b"bad")]:
        (images / name).write_bytes(data)
    manifest = tmp_path / "queries.csv"
    manifest.write_text("photo,expected_person\nknown.jpg,P1\nunknown.jpg,\nbad.jpg,\n", encoding="utf-8")
    report = evaluator.evaluate(manifest, images, settings.data_dir, tmp_path / "report.json")
    assert report["known_correct_rate"] == 1 and report["unknown_false_accept_rate"] == 0
    assert report["unknown_queries"] == 2 and report["unknown_usable_queries"] == 1
    assert report["unusable_count"] == 1


@pytest.mark.parametrize("photo,key,error", [(b"A-gallery", "P1", "duplicates"), (b"A-new", "missing", "absent")])
def test_evaluation_rejects_leakage_and_invalid_labels(evaluator, settings, tmp_path, photo, key, error):
    (tmp_path / "query.jpg").write_bytes(photo)
    manifest = tmp_path / "queries.csv"
    manifest.write_text(f"photo,expected_person\nquery.jpg,{key}\n", encoding="utf-8")
    with pytest.raises(ValueError, match=error):
        evaluator.evaluate(manifest, tmp_path, settings.data_dir, tmp_path / "report.json")


def test_bad_embedding_cannot_write_record(settings, engine):
    database = Database(settings.data_dir / "facerecall.sqlite3")
    sample = engine.extract(b"A")
    sample.embedding[0] = float("nan")
    with pytest.raises(DomainError, match="格式"):
        database.enroll("样例", "", sample, engine.model_id)
    assert database.people(engine.model_id) == []


def test_threshold_config_validation(settings):
    from dataclasses import replace
    with pytest.raises(ValueError):
        replace(settings, threshold=1.1)
    with pytest.raises(ValueError):
        replace(settings, access_token="short")

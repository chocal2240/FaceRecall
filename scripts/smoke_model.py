"""Real EdgeFace-XS HTTP smoke test using upstream example images (not an accuracy benchmark)."""
import argparse
from dataclasses import replace
from io import BytesIO
import json
from pathlib import Path
import sys
import tempfile
import time
import zipfile
import numpy as np
from PIL import Image, ImageEnhance
from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from relay.config import Settings
from relay.engine import FaceEngine
from relay.main import create_app


def run(fixtures: Path, output: Path):
    original = (fixtures / "face0.jpg").read_bytes()
    distinct = (fixtures / "jf.jpg").read_bytes()
    group = (fixtures / "office1.jpg").read_bytes()
    buffer = BytesIO()
    with Image.open(BytesIO(original)) as face:
        ImageEnhance.Brightness(face.convert("RGB")).enhance(.9).save(buffer, format="JPEG", quality=88)
    varied = buffer.getvalue()
    blank = BytesIO(); Image.new("RGB", (320, 320), "white").save(blank, format="PNG")
    tiny = BytesIO(); Image.new("RGB", (1, 320), "white").save(tiny, format="PNG")
    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="model-smoke-", dir=output.parent) as temporary:
        settings = replace(Settings(), data_dir=Path(temporary) / "data")
        engine = FaceEngine(settings)
        with TestClient(create_app(settings, engine), headers={"X-FaceRecall-Client": "1"}) as client:
            assert engine.ready, engine.reason
            def recognize(data):
                return client.post("/api/recognize", files={"file": ("query.jpg", data)})
            empty = recognize(original); assert empty.json()["status"] == "empty_gallery"
            enrolled = client.post("/api/people", data={"name": "官方样例A", "notes": "仅用于流程验证"}, files={"file": ("sample.jpg", original)})
            assert enrolled.status_code == 200, enrolled.text
            same = recognize(original).json(); assert same["status"] == "matched" and same["score"] > .999
            changed = recognize(varied).json(); assert changed["status"] == "matched", changed
            unknown = recognize(distinct).json(); assert unknown["status"] == "unknown", unknown
            for data, code in [(group, "multiple_faces"), (blank.getvalue(), "no_face"), (tiny.getvalue(), "image_too_small"), (b"broken-image", "invalid_image")]:
                response = recognize(data)
                assert response.status_code == 422 and response.json()["error"]["code"] == code, response.text
            timings = [recognize(varied).json()["elapsed_ms"] for _ in range(5)]
            package = BytesIO()
            with zipfile.ZipFile(package, "w") as archive:
                archive.writestr("manifest.csv", "person_key,name,photo\nsample-b,官方样例B,b.jpg\nmissing,缺失样例,missing.jpg\n")
                archive.writestr("b.jpg", distinct)
            imported = client.post("/api/import", files={"file": ("import.zip", package.getvalue())}).json()
            assert imported["created"] == 1 and imported["failed"] == 1, imported
            assert recognize(distinct).json()["person"]["name"] == "官方样例B"
            backup = client.get("/api/backup"); assert backup.status_code == 200 and backup.content.startswith(b"SQLite format 3")
            person_id = enrolled.json()["person_id"]
            assert client.delete(f"/api/people/{person_id}").status_code == 200
            assert recognize(original).json()["status"] == "unknown"
            vector = engine.extract(original).embedding
            report = {"passed": True, "scope": "Functional smoke test; same-source image variation is not independent identity accuracy evidence",
                "model_id": engine.model_id, "device": settings.device, "embedding_shape": list(vector.shape), "embedding_norm": float(np.linalg.norm(vector)),
                "original_score": same["score"], "brightness_jpeg_variant_score": changed["score"], "other_sample_score": unknown["score"],
                "warm_http_service_ms": timings, "median_ms": float(np.median(timings)), "threshold": settings.threshold,
                "checks": ["model loading", "empty gallery", "enrollment", "same image", "brightness and JPEG variant", "unknown example", "multiple faces", "no face", "tiny image", "corrupt image", "real batch import", "backup", "deletion and rematch"]}
        # New application/connection against the same DB confirms persisted person B.
        with TestClient(create_app(settings, engine), headers={"X-FaceRecall-Client": "1"}) as client:
            assert client.get("/api/people").json()["items"][0]["name"] == "官方样例B"
        report["checks"].append("service restart persistence")
    output.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--fixtures", type=Path, required=True)
    parser.add_argument("--output", type=Path, default=ROOT / ".work/model-smoke.json")
    args = parser.parse_args()
    run(args.fixtures, args.output)

"""Evaluate held-out query images against an existing gallery without modifying it."""
import argparse
import csv
from dataclasses import replace
import json
from pathlib import Path
import sys
import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))
from relay.config import Settings, DomainError
from relay.database import Database
from relay.engine import FaceEngine
from relay.service import FaceService


def evaluate(manifest: Path, image_root: Path, data_dir: Path, output: Path):
    if not (data_dir / "facerecall.sqlite3").is_file():
        raise ValueError("Existing gallery database is required")
    settings = replace(Settings(), data_dir=data_dir.resolve())
    engine = FaceEngine(settings); engine.load()
    if not engine.ready:
        raise RuntimeError(engine.reason)
    database = Database(settings.data_dir / "facerecall.sqlite3")
    service = FaceService(settings, engine, database)
    people = database.people(engine.model_id)
    ids = {p["person_key"] or p["id"]: p for p in people}
    if not any(p["active_sample_count"] for p in people):
        raise ValueError("Gallery has no samples for the active model")
    with manifest.open(encoding="utf-8-sig", newline="") as stream:
        reader = csv.DictReader(stream)
        if not {"photo", "expected_person"}.issubset(reader.fieldnames or []):
            raise ValueError("Manifest requires photo,expected_person columns; empty expected_person means unknown")
        rows = list(reader)
    if not rows:
        raise ValueError("Evaluation manifest is empty")
    root = image_root.resolve()
    results = []
    # Exact image reuse is a protocol error, including unknown queries reusing gallery photos.
    import hashlib
    with database.connect() as db:
        enrolled_hashes = {r[0] for r in db.execute("SELECT image_hash FROM samples")}
    prepared = []
    for row in rows:
        key = (row.get("expected_person") or "").strip()
        if key and (key not in ids or not ids[key]["active_sample_count"]):
            raise ValueError(f"Expected person is absent from active gallery: {key}")
        path = (root / row["photo"]).resolve()
        if not path.is_relative_to(root) or not path.is_file():
            raise ValueError(f"Invalid query path: {row['photo']}")
        if path.stat().st_size > settings.max_image_bytes:
            raise ValueError(f"Query exceeds image limit: {row['photo']}")
        data = path.read_bytes()
        if hashlib.sha256(data).hexdigest() in enrolled_hashes:
            raise ValueError(f"Query duplicates an enrolled photo: {row['photo']}")
        prepared.append((row, key, data))
    for row, key, data in prepared:
        expected = ids[key]["id"] if key else None
        try:
            prediction = service.recognize(data)
            predicted = prediction["person"]["id"] if prediction["person"] else None
            result = {"photo": row["photo"], "expected_person": key, "status": prediction["status"],
                "predicted_id": predicted, "correct": predicted == expected,
                "score": prediction["score"], "elapsed_ms": prediction["elapsed_ms"]}
        except DomainError as exc:
            result = {"photo": row["photo"], "expected_person": key, "status": "unusable", "code": exc.code, "correct": False}
        results.append(result)
    known = [r for r in results if r["expected_person"]]
    unknown = [r for r in results if not r["expected_person"]]
    known_usable = [r for r in known if r["status"] != "unusable"]
    unknown_usable = [r for r in unknown if r["status"] != "unusable"]
    ratio = lambda numerator, denominator: numerator / denominator if denominator else None
    latencies = [r["elapsed_ms"] for r in results if "elapsed_ms" in r]
    report = {"model_id": engine.model_id, "threshold": settings.threshold, "margin": settings.margin,
        "manifest": str(manifest.resolve()), "queries": len(results), "known_queries": len(known), "unknown_queries": len(unknown),
        "known_usable_queries": len(known_usable), "unknown_usable_queries": len(unknown_usable),
        "known_correct_rate": ratio(sum(r["correct"] for r in known_usable), len(known_usable)),
        "unknown_false_accept_rate": ratio(sum(r["status"] == "matched" for r in unknown_usable), len(unknown_usable)),
        "known_reject_rate": ratio(sum(r["status"] in {"unknown", "ambiguous"} for r in known_usable), len(known_usable)),
        "known_wrong_identity_rate": ratio(sum(r["status"] == "matched" and not r["correct"] for r in known_usable), len(known_usable)),
        "unusable_count": sum(r["status"] == "unusable" for r in results),
        "latency_median_ms": float(np.median(latencies)) if latencies else None,
        "latency_p95_ms": float(np.percentile(latencies, 95)) if latencies else None, "items": results}
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest", type=Path, required=True)
    parser.add_argument("--images", type=Path, required=True)
    parser.add_argument("--data-dir", type=Path, default=Settings().data_dir)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    report = evaluate(args.manifest, args.images, args.data_dir, args.output)
    print(json.dumps({key: value for key, value in report.items() if key != "items"}, ensure_ascii=False, indent=2))

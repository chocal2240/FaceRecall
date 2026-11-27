"""Import a local photo directory and CSV through the same validated service as the UI."""
import argparse
from io import BytesIO, StringIO
import json
from pathlib import Path
import sys
import zipfile
import csv

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from relay.config import Settings
from relay.database import Database
from relay.engine import FaceEngine
from relay.service import FaceService


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest", type=Path, required=True)
    parser.add_argument("--photos", type=Path, required=True)
    parser.add_argument("--report", type=Path, required=True)
    args = parser.parse_args()
    settings = Settings()
    root = args.photos.resolve()
    if args.manifest.stat().st_size > 256 * 1024:
        parser.error("Manifest exceeds 256 KB")
    manifest = args.manifest.read_bytes()
    reader = csv.DictReader(StringIO(manifest.decode("utf-8-sig")))
    if not {"person_key", "name", "photo"}.issubset(reader.fieldnames or []):
        parser.error("Manifest requires person_key,name,photo")
    rows = list(reader)
    if len(rows) > settings.max_import_rows:
        parser.error("At most 200 records per import")
    package = BytesIO()
    seen, total = set(), len(manifest)
    with zipfile.ZipFile(package, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("manifest.csv", manifest)
        for row in rows:
            name = (row.get("photo") or "").strip()
            path = (root / name).resolve()
            if not name or not path.is_relative_to(root):
                parser.error("Photo path must stay inside --photos")
            if name not in seen and path.is_file():
                total += path.stat().st_size
                if total > 100 * 1024 * 1024 or path.stat().st_size > settings.max_image_bytes:
                    parser.error("Photo or package exceeds the size limit")
                archive.write(path, name)
                seen.add(name)
    if package.tell() > settings.max_request_bytes:
        parser.error("Compressed package exceeds 32 MB")
    engine = FaceEngine(settings); engine.load()
    if not engine.ready:
        parser.error(engine.reason)
    report = FaceService(settings, engine, Database(settings.data_dir / "facerecall.sqlite3")).import_zip(package.getvalue())
    args.report.parent.mkdir(parents=True, exist_ok=True)
    args.report.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({key: report[key] for key in ("created", "skipped", "failed")}))

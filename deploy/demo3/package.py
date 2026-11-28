import argparse
import csv
import hashlib
import json
import sqlite3
import struct
import sys
import tarfile
import tempfile
from collections import defaultdict
from contextlib import closing
from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))
from relay.cli import MODEL_ASSETS, image_path
from relay.recognition import MODEL_VERSION

BUNDLE_NAME = "facerecall-demo3"
RUNTIME_FILES = ("ort.wasm.min.mjs", "ort-wasm-simd-threaded.mjs", "ort-wasm-simd-threaded.wasm")
PYTHON_SHA256 = "7e1adaea26c959d13aa1120be1ae62a1ea1bb52adcb382679fffe9217e22adff"


def sha256(path: Path) -> str:
    with path.open("rb") as file:
        return hashlib.file_digest(file, "sha256").hexdigest()


def verify(path: Path, expected: str) -> None:
    if sha256(path) != expected:
        raise ValueError(f"Checksum mismatch: {path.name}")


def build_archive(args) -> Path:
    models = {filename: expected for filename, (_, expected) in MODEL_ASSETS.items()}
    for filename, expected in models.items():
        verify(args.models / filename, expected)
    verify(args.inputs / "python.tar.gz", PYTHON_SHA256)
    wheels = sorted(args.wheels.glob("*.whl"))
    if not wheels:
        raise FileNotFoundError("No Linux wheels were provided.")

    output = args.output / "FaceRecall-Demo3-linux-x86_64.tar.gz"
    with tempfile.TemporaryDirectory(dir=args.output) as temporary:
        manifest = Path(temporary) / "SHA256SUMS"
        manifest.write_text("".join(f"{digest}  models/{filename}\n" for filename, digest in models.items()), encoding="ascii", newline="\n")
        pending = output.with_suffix(".tmp")
        with tarfile.open(pending, "w:gz", compresslevel=3) as archive:
            def add(source: Path, target: str) -> None:
                archive.add(source, arcname=f"{BUNDLE_NAME}/{target}", recursive=False)

            for file in sorted((ROOT / "src/relay").rglob("*")):
                if file.is_file() and "__pycache__" not in file.parts and file.suffix != ".pyc":
                    add(file, file.relative_to(ROOT).as_posix())
            for filename in ("start.sh", "seed_gallery.py"):
                add(Path(__file__).with_name(filename), filename)
            add(ROOT / "requirements.txt", "requirements.txt")
            add(ROOT / "docs/demo3-server.md", "README.md")
            add(args.inputs / "python.tar.gz", "vendor/python.tar.gz")
            for wheel in wheels:
                add(wheel, f"vendor/wheels/{wheel.name}")
            for filename in models:
                add(args.models / filename, f"models/{filename}")
            add(manifest, "models/SHA256SUMS")
            for filename in ("YuNet-LICENSE.txt", "SFace-LICENSE.txt"):
                add(args.inputs / filename, f"licenses/{filename}")
            add(args.inputs / "ONNX-Runtime-LICENSE.txt", "licenses/ONNX-Runtime-LICENSE.txt")
            ort_path = "dist/demo5/node_modules/onnxruntime-web"
            for filename in RUNTIME_FILES:
                add(args.ort / "dist" / filename, f"{ort_path}/dist/{filename}")
            for filename in ("LICENSE", "ThirdPartyNotices.txt"):
                if (args.ort / filename).is_file():
                    add(args.ort / filename, f"{ort_path}/{filename}")
        pending.replace(output)
    output.with_suffix(output.suffix + ".sha256").write_text(f"{sha256(output)}  {output.name}\n", encoding="ascii")
    return output


def export_faculty(db_path: Path, manifest: Path, output_dir: Path) -> int:
    hashes = defaultdict(set)
    root = manifest.resolve().parent
    with manifest.open(encoding="utf-8-sig", newline="") as file:
        for row in csv.DictReader(file):
            if row["状态"] == "ok" and row["详情页"].strip():
                photo = image_path(root, row["本地文件"])
                if photo.is_file():
                    hashes[f'faculty:{row["详情页"].strip()}'].add(sha256(photo))

    with closing(sqlite3.connect(db_path.resolve().as_uri() + "?mode=ro", uri=True)) as source:
        rows = source.execute("""
            SELECT p.id, p.name, p.source_key, p.position, s.photo_digest, s.feature
            FROM people p JOIN face_samples s ON s.person_id = p.id
            WHERE p.source_key LIKE 'faculty:%' AND s.model_version = ?
            ORDER BY p.id, s.photo_digest
        """, (MODEL_VERSION,)).fetchall()
        schema = source.execute("""
            SELECT sql FROM sqlite_master
            WHERE type = 'table' AND name IN ('people', 'face_samples') ORDER BY name DESC
        """).fetchall()

    people = {}
    samples = []
    browser_people = {}
    for pid, name, source_key, position, digest, feature in rows:
        if digest not in hashes[source_key]:
            continue
        people[pid] = (pid, name, source_key, position)
        samples.append((pid, digest, MODEL_VERSION, feature))
        browser_person = browser_people.setdefault(pid, {
            "id": f"faculty-{pid}", "name": name, "position": position, "samples": [],
        })
        browser_person["samples"].append(struct.unpack("<128f", feature))
    if not people:
        raise ValueError("No automatic faculty imports matched the manifest.")

    with tempfile.TemporaryDirectory(dir=output_dir) as temporary:
        seed = Path(temporary) / "FaceRecall-faculty.sqlite3"
        with closing(sqlite3.connect(seed)) as target, target:
            target.execute("PRAGMA foreign_keys = ON")
            for (sql,) in schema:
                target.execute(sql)
            target.executemany("INSERT INTO people (id, name, source_key, position) VALUES (?, ?, ?, ?)", people.values())
            target.executemany("INSERT INTO face_samples (person_id, photo_digest, model_version, feature) VALUES (?, ?, ?, ?)", samples)
        seed.replace(output_dir / seed.name)

    library = {"modelVersion": MODEL_VERSION, "people": list(browser_people.values())}
    (output_dir / "FaceRecall-faculty-phone.json").write_text(json.dumps(library, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    return len(people)


def main() -> None:
    parser = argparse.ArgumentParser(description="Build the offline Linux deployment archive and optional faculty data")
    for flag in ("inputs", "wheels", "models", "ort", "output"):
        parser.add_argument(f"--{flag}", type=Path, required=True)
    parser.add_argument("--faculty-db", type=Path)
    parser.add_argument("--faculty-manifest", type=Path)
    args = parser.parse_args()
    if bool(args.faculty_db) != bool(args.faculty_manifest):
        parser.error("Specify both faculty options, or neither.")
    args.output.mkdir(parents=True, exist_ok=True)
    print(f"Archive: {build_archive(args).name}")
    if args.faculty_db:
        print(f"Faculty records exported: {export_faculty(args.faculty_db, args.faculty_manifest, args.output)}")


if __name__ == "__main__":
    main()

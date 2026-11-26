import argparse
import csv
import hashlib
import os
import tempfile
from collections import Counter
from pathlib import Path
from urllib.error import URLError
from urllib.request import urlopen

from .gallery import enroll, fill_faculty_positions
from .recognition import DETECTOR, RECOGNIZER, PhotoError, face_engine, runtime_home

MODEL_ORIGIN = "https://media.githubusercontent.com/media/opencv/opencv_zoo/main/models"
MODEL_ASSETS = {
    DETECTOR: ("face_detection_yunet", "8f2383e4dd3cfbb4553ea8718107fc0423210dc964f9f4280604804ed2552fa4"),
    RECOGNIZER: (
        "face_recognition_sface",
        "0ba9fbfa01b5270c96627c4ef784da859931e02f04419c829e83484087c34e79",
    ),
}
FACULTY_POSITIONS = {"院士", "教授", "青年研究员", "副教授", "讲师", "教授级高级实验师", "工程师", "博士后"}


def faculty_position(row: dict[str, str]) -> str:
    for field in ("职位", "职务", "职称"):
        value = (row.get(field) or "").strip()
        if value:
            return value
    category = (row.get("类别") or "").removesuffix("（英文站补充）").strip()
    return category if category in FACULTY_POSITIONS else ""


def sync_positions(manifest: Path) -> int:
    with manifest.open(encoding="utf-8-sig", newline="") as file:
        reader = csv.DictReader(file)
        if "详情页" not in (reader.fieldnames or ()):
            raise ValueError("Manifest column required: 详情页")
        positions = {}
        for row in reader:
            source = (row["详情页"] or "").strip()
            position = faculty_position(row)
            if source and position:
                positions[f"faculty:{source}"] = position
    print(f"positions_updated={fill_faculty_positions(positions)}")
    return 0


def download_models() -> None:
    directory = runtime_home() / "models"
    directory.mkdir(parents=True, exist_ok=True)
    for filename, (folder, expected) in MODEL_ASSETS.items():
        target = directory / filename
        if target.is_file() and hashlib.sha256(target.read_bytes()).hexdigest() == expected:
            print(f"Ready: {filename}")
            continue
        url = f"{MODEL_ORIGIN}/{folder}/{filename}"
        with urlopen(url, timeout=30) as response:
            weights = response.read()
        if hashlib.sha256(weights).hexdigest() != expected:
            raise ValueError(f"SHA-256 mismatch: {filename}")
        with tempfile.NamedTemporaryFile(dir=directory, delete=False) as temporary:
            pending = Path(temporary.name)
        try:
            pending.write_bytes(weights)
            os.replace(pending, target)
        finally:
            pending.unlink(missing_ok=True)
        print(f"Downloaded: {filename}")


def image_path(root: Path, relative: str) -> Path:
    path = (root / relative.replace("\\", "/")).resolve()
    if not relative or not path.is_relative_to(root) or Path(relative).is_absolute():
        raise ValueError("Invalid relative photo path")
    return path


def import_faculty(manifest: Path) -> int:
    root = manifest.resolve().parent
    with manifest.open(encoding="utf-8-sig", newline="") as file:
        reader = csv.DictReader(file)
        required = {"姓名", "状态", "本地文件", "详情页"}
        if not required.issubset(reader.fieldnames or ()):
            raise ValueError("Manifest columns required: 姓名, 状态, 本地文件, 详情页")
        rows = list(reader)

    engine = face_engine()
    counts: Counter[str] = Counter()
    for row in rows:
        if row["状态"] != "ok":
            counts["skipped"] += 1
            continue
        try:
            detail = (row["详情页"] or "").strip()
            if not detail:
                raise ValueError("Missing source record identifier")
            photo = image_path(root, row["本地文件"] or "").read_bytes()
            feature = engine.encode(photo)
            added = enroll(row["姓名"] or "", photo, feature, source_key=f"faculty:{detail}", position=faculty_position(row))
        except PhotoError:
            counts["skipped"] += 1
        except (OSError, ValueError):
            counts["failed"] += 1
        else:
            counts["added" if added else "already_present"] += 1

    summary = " ".join(f"{key}={counts[key]}" for key in ("added", "already_present", "skipped", "failed"))
    print(f"records={len(rows)} {summary}")
    return int(bool(counts["failed"] or (not counts["added"] and not counts["already_present"])))


def main() -> int:
    parser = argparse.ArgumentParser(description="FaceRecall")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("models", help="Download and verify YuNet and SFace")
    faculty = commands.add_parser("import-faculty", help="Build the gallery from the faculty CSV")
    faculty.add_argument("manifest", type=Path)
    titles = commands.add_parser("sync-positions", help="Fill existing positions from the faculty CSV")
    titles.add_argument("manifest", type=Path)
    args = parser.parse_args()
    try:
        if args.command == "models":
            download_models()
            return 0
        if args.command == "sync-positions":
            return sync_positions(args.manifest)
        return import_faculty(args.manifest)
    except URLError:
        parser.exit(1, "Model download failed. Check access to the OpenCV Zoo download host.\n")
    except (OSError, RuntimeError, ValueError) as error:
        parser.exit(1, f"{error}\n")


if __name__ == "__main__":
    raise SystemExit(main())

import argparse
import csv
import hashlib
import json
import os
import tempfile
from collections import Counter
from pathlib import Path
from urllib.error import URLError
from urllib.request import urlopen

import numpy as np

from .gallery import (
    database,
    enroll,
    format_display_title,
    update_faculty_metadata,
)
from .recognition import DETECTOR, MODEL_VERSION, RECOGNIZER, PhotoError, face_engine, runtime_home

MODEL_ORIGIN = "https://media.githubusercontent.com/media/opencv/opencv_zoo/main/models"
MODEL_ASSETS = {
    DETECTOR: ("face_detection_yunet", "8f2383e4dd3cfbb4553ea8718107fc0423210dc964f9f4280604804ed2552fa4"),
    RECOGNIZER: (
        "face_recognition_sface",
        "0ba9fbfa01b5270c96627c4ef784da859931e02f04419c829e83484087c34e79",
    ),
}
FACULTY_CATEGORIES = {
    "院士",
    "教授",
    "青年研究员",
    "副教授",
    "讲师",
    "教授级高级实验师",
    "高级工程师",
    "高级工程师、高级实验师",
    "工程师",
    "协同中心教师",
    "博士后",
    "荣休教职工",
}


def faculty_metadata(row: dict[str, str]) -> dict[str, str]:
    affiliation = ""
    for field in ("院校", "单位", "所属单位", "affiliation"):
        value = (row.get(field) or "").strip()
        if value:
            affiliation = value
            break

    position = ""
    for field in ("职称", "职位", "职务", "position"):
        value = (row.get(field) or "").strip()
        if value:
            position = value
            break
    if not position:
        category = (row.get("类别") or "").removesuffix("（英文站补充）").strip()
        if category in FACULTY_CATEGORIES:
            position = category

    note_parts: list[str] = []
    college = (row.get("学院") or "").strip()
    if college and college not in affiliation:
        note_parts.append(college)
    research = (row.get("研究方向") or "").strip()
    if research:
        note_parts.append(f"研究方向：{research}")
    remark = (row.get("备注") or row.get("notes") or "").strip()
    if remark:
        note_parts.append(remark)
    notes = " · ".join(note_parts)[:500]
    return {"affiliation": affiliation, "position": position, "notes": notes}


def faculty_position(row: dict[str, str]) -> str:
    meta = faculty_metadata(row)
    return format_display_title(meta["affiliation"], meta["position"])


def sync_positions(manifest: Path, *, fill_thumbnails: bool = True) -> int:
    root = manifest.resolve().parent
    with manifest.open(encoding="utf-8-sig", newline="") as file:
        reader = csv.DictReader(file)
        if "详情页" not in (reader.fieldnames or ()):
            raise ValueError("Manifest column required: 详情页")
        rows = list(reader)

    records: dict[str, dict[str, str]] = {}
    photo_paths: dict[str, Path] = {}
    for row in rows:
        source = (row["详情页"] or "").strip()
        if not source:
            continue
        key = f"faculty:{source}"
        records[key] = faculty_metadata(row)
        rel = (row.get("本地文件") or "").strip()
        if fill_thumbnails and rel and row.get("状态") == "ok":
            try:
                candidate = image_path(root, rel)
                if candidate.is_file():
                    photo_paths[key] = candidate
            except ValueError:
                pass

    thumbnails: dict[str, bytes] = {}
    if fill_thumbnails and photo_paths:
        with database() as db:
            missing_keys = {
                row[0]
                for row in db.execute(
                    """
                    SELECT DISTINCT p.source_key
                    FROM people AS p
                    JOIN face_samples AS s ON s.person_id = p.id
                    WHERE s.thumbnail IS NULL
                    """
                ).fetchall()
            }
        need = {key: path for key, path in photo_paths.items() if key in missing_keys}
        if need:
            engine = face_engine()
            for key, path in need.items():
                try:
                    _, thumb = engine.encode_with_preview(path.read_bytes())
                    if thumb:
                        thumbnails[key] = thumb
                except (OSError, PhotoError):
                    continue

    updated_people, updated_thumbs = update_faculty_metadata(records, thumbnails)
    print(f"metadata_updated={updated_people} thumbnails_filled={updated_thumbs}")
    return 0


def export_phone_json(output: Path, *, faculty_only: bool = False) -> int:
    where = "WHERE s.model_version = ? AND p.source_key LIKE 'faculty:%'" if faculty_only else "WHERE s.model_version = ?"
    with database() as db:
        rows = db.execute(
            f"""
            SELECT p.id, p.name, p.affiliation, p.position, s.feature
            FROM people AS p
            JOIN face_samples AS s ON s.person_id = p.id
            {where}
            ORDER BY p.id ASC, s.rowid ASC
            """,
            (MODEL_VERSION,),
        ).fetchall()
    grouped: dict[int, dict] = {}
    for pid, name, affiliation, position, raw in rows:
        vec = np.frombuffer(raw, dtype="<f4")
        if vec.shape != (128,) or not np.isfinite(vec).all():
            continue
        entry = grouped.setdefault(
            pid,
            {
                "id": f"faculty-{pid}",
                "name": name,
                "position": format_display_title(affiliation, position)[:80],
                "samples": [],
            },
        )
        entry["samples"].append([round(float(v), 6) for v in vec])
    payload = {"modelVersion": MODEL_VERSION, "people": list(grouped.values())}
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(payload, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    print(f"exported_people={len(grouped)} output={output}")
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
            feature, thumbnail = engine.encode_with_preview(photo)
            meta = faculty_metadata(row)
            added = enroll(
                row["姓名"] or "",
                photo,
                feature,
                source_key=f"faculty:{detail}",
                affiliation=meta["affiliation"],
                position=meta["position"],
                notes=meta["notes"],
                thumbnail=thumbnail,
            )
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
    titles = commands.add_parser("sync-positions", help="Sync affiliation, position, notes and thumbnails from the faculty CSV")
    titles.add_argument("manifest", type=Path)
    titles.add_argument("--no-thumbnails", action="store_true", help="Skip backfilling face thumbnails")
    exporter = commands.add_parser("export-phone-json", help="Export active gallery to Demo5/6 offline phone JSON")
    exporter.add_argument("output", type=Path)
    exporter.add_argument("--faculty-only", action="store_true", help="Export only faculty records")
    args = parser.parse_args()
    try:
        if args.command == "models":
            download_models()
            return 0
        if args.command == "sync-positions":
            return sync_positions(args.manifest, fill_thumbnails=not args.no_thumbnails)
        if args.command == "export-phone-json":
            return export_phone_json(args.output, faculty_only=args.faculty_only)
        return import_faculty(args.manifest)
    except URLError:
        parser.exit(1, "Model download failed. Check access to the OpenCV Zoo download host.\n")
    except (OSError, RuntimeError, ValueError) as error:
        parser.exit(1, f"{error}\n")


if __name__ == "__main__":
    raise SystemExit(main())

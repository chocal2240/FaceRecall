"""Audit labeled source photos before choosing an EdgeFace fine-tuning split."""
import argparse
from collections import Counter, defaultdict
import csv
import hashlib
import json
from pathlib import Path
import warnings

from PIL import Image, ImageOps, UnidentifiedImageError


ROOT = Path(__file__).resolve().parents[2]
DEFAULT_OUTPUT = ROOT.parent / "FaceRecall-local/experiments/edgeface-xs-finetune/dataset-audit.json"


def audit_dataset(manifest: Path, image_root: Path, id_column=None, photo_column=None):
    """Count distinct inputs; exact duplicates do not count as independent photos.

    The report intentionally contains row numbers and opaque identity hashes rather
    than names or image paths. Pixel hashes catch lossless copies/re-encoding only;
    independent capture and derived-image lineage still require source information.
    """
    manifest, image_root = manifest.resolve(), image_root.resolve()
    if manifest.stat().st_size > 2 * 1024 * 1024:
        raise ValueError("Manifest exceeds 2 MB")
    with manifest.open(encoding="utf-8-sig", newline="") as stream:
        reader = csv.DictReader(stream)
        columns = reader.fieldnames or []
        id_column = id_column or next((c for c in ("person_key", "person_id", "详情页") if c in columns), None)
        photo_column = photo_column or next((c for c in ("photo", "本地文件") if c in columns), None)
        if id_column not in columns or photo_column not in columns:
            raise ValueError("Specify identity and photo columns; supported defaults: person_key/photo or 详情页/本地文件")
        rows = list(reader)
    if not rows:
        raise ValueError("Manifest is empty")

    records, issues = [], []
    skipped = 0
    for row_number, row in enumerate(rows, 2):
        if "状态" in columns and (row.get("状态") or "").strip() != "ok":
            skipped += 1
            continue
        identity = (row.get(id_column) or "").strip()
        filename = (row.get(photo_column) or "").strip().replace("\\", "/")
        if None in row or not identity or not filename:
            issues.append({"row": row_number, "code": "missing_or_invalid_fields"})
            continue
        path = (image_root / filename).resolve()
        if Path(filename).is_absolute() or not path.is_relative_to(image_root) or not path.is_file():
            issues.append({"row": row_number, "code": "invalid_photo_path"})
            continue
        if path.stat().st_size > 10 * 1024 * 1024:
            issues.append({"row": row_number, "code": "photo_exceeds_10mb"})
            continue
        raw_hash = hashlib.sha256(path.read_bytes()).hexdigest()
        try:
            with warnings.catch_warnings():
                warnings.simplefilter("error", Image.DecompressionBombWarning)
                with Image.open(path) as photo:
                    if photo.format not in {"JPEG", "PNG", "WEBP"} or getattr(photo, "n_frames", 1) != 1:
                        raise ValueError("Unsupported image")
                    if photo.width * photo.height > 20_000_000:
                        raise ValueError("Image exceeds pixel limit")
                    image = ImageOps.exif_transpose(photo).convert("RGB")
                    pixel_hash = hashlib.sha256(str(image.size).encode() + image.tobytes()).hexdigest()
                    width, height = image.size
        except (OSError, ValueError, UnidentifiedImageError, Image.DecompressionBombWarning, Image.DecompressionBombError):
            issues.append({"row": row_number, "code": "invalid_image"})
            continue
        records.append({"row": row_number, "identity": hashlib.sha256(identity.encode()).hexdigest(),
                        "raw_sha256": raw_hash, "pixel_sha256": pixel_hash,
                        "width": width, "height": height,
                        "source_id_supplied": bool((row.get("source_id") or "").strip())})

    by_identity, by_pixels = defaultdict(set), defaultdict(list)
    for record in records:
        by_identity[record["identity"]].add(record["pixel_sha256"])
        by_pixels[record["pixel_sha256"]].append(record)
    conflicts = [sorted(r["row"] for r in group) for group in by_pixels.values()
                 if len({r["identity"] for r in group}) > 1]
    counts = [len(images) for images in by_identity.values()]
    report = {
        "seed": 42, "manifest_sha256": hashlib.sha256(manifest.read_bytes()).hexdigest(),
        "rows": len(rows), "skipped_rows": skipped, "readable_images": len(records),
        "identities": len(by_identity), "unique_pixel_images": len(by_pixels),
        "exact_duplicate_rows": sum(len(group) - 1 for group in by_pixels.values()),
        "cross_identity_duplicate_rows": conflicts,
        "unique_images_per_identity_histogram": dict(sorted(Counter(counts).items())),
        "identities_with_at_least_3_distinct_images": sum(n >= 3 for n in counts),
        "source_lineage_rows": sum(r["source_id_supplied"] for r in records),
        "issues": issues, "records": records,
        "independent_capture_verified": False,
        "scope": "Source-image inventory only; distinct pixels do not establish independent captures. "
                 "Keep all derivatives of one source in the same split. "
                 "Synthetic-query evaluation must be reported separately from real identity accuracy.",
    }
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest", type=Path, required=True)
    parser.add_argument("--images", type=Path, help="Default: manifest parent directory")
    parser.add_argument("--id-column")
    parser.add_argument("--photo-column")
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    args = parser.parse_args()
    try:
        report = audit_dataset(args.manifest, args.images or args.manifest.parent, args.id_column, args.photo_column)
    except (OSError, UnicodeError, csv.Error, ValueError) as error:
        parser.error(str(error))
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({k: v for k, v in report.items() if k not in {"records", "scope"}}, ensure_ascii=False, indent=2))
    return int(bool(report["issues"] or report["cross_identity_duplicate_rows"]))


if __name__ == "__main__":
    raise SystemExit(main())

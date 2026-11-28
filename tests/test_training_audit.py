import importlib.util
from pathlib import Path

from PIL import Image


spec = importlib.util.spec_from_file_location("training_audit", Path(__file__).parents[1] / "scripts/training/audit_dataset.py")
audit = importlib.util.module_from_spec(spec)
spec.loader.exec_module(audit)


def test_duplicate_photos_and_conflicting_labels_are_reported(tmp_path):
    photo = Image.new("RGB", (64, 64), "red")
    photo.save(tmp_path / "first.png", compress_level=0)
    photo.save(tmp_path / "copy.png", compress_level=9)
    manifest = tmp_path / "manifest.csv"
    manifest.write_text("person_key,photo\nP1,first.png\nP1,copy.png\nP2,first.png\n", encoding="utf-8")
    report = audit.audit_dataset(manifest, tmp_path)
    assert report["unique_pixel_images"] == 1
    assert report["exact_duplicate_rows"] == 2
    assert report["cross_identity_duplicate_rows"] == [[2, 3, 4]]
    assert report["identities_with_at_least_3_distinct_images"] == 0
    assert report["independent_capture_verified"] is False


def test_faculty_manifest_missing_files_and_path_escape(tmp_path):
    Image.new("RGB", (64, 64), "blue").save(tmp_path / "person.png")
    manifest = tmp_path / "manifest.csv"
    manifest.write_text("姓名,状态,本地文件,详情页\n人员甲,ok,person.png,person-1\n"
                        "人员乙,failed,,person-2\n人员丙,ok,missing.jpg,person-3\n"
                        "人员丁,ok,../outside.png,person-4\n", encoding="utf-8-sig")
    report = audit.audit_dataset(manifest, tmp_path)
    assert report["readable_images"] == 1 and report["skipped_rows"] == 1
    assert [issue["code"] for issue in report["issues"]] == ["invalid_photo_path", "invalid_photo_path"]
    assert report["identities"] == 1
    assert "人员甲" not in str(report)

"""Device-independent enrollment, recognition and bounded ZIP import."""
import csv
from io import BytesIO, StringIO
from pathlib import PurePosixPath
import stat
import time
import zipfile
import zlib
import numpy as np
from .config import DomainError


class FaceService:
    def __init__(self, settings, engine, database):
        self.settings, self.engine, self.database = settings, engine, database

    def enroll(self, content, name, notes="", person_id=None, person_key=None):
        sample = self.engine.extract(content)
        return self.database.enroll(name, notes, sample, self.engine.model_id, person_id, person_key)

    def recognize(self, content):
        started = time.perf_counter()
        sample = self.engine.extract(content)
        gallery = self.database.gallery(self.engine.model_id)
        base = self._match(sample, gallery)
        base["elapsed_ms"] = round((time.perf_counter() - started) * 1000, 1)
        return base

    def recognize_photo(self, content):
        started = time.perf_counter()
        observations = self.engine.extract_photo(content)
        gallery = self.database.gallery(self.engine.model_id)
        faces = []
        for index, observation in enumerate(observations):
            sample = observation["sample"]
            matched = self._match(sample, gallery) if sample is not None else {
                "status": "quality_issue", "person": None, "score": None,
                "message": observation["message"], "issue": observation["issue"],
                "threshold": self.settings.threshold, "calibrated": False,
            }
            faces.append({**matched, "id": f"face-{index + 1}", "bounds": observation["bounds"]})
        return {"status": "complete", "faces": faces, "face_count": len(faces),
                "elapsed_ms": round((time.perf_counter() - started) * 1000, 1)}

    def _match(self, sample, gallery):
        base = {"person": None, "score": None, "model_id": self.engine.model_id,
                "threshold": self.settings.threshold, "margin": self.settings.margin,
                "calibrated": False, "quality": sample.quality}
        if not gallery:
            base.update(status="empty_gallery", message="请先录入人员资料与参考照片。")
        else:
            scores = {}
            for row in gallery:
                vector = np.frombuffer(row["embedding"], dtype="<f4")
                if vector.shape != (512,) or not np.isfinite(vector).all():
                    raise DomainError("gallery_corrupt", "人员库特征异常，请从备份恢复或重新录入。", 503)
                score = float(np.clip(np.dot(sample.embedding, vector), -1, 1))
                if row["id"] not in scores or score > scores[row["id"]][0]:
                    scores[row["id"]] = (score, {k: row[k] for k in ("id", "name", "notes")})
            ranked = sorted(scores.values(), key=lambda item: item[0], reverse=True)
            score, person = ranked[0]
            gap = score - ranked[1][0] if len(ranked) > 1 else None
            base.update(score=round(score, 5), candidate_gap=round(gap, 5) if gap is not None else None)
            if score < self.settings.threshold:
                base.update(status="unknown", message="未匹配到已录入人员。")
            elif gap is not None and gap < self.settings.margin:
                base.update(status="ambiguous", message="匹配结果接近，请换一张更清晰的照片。")
            else:
                base.update(status="matched", person=person, message="身份匹配成功")
        return base

    def import_zip(self, content):
        try:
            archive = zipfile.ZipFile(BytesIO(content))
        except zipfile.BadZipFile as exc:
            raise DomainError("invalid_archive", "请上传包含 manifest.csv 和照片的 ZIP 文件。") from exc
        with archive:
            entries = archive.infolist()
            names = [entry.filename for entry in entries]
            if len(entries) > 500 or sum(e.file_size for e in entries) > 100 * 1024 * 1024:
                raise DomainError("archive_too_large", "导入包解压大小上限为 100 MB，最多 500 个文件。", 413)
            if len(set(names)) != len(names):
                raise DomainError("invalid_archive", "压缩包含重名文件，请核对。")
            for entry in entries:
                path = PurePosixPath(entry.filename)
                if path.is_absolute() or ".." in path.parts or "\\" in entry.filename or ":" in entry.filename or stat.S_ISLNK(entry.external_attr >> 16) or entry.flag_bits & 1:
                    raise DomainError("invalid_archive", "压缩包包含无效路径、链接或加密文件。")
            if "manifest.csv" not in names or archive.getinfo("manifest.csv").file_size > 256 * 1024:
                raise DomainError("invalid_manifest", "ZIP 根目录需要 manifest.csv（上限 256 KB）。")
            try:
                reader = csv.DictReader(StringIO(archive.read("manifest.csv").decode("utf-8-sig")))
                if not {"person_key", "name", "photo"}.issubset(reader.fieldnames or []):
                    raise DomainError("invalid_manifest", "清单需要 person_key、name、photo 三列，可选 notes。")
                rows = list(reader)
            except (UnicodeDecodeError, csv.Error, zipfile.BadZipFile, RuntimeError, NotImplementedError, zlib.error) as exc:
                raise DomainError("invalid_manifest", "清单需要使用 UTF-8 编码的 CSV。") from exc
            if not rows or len(rows) > self.settings.max_import_rows:
                raise DomainError("invalid_manifest", f"清单需要 1–{self.settings.max_import_rows} 条记录。")
            report = []
            for number, row in enumerate(rows, 2):
                item = {"line": number, "name": row.get("name") or "", "photo": row.get("photo") or ""}
                try:
                    if None in row or not all((row.get(key) or "").strip() for key in ("person_key", "name", "photo")):
                        raise DomainError("invalid_row", "请填写人员编号、姓名和照片路径，并检查 CSV 列数。")
                    filename = row["photo"].strip()
                    if filename not in names or archive.getinfo(filename).is_dir():
                        raise DomainError("missing_photo", "清单对应的照片文件缺失。")
                    if archive.getinfo(filename).file_size > self.settings.max_image_bytes:
                        raise DomainError("image_too_large", "照片大小上限为 10 MB。")
                    item.update(self.enroll(archive.read(filename), row["name"], row.get("notes") or "", person_key=row["person_key"]))
                except DomainError as exc:
                    item.update(status="failed", code=exc.code, message=exc.message)
                except (zipfile.BadZipFile, RuntimeError, NotImplementedError, zlib.error) as exc:
                    item.update(status="failed", code="invalid_photo_entry", message="照片文件损坏或压缩格式不受支持。")
                report.append(item)
            return {"items": report, **{key: sum(item["status"] == key for item in report) for key in ("created", "skipped", "failed")}}

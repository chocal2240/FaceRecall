import base64
import csv
from io import BytesIO, StringIO
import json
from pathlib import Path, PurePosixPath
import sqlite3
import stat
import tempfile
import time
from typing import Annotated
import zipfile
import zlib

import cv2
from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field, TypeAdapter, ValidationError

from .cli import faculty_metadata
from .gallery import (
    MATCH_MARGIN,
    MATCH_THRESHOLD,
    Match,
    backup_database,
    database,
    delete_person,
    delete_sample,
    enroll,
    enroll_faces,
    enroll_feature,
    enroll_person,
    export_gallery_payload,
    format_display_title,
    gallery_stats,
    get_person,
    get_sample_thumbnail,
    identify,
    identify_many,
    list_people,
    update_person,
)
from .recognition import (
    DETECTOR,
    MAX_PHOTO_BYTES,
    MODEL_VERSION,
    RECOGNIZER,
    PhotoError,
    face_engine,
    resize_to_fit,
    runtime_home,
)

MAX_ARCHIVE_BYTES = 32 * 1024 * 1024
MAX_ARCHIVE_UNCOMPRESSED = 100 * 1024 * 1024
MAX_IMPORT_ROWS = 300

app = FastAPI(title="FaceRecall")
web_dir = Path(__file__).with_name("web")
studio_dir = web_dir / "studio"
scan_dir = web_dir / "scan"
ort_dist = Path(__file__).resolve().parents[2] / "dist/demo5/node_modules/onnxruntime-web/dist"
offline_models = {DETECTOR, RECOGNIZER}
offline_runtime = {"ort.wasm.min.mjs", "ort-wasm-simd-threaded.mjs", "ort-wasm-simd-threaded.wasm"}

studio_dir.mkdir(parents=True, exist_ok=True)
app.mount("/static", StaticFiles(directory=studio_dir), name="static")
app.mount("/assets", StaticFiles(directory=web_dir), name="assets")


class FaceLabel(BaseModel):
    id: Annotated[str, Field(pattern=r"^[0-9a-f]{20}$")]
    name: Annotated[str, Field(min_length=1, max_length=80)]
    position: Annotated[str, Field(max_length=80)] = ""
    affiliation: Annotated[str, Field(max_length=80)] = ""
    notes: Annotated[str, Field(max_length=500)] = ""


class PersonUpdate(BaseModel):
    name: Annotated[str, Field(min_length=1, max_length=80)]
    affiliation: Annotated[str, Field(max_length=80)] = ""
    position: Annotated[str, Field(max_length=80)] = ""
    notes: Annotated[str, Field(max_length=500)] = ""


face_labels = TypeAdapter(list[FaceLabel])


NO_CACHE = {"Cache-Control": "no-store, no-cache, must-revalidate"}


@app.get("/", include_in_schema=False)
def home() -> FileResponse:
    return FileResponse(studio_dir / "index.html", headers=NO_CACHE)


@app.get("/healthz")
def health_check() -> dict[str, str]:
    return {"status": "ok"}


@app.get("/readyz", include_in_schema=False)
def readiness_check() -> dict[str, str | bool]:
    try:
        face_engine()
        with database() as db:
            db.execute("SELECT person_id FROM face_samples LIMIT 1").fetchone()
    except (RuntimeError, OSError, sqlite3.Error) as error:
        raise HTTPException(503, "模型或人员库尚未就绪。") from error
    return {"status": "ready", "ready": True}


@app.get("/scan/online", include_in_schema=False)
@app.get("/scan/offline", include_in_schema=False)
def scan_page() -> FileResponse:
    return FileResponse(scan_dir / "index.html", headers=NO_CACHE)


@app.get("/scan/sw.js", include_in_schema=False)
def offline_worker() -> FileResponse:
    return FileResponse(scan_dir / "sw.js", headers={"Cache-Control": "no-cache"})


@app.get("/scan/asset/{filename}", include_in_schema=False)
def offline_asset(filename: str) -> FileResponse:
    if filename in offline_models:
        path = runtime_home() / "models" / filename
    elif filename in offline_runtime:
        path = ort_dist / filename
    else:
        raise HTTPException(404)
    if not path.is_file():
        raise HTTPException(404, "离线资源尚未准备。")
    return FileResponse(path)


def photo_bytes(file: UploadFile, limit: int = MAX_PHOTO_BYTES) -> bytes:
    data = file.file.read(limit + 1)
    if not data:
        raise HTTPException(400, "请选择一张照片。")
    if len(data) > limit:
        mb = round(limit / (1024 * 1024))
        raise HTTPException(413, f"文件超过 {mb} MB 上限。")
    return data


def encode(photo: bytes):
    try:
        return face_engine().encode(photo)
    except PhotoError as error:
        raise HTTPException(422, str(error)) from error
    except RuntimeError as error:
        raise HTTPException(503, str(error)) from error


def encode_with_preview(photo: bytes):
    try:
        return face_engine().encode_with_preview(photo)
    except PhotoError as error:
        raise HTTPException(422, str(error)) from error
    except RuntimeError as error:
        raise HTTPException(503, str(error)) from error


def inspect_photo(photo: bytes):
    try:
        return face_engine().inspect(photo)
    except PhotoError as error:
        raise HTTPException(422, str(error)) from error
    except RuntimeError as error:
        raise HTTPException(503, str(error)) from error


def format_faces(faces, width: int, height: int) -> list[dict]:
    found = iter(identify_many([face.feature for face in faces if face.feature is not None]))
    results = []
    for face in faces:
        x, y, w, h = face.box
        match = Match(None, face.issue or "poor_landmarks") if face.feature is None else next(found)
        results.append({
            "id": face.id,
            "box": [x / width, y / height, w / width, h / height],
            "size": [w, h],
            "name": match.name,
            "position": match.position,
            "affiliation": match.affiliation,
            "title": match.title,
            "notes": match.notes,
            "status": match.status,
            "enrollable": face.feature is not None,
        })
    return results


@app.get("/api/status")
def service_status() -> dict:
    ready = True
    message = "YuNet 与 SFace 模型已就绪"
    try:
        face_engine()
    except RuntimeError as error:
        ready = False
        message = str(error)
    stats = gallery_stats()
    return {
        "model": "YuNet 2023mar + SFace 2021dec (OpenCV ONNX · 128D)",
        "model_id": MODEL_VERSION,
        "ready": ready,
        "message": message,
        "device": "cpu",
        "people_count": stats["people_count"],
        "sample_count": stats["sample_count"],
        "active_sample_count": stats["active_sample_count"],
        "threshold": MATCH_THRESHOLD,
        "margin": MATCH_MARGIN,
        "calibrated": False,
        "runtime_home": str(runtime_home()),
        "glasses": "pending",
    }


@app.get("/api/people")
def get_people_list() -> dict:
    return {"items": list_people()}


@app.get("/api/people/{person_id}")
def get_person_detail(person_id: int) -> dict:
    person = get_person(person_id)
    if person is None:
        raise HTTPException(404, "未找到该人员记录。")
    return person


@app.post("/api/people")
def create_or_append_person(
    file: Annotated[UploadFile, File()],
    name: Annotated[str, Form(max_length=80)] = "",
    affiliation: Annotated[str, Form(max_length=80)] = "",
    position: Annotated[str, Form(max_length=80)] = "",
    notes: Annotated[str, Form(max_length=500)] = "",
    person_id: Annotated[str, Form()] = "",
    face_id: Annotated[str, Form()] = "",
) -> dict:
    photo = photo_bytes(file)
    target_id: int | None = None
    if person_id.strip():
        try:
            target_id = int(person_id.strip())
        except ValueError as error:
            raise HTTPException(422, "人员编号格式不正确。") from error
        existing = get_person(target_id)
        if existing is None:
            raise HTTPException(404, "未找到指定的人员记录。")
        if not name.strip():
            name = existing["name"]

    if face_id.strip():
        _, faces = inspect_photo(photo)
        matched_face = next((item for item in faces if item.id == face_id.strip()), None)
        if matched_face is None or matched_face.feature is None:
            raise HTTPException(422, "未找到对应的有效人脸，请换一张更清晰的照片。")
        feature = matched_face.feature
        thumbnail = matched_face.thumbnail
        digest_suffix = matched_face.id if len(faces) > 1 else None
    else:
        feature, thumbnail = encode_with_preview(photo)
        digest_suffix = None

    try:
        return enroll_person(
            name=name,
            photo=photo,
            feature=feature,
            affiliation=affiliation,
            position=position,
            notes=notes,
            person_id=target_id,
            thumbnail=thumbnail,
            digest_suffix=digest_suffix,
        )
    except ValueError as error:
        raise HTTPException(422, str(error)) from error


@app.patch("/api/people/{person_id}")
def edit_person(person_id: int, payload: PersonUpdate) -> dict[str, str]:
    try:
        updated = update_person(
            person_id,
            name=payload.name,
            affiliation=payload.affiliation,
            position=payload.position,
            notes=payload.notes,
        )
    except ValueError as error:
        raise HTTPException(422, str(error)) from error
    if not updated:
        raise HTTPException(404, "未找到该人员记录。")
    return {"status": "updated"}


@app.delete("/api/people/{person_id}")
def remove_person(person_id: int) -> dict[str, str]:
    if not delete_person(person_id):
        raise HTTPException(404, "未找到该人员记录。")
    return {"status": "deleted"}


@app.delete("/api/samples/{sample_id}")
def remove_sample(sample_id: int) -> dict[str, str]:
    if not delete_sample(sample_id):
        raise HTTPException(404, "未找到该照片样本。")
    return {"status": "deleted"}


@app.get("/api/samples/{sample_id}/thumbnail")
def sample_thumbnail(sample_id: int) -> Response:
    data = get_sample_thumbnail(sample_id)
    if data is None:
        raise HTTPException(404, "暂无该样本的预览图。")
    return Response(content=data, media_type="image/jpeg", headers={"Cache-Control": "private, max-age=300"})


@app.post("/api/recognize/photo")
def recognize_photo(file: Annotated[UploadFile, File()]) -> dict:
    started = time.perf_counter()
    image, faces = inspect_photo(photo_bytes(file))
    height, width = image.shape[:2]
    matches = iter(identify_many([face.feature for face in faces if face.feature is not None]))
    issue_messages = {
        "too_small": "该人物在画面中较小，建议靠近拍摄或换一张清晰照。",
        "poor_landmarks": "面部角度偏斜或遮挡较多，暂无法稳定提取特征。",
    }
    status_map = {
        "matched": ("matched", "已匹配到人员库档案"),
        "low_similarity": ("unknown", "未在当前人员库中找到对应记录"),
        "close_matches": ("ambiguous", "多位候选相似度接近，请结合现场核对或换更清晰照片"),
        "empty_gallery": ("empty_gallery", "人员库为空，请先录入或批量导入人员"),
    }

    output_faces = []
    for face in faces:
        x, y, w, h = face.box
        bounds = [x / width, y / height, w / width, h / height]
        landmarks = (
            [[round(px / width, 5), round(py / height, 5)] for px, py in face.landmarks]
            if face.landmarks
            else None
        )
        if face.feature is None:
            issue = face.issue or "poor_landmarks"
            output_faces.append({
                "id": face.id,
                "bounds": bounds,
                "landmarks": landmarks,
                "size": [w, h],
                "enrollable": False,
                "status": "quality_issue",
                "issue": issue,
                "person": None,
                "score": None,
                "candidate_gap": None,
                "threshold": MATCH_THRESHOLD,
                "margin": MATCH_MARGIN,
                "message": issue_messages.get(issue, "图像质量不足，建议更换清晰照片。"),
            })
            continue

        match = next(matches)
        ui_status, message = status_map.get(match.status, ("unknown", "未匹配到已录入人员"))
        person_payload = None
        if ui_status == "matched" and match.name:
            person_payload = {
                "id": match.person_id,
                "name": match.name,
                "affiliation": match.affiliation or "",
                "position": match.title or "",
                "display_title": match.position or format_display_title(match.affiliation, match.title),
                "notes": match.notes or "",
                "thumbnail_id": match.thumbnail_id,
            }
        output_faces.append({
            "id": face.id,
            "bounds": bounds,
            "landmarks": landmarks,
            "size": [w, h],
            "enrollable": True,
            "status": ui_status,
            "issue": None,
            "person": person_payload,
            "score": match.score,
            "candidate_gap": match.candidate_gap,
            "threshold": MATCH_THRESHOLD,
            "margin": MATCH_MARGIN,
            "message": message,
        })

    elapsed_ms = round((time.perf_counter() - started) * 1000, 1)
    return {
        "status": "complete",
        "faces": output_faces,
        "face_count": len(output_faces),
        "image_size": [width, height],
        "elapsed_ms": elapsed_ms,
    }


def _import_json_gallery(content: bytes) -> dict:
    try:
        payload = json.loads(content.decode("utf-8-sig"))
    except (UnicodeDecodeError, json.JSONDecodeError) as error:
        raise HTTPException(422, "JSON 文件格式无效，请确认使用 UTF-8 编码。") from error

    if isinstance(payload, dict):
        version = payload.get("modelVersion")
        if version and version != MODEL_VERSION:
            raise HTTPException(422, f"JSON 人员库模型版本不匹配（需为 {MODEL_VERSION}）。")
        people = payload.get("people")
    elif isinstance(payload, list):
        people = payload
    else:
        people = None

    if not isinstance(people, list) or not people:
        raise HTTPException(422, "JSON 中未找到有效的人员列表（people）。")
    if len(people) > 1000:
        raise HTTPException(422, "单次 JSON 导入上限为 1000 位人员。")

    report = []
    for index, entry in enumerate(people, 1):
        if not isinstance(entry, dict):
            report.append({"line": index, "name": "", "status": "failed", "message": "人员条目格式不正确。"})
            continue
        name = str(entry.get("name") or "").strip()
        raw_aff = str(entry.get("affiliation") or "").strip()
        raw_title = str(entry.get("title") or "").strip()
        raw_pos = str(entry.get("position") or "").strip()
        position = raw_title or raw_pos
        notes = str(entry.get("notes") or "").strip()
        raw_id = str(entry.get("id") or entry.get("person_key") or "").strip()
        source_key = f"json:{raw_id}" if raw_id else None
        samples = entry.get("samples")
        item = {"line": index, "name": name}

        try:
            if not name:
                raise ValueError("缺少姓名。")
            if not isinstance(samples, list) or not samples:
                raise ValueError("缺少特征向量（samples）。")
            added_count = 0
            skipped_count = 0
            for vector in samples:
                if not isinstance(vector, list):
                    raise ValueError("特征向量需为 128 维数值数组。")
                outcome = enroll_feature(
                    name=name,
                    feature=vector,
                    affiliation=raw_aff,
                    position=position,
                    notes=notes,
                    source_key=source_key,
                    strict_source_name=False,
                )
                if outcome["status"] == "created":
                    added_count += 1
                else:
                    skipped_count += 1
            if added_count > 0:
                item.update(status="created", message=f"已导入 {added_count} 条特征" + (f"（跳过 {skipped_count} 条重复）" if skipped_count else ""))
            else:
                item.update(status="skipped", message="特征已存在，已自动跳过")
        except (ValueError, TypeError) as error:
            item.update(status="failed", message=str(error))
        report.append(item)

    return {
        "items": report,
        "created": sum(item["status"] == "created" for item in report),
        "skipped": sum(item["status"] == "skipped" for item in report),
        "failed": sum(item["status"] == "failed" for item in report),
    }


@app.post("/api/import")
def bulk_import(file: Annotated[UploadFile, File()]) -> dict:
    content = photo_bytes(file, limit=MAX_ARCHIVE_BYTES)
    filename = (file.filename or "").lower()
    trimmed = content.lstrip()
    if filename.endswith(".json") or trimmed.startswith((b"{", b"[")):
        return _import_json_gallery(content)

    try:
        archive = zipfile.ZipFile(BytesIO(content))
    except zipfile.BadZipFile as error:
        raise HTTPException(422, "请上传包含 manifest.csv 和照片的 ZIP 文件，或标准 JSON 人员库。") from error

    with archive:
        entries = archive.infolist()
        names = [entry.filename for entry in entries]
        if len(entries) > 600 or sum(entry.file_size for entry in entries) > MAX_ARCHIVE_UNCOMPRESSED:
            raise HTTPException(413, "压缩包解压上限为 100 MB，最多 600 个文件。")
        if len(set(names)) != len(names):
            raise HTTPException(422, "压缩包中存在重名文件，请核对后重试。")
        for entry in entries:
            path = PurePosixPath(entry.filename)
            if (
                path.is_absolute()
                or ".." in path.parts
                or "\\" in entry.filename
                or ":" in entry.filename
                or stat.S_ISLNK(entry.external_attr >> 16)
                or (entry.flag_bits & 1)
            ):
                raise HTTPException(422, "压缩包包含无效路径、符号链接或加密条目。")
        if "manifest.csv" not in names or archive.getinfo("manifest.csv").file_size > 512 * 1024:
            raise HTTPException(422, "ZIP 根目录需要包含 manifest.csv（上限 512 KB）。")
        try:
            reader = csv.DictReader(StringIO(archive.read("manifest.csv").decode("utf-8-sig")))
            fields = set(reader.fieldnames or [])
            rows = list(reader)
        except (UnicodeDecodeError, csv.Error, zipfile.BadZipFile, RuntimeError, zlib.error) as error:
            raise HTTPException(422, "manifest.csv 需要使用 UTF-8 编码。") from error

        standard_mode = {"person_key", "name", "photo"}.issubset(fields)
        faculty_mode = {"姓名", "本地文件"}.issubset(fields)
        if not standard_mode and not faculty_mode:
            raise HTTPException(422, "清单需包含 person_key、name、photo（可选 affiliation、position、notes）或学院清单列。")
        if not rows or len(rows) > MAX_IMPORT_ROWS:
            raise HTTPException(422, f"单次导入需包含 1 至 {MAX_IMPORT_ROWS} 条记录。")

        engine = face_engine()
        report = []
        for line_no, row in enumerate(rows, 2):
            if standard_mode:
                name = (row.get("name") or "").strip()
                person_key = (row.get("person_key") or "").strip()
                photo_rel = (row.get("photo") or "").strip().replace("\\", "/")
                affiliation = (row.get("affiliation") or row.get("院校") or row.get("单位") or "").strip()
                position = (row.get("position") or row.get("职称") or row.get("职务") or "").strip()
                notes = (row.get("notes") or row.get("备注") or "").strip()
                source_key = f"import:{person_key}" if person_key else ""
                strict_name = True
            else:
                name = (row.get("姓名") or "").strip()
                photo_rel = (row.get("本地文件") or "").strip().replace("\\", "/")
                detail = (row.get("详情页") or row.get("序号") or photo_rel).strip()
                source_key = f"faculty:{detail}" if detail else ""
                meta = faculty_metadata(row)
                affiliation, position, notes = meta["affiliation"], meta["position"], meta["notes"]
                strict_name = False

            item = {"line": line_no, "name": name, "photo": photo_rel}
            try:
                if not name or not photo_rel or not source_key:
                    raise ValueError("缺少必填的编号、姓名或照片路径。")
                if photo_rel not in names or archive.getinfo(photo_rel).is_dir():
                    raise ValueError("清单对应的照片文件在压缩包中缺失。")
                if archive.getinfo(photo_rel).file_size > MAX_PHOTO_BYTES:
                    raise ValueError("单张照片大小上限为 10 MB。")
                raw_photo = archive.read(photo_rel)
                feature, thumbnail = engine.encode_with_preview(raw_photo)
                outcome = enroll_person(
                    name=name,
                    photo=raw_photo,
                    feature=feature,
                    affiliation=affiliation,
                    position=position,
                    notes=notes,
                    source_key=source_key,
                    thumbnail=thumbnail,
                    strict_source_name=strict_name,
                )
                item.update(status=outcome["status"], message=outcome["message"])
            except (PhotoError, ValueError) as error:
                item.update(status="failed", message=str(error))
            except (zipfile.BadZipFile, RuntimeError, zlib.error):
                item.update(status="failed", message="照片文件损坏或压缩格式不受支持。")
            report.append(item)

    return {
        "items": report,
        "created": sum(item["status"] == "created" for item in report),
        "skipped": sum(item["status"] == "skipped" for item in report),
        "failed": sum(item["status"] == "failed" for item in report),
    }


@app.get("/api/backup")
def download_backup() -> Response:
    with tempfile.NamedTemporaryFile(suffix=".sqlite3", delete=False) as temp:
        target = Path(temp.name)
    try:
        backup_database(target)
        payload = target.read_bytes()
    finally:
        target.unlink(missing_ok=True)
    return Response(
        content=payload,
        media_type="application/octet-stream",
        headers={"Content-Disposition": 'attachment; filename="facerecall-backup.sqlite3"'},
    )


@app.get("/api/export/json")
def export_json_gallery() -> Response:
    payload = export_gallery_payload()
    body = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    return Response(
        content=body,
        media_type="application/json; charset=utf-8",
        headers={"Content-Disposition": 'attachment; filename="facerecall-gallery.json"'},
    )


@app.post("/api/analyze")
def analyze(file: Annotated[UploadFile, File()]) -> dict:
    image, faces = inspect_photo(photo_bytes(file))
    height, width = image.shape[:2]
    results = format_faces(faces, width, height)
    _, jpeg = cv2.imencode(".jpg", resize_to_fit(image, 1200), [cv2.IMWRITE_JPEG_QUALITY, 86])
    preview = base64.b64encode(jpeg).decode("ascii")
    return {"preview": f"data:image/jpeg;base64,{preview}", "faces": results}


@app.post("/api/scan")
def scan_frame(file: Annotated[UploadFile, File()]) -> dict:
    image, faces = inspect_photo(photo_bytes(file))
    height, width = image.shape[:2]
    results = format_faces(faces, width, height)
    return {"faces": [{key: face[key] for key in ("box", "name", "position", "status")} for face in results]}


@app.post("/api/enroll-faces")
def add_faces(
    file: Annotated[UploadFile, File()],
    labels: Annotated[str, Form()],
) -> dict[str, int]:
    try:
        selected = face_labels.validate_json(labels)
    except ValidationError as error:
        raise HTTPException(422, "姓名或人脸编号不正确。") from error
    if not selected or len({label.id for label in selected}) != len(selected):
        raise HTTPException(422, "请选择需要录入的人脸，每个框填写一次。")
    photo = photo_bytes(file)
    _, faces = inspect_photo(photo)
    by_id = {face.id: face for face in faces}
    samples = []
    for label in selected:
        face = by_id.get(label.id)
        if face is None or face.feature is None:
            raise HTTPException(422, "选中的人脸与当前照片不匹配，请重新选图。")
        samples.append((
            label.name,
            face.id if len(faces) > 1 else None,
            face.feature,
            label.position,
            label.affiliation,
            label.notes,
            face.thumbnail,
        ))
    try:
        added = enroll_faces(photo, samples)
    except ValueError as error:
        raise HTTPException(422, str(error)) from error
    return {"added": added, "already_present": len(samples) - added}


@app.post("/api/recognize")
def recognize(file: Annotated[UploadFile, File()]) -> dict[str, str | None]:
    name = identify(encode(photo_bytes(file)))
    return {"status": "matched" if name else "unknown", "name": name}


@app.post("/api/enroll")
def add_person(
    file: Annotated[UploadFile, File()],
    name: Annotated[str, Form()],
    position: Annotated[str, Form(max_length=80)] = "",
    affiliation: Annotated[str, Form(max_length=80)] = "",
    notes: Annotated[str, Form(max_length=500)] = "",
) -> dict[str, str]:
    name = name.strip()
    if not name or len(name) > 80:
        raise HTTPException(422, "请输入 1 至 80 个字符的姓名。")
    photo = photo_bytes(file)
    feature, thumbnail = encode_with_preview(photo)
    try:
        added = enroll(
            name,
            photo,
            feature,
            position=position,
            affiliation=affiliation,
            notes=notes,
            thumbnail=thumbnail,
        )
    except ValueError as error:
        raise HTTPException(422, str(error)) from error
    return {"status": "added" if added else "already_present"}

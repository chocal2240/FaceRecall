import base64
from pathlib import Path
from typing import Annotated

import cv2
from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field, TypeAdapter, ValidationError

from .gallery import Match, enroll, enroll_faces, identify, identify_many
from .recognition import MAX_PHOTO_BYTES, PhotoError, face_engine, resize_to_fit


app = FastAPI(title="FaceRecall Demo2")
web_dir = Path(__file__).with_name("web")
app.mount("/assets", StaticFiles(directory=web_dir), name="assets")


class FaceLabel(BaseModel):
    id: Annotated[str, Field(pattern=r"^[0-9a-f]{20}$")]
    name: Annotated[str, Field(min_length=1, max_length=80)]
    position: Annotated[str, Field(max_length=80)] = ""


face_labels = TypeAdapter(list[FaceLabel])


@app.get("/", include_in_schema=False)
def home() -> FileResponse:
    return FileResponse(web_dir / "index.html")


@app.get("/healthz")
def health_check() -> dict[str, str]:
    return {"status": "ok"}


def photo_bytes(file: UploadFile) -> bytes:
    data = file.file.read(MAX_PHOTO_BYTES + 1)
    if not data:
        raise HTTPException(400, "请选择一张照片。")
    if len(data) > MAX_PHOTO_BYTES:
        raise HTTPException(413, "照片超过 10 MB。")
    return data


def encode(photo: bytes):
    try:
        return face_engine().encode(photo)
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


@app.post("/api/analyze")
def analyze(file: Annotated[UploadFile, File()]) -> dict:
    image, faces = inspect_photo(photo_bytes(file))
    height, width = image.shape[:2]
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
            "status": match.status,
            "enrollable": face.feature is not None,
        })
    _, jpeg = cv2.imencode(".jpg", resize_to_fit(image, 1200), [cv2.IMWRITE_JPEG_QUALITY, 86])
    preview = base64.b64encode(jpeg).decode("ascii")
    return {"preview": f"data:image/jpeg;base64,{preview}", "faces": results}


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
        samples.append((label.name, face.id if len(faces) > 1 else None, face.feature, label.position))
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
) -> dict[str, str]:
    name = name.strip()
    if not name or len(name) > 80:
        raise HTTPException(422, "请输入 1 至 80 个字符的姓名。")
    photo = photo_bytes(file)
    feature = encode(photo)
    try:
        added = enroll(name, photo, feature, position=position)
    except ValueError as error:
        raise HTTPException(422, str(error)) from error
    return {"status": "added" if added else "already_present"}

from pathlib import Path
from typing import Annotated

from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from .gallery import enroll, identify
from .recognition import MAX_PHOTO_BYTES, PhotoError, face_engine


app = FastAPI(title="FaceRecall Demo1")
web_dir = Path(__file__).with_name("web")
app.mount("/assets", StaticFiles(directory=web_dir), name="assets")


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


@app.post("/api/recognize")
def recognize(file: Annotated[UploadFile, File()]) -> dict[str, str | None]:
    name = identify(encode(photo_bytes(file)))
    return {"status": "matched" if name else "unknown", "name": name}


@app.post("/api/enroll")
def add_person(
    file: Annotated[UploadFile, File()],
    name: Annotated[str, Form()],
) -> dict[str, str]:
    name = name.strip()
    if not name or len(name) > 80:
        raise HTTPException(422, "请输入 1 至 80 个字符的姓名。")
    photo = photo_bytes(file)
    feature = encode(photo)
    try:
        added = enroll(name, photo, feature)
    except ValueError as error:
        raise HTTPException(422, str(error)) from error
    return {"status": "added" if added else "already_present"}

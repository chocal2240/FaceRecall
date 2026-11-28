"""HTTP adapter; FaceService is shared with future device adapters."""
from contextlib import asynccontextmanager
import hmac
import logging
from pathlib import Path
import tempfile
import time
import uuid
from fastapi import FastAPI, Request, UploadFile, File, Form, Depends
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse, FileResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from starlette.concurrency import run_in_threadpool
from starlette.middleware.trustedhost import TrustedHostMiddleware
from .config import Settings, DomainError
from .database import Database
from .engine import FaceEngine
from .service import FaceService
from .segmentation import SegmentationExperiment

LOG = logging.getLogger("facerecall")
WEB = Path(__file__).parent / "web"


class BodyLimitMiddleware:
    """Bound actual received bytes, including requests without Content-Length."""
    def __init__(self, app, limit):
        self.app, self.limit = app, limit

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http" or scope["method"] in ("GET", "HEAD"):
            return await self.app(scope, receive, send)
        body = bytearray()
        while True:
            message = await receive()
            if message["type"] == "http.disconnect":
                return
            body.extend(message.get("body", b""))
            if len(body) > self.limit:
                return await JSONResponse({"error": {"code": "request_too_large", "message": "请求大小上限为 32 MB。"}}, 413)(scope, receive, send)
            if not message.get("more_body", False):
                break
        sent = False
        async def replay():
            nonlocal sent
            if not sent:
                sent = True
                return {"type": "http.request", "body": bytes(body), "more_body": False}
            return await receive()
        await self.app(scope, replay, send)


class PersonUpdate(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    notes: str = Field(default="", max_length=500)


def create_app(settings=None, engine=None):
    settings = settings or Settings()
    engine = engine or FaceEngine(settings)

    @asynccontextmanager
    async def lifespan(app):
        database = Database(settings.data_dir / "facerecall.sqlite3")
        await run_in_threadpool(engine.load)
        app.state.service = FaceService(settings, engine, database)
        yield

    app = FastAPI(title="FaceRecall", version="0.1.0", lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)
    app.state.settings, app.state.engine = settings, engine

    @app.middleware("http")
    async def response_headers(request, call_next):
        request_id = uuid.uuid4().hex[:12]
        started = time.perf_counter()
        try:
            response = await call_next(request)
        except Exception:
            LOG.exception("Unhandled request error id=%s", request_id)
            response = JSONResponse({"error": {"code": "internal_error", "message": "服务暂时异常，请稍后重试。", "request_id": request_id}}, 500)
        response.headers.update({"X-Request-ID": request_id, "Cache-Control": "no-store", "X-Content-Type-Options": "nosniff",
            "Referrer-Policy": "no-referrer", "X-Frame-Options": "DENY",
            "Content-Security-Policy": "default-src 'self'; img-src 'self' blob: data:; style-src 'self'; script-src 'self'; connect-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'"})
        LOG.info("request id=%s method=%s status=%s elapsed_ms=%.1f", request_id, request.method, response.status_code, (time.perf_counter()-started)*1000)
        return response

    app.add_middleware(BodyLimitMiddleware, limit=settings.max_request_bytes)
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=settings.allowed_hosts)

    @app.exception_handler(DomainError)
    async def domain_error(request, exc):
        return JSONResponse({"error": {"code": exc.code, "message": exc.message}}, exc.status)

    @app.exception_handler(RequestValidationError)
    async def validation_error(request, exc):
        return JSONResponse({"error": {"code": "invalid_request", "message": "请检查必填字段、文字长度和上传文件。"}}, 422)

    def authorize(request: Request):
        client = request.client.host if request.client else ""
        if settings.access_token:
            supplied = request.headers.get("authorization", "").removeprefix("Bearer ")
            if not hmac.compare_digest(supplied.encode(), settings.access_token.encode()):
                raise DomainError("authentication_required", "请输入此服务的访问口令。", 401)
        elif client not in {"127.0.0.1", "::1", "testclient"}:
            raise DomainError("local_only", "当前仅允许本机访问，请按说明配置局域网访问口令。", 403)
        if request.method not in {"GET", "HEAD"} and request.headers.get("x-facerecall-client") != "1":
            raise DomainError("invalid_client", "请通过 FaceRecall 页面或带客户端标记的接口提交。", 403)

    def service(request: Request):
        return request.app.state.service

    async def image_bytes(file):
        data = await file.read(settings.max_image_bytes + 1)
        await file.close()
        if len(data) > settings.max_image_bytes:
            raise DomainError("image_too_large", "照片大小上限为 10 MB。", 413)
        return data

    secured = [Depends(authorize)]
    experiment = SegmentationExperiment(settings, engine)

    @app.post("/api/experiments/segmentation", dependencies=secured)
    async def segmentation_comparison(file: UploadFile = File(...)):
        return await run_in_threadpool(experiment.compare, await image_bytes(file))

    @app.get("/healthz")
    def health_check():
        return {"status": "ok"}

    @app.get("/readyz", dependencies=secured)
    def readiness():
        return JSONResponse({"ready": engine.ready, "message": engine.reason}, 200 if engine.ready else 503)

    @app.get("/api/status", dependencies=secured)
    def status(svc=Depends(service)):
        people = svc.database.people(engine.model_id)
        return {"model": "EdgeFace-XS · γ=0.6", "ready": engine.ready, "message": engine.reason,
                "model_id": engine.model_id, "device": settings.device, "people_count": len(people),
                "sample_count": sum(p["sample_count"] for p in people), "active_sample_count": sum(p["active_sample_count"] for p in people),
                "threshold": settings.threshold, "margin": settings.margin, "calibrated": False,
                "glasses": "pending", "authentication": bool(settings.access_token)}

    @app.get("/api/people", dependencies=secured)
    def people(svc=Depends(service)):
        return {"items": svc.database.people(engine.model_id)}

    @app.get("/api/people/{person_id}", dependencies=secured)
    def person(person_id: str, svc=Depends(service)):
        return svc.database.person(person_id)

    @app.post("/api/people", dependencies=secured)
    async def enroll(name: str = Form(..., max_length=80), notes: str = Form("", max_length=500),
                     person_id: str = Form(""), file: UploadFile = File(...), svc=Depends(service)):
        return await run_in_threadpool(svc.enroll, await image_bytes(file), name, notes, person_id or None)

    @app.patch("/api/people/{person_id}", dependencies=secured)
    def update(person_id: str, payload: PersonUpdate, svc=Depends(service)):
        svc.database.update(person_id, payload.name, payload.notes)
        return {"status": "updated"}

    @app.delete("/api/people/{person_id}", dependencies=secured)
    def delete(person_id: str, svc=Depends(service)):
        svc.database.delete_person(person_id)
        return {"status": "deleted"}

    @app.delete("/api/samples/{sample_id}", dependencies=secured)
    def delete_sample(sample_id: str, svc=Depends(service)):
        svc.database.delete_sample(sample_id)
        return {"status": "deleted"}

    @app.get("/api/samples/{sample_id}/thumbnail", dependencies=secured)
    def thumbnail(sample_id: str, svc=Depends(service)):
        return Response(svc.database.thumbnail(sample_id), media_type="image/jpeg")

    @app.post("/api/recognize", dependencies=secured)
    async def recognize(file: UploadFile = File(...), svc=Depends(service)):
        return await run_in_threadpool(svc.recognize, await image_bytes(file))

    @app.post("/api/recognize/photo", dependencies=secured)
    async def recognize_photo(file: UploadFile = File(...), svc=Depends(service)):
        return await run_in_threadpool(svc.recognize_photo, await image_bytes(file))

    @app.post("/api/import", dependencies=secured)
    async def bulk_import(file: UploadFile = File(...), svc=Depends(service)):
        data = await file.read(settings.max_request_bytes + 1)
        await file.close()
        if len(data) > settings.max_request_bytes:
            raise DomainError("archive_too_large", "压缩包大小上限为 32 MB。", 413)
        return await run_in_threadpool(svc.import_zip, data)

    @app.get("/api/backup", dependencies=secured)
    def backup(svc=Depends(service)):
        with tempfile.TemporaryDirectory(prefix="facerecall-backup-") as folder:
            path = Path(folder) / "facerecall.sqlite3"
            svc.database.backup(path)
            return Response(path.read_bytes(), media_type="application/octet-stream", headers={"Content-Disposition": 'attachment; filename="facerecall-backup.sqlite3"'})

    @app.get("/api/openapi.json", dependencies=secured)
    def schema():
        return app.openapi()

    @app.get("/")
    def index():
        return FileResponse(WEB / "index.html")

    app.mount("/static", StaticFiles(directory=WEB), name="static")
    return app


app = create_app()

"""CPU-first YuNet + EdgeFace-XS inference; no network calls during serving."""
from dataclasses import dataclass
import hashlib
from io import BytesIO
import logging
import os
import threading
import warnings

import cv2
import numpy as np
from PIL import Image, ImageOps, UnidentifiedImageError

from .config import DomainError, Settings

LOG = logging.getLogger(__name__)
EDGE_SHA = "5ae7504cd9aee0a5d52c2115fd2eb66b0985dd1730f40134b5854e0cb658ce16"
YUNET_SHA = "8f2383e4dd3cfbb4553ea8718107fc0423210dc964f9f4280604804ed2552fa4"
REFERENCE = np.array([[38.2946, 51.6963], [73.5318, 51.5014], [56.0252, 71.7366],
                      [41.5493, 92.3655], [70.7299, 92.2041]], dtype=np.float64)


@dataclass
class FaceSample:
    embedding: np.ndarray
    thumbnail: bytes
    image_hash: str
    quality: dict


def alignment_matrix(points):
    """Deterministic least-squares similarity transform to ArcFace's 112x112 template."""
    source = np.asarray(points, dtype=np.float64)
    source_mean, target_mean = source.mean(0), REFERENCE.mean(0)
    x, y = source - source_mean, REFERENCE - target_mean
    variance = np.mean(np.sum(x * x, axis=1))
    if variance < 1e-8:
        raise DomainError("bad_landmarks", "人脸关键点不清晰，请换一张正面照片。")
    u, singular, vt = np.linalg.svd(y.T @ x / len(x))
    signs = np.ones(2)
    if np.linalg.det(u @ vt) < 0:
        signs[-1] = -1
    rotation = u @ np.diag(signs) @ vt
    scale = float(np.dot(singular, signs) / variance)
    affine = scale * rotation
    return np.column_stack([affine, target_mean - affine @ source_mean]).astype(np.float32)


def decode_image(content, settings):
    """Validate and decode an upload for recognition or read-only experiments."""
    if not content:
        raise DomainError("empty_image", "请选择一张照片。")
    if len(content) > settings.max_image_bytes:
        raise DomainError("image_too_large", "照片大小上限为 10 MB。", 413)
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("error", Image.DecompressionBombWarning)
            with Image.open(BytesIO(content)) as image:
                if image.format not in {"JPEG", "PNG", "WEBP"}:
                    raise DomainError("unsupported_image", "请选择 JPEG、PNG 或 WebP 照片。")
                if image.width * image.height > settings.max_pixels:
                    raise DomainError("image_too_large", "照片像素过大，请缩小后重试。", 413)
                if min(image.width, image.height) < 32:
                    raise DomainError("image_too_small", "照片尺寸过小，请选择更清晰的图片。")
                if getattr(image, "n_frames", 1) != 1:
                    raise DomainError("animated_image", "请选择静态照片。")
                rgb = ImageOps.exif_transpose(image).convert("RGB")
                rgb.thumbnail((1600, 1600))
                frame = cv2.cvtColor(np.asarray(rgb), cv2.COLOR_RGB2BGR)
    except (UnidentifiedImageError, OSError, ValueError, Image.DecompressionBombError, Image.DecompressionBombWarning) as exc:
        raise DomainError("invalid_image", "照片无法读取，请重新选择有效图片。") from exc
    return frame


class FaceEngine:
    def __init__(self, settings: Settings):
        self.settings = settings
        self.ready = False
        self.reason = "识别模型尚未加载。"
        self.model_id = "edgeface-xs:unavailable"
        self.lock = threading.Lock()

    def load(self):
        try:
            import torch
            from .edgeface import EdgeFaceXS
            checkpoint = self.settings.model_dir / "edgeface_xs_gamma_06.pt"
            detector_file = self.settings.model_dir / "face_detection_yunet_2023mar.onnx"
            custom = os.getenv("FACERECALL_CHECKPOINT")
            if custom:
                from pathlib import Path
                checkpoint = Path(custom).resolve()
            for path in (checkpoint, detector_file):
                if not path.is_file():
                    raise ValueError("模型文件缺失，请先运行 scripts/download_models.py。")
            checkpoint_hash = hashlib.sha256(checkpoint.read_bytes()).hexdigest()
            if not custom and checkpoint_hash != EDGE_SHA:
                raise ValueError("EdgeFace 权重校验失败，请重新下载。")
            if hashlib.sha256(detector_file.read_bytes()).hexdigest() != YUNET_SHA:
                raise ValueError("YuNet 模型校验失败，请重新下载。")
            torch.set_num_threads(min(4, os.cpu_count() or 1))
            self.model = EdgeFaceXS()
            self.model.load_state_dict(torch.load(checkpoint, map_location="cpu", weights_only=True), strict=True)
            self.model.to(self.settings.device).eval()
            self.detector = cv2.FaceDetectorYN.create(str(detector_file), "", (320, 320), 0.8, 0.3, 5000)
            self.model_id = f"edgeface-xs:{checkpoint_hash}:yunet2023mar:arcface112:v1"
            with torch.inference_mode():
                vector = self.model(torch.zeros(1, 3, 112, 112, device=self.settings.device))
                if tuple(vector.shape) != (1, 512) or not torch.isfinite(vector).all():
                    raise ValueError("模型输出维度或数值异常。")
            self.ready, self.reason = True, "模型已就绪"
        except Exception as exc:
            self.ready = False
            self.reason = str(exc) if isinstance(exc, ValueError) else "模型加载失败，请检查依赖和服务端日志。"
            LOG.exception("Face engine initialization failed")

    def extract(self, content: bytes) -> FaceSample:
        if not self.ready:
            raise DomainError("model_not_ready", self.reason, 503)
        frame = decode_image(content, self.settings)
        with self.lock:
            self.detector.setInputSize((frame.shape[1], frame.shape[0]))
            _, faces = self.detector.detect(frame)
            if faces is None or len(faces) == 0:
                raise DomainError("no_face", "照片中没有检测到清晰人脸，请换一张照片。")
            if len(faces) != 1:
                raise DomainError("multiple_faces", "照片中有多张人脸，请裁剪为一人后重试。")
            return self._sample(frame, faces[0], hashlib.sha256(content).hexdigest())

    def extract_photo(self, content: bytes):
        """Return each face independently, with EXIF-oriented normalized coordinates."""
        if not self.ready:
            raise DomainError("model_not_ready", self.reason, 503)
        frame = decode_image(content, self.settings)
        height, width = frame.shape[:2]
        image_hash = hashlib.sha256(content).hexdigest()
        observations = []
        with self.lock:
            self.detector.setInputSize((width, height))
            _, faces = self.detector.detect(frame)
            if faces is None:
                return observations
            if len(faces) > 32:
                raise DomainError("too_many_faces", "单次支持最多 32 人，请分区域上传照片。")
            for face in sorted(faces, key=lambda item: (float(item[0]), float(item[1]))):
                x, y, w, h = map(float, face[:4])
                left, top = max(0, x) / width, max(0, y) / height
                right, bottom = min(width, x + w) / width, min(height, y + h) / height
                if right <= left or bottom <= top:
                    continue
                observation = {"bounds": [left, top, right - left, bottom - top]}
                try:
                    observation["sample"] = self._sample(frame, face, image_hash)
                except DomainError as exc:
                    if exc.code not in {"face_too_small", "blurred_face", "bad_landmarks"}:
                        raise
                    observation.update(sample=None, issue=exc.code, message=exc.message)
                observations.append(observation)
        return observations

    def _sample(self, frame, face, image_hash):
        # Called under the engine lock by both enrollment and photo recognition.
        if min(face[2:4]) < self.settings.min_face_size:
            raise DomainError("face_too_small", "人脸距离较远，请使用更近、更清晰的照片。")
        aligned = cv2.warpAffine(frame, alignment_matrix(face[4:14].reshape(5, 2)), (112, 112))
        blur = float(cv2.Laplacian(cv2.cvtColor(aligned, cv2.COLOR_BGR2GRAY), cv2.CV_64F).var())
        if blur < 12:
            raise DomainError("blurred_face", "人脸较模糊，请换一张清晰照片。")
        import torch
        pixels = cv2.cvtColor(aligned, cv2.COLOR_BGR2RGB).astype(np.float32) / 255.0
        tensor = torch.from_numpy(((pixels - 0.5) / 0.5).transpose(2, 0, 1).copy()).unsqueeze(0)
        with torch.inference_mode():
            vector = self.model(tensor.to(self.settings.device)).cpu().numpy()[0].astype(np.float32)
        norm = float(np.linalg.norm(vector))
        if not np.isfinite(vector).all() or norm < 1e-8:
            raise DomainError("invalid_embedding", "特征提取失败，请换一张照片。", 503)
        vector /= norm
        success, jpeg = cv2.imencode(".jpg", aligned, [cv2.IMWRITE_JPEG_QUALITY, 90])
        if not success:
            raise DomainError("invalid_image", "人脸预览生成失败。")
        return FaceSample(vector, jpeg.tobytes(), image_hash,
                          {"detection_score": round(float(face[-1]), 4), "sharpness": round(blur, 2)})

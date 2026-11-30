import hashlib
import os
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from threading import Lock

import cv2
import numpy as np

DETECTOR = "face_detection_yunet_2023mar.onnx"
RECOGNIZER = "face_recognition_sface_2021dec.onnx"
MODEL_VERSION = "yunet-2023mar_sface-2021dec"
MAX_PHOTO_BYTES = 10 * 1024 * 1024
MIN_FACE_SIDE = 60
MIN_QUERY_FACE_SIDE = 24
DETECTION_EDGE = 1600
TILE_EDGE = 1280
TILE_OVERLAP = 256
MAX_TILE_IMAGE_EDGE = 4608


class PhotoError(ValueError):
    pass


@dataclass(frozen=True)
class Face:
    id: str
    box: tuple[int, int, int, int]
    feature: np.ndarray | None
    issue: str | None
    landmarks: tuple[tuple[float, float], ...] | None = None
    thumbnail: bytes | None = None


def decode_photo(photo: bytes) -> np.ndarray:
    if not photo or len(photo) > MAX_PHOTO_BYTES:
        raise PhotoError("请选择一张不超过 10 MB 的照片。")
    try:
        image = cv2.imdecode(np.frombuffer(photo, dtype=np.uint8), cv2.IMREAD_COLOR)
    except cv2.error as error:
        raise PhotoError("照片无法读取，请试试 JPG 或 PNG。") from error
    if image is None:
        raise PhotoError("照片无法读取，请试试 JPG 或 PNG。")
    return image


def resize_to_fit(image: np.ndarray, limit: int) -> np.ndarray:
    height, width = image.shape[:2]
    if max(height, width) <= limit:
        return image
    scale = limit / max(height, width)
    return cv2.resize(
        image, (max(1, round(width * scale)), max(1, round(height * scale))), interpolation=cv2.INTER_AREA
    )


def tile_starts(length: int) -> list[int]:
    last = max(0, length - TILE_EDGE)
    return [*range(0, last, TILE_EDGE - TILE_OVERLAP), last]


def runtime_home() -> Path:
    default = Path.home() / "FaceRecallRuntime"
    return Path(os.environ.get("FACERECALL_HOME") or default).expanduser().resolve()


class FaceEngine:
    def __init__(self, model_dir: Path):
        detector = model_dir / DETECTOR
        recognizer = model_dir / RECOGNIZER
        if not detector.is_file() or not recognizer.is_file():
            raise RuntimeError("识别模型未就绪，请先下载模型。")
        try:
            self.detector = cv2.FaceDetectorYN.create(str(detector), "", (320, 320), 0.6)
            self.recognizer = cv2.FaceRecognizerSF.create(str(recognizer), "")
        except cv2.error as error:
            raise RuntimeError("模型加载失败，请检查 ONNX 文件。") from error
        self.lock = Lock()

    def encode(self, photo: bytes) -> np.ndarray:
        """Keep the single-photo path used by Demo1 and the faculty importer."""
        feature, _ = self.encode_with_preview(photo)
        return feature

    def encode_with_preview(self, photo: bytes) -> tuple[np.ndarray, bytes | None]:
        """Extract a single SFace 128-D feature and an aligned face preview JPEG."""
        image = decode_photo(photo)
        height, width = image.shape[:2]
        if max(height, width) > 960:
            scale = 960 / max(height, width)
            image = cv2.resize(image, (max(1, round(width * scale)), max(1, round(height * scale))))
        height, width = image.shape[:2]
        if min(height, width) < MIN_FACE_SIDE:
            raise PhotoError("照片太小，请换一张清晰的近照。")

        # The detector's input size is mutable. Keep it paired with the image
        # even when multiple requests run on different worker threads.
        with self.lock:
            self.detector.setInputSize((width, height))
            _, faces = self.detector.detect(image)
            if faces is None or len(faces) == 0:
                raise PhotoError("没有找到人脸，请换一张正脸照片。")
            if len(faces) != 1:
                raise PhotoError("照片中有多张人脸，请选择单人照片。")
            if min(faces[0, 2:4]) < MIN_FACE_SIDE:
                raise PhotoError("人脸在照片中太小，请换一张近照。")
            return self._feature_and_thumbnail(image, faces[0])

    def _feature_and_thumbnail(self, image: np.ndarray, face: np.ndarray) -> tuple[np.ndarray, bytes | None]:
        aligned = self.recognizer.alignCrop(image, face)
        feature = self.recognizer.feature(aligned).reshape(-1)
        length = np.linalg.norm(feature)
        if feature.size != 128 or not np.isfinite(length) or length == 0:
            raise PhotoError("无法提取有效特征，请换一张照片。")
        preview = self._portrait_thumbnail(image, face, aligned)
        return (feature / length).astype("<f4"), preview

    def _portrait_thumbnail(self, image: np.ndarray, face: np.ndarray, aligned: np.ndarray) -> bytes | None:
        height, width = image.shape[:2]
        x, y, w, h = map(float, face[:4])
        side = max(w, h) * 1.45
        cx, cy = x + w / 2, y + h * 0.48
        x0 = max(0, round(cx - side / 2))
        y0 = max(0, round(cy - side / 2))
        x1 = min(width, round(cx + side / 2))
        y1 = min(height, round(cy + side / 2))
        crop = image[y0:y1, x0:x1] if (x1 - x0 >= 32 and y1 - y0 >= 32) else aligned
        resized = cv2.resize(crop, (160, 160), interpolation=cv2.INTER_AREA)
        ok, encoded = cv2.imencode(".jpg", resized, [cv2.IMWRITE_JPEG_QUALITY, 86])
        return encoded.tobytes() if ok else None

    def _feature(self, image: np.ndarray, face: np.ndarray) -> np.ndarray:
        feature, _ = self._feature_and_thumbnail(image, face)
        return feature

    def _detect(self, image: np.ndarray) -> list[np.ndarray]:
        height, width = image.shape[:2]
        if min(height, width) < 16:
            return []
        self.detector.setInputSize((width, height))
        _, faces = self.detector.detect(image)
        return [] if faces is None else list(faces)

    def _candidates(self, image: np.ndarray) -> list[np.ndarray]:
        whole = resize_to_fit(image, DETECTION_EDGE)
        height, width = image.shape[:2]
        whole_height, whole_width = whole.shape[:2]
        found = self._detect(whole)
        if not found:
            # Retry the opposite pose on small, single-subject photos.
            for face in self._detect(cv2.flip(whole, 1)):
                face[0] = whole_width - face[0] - face[2]
                points = face[4:14].reshape(5, 2)
                points[:] = points[[1, 0, 2, 4, 3]]
                points[:, 0] = whole_width - 1 - points[:, 0]
                found.append(face)
        for face in found:
            face[:14:2] *= width / whole_width
            face[1:14:2] *= height / whole_height

        if max(height, width) > DETECTION_EDGE:
            tiled = resize_to_fit(image, MAX_TILE_IMAGE_EDGE)
            tiled_height, tiled_width = tiled.shape[:2]
            for y in tile_starts(tiled_height):
                for x in tile_starts(tiled_width):
                    for face in self._detect(tiled[y:y + TILE_EDGE, x:x + TILE_EDGE]):
                        face[0] += x
                        face[1] += y
                        face[4:14:2] += x
                        face[5:14:2] += y
                        face[:14:2] *= width / tiled_width
                        face[1:14:2] *= height / tiled_height
                        found.append(face)

        if not found:
            return []
        kept = cv2.dnn.NMSBoxes(
            [face[:4].tolist() for face in found], [float(face[14]) for face in found], 0, 0.4
        )
        return [found[index] for index in np.asarray(kept, dtype=int).ravel()]

    def inspect(self, photo: bytes) -> tuple[np.ndarray, list[Face]]:
        image = decode_photo(photo)
        height, width = image.shape[:2]
        digest = hashlib.sha256(photo).hexdigest()
        faces = []
        with self.lock:
            for detection in self._candidates(image):
                x, y, w, h = map(float, detection[:4])
                left, top = max(0, round(x)), max(0, round(y))
                right, bottom = min(width, round(x + w)), min(height, round(y + h))
                if right <= left or bottom <= top:
                    continue
                box = (left, top, right - left, bottom - top)
                face_id = hashlib.sha256(f"{digest}:{box}".encode()).hexdigest()[:20]
                points = detection[4:14].reshape(5, 2)
                landmarks = (
                    tuple((float(px), float(py)) for px, py in points)
                    if np.isfinite(points).all()
                    else None
                )
                issue, feature, thumbnail = self._inspect_face(image, detection, box)
                faces.append(Face(face_id, box, feature, issue, landmarks, thumbnail))
        return image, sorted(faces, key=lambda face: (face.box[0], face.box[1]))

    def _inspect_face(
        self, image: np.ndarray, detection: np.ndarray, box: tuple[int, int, int, int]
    ) -> tuple[str | None, np.ndarray | None, bytes | None]:
        left, top, width, height = box
        if min(width, height) < MIN_QUERY_FACE_SIDE:
            return "too_small", None, None
        points = detection[4:14].reshape(5, 2)
        if not np.isfinite(points).all() or max(np.ptp(points, axis=0)) < 3:
            return "poor_landmarks", None, None
        pad = max(width, height) // 2
        x0, y0 = max(0, left - pad), max(0, top - pad)
        crop = image[y0:top + height + pad, x0:left + width + pad]
        face = detection.copy()
        face[0] -= x0
        face[1] -= y0
        face[4:14:2] -= x0
        face[5:14:2] -= y0
        try:
            feature, thumbnail = self._feature_and_thumbnail(crop, face)
            return None, feature, thumbnail
        except (cv2.error, PhotoError):
            return "poor_landmarks", None, None


@lru_cache(maxsize=1)
def face_engine() -> FaceEngine:
    return FaceEngine(runtime_home() / "models")

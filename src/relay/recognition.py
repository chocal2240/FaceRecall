import os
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


class PhotoError(ValueError):
    pass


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
        if not photo or len(photo) > MAX_PHOTO_BYTES:
            raise PhotoError("请选择一张不超过 10 MB 的照片。")
        try:
            image = cv2.imdecode(np.frombuffer(photo, dtype=np.uint8), cv2.IMREAD_COLOR)
        except cv2.error as error:
            raise PhotoError("照片无法读取，请试试 JPG 或 PNG。") from error
        if image is None:
            raise PhotoError("照片无法读取，请试试 JPG 或 PNG。")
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
            aligned = self.recognizer.alignCrop(image, faces[0])
            feature = self.recognizer.feature(aligned).reshape(-1)
            length = np.linalg.norm(feature)
            if feature.size != 128 or not np.isfinite(length) or length == 0:
                raise PhotoError("无法提取有效特征，请换一张照片。")
            return (feature / length).astype("<f4")


@lru_cache(maxsize=1)
def face_engine() -> FaceEngine:
    return FaceEngine(runtime_home() / "models")

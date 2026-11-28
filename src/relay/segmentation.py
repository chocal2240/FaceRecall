"""Read-only experiment: whole-image face parsing versus YuNet localization.

BiSeNet predicts semantic parts, not face instances or landmarks. Connected
regions and part centroids below are an experimental geometry heuristic.
Neither YuNet boxes nor its landmarks enter the segmentation branch.
"""
import base64
import hashlib
import threading
import time

import cv2
import numpy as np

from .config import DomainError
from .engine import alignment_matrix, decode_image

PARSING_SHA = "37cc52ffdf0ccb45a555a4a1a52d59266959da5cee981c244177d9768447ff37"
PARSING_FILE = "face-parsing-bisenet.onnx"


def region_points(labels):
    """Return candidate regions and approximate image-space five-point sets."""
    face_mask = np.isin(labels, list(range(1, 14))).astype(np.uint8)
    face_mask = cv2.morphologyEx(face_mask, cv2.MORPH_CLOSE, np.ones((5, 5), np.uint8))
    count, components, stats, _ = cv2.connectedComponentsWithStats(face_mask)
    regions, points = [], []
    for index in range(1, count):
        x, y, w, h, area = stats[index]
        if area < 80 or min(w, h) < 12:
            continue
        regions.append([int(x), int(y), int(w), int(h)])
        region = components == index
        parts = []
        for ids in ([4], [5], [10], [11, 12, 13]):
            ys, xs = np.where(region & np.isin(labels, ids))
            parts.append(np.column_stack([xs, ys]))
        if any(len(part) < 3 for part in parts):
            continue
        eyes = sorted([part.mean(0) for part in parts[:2]], key=lambda point: point[0])
        nose = parts[2].mean(0)
        mouth = parts[3]
        low, high = np.percentile(mouth[:, 0], [8, 92])
        corners = [mouth[mouth[:, 0] <= low].mean(0), mouth[mouth[:, 0] >= high].mean(0)]
        eye_distance = np.linalg.norm(eyes[1] - eyes[0])
        if eye_distance < 5 or nose[1] <= np.mean(eyes, axis=0)[1] or np.mean(corners, axis=0)[1] <= nose[1]:
            continue
        points.append(np.array([*eyes, nose, *corners], dtype=np.float32))
    return regions, points


def image_uri(frame):
    ok, data = cv2.imencode(".jpg", frame, [cv2.IMWRITE_JPEG_QUALITY, 85])
    if not ok:
        raise DomainError("preview_failed", "实验预览生成失败。", 503)
    return "data:image/jpeg;base64," + base64.b64encode(data).decode("ascii")


class SegmentationExperiment:
    def __init__(self, settings, engine):
        self.settings, self.engine = settings, engine
        self.lock = threading.Lock()
        self.session = None

    def load(self):
        if self.session is not None:
            return
        path = self.settings.model_dir / PARSING_FILE
        if not path.is_file():
            raise DomainError("experiment_not_ready", "分割实验模型未安装，请运行 scripts/download_segmentation.py。", 503)
        if hashlib.sha256(path.read_bytes()).hexdigest() != PARSING_SHA:
            raise DomainError("experiment_model_invalid", "分割模型校验失败，请重新下载。", 503)
        try:
            import onnxruntime as ort
        except ImportError as exc:
            raise DomainError("experiment_dependency_missing", "请安装 requirements-experiments.txt 中的实验依赖。", 503) from exc
        options = ort.SessionOptions()
        options.intra_op_num_threads = 4
        options.inter_op_num_threads = 1
        session = ort.InferenceSession(str(path), sess_options=options, providers=["CPUExecutionProvider"])
        name = session.get_inputs()[0].name
        session.run(None, {name: np.zeros((1, 3, 512, 512), dtype=np.float32)})
        self.input_name, self.session = name, session

    def compare(self, content):
        frame = decode_image(content, self.settings)
        if max(frame.shape[:2]) > 960:
            scale = 960 / max(frame.shape[:2])
            frame = cv2.resize(frame, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA)
        if not self.engine.ready:
            raise DomainError("model_not_ready", self.engine.reason, 503)
        # A single bounded experiment at a time; no writes to the gallery.
        with self.lock:
            self.load()
            with self.engine.lock:
                self.engine.detector.setInputSize((frame.shape[1], frame.shape[0]))
                self.engine.detector.detect(frame)  # warm the current shape
                start = time.perf_counter()
                _, faces = self.engine.detector.detect(frame)
                detection_ms = (time.perf_counter() - start) * 1000
            faces = [] if faces is None else faces
            start = time.perf_counter()
            rgb = cv2.cvtColor(cv2.resize(frame, (512, 512)), cv2.COLOR_BGR2RGB).astype(np.float32) / 255
            tensor = ((rgb - np.array([.485, .456, .406], np.float32)) /
                      np.array([.229, .224, .225], np.float32)).transpose(2, 0, 1)[None].copy()
            logits = self.session.run(None, {self.input_name: tensor})[0]
            labels = logits[0].argmax(axis=0).astype(np.uint8)
            regions, estimates = region_points(labels)
            segmentation_ms = (time.perf_counter() - start) * 1000
            scale_xy = np.array([frame.shape[1] / 512, frame.shape[0] / 512], np.float32)
            estimates = [points * scale_xy for points in estimates]
            detection_view = frame.copy()
            for face in faces:
                x, y, w, h = face[:4].astype(int)
                cv2.rectangle(detection_view, (x, y), (x+w, y+h), (238, 163, 74), 2)
                for px, py in face[4:14].reshape(5, 2).astype(int):
                    cv2.circle(detection_view, (px, py), 3, (120, 240, 120), -1)
            labels_view = cv2.resize(labels, (frame.shape[1], frame.shape[0]), interpolation=cv2.INTER_NEAREST)
            palette = np.zeros((19, 3), np.uint8)
            palette[1:14] = [235, 160, 85]
            palette[4:6] = [110, 225, 105]
            palette[10] = [70, 170, 250]
            palette[11:14] = [225, 100, 195]
            segmentation_view = frame.copy()
            mask = np.isin(labels_view, list(range(1, 14)))
            tint = cv2.addWeighted(frame, .5, palette[labels_view], .5, 0)
            segmentation_view[mask] = tint[mask]
            for points in estimates:
                for px, py in points.astype(int):
                    cv2.circle(segmentation_view, (px, py), 3, (255, 255, 255), -1)
            notes = ["分割分支直接处理整图，未使用检测框或检测关键点；白点来自面部区域的几何估计。",
                     "耗时包含各分支预处理、模型推理和定位后处理，模型加载、预览编码及身份检索另计。"]
            cosine = None
            if len(faces) == len(estimates) == len(regions) == 1:
                # Diagnostic only: compare embeddings of two crops of the SAME image.
                vectors = []
                import torch
                with self.engine.lock, torch.inference_mode():
                    for points in (faces[0][4:14].reshape(5, 2), estimates[0]):
                        aligned = cv2.warpAffine(frame, alignment_matrix(points), (112, 112))
                        pixels = cv2.cvtColor(aligned, cv2.COLOR_BGR2RGB).astype(np.float32) / 255
                        inp = torch.from_numpy(((pixels-.5)/.5).transpose(2, 0, 1).copy())[None]
                        vector = self.engine.model(inp.to(self.settings.device)).cpu().numpy()[0]
                        norm = float(np.linalg.norm(vector))
                        if not np.isfinite(vector).all() or norm < 1e-8:
                            raise DomainError("invalid_embedding", "实验特征数值异常。", 503)
                        vectors.append(vector / norm)
                cosine = float(np.clip(vectors[0] @ vectors[1], -1, 1))
                notes.append(f"同图两种对齐方式的 EdgeFace 特征余弦相似度为 {cosine:.4f}，用于观察对齐变化；识别准确率需由独立照片评价。")
            else:
                notes.append("本次两分支未同时得到唯一人脸及完整估计点，跳过单人特征对照。多区域计数是语义连通区域数。")
            notes.append("鼻部中心、口部边界与训练使用的五点定义存在偏差，当前分割结果用于实验观察。")
            return {"detection": {"image": image_uri(detection_view), "face_count": len(faces), "elapsed_ms": detection_ms},
                    "segmentation": {"image": image_uri(segmentation_view), "region_count": len(regions),
                                     "alignment_count": len(estimates), "elapsed_ms": segmentation_ms},
                    "same_image_embedding_cosine": cosine, "notes": notes,
                    "protocol": {"input_size": list(frame.shape[:2]), "segmentation_size": [512, 512],
                                 "model_sha256": PARSING_SHA, "backend": "onnxruntime-cpu", "seed": 42}}

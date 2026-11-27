"""Runtime settings. Private data and weights live outside the checkout by default."""
from dataclasses import dataclass, field
from pathlib import Path
import os

ROOT = Path(__file__).resolve().parents[2]
RUNTIME = ROOT.parent / "FaceRecall-local"


@dataclass(frozen=True)
class Settings:
    data_dir: Path = field(default_factory=lambda: Path(os.getenv("FACERECALL_DATA_DIR", str(RUNTIME / "data"))).resolve())
    model_dir: Path = field(default_factory=lambda: Path(os.getenv("FACERECALL_MODEL_DIR", str(RUNTIME / "models"))).resolve())
    threshold: float = field(default_factory=lambda: float(os.getenv("FACERECALL_THRESHOLD", "0.55")))
    margin: float = field(default_factory=lambda: float(os.getenv("FACERECALL_MARGIN", "0.08")))
    device: str = field(default_factory=lambda: os.getenv("FACERECALL_DEVICE", "cpu"))
    access_token: str = field(default_factory=lambda: os.getenv("FACERECALL_ACCESS_TOKEN", ""))
    allowed_hosts: list[str] = field(default_factory=lambda: os.getenv("FACERECALL_ALLOWED_HOSTS", "localhost,127.0.0.1,[::1],testserver").split(","))
    max_image_bytes: int = 10 * 1024 * 1024
    max_request_bytes: int = 32 * 1024 * 1024
    max_pixels: int = 20_000_000
    min_face_size: int = 40
    max_import_rows: int = 200

    def __post_init__(self):
        if not -1 <= self.threshold <= 1 or not 0 <= self.margin <= 2:
            raise ValueError("Recognition threshold/margin out of range")
        if self.access_token and len(self.access_token) < 24:
            raise ValueError("FACERECALL_ACCESS_TOKEN must contain at least 24 characters")
        if self.device != "cpu" and not self.device.startswith("cuda"):
            raise ValueError("FACERECALL_DEVICE must be cpu or cuda[:index]")


class DomainError(Exception):
    def __init__(self, code: str, message: str, status: int = 422):
        super().__init__(message)
        self.code, self.message, self.status = code, message, status

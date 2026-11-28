"""Read-only YuNet/BiSeNet comparison. Saves private previews outside Git."""
import argparse
import base64
import hashlib
import json
from pathlib import Path
import platform
import sys

import cv2
import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))
from relay.config import Settings, DomainError
from relay.engine import FaceEngine
from relay.segmentation import SegmentationExperiment


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--images", type=Path, nargs="+", required=True)
    parser.add_argument("--output", type=Path, default=ROOT.parent / "FaceRecall-local/experiments/segmentation")
    args = parser.parse_args()
    cv2.setNumThreads(4)
    np.random.seed(42)
    import torch
    import onnxruntime as ort
    torch.manual_seed(42)
    settings = Settings()
    engine = FaceEngine(settings)
    engine.load()
    if not engine.ready:
        raise RuntimeError(engine.reason)
    lab = SegmentationExperiment(settings, engine)
    args.output.mkdir(parents=True, exist_ok=True)
    items = []
    for index, path in enumerate(args.images):
        with path.open("rb") as stream:
            data = stream.read(settings.max_image_bytes + 1)
        try:
            result = lab.compare(data)
            for branch in ("detection", "segmentation"):
                uri = result[branch].pop("image")
                name = f"{index:03d}-{branch}.jpg"
                (args.output / name).write_bytes(base64.b64decode(uri.split(",", 1)[1]))
                result[branch]["preview"] = name
        except DomainError as exc:
            result = {"error": exc.code, "message": exc.message}
        result.update({"index": index, "input_sha256": hashlib.sha256(data).hexdigest()})
        items.append(result)
    report = {"seed": 42, "threads": 4, "python": platform.python_version(),
              "opencv": cv2.__version__, "onnxruntime": ort.__version__, "torch": torch.__version__,
              "recognition_model_id": engine.model_id,
              "scope": "single warm localization pass per input; same-image alignment diagnostic, not recognition accuracy",
              "items": items}
    output = args.output / "results.json"
    output.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Compared {len(items)} images: {output}")


if __name__ == "__main__":
    main()

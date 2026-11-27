"""Download official model assets, verify checksums, and install atomically."""
import argparse
import hashlib
import json
from pathlib import Path
import urllib.request

ROOT = Path(__file__).resolve().parents[1]
DEFAULT = ROOT.parent / "FaceRecall-local" / "models"
ASSETS = [
    {
        "file": "edgeface_xs_gamma_06.pt",
        "url": "https://huggingface.co/Idiap/EdgeFace-XS-GAMMA/resolve/main/edgeface_xs_gamma_06.pt",
        "algorithm": "sha256",
        "checksum": "5ae7504cd9aee0a5d52c2115fd2eb66b0985dd1730f40134b5854e0cb658ce16",
        "upstream_md5": "ebf343ca6930bd4d7cfea256cf14d703",
        "license": "CC-BY-NC-SA-4.0 (Idiap model card)",
    },
    {
        "file": "face_detection_yunet_2023mar.onnx",
        "url": "https://media.githubusercontent.com/media/opencv/opencv_zoo/main/models/face_detection_yunet/face_detection_yunet_2023mar.onnx",
        "algorithm": "sha256",
        "checksum": "8f2383e4dd3cfbb4553ea8718107fc0423210dc964f9f4280604804ed2552fa4",
        "license": "MIT (OpenCV Zoo YuNet)",
    },
]


def download(destination: Path):
    destination.mkdir(parents=True, exist_ok=True)
    records = []
    for asset in ASSETS:
        target = destination / asset["file"]
        valid = target.exists() and hashlib.new(asset["algorithm"], target.read_bytes()).hexdigest() == asset["checksum"]
        if not valid:
            temporary = target.with_suffix(target.suffix + ".part")
            try:
                request = urllib.request.Request(asset["url"], headers={"User-Agent": "FaceRecall/0.1"})
                with urllib.request.urlopen(request, timeout=60) as response, temporary.open("wb") as output:
                    total = 0
                    while chunk := response.read(1024 * 1024):
                        total += len(chunk)
                        if total > 50 * 1024 * 1024:
                            raise ValueError("Unexpected asset size")
                        output.write(chunk)
                digest = hashlib.new(asset["algorithm"], temporary.read_bytes()).hexdigest()
                if digest != asset["checksum"]:
                    raise ValueError(f"Checksum mismatch: {asset['file']}")
                temporary.replace(target)
            finally:
                temporary.unlink(missing_ok=True)
        record = {**asset, "sha256": hashlib.sha256(target.read_bytes()).hexdigest(), "bytes": target.stat().st_size}
        records.append(record)
        print(f"Verified {target.name}: {record['bytes']} bytes; sha256={record['sha256']}", flush=True)
    (destination / "manifest.json").write_text(json.dumps(records, indent=2), encoding="utf-8")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=DEFAULT)
    download(parser.parse_args().output.resolve())

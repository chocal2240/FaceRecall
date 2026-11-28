"""Download optional BiSeNet weights outside the repository and verify SHA256."""
import argparse
import hashlib
from pathlib import Path
import sys
import urllib.request

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from relay.config import Settings
from relay.segmentation import PARSING_FILE, PARSING_SHA

URL = "https://github.com/clibdev/face-parsing.PyTorch/releases/download/1.0.0/face-parsing-bisenet.onnx"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model-dir", type=Path, default=Settings().model_dir)
    args = parser.parse_args()
    args.model_dir.mkdir(parents=True, exist_ok=True)
    path = args.model_dir / PARSING_FILE
    if path.exists() and hashlib.sha256(path.read_bytes()).hexdigest() == PARSING_SHA:
        print("BiSeNet already verified.")
        return
    part = path.with_suffix(".part")
    try:
        with urllib.request.urlopen(URL, timeout=120) as response, part.open("wb") as out:
            while chunk := response.read(1024 * 1024):
                out.write(chunk)
        if hashlib.sha256(part.read_bytes()).hexdigest() != PARSING_SHA:
            raise ValueError("BiSeNet checksum mismatch")
        part.replace(path)
    finally:
        part.unlink(missing_ok=True)
    print(f"BiSeNet verified: {path}")


if __name__ == "__main__":
    main()

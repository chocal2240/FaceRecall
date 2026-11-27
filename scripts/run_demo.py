"""Start the local demo. LAN mode requires an explicit access token and host."""
import argparse
import logging
import os
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--host", default="127.0.0.1", help="Bind address; use your LAN IPv4 address for phone demo")
    parser.add_argument("--port", type=int, default=8000)
    parser.add_argument("--data-dir", type=Path)
    parser.add_argument("--model-dir", type=Path)
    args = parser.parse_args()
    if args.host not in {"127.0.0.1", "localhost", "::1"}:
        if len(os.getenv("FACERECALL_ACCESS_TOKEN", "")) < 24:
            parser.error("LAN mode requires FACERECALL_ACCESS_TOKEN of at least 24 characters.")
        if args.host == "0.0.0.0" and not os.getenv("FACERECALL_ALLOWED_HOSTS"):
            parser.error("For 0.0.0.0, set FACERECALL_ALLOWED_HOSTS to your actual host/IP.")
        if not os.getenv("FACERECALL_ALLOWED_HOSTS"):
            os.environ["FACERECALL_ALLOWED_HOSTS"] = f"localhost,127.0.0.1,{args.host}"
    if args.data_dir:
        os.environ["FACERECALL_DATA_DIR"] = str(args.data_dir.resolve())
    if args.model_dir:
        os.environ["FACERECALL_MODEL_DIR"] = str(args.model_dir.resolve())
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    import uvicorn
    print(f"FaceRecall: http://{args.host}:{args.port}", flush=True)
    uvicorn.run("relay.main:app", host=args.host, port=args.port, proxy_headers=False, access_log=False)


if __name__ == "__main__":
    main()

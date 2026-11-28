import argparse
import base64
import gzip
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

import cv2
import numpy as np


ROOT = Path(__file__).resolve().parents[1]
WEB = ROOT / "src/relay/web"
sys.path.insert(0, str(ROOT / "src"))
from relay.cli import MODEL_ASSETS
from relay.recognition import DETECTOR, RECOGNIZER

ORT_FILES = ("ort.wasm.min.mjs", "ort-wasm-simd-threaded.mjs", "ort-wasm-simd-threaded.wasm")
LICENSES = ("YuNet-LICENSE.txt", "SFace-LICENSE.txt", "ONNX-Runtime-LICENSE.txt")
SCAN_FILES = ("scan.css", "scan.mjs", "offline-assets.mjs", "offline-engine.mjs", "offline-worker.mjs", "offline-gallery.mjs")
PHOTO_MODULES = ("file-photo.mjs", "offline-assets.mjs", "offline-engine.mjs", "offline-gallery.mjs",
                 "live-camera.mjs", "demo6-offline.mjs")
CAMERA_PANEL = """
    <section class="card live-camera" aria-label="相机扫描">
      <div class="scan-actions">
        <button type="button" id="scan-start">相机扫描</button>
        <button type="button" id="scan-stop" hidden>停止</button>
        <label hidden>镜头 <select id="scan-lens"></select></label>
      </div>
      <p id="scan-status" role="status"></p>
      <div id="scan-view" class="scan-view" hidden>
        <video id="scan-video" muted playsinline></video>
        <div id="scan-box" class="scan-box" hidden><span id="scan-label"></span></div>
      </div>
    </section>
"""


def write(path: Path, text: str) -> None:
    path.write_text(text, encoding="utf-8", newline="\n")


def icon(path: Path, size: int) -> None:
    image = np.full((size, size, 3), (46, 75, 29), dtype=np.uint8)
    scale = size / 128
    line = max(2, size // 33)
    label = "FR"
    (width, height), _ = cv2.getTextSize(label, cv2.FONT_HERSHEY_SIMPLEX, scale, line)
    cv2.putText(image, label, ((size - width) // 2, (size + height) // 2),
                cv2.FONT_HERSHEY_SIMPLEX, scale, (228, 245, 238), line, cv2.LINE_AA)
    path.write_bytes(cv2.imencode(".png", image)[1].tobytes())


def page(mode: str) -> str:
    return (WEB / "scan/index.html").read_text(encoding="utf-8").replace(
        '<body>', f'<body data-offline-mode="{mode}">'
    ).replace('<title>相机扫描 · FaceRecall</title>', '<title>离线识别 · FaceRecall</title>')


def build_site(site: Path, args, bundle: str) -> None:
    scan = site / "assets/scan"
    scan.mkdir(parents=True)
    assets = site / "scan/asset"
    assets.mkdir(parents=True)
    scan_files = ("offline-assets.mjs", "offline-worker.mjs") if args.demo6 else SCAN_FILES
    for name in scan_files:
        shutil.copyfile(WEB / "scan" / name, scan / name)
    shutil.copyfile(WEB / "style.css", site / "assets/style.css")
    for name in ORT_FILES[1:] if args.demo6 else ORT_FILES:
        shutil.copyfile(args.ort / name, assets / name)
    shutil.copyfile(args.models / DETECTOR, assets / DETECTOR)
    with (args.models / RECOGNIZER).open("rb") as model:
        for part in (1, 2):
            (assets / f"{RECOGNIZER}.part{part}").write_bytes(model.read(20 * 1024 * 1024))
        if model.read(1):
            raise ValueError("SFace model is larger than the declared two parts.")

    if args.demo6:
        html = photo_page("demo6", True)
        shutil.copyfile(WEB / "scan/scan.css", scan / "camera.css")
        write(site / "assets/demo6-camera-v2.js", bundle)
    else:
        html = page("standalone").replace('"/assets/', '"./assets/')
    html = html.replace("</head>", '  <link rel="manifest" href="./manifest.webmanifest">\n</head>')
    write(site / "index.html", html)
    if args.demo6:
        write(site / "camera.html", html)
        write(site / "camera-v2.html", html)
    worker_module = "./assets/scan/offline-worker.mjs?camera=3" if args.demo6 else "./assets/scan/offline-worker.mjs"
    call = "cacheOfflinePage(true, true);" if args.demo6 else "cacheOfflinePage(true);"
    worker = f'import {{ cacheOfflinePage }} from "{worker_module}";\n\n{call}\n'
    write(site / "sw.js", worker)
    if args.demo6:
        write(site / "sw-camera.js", worker)
        write(site / "sw-camera-v2.js", worker)
    icons = site / "icons"
    icons.mkdir()
    for size in (192, 512):
        icon(icons / f"icon-{size}.png", size)
    manifest = {
        "name": "FaceRecall 离线识别", "short_name": "FaceRecall", "id": "./", "start_url": "./", "scope": "./",
        "display": "standalone", "lang": "zh-CN", "background_color": "#f4f6f0", "theme_color": "#1d4b2e",
        "icons": [{"src": f"./icons/icon-{size}.png", "sizes": f"{size}x{size}", "type": "image/png"} for size in (192, 512)],
    }
    write(site / "manifest.webmanifest", json.dumps(manifest, ensure_ascii=False, indent=2) + "\n")
    licenses = site / "licenses"
    licenses.mkdir()
    for name in LICENSES:
        shutil.copyfile(args.licenses / name, licenses / name)
    if args.demo6:
        shutil.copyfile(args.esbuild.resolve().parents[2] / "fflate/LICENSE", licenses / "fflate-LICENSE.txt")


def bundle_photo(staging: Path, args) -> str:
    scan = staging / "assets/scan"
    scan.mkdir(parents=True)
    assets = staging / "scan/asset"
    assets.mkdir(parents=True)
    shutil.copyfile(WEB / "app.js", scan.parent / "app.js")
    shutil.copyfile(args.ort / ORT_FILES[0], assets / ORT_FILES[0])
    for name in PHOTO_MODULES:
        shutil.copyfile(WEB / "scan" / name, scan / name)
    node_modules = args.esbuild.resolve().parents[2]
    return subprocess.run(
        ["node", str(args.esbuild.resolve()), str(scan / "file-photo.mjs"), "--bundle", "--minify",
         "--format=iife", "--target=es2020", "--log-level=error"],
        check=True, capture_output=True, encoding="utf-8", env={**os.environ, "NODE_PATH": str(node_modules)},
    ).stdout


def photo_page(mode: str, demo6: bool) -> str:
    hosted = mode == "demo6"
    html = (WEB / "index.html").read_text(encoding="utf-8")
    html = html.replace("<body>", f'<body data-offline-mode="{mode}">')
    gallery = """
      <p id="local-gallery-status" role="status">若本提示一直未消失，请先把文件保存到手机，再用支持 JavaScript 的浏览器打开。</p>
      <details><summary>导入其他人员库</summary><input id="local-gallery-import" type="file" aria-label="导入已有人员库" accept=".json,application/json"></details>""".rstrip()
    if demo6:
        gallery = gallery.replace("导入其他人员库", "导入人员库")
    if hosted:
        gallery += """
      <div class="scan-actions"><button type="button" id="prepare-offline">准备离线资源</button></div>
      <p id="offline-status" role="status"></p>"""
        html = html.replace('href="/assets/style.css"', 'href="./assets/style.css"')
        html = html.replace('<script defer src="/assets/app.js"></script>',
                            '<link rel="stylesheet" href="./assets/scan/camera.css">\n  <script defer src="./assets/demo6-camera-v2.js"></script>')
    else:
        css = (WEB / "style.css").read_text(encoding="utf-8")
        if demo6:
            css += (WEB / "scan/scan.css").read_text(encoding="utf-8")
        html = html.replace('<link rel="stylesheet" href="/assets/style.css">', f"<style>\n{css}</style>")
        html = html.replace('  <script defer src="/assets/app.js"></script>\n', "")
    html = html.replace('      <p><a href="/scan/online">相机扫描</a> · <a href="/scan/offline">离线识别</a></p>', gallery)
    if demo6:
        html = html.replace("熟人识别 · FaceRecall", "熟人识别 · FaceRecall Demo6")
        html = html.replace("</header>\n", "</header>\n" + CAMERA_PANEL)
        html = html.replace('        <button type="button" id="retry"', '        <button type="button" id="deep-scan" hidden>补检小脸</button>\n        <button type="button" id="retry"')
    return html


def build_portable(output: Path, args, bundle: str) -> list[Path]:
    html = photo_page("file", args.demo6)
    files = [(name, args.models / name) for name in (DETECTOR, RECOGNIZER)]
    files += [(name, args.ort / name) for name in ORT_FILES[1:]]
    embedded = [(name, base64.b64encode(gzip.compress(file.read_bytes(), compresslevel=5, mtime=0)).decode("ascii"))
                for name, file in files]
    license_paths = [args.licenses / name for name in LICENSES] + [args.esbuild.resolve().parents[2] / "fflate/LICENSE"]
    licenses = [f"<!-- {path.name}\n{path.read_text(encoding='utf-8-sig').replace('-->', '-- >')}\n-->\n"
                for path in license_paths]
    demo = "Demo6" if args.demo6 else "Demo5"
    variants = [(f"FaceRecall-{demo}-offline.html", None)]
    if args.gallery:
        gallery = json.loads(args.gallery.read_text(encoding="utf-8-sig"))
        variants.append((f"FaceRecall-{demo}-WeChat.html", gallery))
    before, after = html.rsplit("</body>", 1)
    script = bundle.replace("</script", "<\\/script")
    destinations = []
    for name, gallery in variants:
        destination = output / name
        with destination.open("w", encoding="utf-8", newline="\n") as file:
            file.write(before)
            if gallery:
                seed = json.dumps(gallery, ensure_ascii=False, separators=(",", ":")).replace("<", "\\u003c")
                file.write(f'<script type="application/json" id="embedded-gallery">{seed}</script>\n')
            for asset, data in embedded:
                file.write(f'<script type="application/octet-stream" id="binary-{asset}">{data}</script>\n')
            file.writelines(licenses)
            file.write(f"<script>\n{script}\n</script>\n</body>{after}")
        destinations.append(destination)
    return destinations


def main() -> None:
    parser = argparse.ArgumentParser(description="Package FaceRecall as a static site and an offline HTML file")
    parser.add_argument("--demo6", action="store_true", help="Build Demo6 with live camera and fast photo mode")
    parser.add_argument("--output", type=Path, default=ROOT / "dist")
    parser.add_argument("--models", type=Path, default=ROOT / "dist/demo3-runtime/models")
    parser.add_argument("--ort", type=Path, default=ROOT / "dist/demo5/node_modules/onnxruntime-web/dist")
    parser.add_argument("--esbuild", type=Path, default=ROOT / "dist/demo5/node_modules/esbuild/bin/esbuild")
    parser.add_argument("--licenses", type=Path, default=ROOT / "dist/demo3-build/downloads")
    parser.add_argument("--gallery", type=Path, help="Include this private library in a separate WeChat file")
    args = parser.parse_args()
    for name, (_, expected) in MODEL_ASSETS.items():
        with (args.models / name).open("rb") as model:
            if hashlib.file_digest(model, "sha256").hexdigest() != expected:
                raise ValueError(f"Checksum mismatch for {name}")
    args.output.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=args.output) as directory:
        temporary = Path(directory)
        site = temporary / "site"
        bundle = bundle_photo(temporary / "source", args)
        build_site(site, args, bundle)
        archive_name = "FaceRecall-Demo6-web.zip" if args.demo6 else "FaceRecall-Demo5-web.zip"
        archive_path = temporary / archive_name
        with zipfile.ZipFile(archive_path, "w", zipfile.ZIP_DEFLATED, compresslevel=3) as archive:
            for item in sorted(site.rglob("*")):
                if item.is_file():
                    archive.write(item, item.relative_to(site).as_posix())
        portable_paths = build_portable(temporary, args, bundle)
        for artifact in (archive_path, *portable_paths):
            artifact.replace(args.output / artifact.name)
            print(f"Ready: {artifact.name}")


if __name__ == "__main__":
    main()

export const OFFLINE_CACHE = "facerecall-offline-v4";
export const SITE_ROOT = import.meta.url ? new URL("../../", import.meta.url) : new URL("./", location.href);
export const ASSET_PATH = new URL("scan/asset/", SITE_ROOT).href;
export const DETECTOR = "face_detection_yunet_2023mar.onnx";
export const RECOGNIZER = "face_recognition_sface_2021dec.onnx";
export const MODEL_VERSION = "yunet-2023mar_sface-2021dec";
export const RECOGNIZER_PARTS = [RECOGNIZER + ".part1", RECOGNIZER + ".part2"];
export const DEMO6_CACHE = `facerecall-demo6-v1:${SITE_ROOT.href}`;
export const DEMO6_ENTRY = "camera-v2.html";

export function demo6Paths() {
  return [
    DEMO6_ENTRY, "manifest.webmanifest", "icons/icon-192.png", "icons/icon-512.png",
    "assets/style.css", "assets/scan/camera.css", "assets/demo6-camera-v2.js",
    ...[DETECTOR, ...RECOGNIZER_PARTS, "ort-wasm-simd-threaded.mjs", "ort-wasm-simd-threaded.wasm"]
      .map(name => `scan/asset/${name}`),
  ].map(path => new URL(path, SITE_ROOT).href);
}

export function offlinePaths(standalone) {
  return [
    standalone ? "./" : "scan/offline",
    "assets/style.css",
    ...["scan.css", "scan.mjs", "offline-assets.mjs", "offline-engine.mjs", "offline-gallery.mjs"].map(name => `assets/scan/${name}`),
    ...[DETECTOR, ...(standalone ? RECOGNIZER_PARTS : [RECOGNIZER]), "ort.wasm.min.mjs",
      "ort-wasm-simd-threaded.mjs", "ort-wasm-simd-threaded.wasm"].map(name => `scan/asset/${name}`),
    ...(standalone ? ["manifest.webmanifest", "icons/icon-192.png", "icons/icon-512.png"] : []),
  ].map(path => new URL(path, SITE_ROOT).href);
}

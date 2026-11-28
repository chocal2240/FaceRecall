import * as ort from "../../scan/asset/ort.wasm.min.mjs";
import { ASSET_PATH, DEMO6_CACHE, DETECTOR, OFFLINE_CACHE, RECOGNIZER, RECOGNIZER_PARTS } from "./offline-assets.mjs";

ort.env.wasm.numThreads = 1;
ort.env.wasm.wasmPaths = ASSET_PATH;
ort.env.logLevel = "error";

const DETECTION_SIZE = 640;
const ALIGN_SIZE = 112;
const alignPoints = [[38.2946, 51.6963], [73.5318, 51.5014], [56.0252, 71.7366], [41.5493, 92.3655], [70.7299, 92.2041]];
const options = { executionProviders: ["wasm"], logSeverityLevel: 3 };
let models;
let readEmbedded;

export function useEmbeddedModels(reader) {
  readEmbedded = reader;
}

async function loadModels() {
  const mode = document.body.dataset.offlineMode;
  const embedded = mode === "file";
  const demo6 = mode === "demo6";
  const cache = embedded ? null : demo6
    ? await window.caches?.open(DEMO6_CACHE).catch(() => null)
    : await caches.open(OFFLINE_CACHE);
  const read = async name => {
    if (embedded) return readEmbedded(name);
    if (demo6) {
      const path = ASSET_PATH + name;
      const bytes = await cache?.match(path).then(response => response?.arrayBuffer()).catch(() => null);
      if (bytes) return new Uint8Array(bytes);
      try {
        const response = await fetch(path, { cache: "reload" });
        if (!response.ok) throw new Error(`HTTP ${response.status}`);
        return new Uint8Array(await response.arrayBuffer());
      } catch (error) {
        throw new Error(`无法读取模型资源 ${name}，请确认当前网页的服务仍在运行，再重试。`, { cause: error });
      }
    }
    const response = await cache.match(ASSET_PATH + name);
    if (!response) throw new Error("请先准备离线资源。");
    return new Uint8Array(await response.arrayBuffer());
  };
  let loader;
  if (embedded) {
    const name = "ort-wasm-simd-threaded.mjs";
    // The WASM loader resolves a default filename even when its binary is supplied.
    const source = new TextDecoder().decode(await read(name))
      .replaceAll("import.meta.url", JSON.stringify(new URL(name, location.href).href));
    loader = URL.createObjectURL(new Blob([source], { type: "text/javascript" }));
    ort.env.wasm.wasmPaths = { mjs: loader };
  }
  // WASM builds initialize one shared runtime. Load sessions in order.
  let detector;
  try {
    ort.env.wasm.wasmBinary = await read("ort-wasm-simd-threaded.wasm");
    detector = await ort.InferenceSession.create(await read(DETECTOR), options);
    let recognizerBytes;
    if (mode === "standalone" || mode === "demo6") {
      const [first, second] = await Promise.all(RECOGNIZER_PARTS.map(read));
      recognizerBytes = new Uint8Array(first.length + second.length);
      recognizerBytes.set(first);
      recognizerBytes.set(second, first.length);
    } else {
      recognizerBytes = await read(RECOGNIZER);
    }
    const recognizer = await ort.InferenceSession.create(recognizerBytes, options);
    return { detector, recognizer };
  } catch (error) {
    await detector?.release();
    throw error;
  } finally {
    if (loader) URL.revokeObjectURL(loader);
  }
}

function inputTensor(image, rgb) {
  const { data, width, height } = image;
  const plane = width * height;
  const values = new Float32Array(plane * 3);
  for (let pixel = 0; pixel < plane; pixel++) {
    const offset = pixel * 4;
    values[pixel] = data[offset + (rgb ? 0 : 2)];
    values[plane + pixel] = data[offset + 1];
    values[plane * 2 + pixel] = data[offset + (rgb ? 2 : 0)];
  }
  return new ort.Tensor("float32", values, [1, 3, height, width]);
}

function canvas2d(width, height, options) {
  const canvas = document.createElement("canvas");
  canvas.width = width;
  canvas.height = height;
  return canvas.getContext("2d", options);
}

async function infer(session, image, rgb) {
  const tensor = inputTensor(image, rgb);
  try {
    return await session.run({ [session.inputNames[0]]: tensor });
  } finally {
    tensor.dispose();
  }
}

function overlap(first, second) {
  const [x, y, w, h] = first;
  const [u, v, a, b] = second;
  const intersection = Math.max(0, Math.min(x + w, u + a) - Math.max(x, u)) *
    Math.max(0, Math.min(y + h, v + b) - Math.max(y, v));
  return intersection / (w * h + a * b - intersection);
}

function decodeDetections(outputs, width, height, scale) {
  const candidates = [];
  for (const stride of [8, 16, 32]) {
    const cols = DETECTION_SIZE / stride;
    const cls = outputs[`cls_${stride}`].data;
    const obj = outputs[`obj_${stride}`].data;
    const boxes = outputs[`bbox_${stride}`].data;
    const points = outputs[`kps_${stride}`].data;
    for (let index = 0; index < cls.length; index++) {
      const score = Math.sqrt(Math.min(1, Math.max(0, cls[index])) * Math.min(1, Math.max(0, obj[index])));
      if (!(score >= 0.6)) continue;

      const col = index % cols;
      const row = Math.floor(index / cols);
      const step = stride / scale;
      const cx = (col + boxes[index * 4]) * step;
      const cy = (row + boxes[index * 4 + 1]) * step;
      const w = Math.exp(boxes[index * 4 + 2]) * step;
      const h = Math.exp(boxes[index * 4 + 3]) * step;
      if (cx < 0 || cx >= width || cy < 0 || cy >= height) continue;
      const left = Math.max(0, cx - w / 2);
      const top = Math.max(0, cy - h / 2);
      const box = [left, top, Math.min(width, cx + w / 2) - left, Math.min(height, cy + h / 2) - top];
      if (Math.min(box[2], box[3]) < 24) continue;
      const landmarks = alignPoints.map((_, point) => [
        (col + points[index * 10 + point * 2]) * step,
        (row + points[index * 10 + point * 2 + 1]) * step,
      ]);
      candidates.push({ box, landmarks, score });
    }
  }
  return candidates;
}

function suppressDuplicates(candidates) {
  const kept = [];
  candidates.sort((first, second) => second.score - first.score);
  for (const face of candidates) {
    if (!kept.some(other => overlap(face.box, other.box) > 0.3)) kept.push(face);
  }
  return kept;
}

function align(source, landmarks) {
  // Least-squares similarity transform from the five YuNet points to the SFace template.
  const mean = points => points.reduce(([x, y], [u, v]) => [x + u / 5, y + v / 5], [0, 0]);
  const [sx, sy] = mean(landmarks);
  const [dx, dy] = mean(alignPoints);
  let denominator = 0;
  let real = 0;
  let imaginary = 0;
  for (let index = 0; index < landmarks.length; index++) {
    const x = landmarks[index][0] - sx;
    const y = landmarks[index][1] - sy;
    const u = alignPoints[index][0] - dx;
    const v = alignPoints[index][1] - dy;
    denominator += x * x + y * y;
    real += x * u + y * v;
    imaginary += x * v - y * u;
  }
  if (!Number.isFinite(denominator) || denominator < 1) throw new Error("人脸关键点不足，请换一张清晰正脸照。");
  const a = real / denominator;
  const b = imaginary / denominator;
  const crop = canvas2d(ALIGN_SIZE, ALIGN_SIZE, { alpha: false });
  crop.setTransform(a, b, -b, a, dx - a * sx + b * sy, dy - b * sx - a * sy);
  crop.drawImage(source, 0, 0);
  return crop.getImageData(0, 0, ALIGN_SIZE, ALIGN_SIZE);
}

async function detect(detector, input, source, [x, y, width, height]) {
  const scale = DETECTION_SIZE / Math.max(width, height);
  input.clearRect(0, 0, DETECTION_SIZE, DETECTION_SIZE);
  input.drawImage(source, x, y, width, height, 0, 0, width * scale, height * scale);
  const predictions = await infer(detector, input.getImageData(0, 0, DETECTION_SIZE, DETECTION_SIZE), false);
  try {
    return decodeDetections(predictions, width, height, scale).map(({ box, landmarks, score }) => ({
      box: [box[0] + x, box[1] + y, box[2], box[3]],
      landmarks: landmarks.map(([u, v]) => [u + x, v + y]),
      score,
    }));
  } finally {
    for (const tensor of Object.values(predictions)) tensor.dispose();
  }
}

function tileStarts(length) {
  const last = Math.max(0, length - DETECTION_SIZE);
  const starts = [];
  for (let offset = 0; offset < last; offset += 480) starts.push(offset);
  starts.push(last);
  return starts;
}

async function encodeFace(recognizer, source, { box: [x, y, w, h], landmarks }) {
  const { width, height } = source;
  const result = await infer(recognizer, align(source, landmarks), true);
  const output = result[recognizer.outputNames[0]];
  try {
    const vector = output.data;
    const norm = Math.hypot(...vector);
    if (vector.length !== 128 || !Number.isFinite(norm) || norm === 0) throw new Error("无法提取有效特征。");
    return { box: [x / width, y / height, w / width, h / height], feature: Array.from(vector, value => value / norm) };
  } finally {
    output.dispose();
  }
}

async function inspect(image, enroll, multiple, signal) {
  const { detector, recognizer } = await models;
  const { width, height } = image;
  let source = image;
  if (image instanceof ImageData) {
    const context = canvas2d(width, height);
    context.putImageData(image, 0, 0);
    source = context.canvas;
  }
  const input = canvas2d(DETECTION_SIZE, DETECTION_SIZE, { alpha: false });
  const candidates = await detect(detector, input, source, [0, 0, width, height]);
  const canTile = Math.max(width, height) > DETECTION_SIZE;
  const scanTiles = canTile && (multiple === true || (multiple === "fast" && !candidates.length));
  if (scanTiles) {
    for (const y of tileStarts(height)) {
      for (const x of tileStarts(width)) {
        if (signal?.aborted) throw signal.reason;
        const tile = [x, y, Math.min(width, DETECTION_SIZE), Math.min(height, DETECTION_SIZE)];
        candidates.push(...await detect(detector, input, source, tile));
      }
    }
  }
  const faces = suppressDuplicates(candidates);
  if (multiple) {
    const features = [];
    faces.sort((a, b) => a.box[1] - b.box[1] || a.box[0] - b.box[0]);
    for (const face of faces) {
      if (signal?.aborted) throw signal.reason;
      features.push(await encodeFace(recognizer, source, face));
    }
    return multiple === "fast" ? { faces: features, canRescan: canTile && !scanTiles } : features;
  }
  if (enroll && faces.length !== 1) throw new Error("录入需要一张清晰的单人照片。");
  if (!faces.length) return null;
  const centerDistance = ({ box: [x, y, w, h] }) => Math.hypot((x + w / 2) / width - 0.5, (y + h / 2) / height - 0.5);
  const face = faces.sort((a, b) => centerDistance(a) - centerDistance(b))[0];
  if (signal?.aborted) throw signal.reason;
  return encodeFace(recognizer, source, face);
}

let work = Promise.resolve();
export function runLocalInference(image, enroll, multiple = false, signal) {
  const operation = work.then(async () => {
    if (signal?.aborted) throw signal.reason;
    models ??= loadModels().catch(error => { models = undefined; throw error; });
    return image ? inspect(image, enroll, multiple, signal) : models;
  });
  work = operation.catch(() => {});
  return operation;
}

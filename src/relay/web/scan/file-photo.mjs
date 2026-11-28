import { gunzipSync } from "fflate";
import { runLocalInference, useEmbeddedModels } from "./offline-engine.mjs";
import { matchLocalFace, parseGallery } from "./offline-gallery.mjs";
import { enableLiveCamera } from "./live-camera.mjs";
import { enableOfflinePreparation } from "./demo6-offline.mjs";

const mode = document.body.dataset.offlineMode;
const hosted = mode === "demo6";
const live = document.querySelector("#scan-start");
const prepare = hosted ? enableOfflinePreparation() : async () => {};
const storageKey = hosted ? "facerecall-local-sface-2021dec-v1" : "facerecall-file-gallery-v1";
const status = document.querySelector("#local-gallery-status");
const seed = document.querySelector("#embedded-gallery");
const picker = document.querySelector("#local-gallery-import");
const builtIn = seed ? parseGallery(seed.textContent) : [];
let library = builtIn;
let currentPhoto;

try {
  const saved = JSON.parse(localStorage.getItem(storageKey) || "null");
  if (Array.isArray(saved)) {
    const ids = new Set(saved.map(person => person.id));
    library = [...builtIn.filter(person => !ids.has(person.id)), ...saved];
  }
} catch {
  // Some mobile viewers scope or disable storage for local files.
}

function reportGallery() {
  status.textContent = library.length ? `人员库 ${library.length} 人。` : "请导入人员库，或从照片录入熟人。";
}

function saveLibrary(next) {
  library = next;
  reportGallery();
  try {
    localStorage.setItem(storageKey, JSON.stringify(next));
  } catch {
    return "部分浏览器仅能保留本次操作，重新打开时将使用随文件提供的资料。";
  }
  return "";
}

if (!hosted) useEmbeddedModels(name => {
  const encoded = document.getElementById(`binary-${name}`).textContent.trim();
  if (Uint8Array.fromBase64) return gunzipSync(Uint8Array.fromBase64(encoded));
  const padding = encoded.endsWith("==") ? 2 : Number(encoded.endsWith("="));
  const bytes = new Uint8Array(encoded.length / 4 * 3 - padding);
  for (let start = 0; start < encoded.length; start += 65536) {
    const chunk = atob(encoded.slice(start, start + 65536));
    const offset = start / 4 * 3;
    for (let index = 0; index < chunk.length; index++) bytes[offset + index] = chunk.charCodeAt(index);
  }
  return gunzipSync(bytes);
});

picker.addEventListener("change", async () => {
  const file = picker.files[0];
  picker.value = "";
  if (!file) return;
  try {
    if (file.size > 4 * 1024 * 1024) throw new Error("人员库文件超过 4 MB。");
    const people = parseGallery(await file.text());
    const ids = new Set(people.map(person => person.id));
    const notice = saveLibrary([...library.filter(person => !ids.has(person.id)), ...people]);
    if (notice) status.textContent += ` ${notice}`;
  } catch (error) {
    status.textContent = error instanceof SyntaxError ? "无法读取人员库 JSON。" : error.message;
  }
});

async function analyzePhoto(file, detailed, signal) {
  await prepare();
  if (signal.aborted) return;
  const canvas = document.createElement("canvas");
  const image = new Image();
  const url = URL.createObjectURL(file);
  try {
    await new Promise((resolve, reject) => {
      image.onload = resolve;
      image.onerror = () => reject(new Error("照片无法读取，请试试 JPG 或 PNG。"));
      image.src = url;
    });
    const scale = Math.min(1, 1920 / Math.max(image.naturalWidth, image.naturalHeight));
    canvas.width = Math.max(1, Math.round(image.naturalWidth * scale));
    canvas.height = Math.max(1, Math.round(image.naturalHeight * scale));
    const context = canvas.getContext("2d");
    context.drawImage(image, 0, 0, canvas.width, canvas.height);
    if (signal.aborted) return;
    const fast = live && !detailed;
    const result = await runLocalInference(canvas, false, fast ? "fast" : true, signal);
    if (signal.aborted) return;
    const detected = fast ? result.faces : result;
    currentPhoto = { file, detected };
    return {
      preview: canvas.toDataURL("image/jpeg", 0.88),
      canRescan: fast && result.canRescan,
      faces: detected.map(({ box, feature }, index) => ({
        box, ...matchLocalFace(feature, library), id: String(index), enrollable: true,
      })),
    };
  } finally {
    URL.revokeObjectURL(url);
  }
}

function enrollFaces(file, labels) {
  if (currentPhoto?.file !== file) throw new Error("请重新选图，确认要保存的人脸。");
  const next = [...library];
  let added = 0;
  for (const { id, name, position } of labels) {
    const face = currentPhoto.detected[Number(id)];
    if (!face) throw new Error("选中的人脸不在当前照片中。");
    const matches = next.filter(person => person.name === name);
    if (matches.length > 1) throw new Error("人员库有同名记录，请使用可区分的姓名。");
    const person = matches[0] || { name, position: "", samples: [] };
    const duplicate = person.samples.some(sample => sample.every((value, index) => value === face.feature[index]));
    const samples = duplicate ? person.samples : [...person.samples, face.feature].slice(-5);
    const updated = { ...person, position: position || person.position, samples };
    if (matches.length) next[next.indexOf(person)] = updated;
    else next.push(updated);
    if (!duplicate) added++;
  }
  const notice = saveLibrary(next);
  return { added, already_present: labels.length - added, notice };
}

window.faceRecallLocalPhoto = (path, payload, signal) => {
  const file = payload.get("file");
  return path === "/api/analyze" ? analyzePhoto(file, payload.has("detailed"), signal) : enrollFaces(file, JSON.parse(payload.get("labels")));
};
if (live) {
  enableLiveCamera(prepare, () => library);
  document.querySelector("#photo").addEventListener("change", () => {
    const stop = document.querySelector("#scan-stop");
    if (!stop.hidden) stop.click();
  });
}
reportGallery();
import("../app.js");

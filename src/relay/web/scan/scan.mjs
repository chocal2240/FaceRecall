import { ASSET_PATH, OFFLINE_CACHE, SITE_ROOT, offlinePaths } from "./offline-assets.mjs";
import { matchLocalFace, parseGallery } from "./offline-gallery.mjs";

const element = id => document.getElementById(id);
const offlineMode = document.body.dataset.offlineMode;
const standalone = offlineMode === "standalone";
const offline = standalone || location.pathname === "/scan/offline";
const video = element("scan-video");
const still = element("scan-still");
const view = element("scan-view");
const outline = element("scan-box");
const label = element("scan-label");
const status = element("scan-status");
const start = element("scan-start");
const stop = element("scan-stop");
const photo = element("scan-photo");
const placeholder = element("scan-placeholder");
const statusDot = element("scan-status-dot");
const currentBox = element("scan-current");
const currentName = element("scan-current-name");
const currentTitle = element("scan-current-title");
const resultTag = element("scan-result-tag");
const historyList = element("scan-history");
const clearHistoryBtn = element("scan-clear-history");
const fileCanvas = document.createElement("canvas");
const storageKey = "facerecall-local-sface-2021dec-v1";
const interval = 550;
let stream;
let run;
let library = [];
let recentHits = [];

function recordHistory(face) {
  if (!historyList || !face?.name) return;
  const key = `${face.name}|${face.position || ""}`;
  const now = new Date();
  const timeText = now.toTimeString().slice(0, 8);
  recentHits = [{ key, name: face.name, position: face.position || "", time: timeText }, ...recentHits.filter(item => item.key !== key)].slice(0, 6);
  renderHistory();
}

function renderHistory() {
  if (!historyList) return;
  historyList.replaceChildren();
  if (!recentHits.length) {
    const empty = document.createElement("li");
    empty.className = "history-empty";
    empty.textContent = "暂无识别记录";
    historyList.append(empty);
    if (clearHistoryBtn) clearHistoryBtn.hidden = true;
    return;
  }
  if (clearHistoryBtn) clearHistoryBtn.hidden = false;
  for (const item of recentHits) {
    const li = document.createElement("li");
    li.className = "history-item";
    const info = document.createElement("div");
    const nameEl = document.createElement("strong");
    nameEl.textContent = item.name;
    info.append(nameEl);
    if (item.position) {
      const posEl = document.createElement("small");
      posEl.textContent = item.position;
      info.append(posEl);
    }
    const timeEl = document.createElement("span");
    timeEl.className = "history-time";
    timeEl.textContent = item.time;
    li.append(info, timeEl);
    historyList.append(li);
  }
}

clearHistoryBtn?.addEventListener("click", () => {
  recentHits = [];
  renderHistory();
});

function updateSideResult(face) {
  if (!currentBox || !currentName || !currentTitle) return;
  if (!face) {
    currentBox.className = "current-result idle";
    currentName.textContent = "等待识别";
    currentTitle.textContent = "请将人物移至画面中央";
    if (resultTag) { resultTag.textContent = "待命"; resultTag.className = "mini-tag"; }
    return;
  }
  if (face.name) {
    currentBox.className = "current-result matched";
    currentName.textContent = face.name;
    currentTitle.textContent = face.position || "已匹配人员库";
    if (resultTag) { resultTag.textContent = "已识别"; resultTag.className = "mini-tag matched"; }
    recordHistory(face);
    return;
  }
  currentBox.className = "current-result";
  currentName.textContent = describe(face);
  currentTitle.textContent = face.status === "checking" ? "正在连续确认身份…" : "未在人员库中匹配到熟人";
  if (resultTag) {
    resultTag.textContent = face.status === "checking" ? "确认中" : "未匹配";
    resultTag.className = "mini-tag warn";
  }
}

function drawSource(canvas, source, width, height, limit) {
  const scale = Math.min(1, limit / Math.max(width, height));
  canvas.width = Math.max(1, Math.round(width * scale));
  canvas.height = Math.max(1, Math.round(height * scale));
  canvas.getContext("2d").drawImage(source, 0, 0, canvas.width, canvas.height);
}

function describe(face) {
  if (face?.name) return [face.position, face.name].filter(Boolean).join(" ");
  return ({ checking: "正在确认", too_small: "请靠近一点", empty_gallery: "请先录入人物" })[face?.status] || "未识别";
}

function render(face) {
  outline.hidden = !face;
  updateSideResult(face);
  if (!face) return;
  const [x, y, w, h] = face.box;
  const left = Math.max(0, x - w * 0.16);
  const top = Math.max(0, y - h * 0.28);
  const right = Math.min(1, x + w * 1.16);
  const bottom = Math.min(1, y + h * 1.16);
  Object.assign(outline.style, {
    left: `${left * 100}%`, top: `${top * 100}%`, width: `${(right - left) * 100}%`, height: `${(bottom - top) * 100}%`,
  });
  label.textContent = describe(face);
  label.hidden = false;
  const width = view.clientWidth;
  const height = view.clientHeight;
  label.style.maxWidth = `${Math.max(0, width - 12)}px`;
  const lx = Math.max(4, Math.min(left * width, width - label.offsetWidth - 4));
  const above = top * height - label.offsetHeight - 4;
  const below = bottom * height + 4;
  const ly = above > 2 ? above : below;
  label.hidden = ly + label.offsetHeight > height - 2;
  label.style.left = `${lx - left * width - 2}px`;
  label.style.top = `${ly - top * height - 2}px`;
}

function closest(faces) {
  const distance = ({ box: [x, y, w, h] }) => Math.hypot(x + w / 2 - 0.5, y + h / 2 - 0.5);
  return faces.reduce((best, face) => !best || distance(face) < distance(best) ? face : best, null);
}

async function onlineFace(canvas, signal) {
  const blob = await new Promise(resolve => canvas.toBlob(resolve, "image/jpeg", 0.8));
  if (!blob) throw new Error("无法编码当前画面。");
  if (signal.aborted) throw new DOMException("已停止识别。", "AbortError");
  const body = new FormData();
  body.append("file", blob, "frame.jpg");
  const request = new AbortController();
  const abort = () => request.abort();
  const timeout = setTimeout(abort, 5000);
  signal.addEventListener("abort", abort, { once: true });
  try {
    const response = await fetch("/api/scan", { method: "POST", body, signal: request.signal });
    if (!response.ok) throw new Error(`识别服务暂不可用（${response.status}）。`);
    return closest((await response.json()).faces);
  } finally {
    clearTimeout(timeout);
    signal.removeEventListener("abort", abort);
  }
}

async function localInference(canvas, enroll = false) {
  if (!window.caches) throw new Error("离线识别需要 localhost 或手机 HTTPS。");
  const cache = await caches.open(OFFLINE_CACHE);
  if (!await cache.match(ASSET_PATH + "ort.wasm.min.mjs")) throw new Error("请先准备离线资源。");
  const image = canvas?.getContext("2d").getImageData(0, 0, canvas.width, canvas.height);
  const { runLocalInference } = await import("./offline-engine.mjs");
  return runLocalInference(image, enroll);
}

async function localFace(canvas) {
  const face = await localInference(canvas);
  if (!face) return null;
  const { box, feature } = face;
  return { box, ...matchLocalFace(feature, library) };
}

const findFace = offline ? localFace : onlineFace;

function fromGalleryFile(file) {
  if (file.size > 4 * 1024 * 1024) throw new Error("人员库文件超过 4 MB。");
  return file.text().then(parseGallery);
}

function finishRun(current = run) {
  if (run !== current) return;
  run?.abort();
  run = undefined;
  stream?.getTracks().forEach(track => track.stop());
  stream = undefined;
  video.srcObject = null;
  video.hidden = true;
  still.hidden = true;
  view.hidden = true;
  if (placeholder) placeholder.hidden = false;
  if (statusDot) statusDot.classList.remove("active");
  render(null);
  start.disabled = false;
  stop.disabled = true;
  photo.disabled = false;
}

function near(first, second) {
  const [x, y, w, h] = first.box;
  const [u, v, a, b] = second.box;
  return Math.abs(x + w / 2 - u - a / 2) < Math.max(w, a) * 0.6 &&
    Math.abs(y + h / 2 - v - b / 2) < Math.max(h, b) * 0.6;
}

async function scanCamera(current) {
  let previous;
  while (!current.signal.aborted) {
    const began = performance.now();
    if (video.readyState >= 2) {
      drawSource(fileCanvas, video, video.videoWidth, video.videoHeight, offline ? 640 : 1280);
      const timer = setTimeout(() => { if (run === current) render(null); }, 1500);
      try {
        const face = await findFace(fileCanvas, current.signal);
        if (current.signal.aborted) return;
        const currentFace = face?.name && !(previous?.name === face.name && near(face, previous))
          ? { ...face, name: null, status: "checking" } : face;
        render(currentFace);
        status.textContent = `${currentFace ? describe(currentFace) : "请把人脸移到画面中央"} · ${Math.round(performance.now() - began)} ms`;
        previous = face;
      } catch (error) {
        if (current.signal.aborted) return;
        if (offline) throw error;
        previous = null;
        render(null);
        status.textContent = "连接识别服务失败，正在重试…";
        await new Promise(resolve => setTimeout(resolve, 1000));
      } finally {
        clearTimeout(timer);
      }
    }
    await new Promise(resolve => setTimeout(resolve, Math.max(50, interval - (performance.now() - began))));
  }
}

start.addEventListener("click", async () => {
  if (!navigator.mediaDevices?.getUserMedia) {
    status.textContent = "当前地址无法调用相机。电脑请用 localhost，手机请用浏览器认可的 HTTPS。";
    return;
  }
  finishRun();
  const current = run = new AbortController();
  start.disabled = true;
  stop.disabled = false;
  photo.disabled = true;
  status.textContent = offline ? "正在加载本机模型…" : "正在打开相机…";
  try {
    if (offline) await localInference();
    if (current.signal.aborted) return;
    const camera = await navigator.mediaDevices.getUserMedia({ video: { facingMode: "environment", width: { ideal: 1280 } }, audio: false });
    if (current.signal.aborted) {
      camera.getTracks().forEach(track => track.stop());
      return;
    }
    stream = camera;
    video.srcObject = stream;
    if (placeholder) placeholder.hidden = true;
    if (statusDot) statusDot.classList.add("active");
    view.hidden = video.hidden = false;
    await video.play();
    await scanCamera(current);
  } catch (error) {
    if (current.signal.aborted) return;
    finishRun(current);
    status.textContent = error.name === "NotAllowedError" ? "请允许浏览器使用相机。" : error.message;
  }
});

stop.addEventListener("click", () => {
  finishRun();
  status.textContent = "已停止识别。";
});
document.addEventListener("visibilitychange", () => { if (document.hidden && run) stop.click(); });
window.addEventListener("pagehide", () => finishRun());

async function openImage(canvas, file, limit) {
  const image = await createImageBitmap(file);
  try {
    drawSource(canvas, image, image.width, image.height, limit);
  } finally {
    image.close();
  }
}

photo.addEventListener("change", async () => {
  const file = photo.files[0];
  if (!file) return;
  finishRun();
  const current = run = new AbortController();
  photo.value = "";
  status.textContent = "正在识别照片…";
  try {
    await openImage(still, file, offline ? 640 : 1280);
    if (current.signal.aborted) return;
    if (placeholder) placeholder.hidden = true;
    view.hidden = still.hidden = false;
    const face = await findFace(still, current.signal);
    if (current.signal.aborted) return;
    render(face);
    status.textContent = face ? describe(face) : "照片里没有找到可用的人脸。";
    run = undefined;
  } catch (error) {
    if (current.signal.aborted) return;
    finishRun(current);
    status.textContent = error.message;
  }
});

if (offline) {
  const offlineStatus = element("offline-status");
  const prepare = element("prepare-offline");
  const form = element("local-enroll");
  const showCount = () => { element("library-size").textContent = `本机库 ${library.length} 人`; };
  element("scan-title").textContent = "本机离线识别";
  if (standalone) {
    element("other-mode").parentElement.hidden = true;
  } else {
    element("other-mode").textContent = "联网相机扫描";
    element("other-mode").href = "/scan/online";
  }
  element("offline-tools").hidden = false;
  try {
    library = JSON.parse(localStorage.getItem(storageKey) || "[]");
  } catch {
    offlineStatus.textContent = "读取本机库失败，请检查浏览器存储设置。";
  }
  showCount();

  function persistLibrary(next) {
    localStorage.setItem(storageKey, JSON.stringify(next));
    library = next;
    showCount();
  }

  element("import-gallery").addEventListener("change", async event => {
    const picker = event.target;
    const file = picker.files[0];
    if (!file) return;
    picker.value = "";
    try {
      const imported = await fromGalleryFile(file);
      const byId = new Map(imported.map(person => [person.id, person]));
      persistLibrary([...library.filter(person => !byId.has(person.id)), ...imported]);
      offlineStatus.textContent = `已导入 ${imported.length} 人到本机库。`;
    } catch (error) {
      offlineStatus.textContent = error instanceof SyntaxError ? "无法读取人员库 JSON。" : error.message;
    }
  });

  const readyText = "离线资源已就绪。可断网后重新打开本页。";
  const paths = offlinePaths(standalone);
  if (window.caches && navigator.serviceWorker?.controller) {
    caches.open(OFFLINE_CACHE).then(cache => Promise.all(paths.map(path => cache.match(path))))
      .then(resources => { if (resources.every(Boolean)) offlineStatus.textContent = readyText; }).catch(() => {});
  }
  prepare.addEventListener("click", async () => {
    if (!navigator.serviceWorker || !window.caches) {
      offlineStatus.textContent = "请通过电脑 localhost 或手机 HTTPS 打开本页，再准备离线资源。";
      return;
    }
    prepare.disabled = true;
    offlineStatus.textContent = "正在下载离线资源并加载模型…";
    try {
      const worker = new URL(standalone ? "sw.js" : "scan/sw.js", SITE_ROOT);
      await navigator.serviceWorker.register(worker, { type: "module" });
      const cache = await caches.open(OFFLINE_CACHE);
      for (const path of paths) {
        if (await cache.match(path)) continue;
        const response = await fetch(path, { cache: "reload" });
        if (!response.ok) throw new Error(`无法下载 ${new URL(path).pathname}（${response.status}）。`);
        await cache.put(path, response);
      }
      await navigator.serviceWorker.ready;
      if (!navigator.serviceWorker.controller) {
        await new Promise(resolve => navigator.serviceWorker.addEventListener("controllerchange", resolve, { once: true }));
      }
      await localInference();
      offlineStatus.textContent = readyText;
    } catch (error) {
      offlineStatus.textContent = `准备失败，连网后可重试。${error.message}`;
    } finally {
      prepare.disabled = false;
    }
  });

  form.addEventListener("submit", async event => {
    event.preventDefault();
    const name = element("local-name").value.trim();
    const position = element("local-position").value.trim();
    const file = element("local-photo").files[0];
    if (!name || !file) return;
    const submit = form.querySelector("button");
    submit.disabled = true;
    offlineStatus.textContent = "正在提取本机特征…";
    try {
      const canvas = document.createElement("canvas");
      await openImage(canvas, file, 960);
      const { feature } = await localInference(canvas, true);
      const people = library.filter(person => person.name === name);
      if (people.length > 1) throw new Error("本机库里有人同名，请用可区分的姓名录入。");
      const existing = people[0];
      const samples = [...(existing?.samples || []), feature].slice(-5);
      const updated = { ...existing, name, position: position || existing?.position || "", samples };
      const next = [...library.filter(person => person !== existing), updated];
      persistLibrary(next);
      form.reset();
      offlineStatus.textContent = "已保存到本机库。";
    } catch (error) {
      offlineStatus.textContent = error.message;
    } finally {
      submit.disabled = false;
    }
  });
}

import { runLocalInference } from "./offline-engine.mjs";
import { matchLocalFace } from "./offline-gallery.mjs";

async function openVideo(deviceId) {
  const media = navigator.mediaDevices;
  const video = { resizeMode: "none" };
  if (deviceId) return media.getUserMedia({ video: { ...video, deviceId: { exact: deviceId } }, audio: false });
  try {
    return await media.getUserMedia({ video: { ...video, facingMode: { exact: "environment" } }, audio: false });
  } catch (error) {
    if (error.name !== "OverconstrainedError" && error.name !== "NotFoundError") throw error;
    return media.getUserMedia({ video: { ...video, facingMode: "environment" }, audio: false });
  }
}

async function resetZoom(track) {
  const zoom = track.getCapabilities?.().zoom;
  const current = track.getSettings?.().zoom;
  if (!zoom || !Number.isFinite(current)) return;
  const target = Math.max(zoom.min, Math.min(1, zoom.max));
  if (current <= target) return;
  const constraints = track.getConstraints();
  await track.applyConstraints({
    ...constraints, advanced: [...(constraints.advanced || []), { zoom: target }],
  }).catch(() => {});
}

export function enableLiveCamera(prepare, getLibrary) {
  const start = document.querySelector("#scan-start");
  const stop = document.querySelector("#scan-stop");
  const video = document.querySelector("#scan-video");
  const view = document.querySelector("#scan-view");
  const outline = document.querySelector("#scan-box");
  const label = document.querySelector("#scan-label");
  const status = document.querySelector("#scan-status");
  const lens = document.querySelector("#scan-lens");
  const canvas = document.createElement("canvas");
  const context = canvas.getContext("2d", { alpha: false });
  const sharedFileMessage = location.protocol === "content:"
    ? "浏览器没有为这个分享文件开放相机。请打开 Demo6 的 HTTPS 网页扫描，或从相册选照片。"
    : "";
  let active;

  function finish(message) {
    active?.abort();
    active = undefined;
    video.srcObject?.getTracks().forEach(track => track.stop());
    video.srcObject = null;
    view.hidden = outline.hidden = stop.hidden = true;
    start.disabled = false;
    status.textContent = message;
  }

  async function showLenses(track, signal) {
    const current = track.getSettings?.().deviceId;
    const devices = await navigator.mediaDevices.enumerateDevices?.().catch(() => []);
    if (signal.aborted || !current || !devices) return;
    const cameras = devices.filter(device => device.kind === "videoinput" && device.deviceId);
    const rear = cameras.filter(device => /后置|背面|rear|back|environment/i.test(device.label));
    const choices = rear.length > 1 && rear.some(device => device.deviceId === current) ? rear : cameras;
    if (!choices.some(device => device.deviceId === current)) return;
    lens.replaceChildren(...choices.map((device, index) => new Option(device.label || `镜头 ${index + 1}`, device.deviceId)));
    lens.value = current;
    lens.parentElement.hidden = choices.length < 2;
  }

  function showFace(box, text) {
    const [x, y, w, h] = box;
    const left = Math.max(0, x - w * 0.16);
    const top = Math.max(0, y - h * 0.28);
    const right = Math.min(1, x + w * 1.16);
    const bottom = Math.min(1, y + h * 1.16);
    Object.assign(outline.style, {
      left: `${left * 100}%`, top: `${top * 100}%`, width: `${(right - left) * 100}%`, height: `${(bottom - top) * 100}%`,
    });
    outline.hidden = label.hidden = false;
    label.textContent = text;
    const width = view.clientWidth;
    const height = view.clientHeight;
    label.style.maxWidth = `${width - 8}px`;
    const labelX = Math.max(4, Math.min(left * width, width - label.offsetWidth - 4));
    const above = top * height - label.offsetHeight - 4;
    const labelY = above >= 4 ? above : bottom * height + 4;
    label.hidden = labelY + label.offsetHeight > height - 4;
    label.style.left = `${labelX - left * width - 2}px`;
    label.style.top = `${labelY - top * height - 2}px`;
  }

  async function scan(signal) {
    let previous;
    let lastFrame = -1;
    while (!signal.aborted) {
      const began = performance.now();
      if (video.readyState >= 2 && video.currentTime !== lastFrame) {
        lastFrame = video.currentTime;
        const scale = Math.min(1, 640 / Math.max(video.videoWidth, video.videoHeight));
        const width = Math.max(1, Math.round(video.videoWidth * scale));
        const height = Math.max(1, Math.round(video.videoHeight * scale));
        if (canvas.width !== width || canvas.height !== height) {
          canvas.width = width;
          canvas.height = height;
          previous = null;
        }
        context.drawImage(video, 0, 0, canvas.width, canvas.height);
        const face = await runLocalInference(canvas, false, false, signal);
        if (signal.aborted) return;
        const match = face && matchLocalFace(face.feature, getLibrary());
        const [x, y, w, h] = face?.box || [0, 0, 0, 0];
        const center = [x + w / 2, y + h / 2];
        const confirmed = match?.name && previous?.name === match.name && previous.position === match.position &&
          Math.abs(previous.center[0] - center[0]) < w * 0.6 && Math.abs(previous.center[1] - center[1]) < h * 0.6;
        const text = confirmed ? [match.name, match.position].filter(Boolean).join(" - ") :
          match?.name ? "正在确认" : match?.status === "empty_gallery" ? "请先导入人员库" : "未识别";
        if (face) showFace(face.box, text);
        else outline.hidden = true;
        status.textContent = face ? text : "请把人脸移到画面中央。";
        previous = match?.name ? { ...match, center } : null;
      }
      await new Promise(resolve => setTimeout(resolve, Math.max(30, 350 - (performance.now() - began))));
    }
  }

  async function startCamera(deviceId) {
    if (!navigator.mediaDevices?.getUserMedia) {
      status.textContent = sharedFileMessage || "这个打开方式无法启动摄像头。请用浏览器打开 Demo6 的 HTTPS 链接。";
      return;
    }
    const { signal } = active = new AbortController();
    start.disabled = true;
    stop.hidden = false;
    status.textContent = "正在打开相机…";
    try {
      const stream = await openVideo(deviceId);
      if (signal.aborted) {
        stream.getTracks().forEach(track => track.stop());
        return;
      }
      const track = stream.getVideoTracks()[0];
      track.addEventListener("ended", () => { if (!signal.aborted) finish("相机已关闭。"); }, { once: true });
      video.srcObject = stream;
      view.hidden = false;
      await video.play();
      if (signal.aborted) return;
      await resetZoom(track);
      if (signal.aborted) return;
      void showLenses(track, signal);
      status.textContent = "正在加载本机识别模型…";
      await prepare();
      if (!signal.aborted) await scan(signal);
    } catch (error) {
      if (signal.aborted) return;
      const denied = sharedFileMessage || (document.body.dataset.offlineMode === "file"
        ? "请允许浏览器访问相机，或用浏览器打开 Demo6 的 HTTPS 链接。"
        : "请在浏览器的站点设置中允许相机权限后重试。");
      finish(error.name === "NotAllowedError" || error.name === "SecurityError" ? denied : error.message);
    }
  }
  start.addEventListener("click", () => startCamera(lens.value));
  lens.addEventListener("change", () => {
    if (!active) return;
    finish("");
    void startCamera(lens.value);
  });
  stop.addEventListener("click", () => finish("已停止扫描。"));
  document.addEventListener("visibilitychange", () => { if (document.hidden && active) finish("已停止扫描。"); });
  window.addEventListener("pagehide", () => { if (active) finish("已停止扫描。"); });
}

const form = document.querySelector("#photo-form");
const photo = document.querySelector("#photo");
const preview = document.querySelector("#preview");
const stage = document.querySelector("#stage");
const photoArea = document.querySelector("#photo-area");
const boxes = document.querySelector("#face-boxes");
const outlines = document.querySelector("#face-outlines");
const badgeLayer = document.querySelector("#face-badges");
const badgeRail = document.querySelector("#photo-label-rail");
const faceList = document.querySelector("#face-list");
const hint = document.querySelector("#enroll-hint");
const pickerLabel = document.querySelector("#picker-label");
const retry = document.querySelector("#retry");
const deepScan = document.querySelector("#deep-scan");
const submit = document.querySelector("#submit");
const result = document.querySelector("#result");
const localPhoto = window.faceRecallLocalPhoto;
const modeButtons = [...document.querySelectorAll("[data-mode]")];
const statuses = {
  too_small: ["人脸太小", "请换一张更近的照片"],
  poor_landmarks: ["未识别", "面部特征不清晰"],
  low_similarity: ["未识别", "相似度不足"],
  close_matches: ["未识别", "候选人太接近"],
  empty_gallery: ["未识别", "认人库为空"],
};
let mode = "recognize";
let faces = [];
let request;
let refreshMatches = false;
let detailed = false;
const labels = new Map();
let placedFaces = [];

function expand([x, y, w, h], side, top, bottom) {
  const left = Math.max(0, x - w * side);
  const upper = Math.max(0, y - h * top);
  return [left, upper, Math.min(1, x + w * (1 + side)) - left, Math.min(1, y + h * (1 + bottom)) - upper];
}

function svgElement(name, attributes) {
  const node = document.createElementNS("http://www.w3.org/2000/svg", name);
  for (const [key, value] of Object.entries(attributes)) node.setAttribute(key, value);
  return node;
}

function rectangle([x, y, w, h], attributes = {}) {
  return svgElement("rect", { x: x * 1000, y: y * 1000, width: w * 1000, height: h * 1000, ...attributes });
}

function intersects([x, y, w, h], [a, b, s, t]) {
  return x < a + s && x + w > a && y < b + t && y + h > b;
}

function findBadgeSlot([x, y, w, h], bw, bh, width, height, occupied) {
  const maxX = width - bw;
  const maxY = height - bh;
  if (maxX < 0 || maxY < 0) return null;
  const fits = ([a, b]) => a >= 0 && b >= 0 && a <= maxX && b <= maxY
    && !occupied.some((rect) => intersects([a - 2, b - 2, bw + 4, bh + 4], rect));
  const left = Math.max(0, Math.min(x, maxX));
  const top = Math.max(0, Math.min(y, maxY));
  const beside = [
    [left, y + h + 4], [left, y - bh - 4], [x + w + 4, top], [x - bw - 4, top],
  ].find(fits);
  if (beside) return beside;

  // A tight group may have space away from the frame. Keep the label close
  // to its own face and let the leader line show which one it belongs to.
  let best = null;
  let distance = Infinity;
  const step = Math.max(8, Math.floor(bh / 2));
  for (let i = 0; i <= Math.ceil(maxY / step); i++) {
    for (let j = 0; j <= Math.ceil(maxX / step); j++) {
      const a = Math.min(j * step, maxX);
      const b = Math.min(i * step, maxY);
      const gap = (a + bw / 2 - x - w / 2) ** 2 + (b + bh / 2 - y - h / 2) ** 2;
      if (gap < distance && fits([a, b])) {
        best = [a, b];
        distance = gap;
      }
    }
  }
  return best;
}

function pointLeader(leader, endpointX, endpointY) {
  leader.setAttribute("x2", endpointX * 1000);
  leader.setAttribute("y2", endpointY * 1000);
}

function layoutBadges() {
  const { width, height, left } = photoArea.getBoundingClientRect();
  if (!width || !height) return;
  const inPixels = ([x, y, w, h]) => [x * width, y * height, w * width, h * height];
  const taken = faces.map(({ box }) => inPixels(expand(box, .025, .025, .025)));
  const overflow = [];
  badgeLayer.style.setProperty("--photo-width", `${width}px`);
  for (const { frame, badge, leader } of placedFaces) {
    if (badge.parentElement !== badgeLayer) badgeLayer.append(badge);
    delete badge.dataset.compact;
    let { width: bw, height: bh } = badge.getBoundingClientRect();
    const near = inPixels(frame);
    let fit = findBadgeSlot(near, bw, bh, width, height, taken);
    if (!fit) {
      badge.dataset.compact = "true";
      ({ width: bw, height: bh } = badge.getBoundingClientRect());
      fit = findBadgeSlot(near, bw, bh, width, height, taken);
    }
    if (fit) {
      badge.style.left = `${fit[0]}px`;
      badge.style.top = `${fit[1]}px`;
      taken.push([...fit, bw, bh]);
      pointLeader(leader, (fit[0] + bw / 2) / width, (fit[1] + bh / 2) / height);
    } else {
      delete badge.dataset.compact;
      badgeRail.append(badge);
      overflow.push({ badge, leader });
    }
  }
  badgeRail.hidden = overflow.length === 0;
  for (const { badge, leader } of overflow) {
    const bounds = badge.getBoundingClientRect();
    pointLeader(leader, (bounds.left - left + bounds.width / 2) / width, 1);
  }
}

function personLabel(name, position) {
  return position ? `${name} - ${position}` : name;
}

function show(message, kind = "") {
  result.textContent = message;
  result.dataset.kind = kind;
  result.hidden = !message;
}

function renderFaces() {
  const enrolling = mode === "enroll";
  const hasEnrollables = faces.some((face) => face.enrollable);
  hint.hidden = !enrolling || !hasEnrollables;
  submit.hidden = !enrolling || !hasEnrollables;
  faceList.hidden = !enrolling || faces.length === 0;
  boxes.replaceChildren();
  badgeLayer.replaceChildren();
  badgeRail.replaceChildren();
  badgeRail.hidden = true;
  faceList.replaceChildren();
  placedFaces = [];
  const mask = svgElement("mask", { id: "keep-faces-clear", maskUnits: "userSpaceOnUse", "mask-type": "luminance" });
  mask.append(rectangle([0, 0, 1, 1], { fill: "white" }));
  for (const face of faces) mask.append(rectangle(expand(face.box, .025, .025, .025), { fill: "black" }));
  const leaders = svgElement("g", { mask: "url(#keep-faces-clear)" });
  const strokes = svgElement("g", { mask: "url(#keep-faces-clear)" });
  outlines.replaceChildren(mask, leaders, strokes);
  for (const [index, face] of faces.entries()) {
    const number = index + 1;
    const [label, reason] = face.name ? [personLabel(face.name, face.position), ""] : statuses[face.status];
    const frame = expand(face.box, .18, .38, .18);
    const [x, y, width, height] = frame;
    const actionable = enrolling && face.enrollable;
    const box = document.createElement("button");
    box.type = "button";
    box.className = "face-box";
    box.setAttribute("aria-label", actionable ? `标注人脸 ${number}` : `人脸 ${number} · ${label}${reason ? `，${reason}` : ""}`);
    const outline = rectangle(frame, { class: "face-outline", "data-kind": face.name ? "matched" : "unknown" });
    strokes.append(outline);
    const leader = svgElement("line", {
      class: "face-leader", "data-kind": outline.dataset.kind,
      x1: (x + width / 2) * 1000, y1: (y + height / 2) * 1000,
      x2: (x + width / 2) * 1000, y2: (y + height / 2) * 1000,
    });
    leaders.append(leader);
    Object.assign(box.style, {
      left: `${x * 100}%`, top: `${y * 100}%`,
      width: `${width * 100}%`, height: `${height * 100}%`,
    });
    const badge = document.createElement("button");
    badge.type = "button";
    badge.className = "face-badge";
    const entered = labels.get(face.id) || { name: "", position: "" };
    const setBadge = () => {
      const fullName = personLabel(entered.name.trim(), entered.position.trim());
      badge.textContent = `#${number}${enrolling ? (entered.name.trim() ? ` ${fullName}` : "") : ` ${label}`}`;
    };
    setBadge();
    badgeLayer.append(badge);
    placedFaces.push({ frame, badge, leader });
    boxes.append(box);
    const setActive = (active) => {
      for (const element of [outline, badge, leader]) {
        if (active) element.dataset.active = "true";
        else delete element.dataset.active;
      }
    };
    for (const control of [box, badge]) {
      control.addEventListener("focus", () => setActive(true));
      control.addEventListener("blur", () => setActive(false));
    }
    badge.addEventListener("click", () => box.click());
    if (!enrolling) {
      box.addEventListener("click", () => {
        box.focus({ preventScroll: true });
        if (reason) show(`人脸 ${number} · ${reason}`);
      });
      continue;
    }

    const item = document.createElement("li");
    item.className = "face-row";
    item.tabIndex = -1;
    item.addEventListener("focusin", () => setActive(true));
    item.addEventListener("focusout", () => setActive(false));
    const description = document.createElement("span");
    description.textContent = `人脸 ${number}`;
    item.append(description);
    if (actionable) {
      const addField = (key, fieldName, placeholder) => {
        const input = document.createElement("input");
        input.type = "text";
        input.maxLength = 80;
        input.autocomplete = "off";
        input.placeholder = placeholder;
        input.setAttribute("aria-label", `人脸 ${number} 的${fieldName}`);
        input.value = entered[key];
        input.addEventListener("input", () => {
          entered[key] = input.value;
          labels.set(face.id, entered);
          setBadge();
          layoutBadges();
        });
        item.append(input);
        return input;
      };
      const nameInput = addField("name", "姓名", face.name ? `已识别为 ${face.name}` : "填写姓名");
      addField("position", "职位", face.position ? `现有职位：${face.position}` : "职位（可选）");
      box.addEventListener("click", () => nameInput.focus());
    } else {
      if (reason) {
        const detail = document.createElement("small");
        detail.textContent = reason;
        item.append(detail);
      }
      box.addEventListener("click", () => item.focus());
    }
    faceList.append(item);
  }
  layoutBadges();
}

async function send(path, payload, signal) {
  if (localPhoto) return localPhoto(path, payload, signal);
  const response = await fetch(path, { method: "POST", body: payload, signal });
  const data = await response.json();
  if (!response.ok) {
    throw new Error(typeof data.detail === "string" ? data.detail : "请求失败，请重试。");
  }
  return data;
}

async function analyze() {
  if (request) request.abort();
  refreshMatches = false;
  stage.hidden = true;
  preview.removeAttribute("src");
  retry.hidden = true;
  if (deepScan) deepScan.hidden = true;
  faces = [];
  labels.clear();
  renderFaces();
  const file = photo.files[0];
  pickerLabel.textContent = file ? "更换照片" : "从相册选照片";
  if (!file) {
    show("");
    return;
  }
  const upload = new AbortController();
  request = upload;
  const payload = new FormData();
  payload.set("file", file);
  if (detailed) payload.set("detailed", "1");
  show(detailed ? "正在分区补检人脸…" : "正在检测人脸…");
  try {
    const data = await send("/api/analyze", payload, upload.signal);
    if (upload.signal.aborted) return;
    preview.src = data.preview;
    stage.hidden = false;
    faces = data.faces;
    renderFaces();
    if (deepScan) deepScan.hidden = !data.canRescan;
    show(faces.length ? `检测到 ${faces.length} 张人脸` : "没有检测到人脸，请换一张照片。");
  } catch (error) {
    if (upload.signal.aborted) return;
    retry.hidden = false;
    show(!localPhoto && error instanceof TypeError ? "暂时无法连接识别服务，请重试。" : error.message, "error");
  }
}

for (const button of modeButtons) {
  button.addEventListener("click", () => {
    mode = button.dataset.mode;
    for (const other of modeButtons) {
      other.setAttribute("aria-pressed", String(other === button));
    }
    if (mode === "recognize" && refreshMatches) analyze();
    else renderFaces();
  });
}

photo.addEventListener("change", () => { detailed = false; analyze(); });
retry.addEventListener("click", analyze);
deepScan?.addEventListener("click", () => { detailed = true; analyze(); });
preview.addEventListener("load", layoutBadges);
window.addEventListener("resize", layoutBadges);

form.addEventListener("submit", async (event) => {
  event.preventDefault();
  const selected = faces.flatMap((face) => {
    const entry = labels.get(face.id);
    const name = entry?.name.trim();
    return face.enrollable && name ? [{ id: face.id, name, position: entry.position.trim() }] : [];
  });
  if (mode !== "enroll" || !selected.length) {
    show("请至少填写一个姓名。", "error");
    return;
  }
  const payload = new FormData();
  payload.set("file", photo.files[0]);
  payload.set("labels", JSON.stringify(selected));
  const controls = [submit, photo, ...modeButtons, ...stage.querySelectorAll("button"), ...faceList.querySelectorAll("input")];
  if (deepScan) controls.push(deepScan);
  for (const control of controls) control.disabled = true;
  show("正在录入…");
  try {
    const data = await send("/api/enroll-faces", payload);
    refreshMatches = true;
    show(`信息已保存。新增 ${data.added} 张，${data.already_present} 张已有样本未重复入库。${data.notice || ""}`);
  } catch (error) {
    show(!localPhoto && error instanceof TypeError ? "暂时无法连接识别服务，请重试。" : error.message, "error");
  } finally {
    for (const control of controls) control.disabled = false;
  }
});

const form = document.querySelector("#photo-form");
const photo = document.querySelector("#photo");
const preview = document.querySelector("#preview");
const pickerLabel = document.querySelector("#picker-label");
const nameField = document.querySelector("#name-field");
const personName = document.querySelector("#person-name");
const submit = document.querySelector("#submit");
const result = document.querySelector("#result");
const modeButtons = [...document.querySelectorAll("[data-mode]")];
let mode = "recognize";
let previewUrl;

function show(message, kind = "") {
  result.textContent = message;
  result.dataset.kind = kind;
  result.hidden = !message;
}

for (const button of modeButtons) {
  button.addEventListener("click", () => {
    mode = button.dataset.mode;
    for (const other of modeButtons) {
      other.setAttribute("aria-pressed", String(other === button));
    }
    const enrolling = mode === "enroll";
    nameField.hidden = !enrolling;
    personName.disabled = !enrolling;
    personName.required = enrolling;
    submit.textContent = enrolling ? "保存到认人库" : "开始识别";
    show("");
  });
}

photo.addEventListener("change", () => {
  if (previewUrl) URL.revokeObjectURL(previewUrl);
  const selected = photo.files[0];
  previewUrl = selected ? URL.createObjectURL(selected) : undefined;
  if (previewUrl) preview.src = previewUrl;
  else preview.removeAttribute("src");
  preview.hidden = !selected;
  pickerLabel.textContent = selected ? "更换照片" : "从相册选照片";
  show("");
});
preview.addEventListener("error", () => { preview.hidden = true; });

form.addEventListener("submit", async (event) => {
  event.preventDefault();
  const payload = new FormData(form);
  submit.disabled = true;
  photo.disabled = true;
  for (const button of modeButtons) button.disabled = true;
  show(mode === "enroll" ? "正在录入…" : "正在识别…");
  try {
    const response = await fetch(`/api/${mode}`, { method: "POST", body: payload });
    const data = await response.json();
    if (!response.ok) {
      show(typeof data.detail === "string" ? data.detail : "请检查姓名和照片后重试。", "error");
      return;
    }
    if (data.status === "matched") show(data.name, "matched");
    else if (data.status === "unknown") show("未识别");
    else if (data.status === "added") show("已保存到认人库。");
    else show("这张照片已录入。");
  } catch {
    show("暂时无法连接识别服务，请重试。", "error");
  } finally {
    submit.disabled = false;
    photo.disabled = false;
    for (const button of modeButtons) button.disabled = false;
  }
});

'use strict';
const $ = (selector) => document.querySelector(selector);
const $$ = (selector) => [...document.querySelectorAll(selector)];
const state = { people: [], status: null, selected: null, previewURL: null, report: null, thumbnails: [], resultThumbnails: [], peopleView: 'cards', render: 0, busy: false };
const photoLabels = new FaceLabels.View($('#photo-stage'), $('#recognize-preview'), showFace);
let photoResult = null;
const titles = { recognize: '人脸识别', people: '人员库', import: '批量导入', system: '运行状态', experiment: '模型实验' };
let token = sessionStorage.getItem('facerecall-token') || '';
let toastTimer;
function element(tag, text, className) { const node = document.createElement(tag); if (text !== undefined) node.textContent = text; if (className) node.className = className; return node; }
function toast(message) { $('#toast').textContent = message; $('#toast').hidden = false; clearTimeout(toastTimer); toastTimer = setTimeout(() => $('#toast').hidden = true, 4000); }
function alertMessage(message) { $('#global-alert').textContent = message; $('#global-alert').hidden = !message; }
async function api(path, options = {}, binary = false) {
  const headers = new Headers(options.headers || {});
  headers.set('X-FaceRecall-Client', '1');
  if (token) headers.set('Authorization', `Bearer ${token}`);
  const controller = new AbortController();
  const timeout = setTimeout(() => controller.abort(), path === '/api/import' ? 300000 : 60000);
  try {
    const response = await fetch(path, { ...options, headers, signal: controller.signal, cache: 'no-store' });
    if (!response.ok) {
      const data = await response.json().catch(() => ({}));
      if (response.status === 401 || response.status === 403) $('#auth-panel').hidden = false;
      throw new Error(data.error?.message || `请求失败（${response.status}）`);
    }
    return binary ? await response.blob() : await response.json();
  } catch (error) {
    if (error.name === 'AbortError') throw new Error('请求等待超时。录入或导入可能仍在处理，请先刷新人员库确认结果。');
    if (error instanceof TypeError) throw new Error('服务连接中断，请检查网络并重试。');
    throw error;
  } finally { clearTimeout(timeout); }
}
async function buttonTask(button, task, errorTarget = null) {
  const originalContent = [...button.childNodes].map(node => node.cloneNode(true));
  button.disabled = true; button.textContent = '正在处理…';
  if (errorTarget) errorTarget.textContent = '';
  try { await task(); } catch (error) { if (errorTarget) errorTarget.textContent = error.message; else toast(error.message); }
  finally { button.disabled = false; button.replaceChildren(...originalContent); }
}
function page(name) {
  if (!titles[name]) name = 'recognize';
  $$('.page').forEach(node => node.hidden = node.id !== `page-${name}`);
  $$('.nav-item').forEach(node => { const active = node.dataset.page === name; node.classList.toggle('active', active); if (active) node.setAttribute('aria-current', 'page'); else node.removeAttribute('aria-current'); });
  $('#breadcrumb').textContent = titles[name];
  history.replaceState(null, '', `#${name}`);
  if (name === 'recognize') photoLabels.render();
  if (name === 'people') renderPeople();
}
async function refresh() {
  try {
    const [status, people] = await Promise.all([api('/api/status'), api('/api/people')]);
    state.status = status; state.people = people.items;
    $('#auth-panel').hidden = true; alertMessage('');
    $('#people-count').textContent = status.people_count;
    $('#sample-count').textContent = status.active_sample_count;
    $('#engine-state').textContent = status.ready ? '已就绪' : '待加载';
    $('#connection-status').textContent = status.ready ? '识别服务已就绪' : '服务已连接 · 模型待就绪';
    $('#connection-status').classList.toggle('warning', !status.ready);
    if (!status.ready) alertMessage(status.message);
    if (status.sample_count > status.active_sample_count) alertMessage('部分照片使用旧模型特征，请为对应人员重新录入照片。');
    $('#recognize-submit').disabled = !state.selected || !status.ready || state.busy;
    renderSystem(); await renderPeople();
  } catch (error) {
    $('#connection-status').textContent = '连接待确认'; $('#connection-status').classList.add('warning');
    $('#engine-state').textContent = '未连接'; $('#recognize-submit').disabled = true; alertMessage(error.message);
  }
}
function result(kind, title, message, detail = '') {
  const target = $('#result'); target.replaceChildren(); target.className = `result-content ${kind}`;
  state.resultThumbnails.forEach(URL.revokeObjectURL); state.resultThumbnails = [];
  $('#step-photo').classList.toggle('active', !kind);
  $('#step-match').classList.toggle('active', kind === 'loading');
  $('#step-result').classList.toggle('active', !!kind && kind !== 'loading');
  target.setAttribute('aria-busy', String(kind === 'loading'));
  if (kind === 'loading') {
    const loader = element('div', undefined, 'vision-loader'); loader.setAttribute('aria-hidden', 'true');
    for (let i = 0; i < 4; i++) loader.append(element('span'));
    target.append(loader);
  } else {
    const symbol = element('div', kind === 'matched' ? '✓' : kind === 'error' ? '!' : '◎', 'result-symbol');
    symbol.setAttribute('aria-hidden','true'); target.append(symbol);
  }
  target.append(element('h3', title, kind === 'matched' ? 'person-name' : ''));
  if (message) target.append(element('p', message));
  if (detail) target.append(element('p', detail, 'timing'));
}
function resultDetails(data) {
  if (typeof data.score === 'number') {
    const details = element('details', undefined, 'match-details');
    details.append(element('summary', '查看匹配依据'));
    const values = element('dl');
    for (const [label, value] of [['特征相似度', data.score.toFixed(3)], ['当前匹配阈值', data.threshold.toFixed(3)], ['处理耗时', `${Math.round(data.elapsed_ms)} ms`]]) {
      values.append(element('dt', label), element('dd', value));
    }
    const meter = element('meter'); meter.min = -1; meter.max = 1; meter.value = data.score;
    meter.setAttribute('aria-label', `余弦相似度 ${data.score.toFixed(3)}`);
    details.append(values, meter, element('p', '相似度用于比较人脸特征；当前阈值待实际数据校准。', 'help'));
    $('#result').append(details);
  }
  const action = element('button', data.person ? '查看人员资料' : data.status === 'empty_gallery' ? '录入人员' : '更换照片', 'secondary result-action');
  action.type = 'button';
  action.onclick = () => {
    if (data.person) openEdit(data.person.id).catch(error => toast(error.message));
    else if (data.status === 'empty_gallery') openEnroll();
    else $('#recognize-file').click();
  };
  $('#result').append(action);
}
function clearPhotoResults() {
  photoResult = null; photoLabels.set([]);
  $('#face-navigation').replaceChildren(); $('#face-navigation').hidden = true;
  $('#photo-result-summary').textContent = '点击标签查看对应人员的匹配详情';
  $('#photo-result-summary').hidden = true;
}
function showFace(id, fromLabel = false) {
  const face = photoResult?.faces.find(item => item.id === id);
  if (!face) return;
  const index = photoResult.faces.indexOf(face);
  const title = face.person?.name || { unknown: '未检索到匹配项', ambiguous: '匹配结果待核验', quality_issue: '图像质量待改善', empty_gallery: '请先录入人员' }[face.status];
  result(face.status, title, face.person?.notes || face.message);
  $('#result').prepend(element('span', `人物 ${index + 1} · ${face.person ? '已匹配人员库' : '待核验'}`, 'result-status'));
  if ($('#recognize-preview').complete && $('#recognize-preview').naturalWidth) {
    const avatar = element('img', undefined, 'result-avatar'); avatar.alt = `本次照片中的人物 ${index + 1}`;
    avatar.src = FaceLabels.crop($('#recognize-preview'), face.bounds);
    $('#result').insertBefore(avatar, $('#result').querySelector('h3')); $('#result').querySelector('.result-symbol')?.remove();
  }
  resultDetails({ ...face, elapsed_ms: photoResult.elapsed_ms });
  photoLabels.select(id);
  for (const button of $('#face-navigation').children) button.setAttribute('aria-pressed', String(button.dataset.face === id));
  if (fromLabel) {
    const details = $('#result .match-details'); if (details) details.open = true;
    // Keep keyboard and small-screen users at the details they requested.
    $('#result').focus({ preventScroll: true });
    if (matchMedia('(max-width: 800px)').matches) $('#result').scrollIntoView({ behavior: matchMedia('(prefers-reduced-motion: reduce)').matches ? 'instant' : 'smooth', block: 'nearest' });
  }
}
function showPhotoResults(data) {
  photoResult = data; photoLabels.set(data.faces);
  const nav = $('#face-navigation'); nav.replaceChildren(); nav.hidden = data.faces.length < 2;
  for (const [index, face] of data.faces.entries()) {
    const button = element('button', `${index + 1} · ${FaceLabels.caption(face)}`, 'secondary small'); button.type = 'button'; button.dataset.face = face.id;
    button.setAttribute('aria-controls', 'result'); button.onclick = () => showFace(face.id); nav.append(button);
  }
  const matched = data.faces.filter(face => face.status === 'matched').length;
  $('#photo-result-summary').textContent = data.face_count ? `${data.face_count} 位人物 · ${matched} 位已匹配。点击侧边标签查看详情。` : '照片中未检测到清晰人脸，请选择更清晰的照片。';
  $('#photo-result-summary').hidden = false;
  if (data.faces.length) showFace(data.faces[0].id);
  else result('', '未检测到清晰人脸', '请使用人物更清晰、面部可见的照片。');
}
function selectPhoto(file) {
  if (state.busy) return;
  if (!file) return;
  if (file.size > 10 * 1024 * 1024) { toast('照片大小上限为 10 MB。'); return; }
  if (!['image/jpeg', 'image/png', 'image/webp'].includes(file.type)) { toast('请选择 JPG、PNG 或 WebP 照片。'); return; }
  clearPhotoResults();
  state.selected = file;
  if (state.previewURL) URL.revokeObjectURL(state.previewURL);
  state.previewURL = URL.createObjectURL(file);
  $('#recognize-preview').src = state.previewURL;
  $('#photo-meta').textContent = `${file.type.replace('image/', '').toUpperCase()} / ${(file.size / 1024).toFixed(0)} KB`; $('#photo-meta').hidden = false;
  $('#preview-wrap').hidden = false; $('#recognize-drop').hidden = true;
  $('#photo-name').textContent = file.name;
  $('#recognize-submit').disabled = !state.status?.ready;
  result('', '照片已准备好', '点击“开始识别”，检索人员库。');
}
$('#recognize-file').addEventListener('change', event => selectPhoto(event.target.files[0]));
$('#change-photo').addEventListener('click', () => $('#recognize-file').click());
$('#clear-photo').addEventListener('click', () => {
  if (state.busy) return;
  clearPhotoResults();
  if (state.previewURL) URL.revokeObjectURL(state.previewURL);
  state.previewURL = null; state.selected = null;
  $('#recognize-file').value = ''; $('#recognize-preview').removeAttribute('src');
  $('#preview-wrap').hidden = true; $('#recognize-drop').hidden = false; $('#photo-meta').hidden = true;
  $('#recognize-submit').disabled = true;
  result('', '等待识别', '选择一张清晰的人像或合照，开始检索人员库。');
});
for (const type of ['dragenter', 'dragover']) $('#recognize-drop').addEventListener(type, event => { event.preventDefault(); $('#recognize-drop').classList.add('dragging'); });
for (const type of ['dragleave', 'drop']) $('#recognize-drop').addEventListener(type, event => { event.preventDefault(); $('#recognize-drop').classList.remove('dragging'); if (type === 'drop') selectPhoto(event.dataTransfer.files[0]); });
$('#recognize-form').addEventListener('submit', async event => {
  event.preventDefault(); if (!state.selected || state.busy) return;
  state.busy = true; $('#change-photo').disabled = true; $('#clear-photo').disabled = true;
  await buttonTask($('#recognize-submit'), async () => {
    clearPhotoResults();
    result('loading', '正在匹配身份', '照片正在本地服务中处理。');
    try {
      const body = new FormData(); body.set('file', state.selected);
      const data = await api('/api/recognize/photo', { method: 'POST', body });
      showPhotoResults(data);
    } catch (error) { result('error', '本次识别未完成', error.message); }
  });
  state.busy = false; $('#change-photo').disabled = false; $('#clear-photo').disabled = false;
});
function openEnroll(id = '') {
  const person = state.people.find(p => p.id === id);
  $('#enroll-form').reset(); $('#enroll-error').textContent = '';
  $('#enroll-id').value = id; $('#enroll-name').value = person?.name || ''; $('#enroll-notes').value = person?.notes || '';
  $('#enroll-name').readOnly = !!person; $('#enroll-notes').readOnly = !!person;
  $('#enroll-title').textContent = person ? `为 ${person.name} 补充照片` : '录入人员';
  $('#enroll-dialog').showModal();
}
$$('[data-enroll]').forEach(node => node.addEventListener('click', () => openEnroll(node.dataset.enroll)));
$$('[data-close]').forEach(node => node.addEventListener('click', () => $(`#${node.dataset.close}`).close()));
$('#enroll-form').addEventListener('submit', async event => {
  event.preventDefault();
  await buttonTask(event.submitter, async () => {
    const response = await api('/api/people', { method: 'POST', body: new FormData(event.target) });
    $('#enroll-dialog').close(); toast(response.message); await refresh();
  }, $('#enroll-error'));
});
async function loadThumbnail(id, image, urls = state.thumbnails) {
  try { const blob = await api(`/api/samples/${id}/thumbnail`, {}, true); const url = URL.createObjectURL(blob); if (!image.isConnected) { URL.revokeObjectURL(url); return; } urls.push(url); image.src = url; } catch { image.alt = '预览暂不可用'; }
}
async function renderPeople() {
  const generation = ++state.render;
  state.thumbnails.forEach(URL.revokeObjectURL); state.thumbnails = [];
  const target = $('#people-list'); target.replaceChildren(); target.classList.toggle('list-view', state.peopleView === 'list');
  const query = $('#people-search').value.trim().toLowerCase();
  const people = state.people.filter(p => `${p.name} ${p.notes}`.toLowerCase().includes(query));
  $('#people-summary').textContent = query ? `找到 ${people.length} 位人员，共 ${state.people.length} 位` : `共 ${people.length} 位人员`;
  if (!people.length) {
    const empty = element('div', undefined, 'empty'); empty.append(element('h2', query ? '没有找到匹配的人员' : '人员库尚未录入资料'), element('p', query ? '请尝试其他姓名或备注关键词。' : '添加姓名与一张清晰照片，建立第一条人员记录。'));
    if (!query) { const button = element('button', '新建人员记录', 'primary'); button.onclick = () => openEnroll(); empty.append(button); }
    target.append(empty); return;
  }
  for (const person of people) {
    if (generation !== state.render) return;
    const card = element('article', undefined, 'card person-card');
    const top = element('div', undefined, 'person-top');
    const avatar = person.thumbnail_id ? element('img', undefined, 'avatar') : element('span', person.name.slice(0, 1), 'avatar');
    if (person.thumbnail_id) avatar.alt = `${person.name} 的人脸预览`;
    const meta = element('div'); meta.append(element('h3', person.name), element('span', `${person.active_sample_count} 张有效照片${person.active_sample_count < person.sample_count ? ' · 需补图' : ''}`, 'quiet'));
    top.append(avatar, meta);
    const actions = element('div', undefined, 'actions');
    const add = element('button', '补充照片', 'secondary small'); add.onclick = () => openEnroll(person.id);
    const edit = element('button', '管理', 'secondary small'); edit.onclick = () => openEdit(person.id).catch(error => toast(error.message));
    actions.append(add, edit); card.append(top, element('p', person.notes || '暂未填写备注'), actions); target.append(card);
    if (person.thumbnail_id) loadThumbnail(person.thumbnail_id, avatar);
  }
}
$('#people-search').addEventListener('input', renderPeople);
$$('[data-view]').forEach(button => button.addEventListener('click', () => {
  state.peopleView = button.dataset.view;
  $$('[data-view]').forEach(item => item.setAttribute('aria-pressed', String(item === button)));
  renderPeople();
}));
async function openEdit(id) {
  const person = await api(`/api/people/${id}`);
  $('#edit-id').value = id; $('#edit-name').value = person.name; $('#edit-notes').value = person.notes; $('#edit-error').textContent = '';
  const samples = $('#sample-list'); samples.replaceChildren();
  if (!person.samples.length) samples.append(element('p', '还没有照片，请从人员库中补充。', 'help'));
  for (const sample of person.samples) {
    const item = element('div', undefined, 'sample-item'); const image = element('img'); image.alt = `${person.name} 的已录入照片`;
    const button = element('button', '移除此照片', 'secondary small');
    button.onclick = () => { if (confirm('移除此照片的人脸特征与预览？')) buttonTask(button, async () => { await api(`/api/samples/${sample.id}`, { method: 'DELETE' }); await refresh(); await openEdit(id); }, $('#edit-error')); };
    item.append(image, button); samples.append(item); loadThumbnail(sample.id, image);
  }
  if (!$('#edit-dialog').open) $('#edit-dialog').showModal();
}
$('#edit-form').addEventListener('submit', async event => { event.preventDefault(); await buttonTask(event.submitter, async () => {
  await api(`/api/people/${$('#edit-id').value}`, { method: 'PATCH', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ name: $('#edit-name').value, notes: $('#edit-notes').value }) });
  $('#edit-dialog').close(); toast('资料已更新'); await refresh();
}, $('#edit-error')); });
$('#delete-person').addEventListener('click', async event => {
  if (!confirm('确认删除该人员及全部人脸特征和预览？如需恢复，请使用此前导出的备份。')) return;
  await buttonTask(event.target, async () => { await api(`/api/people/${$('#edit-id').value}`, { method: 'DELETE' }); $('#edit-dialog').close(); toast('人员记录已删除'); await refresh(); }, $('#edit-error'));
});
function download(blob, name) { const url = URL.createObjectURL(blob); const link = element('a'); link.href = url; link.download = name; document.body.append(link); link.click(); link.remove(); setTimeout(() => URL.revokeObjectURL(url), 1000); }
$('#backup-button').addEventListener('click', event => buttonTask(event.target, async () => { download(await api('/api/backup', {}, true), `facerecall-backup-${new Date().toISOString().slice(0, 10)}.sqlite3`); toast('备份已下载，请妥善保管。'); }));
$('#template-button').addEventListener('click', () => download(new Blob(['\ufeffperson_key,name,photo,notes\nP001,示例老师,photos/person-001.jpg,学院或研究方向\nP002,示例同事,photos/person-002.jpg,所属机构\n'], { type: 'text/csv;charset=utf-8' }), 'manifest.csv'));
$('#import-file').addEventListener('change', event => $('#import-name').textContent = event.target.files[0]?.name || '最大 32 MB，每次最多 200 条记录');
$('#import-form').addEventListener('submit', async event => {
  event.preventDefault(); await buttonTask(event.submitter, async () => {
    const file = $('#import-file').files[0]; if (!file) throw new Error('请选择 ZIP 文件。'); if (file.size > 32 * 1024 * 1024) throw new Error('压缩包大小上限为 32 MB。');
    const form = new FormData(); form.set('file', file);
    state.report = await api('/api/import', { method: 'POST', body: form });
    $('#import-report').hidden = false; $('#import-summary').textContent = `新增 ${state.report.created} 条 · 跳过 ${state.report.skipped} 条 · 失败 ${state.report.failed} 条`;
    $('#import-results').replaceChildren();
    const labels = { created: '已录入', skipped: '已跳过', failed: '需修正' };
    for (const item of state.report.items) { const row = element('tr'); for (const value of [item.line, item.name, labels[item.status], item.message]) row.append(element('td', String(value))); $('#import-results').append(row); }
    await refresh(); toast('导入检查完成');
  });
});
$('#report-button').addEventListener('click', () => download(new Blob([JSON.stringify(state.report, null, 2)], { type: 'application/json' }), 'import-report.json'));
function renderSystem() {
  const status = state.status; const target = $('#system-details'); target.replaceChildren();
  const rows = [['识别引擎', status.model], ['模型状态', status.message], ['推理设备', status.device.toUpperCase()], ['人员 / 有效照片', `${status.people_count} 位 / ${status.active_sample_count} 张`], ['匹配阈值 / 候选差距', `${status.threshold} / ${status.margin}（初始值，待校准）`], ['访问方式', status.authentication ? '口令保护' : '仅本机访问'], ['模型版本', status.model_id]];
  for (const [key, value] of rows) target.append(element('dt', key), element('dd', value));
}
$('#auth-form').addEventListener('submit', async event => { event.preventDefault(); token = $('#access-token').value; sessionStorage.setItem('facerecall-token', token); $('#access-token').value = ''; await refresh(); });
$('#disconnect-button').addEventListener('click', () => {
  clearPhotoResults();
  token = ''; sessionStorage.removeItem('facerecall-token'); state.people = []; state.status = null;
  state.thumbnails.forEach(URL.revokeObjectURL); state.thumbnails = [];
  $('#people-list').replaceChildren(); $('#system-details').replaceChildren();
  $('#people-count').textContent = '—'; $('#sample-count').textContent = '—';
  result('', '等待识别', '连接服务后可查询人员库。');
  refresh(); toast('本页访问口令已清除');
});
$('#refresh-button').addEventListener('click', event => buttonTask(event.target, refresh));
$$('[data-page]').forEach(node => node.addEventListener('click', () => page(node.dataset.page)));
page(location.hash.slice(1)); refresh();

$('#experiment-form').addEventListener('submit', async event => {
  event.preventDefault();
  await buttonTask(event.submitter, async () => {
    const file = $('#experiment-file').files[0];
    if (!file || file.size > 10 * 1024 * 1024) throw new Error('请选择不超过 10 MB 的照片。');
    $('#experiment-output').hidden = true;
    const body = new FormData(); body.set('file', file);
    const data = await api('/api/experiments/segmentation', { method: 'POST', body });
    $('#detection-image').src = data.detection.image;
    $('#segmentation-image').src = data.segmentation.image;
    $('#detection-time').textContent = `${data.detection.elapsed_ms.toFixed(1)} ms`;
    $('#segmentation-time').textContent = `${data.segmentation.elapsed_ms.toFixed(1)} ms`;
    $('#detection-summary').textContent = `检测到 ${data.detection.face_count} 张人脸`;
    $('#segmentation-summary').textContent = `分割产生 ${data.segmentation.region_count} 个候选面部区域，${data.segmentation.alignment_count} 组可估计点`;
    $('#experiment-notes').replaceChildren(...data.notes.map(note => element('li', note)));
    $('#experiment-output').hidden = false;
  }, $('#experiment-error'));
});

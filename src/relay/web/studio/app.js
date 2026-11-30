'use strict';

const $ = selector => document.querySelector(selector);
const $$ = selector => [...document.querySelectorAll(selector)];

const state = {
  people: [],
  status: null,
  selected: null,
  previewURL: null,
  report: null,
  thumbnails: [],
  resultThumbnails: [],
  peopleView: 'cards',
  renderToken: 0,
  busy: false,
  photoResult: null,
  activeFaceId: null,
};

const pageTitles = {
  recognize: '照片识别',
  people: '人员名录',
  import: '批量导入',
  system: '运行状态',
};

const photoLabels = new FaceLabels.View($('#photo-stage'), $('#recognize-preview'), showFace);
let toastTimer = null;

function el(tag, text, className) {
  const node = document.createElement(tag);
  if (text !== undefined && text !== null) node.textContent = text;
  if (className) node.className = className;
  return node;
}

function toast(message) {
  const node = $('#toast');
  node.textContent = message;
  node.hidden = false;
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => {
    node.hidden = true;
  }, 3800);
}

function alertMessage(message) {
  const node = $('#global-alert');
  node.textContent = message;
  node.hidden = !message;
}

async function api(path, options = {}, binary = false) {
  const controller = new AbortController();
  const timeout = setTimeout(() => controller.abort(), path === '/api/import' ? 300000 : 60000);
  try {
    const response = await fetch(path, { ...options, signal: controller.signal, cache: 'no-store' });
    if (!response.ok) {
      const data = await response.json().catch(() => ({}));
      const msg = data.detail || data.error?.message || `请求失败（${response.status}）`;
      throw new Error(typeof msg === 'string' ? msg : `请求失败（${response.status}）`);
    }
    return binary ? await response.blob() : await response.json();
  } catch (error) {
    if (error.name === 'AbortError') {
      throw new Error('处理时间较长，请求已超时。请稍后刷新页面确认结果。');
    }
    if (error instanceof TypeError) {
      throw new Error('与本地服务的连接已中断，请确认服务仍在运行。');
    }
    throw error;
  } finally {
    clearTimeout(timeout);
  }
}

async function buttonTask(button, task, errorTarget = null) {
  const original = [...button.childNodes].map(node => node.cloneNode(true));
  button.disabled = true;
  button.textContent = '处理中…';
  if (errorTarget) errorTarget.textContent = '';
  try {
    await task();
  } catch (error) {
    if (errorTarget) errorTarget.textContent = error.message;
    else toast(error.message);
  } finally {
    button.disabled = false;
    button.replaceChildren(...original);
  }
}

function navigate(name) {
  const target = pageTitles[name] ? name : 'recognize';
  $$('.page').forEach(section => {
    section.hidden = section.id !== `page-${target}`;
  });
  $$('.nav-item').forEach(button => {
    const active = button.dataset.page === target;
    button.classList.toggle('active', active);
    if (active) button.setAttribute('aria-current', 'page');
    else button.removeAttribute('aria-current');
  });
  $('#breadcrumb').textContent = pageTitles[target];
  history.replaceState(null, '', `#${target}`);
  if (target === 'recognize') photoLabels.render();
  if (target === 'people') renderPeople();
}

function syncDirectoryFilters() {
  const affSelect = $('#filter-affiliation');
  const posSelect = $('#filter-position');
  const prevAff = affSelect.value;
  const prevPos = posSelect.value;

  const affiliations = [...new Set(state.people.map(p => p.affiliation).filter(Boolean))].sort((a, b) => a.localeCompare(b, 'zh-CN'));
  const positions = [...new Set(state.people.map(p => p.position).filter(Boolean))].sort((a, b) => a.localeCompare(b, 'zh-CN'));

  affSelect.replaceChildren(el('option', '全部单位'));
  affSelect.firstChild.value = '';
  for (const aff of affiliations) {
    const option = el('option', aff);
    option.value = aff;
    affSelect.append(option);
  }
  affSelect.value = affiliations.includes(prevAff) ? prevAff : '';

  posSelect.replaceChildren(el('option', '全部职称'));
  posSelect.firstChild.value = '';
  for (const pos of positions) {
    const option = el('option', pos);
    option.value = pos;
    posSelect.append(option);
  }
  posSelect.value = positions.includes(prevPos) ? prevPos : '';
}

async function refresh() {
  try {
    const [status, people] = await Promise.all([api('/api/status'), api('/api/people')]);
    state.status = status;
    state.people = people.items;
    alertMessage(status.ready ? '' : status.message);

    $('#people-count').textContent = String(status.people_count);
    $('#sample-count').textContent = String(status.active_sample_count);
    $('#engine-state').textContent = status.ready ? '已就绪' : '待准备';
    $('#connection-status').textContent = status.ready ? '本地服务已就绪' : '模型文件待准备';
    $('#connection-status').classList.toggle('warning', !status.ready);
    $('#recognize-submit').disabled = !state.selected || !status.ready || state.busy;

    syncDirectoryFilters();
    renderSystem();
    await renderPeople();
  } catch (error) {
    $('#connection-status').textContent = '服务未连接';
    $('#connection-status').classList.add('warning');
    $('#engine-state').textContent = '未连接';
    $('#recognize-submit').disabled = true;
    alertMessage(error.message);
  }
}

function revokeList(list) {
  list.forEach(url => URL.revokeObjectURL(url));
  list.length = 0;
}

async function loadThumbnail(sampleId, image, bucket = state.thumbnails, fallbackCb = null) {
  try {
    const blob = await api(`/api/samples/${sampleId}/thumbnail`, {}, true);
    const url = URL.createObjectURL(blob);
    if (!image.isConnected) {
      URL.revokeObjectURL(url);
      return;
    }
    bucket.push(url);
    image.src = url;
  } catch {
    if (fallbackCb) fallbackCb();
  }
}

function setResultIdle(title, message, kind = '') {
  revokeList(state.resultThumbnails);
  const target = $('#result');
  target.replaceChildren();
  target.className = `result-content ${kind}`.trim();
  target.setAttribute('aria-busy', String(kind === 'loading'));
  $('#result-badge').textContent = kind === 'loading' ? '识别中' : kind === 'error' ? '异常' : '等待查询';

  if (kind === 'loading') {
    const spinner = el('div', undefined, 'quiet-spinner');
    spinner.setAttribute('aria-hidden', 'true');
    target.append(spinner);
  } else {
    const emblem = el('div', undefined, 'idle-emblem');
    emblem.setAttribute('aria-hidden', 'true');
    emblem.innerHTML = '<svg class="icon"><use href="#ic-portrait"/></svg>';
    target.append(emblem);
  }
  target.append(el('h3', title), el('p', message));
}

function clearPhotoResults() {
  state.photoResult = null;
  state.activeFaceId = null;
  photoLabels.set([]);
  $('#face-navigation').replaceChildren();
  $('#face-navigation').hidden = true;
  $('#photo-result-summary').hidden = true;
}

function showFace(id, fromInteraction = false) {
  const data = state.photoResult;
  const face = data?.faces.find(item => item.id === id);
  if (!face) return;

  state.activeFaceId = id;
  const index = data.faces.indexOf(face);
  const target = $('#result');
  revokeList(state.resultThumbnails);
  target.replaceChildren();
  target.className = `result-content ${face.status}`;
  target.setAttribute('aria-busy', 'false');

  const isMatched = face.status === 'matched' && face.person;
  $('#result-badge').textContent = isMatched ? '已匹配' : '未匹配';

  // 头部序号与状态
  const head = el('div', undefined, 'dossier-head');
  head.append(
    el('span', `人物 ${index + 1} / ${data.face_count}`, 'dossier-index'),
    el('span', isMatched ? '已收录档案' : {
      unknown: '名录中暂无此人',
      ambiguous: '候选结果接近',
      quality_issue: '照片清晰度不足',
      empty_gallery: '人员库为空',
    }[face.status] || '待核对', `dossier-badge${isMatched ? '' : ' warn'}`)
  );
  target.append(head);

  // 身份主卡（当前人物头像 + 院校职称 + 姓名，不显示档案参考照）
  const hero = el('div', undefined, 'dossier-hero');
  if ($('#recognize-preview').complete && $('#recognize-preview').naturalWidth) {
    const currentImg = el('img', undefined, 'dossier-hero-avatar');
    currentImg.alt = `照片中的人物 ${index + 1}`;
    currentImg.src = FaceLabels.crop($('#recognize-preview'), face.bounds);
    hero.append(currentImg);
  }

  const identity = el('div', undefined, 'dossier-identity');
  if (isMatched) {
    const fullTitle = face.person.display_title || [face.person.affiliation, face.person.position].filter(Boolean).join('');
    if (fullTitle) {
      identity.append(el('span', fullTitle, 'dossier-title-line'));
    }
    identity.append(el('h3', face.person.name, 'dossier-name'));

    const tags = el('div', undefined, 'dossier-tags');
    if (face.person.affiliation) tags.append(el('span', `单位：${face.person.affiliation}`, 'dossier-chip'));
    if (face.person.position) tags.append(el('span', `职称：${face.person.position}`, 'dossier-chip'));
    if (tags.childElementCount) identity.append(tags);
  } else {
    const fallbackTitle = {
      unknown: '未识别到已收录熟人',
      ambiguous: '候选结果接近，请核对',
      quality_issue: '暂无法清晰提取特征',
      empty_gallery: '尚未建立人员名录',
    }[face.status] || '待核对';
    identity.append(el('h3', fallbackTitle, 'dossier-name'));
  }
  hero.append(identity);
  target.append(hero);

  // 备注 / 研究方向 / 提示说明
  const notesWrap = el('div', undefined, 'dossier-notes');
  if (isMatched) {
    notesWrap.append(
      el('strong', '学院 / 研究方向与备注'),
      document.createTextNode(face.person.notes || '暂未补充研究方向或备注信息，可在「编辑档案」中完善。')
    );
  } else {
    notesWrap.append(
      el('strong', '识别说明'),
      document.createTextNode(face.message || '可更换更清晰的照片，或直接将这位人物录入名录。')
    );
  }
  target.append(notesWrap);

  // 匹配依据折叠面板
  if (typeof face.score === 'number') {
    const details = el('details', undefined, 'match-details');
    details.append(el('summary', '查看特征匹配依据'));
    const dl = el('dl');
    const rows = [
      ['余弦相似度', face.score.toFixed(3)],
      ['当前识别阈值', face.threshold.toFixed(3)],
    ];
    if (typeof face.candidate_gap === 'number') {
      rows.push(['领先次优候选', `+${face.candidate_gap.toFixed(3)}`]);
    }
    rows.push(['本次处理耗时', `${Math.round(data.elapsed_ms)} ms`]);
    for (const [label, value] of rows) {
      dl.append(el('dt', label), el('dd', value));
    }
    const meter = el('meter');
    meter.min = 0;
    meter.max = 1;
    meter.value = Math.max(0, Math.min(1, face.score));
    details.append(dl, meter);
    target.append(details);
  }

  // 快捷操作按钮
  const actions = el('div', undefined, 'dossier-actions');
  if (isMatched) {
    const editBtn = el('button', '编辑档案', 'secondary');
    editBtn.type = 'button';
    editBtn.onclick = () => openEdit(face.person.id).catch(err => toast(err.message));
    const addBtn = el('button', '补充照片', 'secondary');
    addBtn.type = 'button';
    addBtn.onclick = () => openEnroll({ personId: face.person.id });
    actions.append(editBtn, addBtn);
  } else if (face.enrollable && state.selected) {
    const quickBtn = el('button', '快速录入此人', 'primary');
    quickBtn.type = 'button';
    quickBtn.onclick = () => openEnroll({ face });
    const retryBtn = el('button', '换一张照片', 'secondary');
    retryBtn.type = 'button';
    retryBtn.onclick = () => $('#recognize-file').click();
    actions.append(quickBtn, retryBtn);
  } else {
    const retryBtn = el('button', '更换清晰照片', 'secondary');
    retryBtn.type = 'button';
    retryBtn.onclick = () => $('#recognize-file').click();
    actions.append(retryBtn);
  }
  target.append(actions);

  photoLabels.select(id);
  for (const button of $('#face-navigation').children) {
    button.setAttribute('aria-pressed', String(button.dataset.face === id));
  }

  if (fromInteraction) {
    if (matchMedia('(max-width: 820px)').matches) {
      $('#result').scrollIntoView({ behavior: 'smooth', block: 'nearest' });
    }
  }
}

function showPhotoResults(data) {
  state.photoResult = data;
  photoLabels.set(data.faces);

  const nav = $('#face-navigation');
  nav.replaceChildren();
  nav.hidden = data.faces.length < 2;
  data.faces.forEach((face, index) => {
    const label = face.person
      ? `${index + 1} · ${face.person.name}`
      : `${index + 1} · ${FaceLabels.caption(face)}`;
    const button = el('button', label, 'secondary small');
    button.type = 'button';
    button.dataset.face = face.id;
    button.setAttribute('aria-controls', 'result');
    button.onclick = () => showFace(face.id);
    nav.append(button);
  });

  const matched = data.faces.filter(face => face.status === 'matched').length;
  const summary = $('#photo-result-summary');
  summary.textContent = data.face_count
    ? `检测到 ${data.face_count} 位人物，已匹配 ${matched} 位（耗时 ${Math.round(data.elapsed_ms)} ms）`
    : '未检测到清晰人脸，请换一张正面或更清晰的照片。';
  summary.hidden = false;

  if (data.faces.length) {
    showFace(data.faces[0].id);
  } else {
    setResultIdle('未检测到清晰人脸', '请尝试光线更充足、人物面部更清晰的照片。');
  }
}

function selectPhoto(file) {
  if (state.busy || !file) return;
  if (file.size > 10 * 1024 * 1024) {
    toast('照片大小上限为 10 MB。');
    return;
  }
  if (file.type && !['image/jpeg', 'image/png', 'image/webp'].includes(file.type)) {
    toast('请选择 JPG、PNG 或 WebP 格式的照片。');
    return;
  }
  clearPhotoResults();
  state.selected = file;
  if (state.previewURL) URL.revokeObjectURL(state.previewURL);
  state.previewURL = URL.createObjectURL(file);
  $('#recognize-preview').src = state.previewURL;
  $('#photo-name').textContent = file.name || '剪贴板照片.jpg';
  $('#photo-meta').textContent = `${(file.type || 'image/jpeg').replace('image/', '').toUpperCase()} · ${(file.size / 1024).toFixed(0)} KB`;
  $('#photo-meta').hidden = false;
  $('#preview-wrap').hidden = false;
  $('#recognize-drop').hidden = true;
  $('#recognize-submit').disabled = !state.status?.ready;
  setResultIdle('照片已就绪', '点击下方「开始识别」检索人员名录。');
}

async function runRecognize() {
  if (!state.selected || state.busy) return;
  state.busy = true;
  $('#change-photo').disabled = true;
  $('#clear-photo').disabled = true;
  await buttonTask($('#recognize-submit'), async () => {
    clearPhotoResults();
    setResultIdle('正在本地比对', '正在使用 YuNet + SFace 逐位核对人员档案…', 'loading');
    try {
      const body = new FormData();
      body.set('file', state.selected);
      const data = await api('/api/recognize/photo', { method: 'POST', body });
      showPhotoResults(data);
    } catch (error) {
      setResultIdle('本次识别未完成', error.message, 'error');
    }
  });
  state.busy = false;
  $('#change-photo').disabled = false;
  $('#clear-photo').disabled = false;
}

$('#recognize-file').addEventListener('change', event => selectPhoto(event.target.files[0]));
$('#change-photo').addEventListener('click', () => $('#recognize-file').click());
$('#clear-photo').addEventListener('click', () => {
  if (state.busy) return;
  clearPhotoResults();
  if (state.previewURL) URL.revokeObjectURL(state.previewURL);
  state.previewURL = null;
  state.selected = null;
  $('#recognize-file').value = '';
  $('#recognize-preview').removeAttribute('src');
  $('#preview-wrap').hidden = true;
  $('#recognize-drop').hidden = false;
  $('#photo-meta').hidden = true;
  $('#recognize-submit').disabled = true;
  setResultIdle('等待上传照片', '选择照片并点击「开始识别」查看结果。');
});

for (const type of ['dragenter', 'dragover']) {
  $('#recognize-drop').addEventListener(type, event => {
    event.preventDefault();
    $('#recognize-drop').classList.add('dragging');
  });
}
for (const type of ['dragleave', 'drop']) {
  $('#recognize-drop').addEventListener(type, event => {
    event.preventDefault();
    $('#recognize-drop').classList.remove('dragging');
    if (type === 'drop') selectPhoto(event.dataTransfer.files[0]);
  });
}

// 支持剪贴板粘贴照片
document.addEventListener('paste', event => {
  if ($('#page-recognize').hidden || $('#enroll-dialog').open || $('#edit-dialog').open) return;
  const item = [...(event.clipboardData?.items || [])].find(entry => entry.type.startsWith('image/'));
  if (!item) return;
  const file = item.getAsFile();
  if (file) {
    selectPhoto(file);
    toast('已粘贴照片，点击「开始识别」即可查询');
  }
});

// 支持左右方向键在合照中快速切换人物
document.addEventListener('keydown', event => {
  if ($('#page-recognize').hidden || !state.photoResult || state.photoResult.faces.length < 2) return;
  if (['INPUT', 'TEXTAREA', 'SELECT'].includes(document.activeElement?.tagName)) return;
  if (event.key !== 'ArrowLeft' && event.key !== 'ArrowRight') return;
  const faces = state.photoResult.faces;
  const idx = faces.findIndex(f => f.id === state.activeFaceId);
  if (idx < 0) return;
  const next = (idx + (event.key === 'ArrowRight' ? 1 : -1) + faces.length) % faces.length;
  showFace(faces[next].id);
});

$('#recognize-form').addEventListener('submit', event => {
  event.preventDefault();
  runRecognize();
});

// 录入 / 补照 / 合照快捷建档
function openEnroll({ personId = '', face = null } = {}) {
  const person = personId ? state.people.find(p => String(p.id) === String(personId)) : null;
  $('#enroll-form').reset();
  $('#enroll-error').textContent = '';
  $('#enroll-id').value = person ? String(person.id) : '';
  $('#enroll-face-id').value = face ? face.id : '';

  $('#enroll-name').value = person?.name || '';
  $('#enroll-affiliation').value = person?.affiliation || '';
  $('#enroll-position').value = person?.position || '';
  $('#enroll-notes').value = person?.notes || '';

  const isAppend = Boolean(person);
  $('#enroll-name').readOnly = isAppend;
  $('#enroll-affiliation').readOnly = isAppend;
  $('#enroll-position').readOnly = isAppend;
  $('#enroll-notes').readOnly = isAppend;

  const fromGroup = Boolean(face && state.selected);
  $('#enroll-face-preview-wrap').hidden = !fromGroup;
  $('#enroll-file-wrap').hidden = fromGroup;
  $('#enroll-file').required = !fromGroup;
  if (fromGroup) {
    $('#enroll-face-preview').src = FaceLabels.crop($('#recognize-preview'), face.bounds);
    $('#enroll-title').textContent = '从当前照片快速录入';
  } else if (person) {
    $('#enroll-title').textContent = `为 ${person.name} 补充参考照`;
  } else {
    $('#enroll-title').textContent = '录入新成员';
  }
  $('#enroll-dialog').showModal();
}

$$('[data-enroll]').forEach(node => {
  node.addEventListener('click', () => openEnroll({ personId: node.dataset.enroll }));
});

$$('[data-close]').forEach(node => {
  node.addEventListener('click', () => $(`#${node.dataset.close}`).close());
});

$('#enroll-form').addEventListener('submit', async event => {
  event.preventDefault();
  await buttonTask(event.submitter, async () => {
    const formData = new FormData(event.target);
    const fromFaceId = $('#enroll-face-id').value.trim();
    if (fromFaceId && state.selected) {
      formData.set('file', state.selected);
    }
    const response = await api('/api/people', { method: 'POST', body: formData });
    $('#enroll-dialog').close();
    toast(response.message || '已保存到人员名录');
    await refresh();
    if (fromFaceId && state.selected) {
      await runRecognize();
    }
  }, $('#enroll-error'));
});

// 人员名录渲染
async function renderPeople() {
  const token = ++state.renderToken;
  revokeList(state.thumbnails);
  const target = $('#people-list');
  target.replaceChildren();
  target.classList.toggle('list-view', state.peopleView === 'list');

  const query = $('#people-search').value.trim().toLowerCase();
  const affFilter = $('#filter-affiliation').value;
  const posFilter = $('#filter-position').value;

  const filtered = state.people.filter(person => {
    if (affFilter && person.affiliation !== affFilter) return false;
    if (posFilter && person.position !== posFilter) return false;
    if (!query) return true;
    const haystack = `${person.name} ${person.affiliation} ${person.position} ${person.display_title} ${person.notes}`.toLowerCase();
    return haystack.includes(query);
  });

  const filtering = Boolean(query || affFilter || posFilter);
  $('#people-summary').textContent = filtering
    ? `筛选出 ${filtered.length} 位，共 ${state.people.length} 位人员`
    : `共收录 ${filtered.length} 位人员`;

  if (!filtered.length) {
    const empty = el('div', undefined, 'empty');
    empty.append(
      el('h2', filtering ? '没有符合条件的人员' : '人员名录暂为空'),
      el('p', filtering ? '可以清空筛选条件或换一个关键词试试。' : '点击右上角「录入新成员」，或前往「批量导入」导入学院名单。')
    );
    if (!filtering) {
      const btn = el('button', '录入第一位成员', 'primary');
      btn.type = 'button';
      btn.onclick = () => openEnroll();
      empty.append(btn);
    }
    target.append(empty);
    return;
  }

  for (const person of filtered) {
    if (token !== state.renderToken) return;
    const card = el('article', undefined, 'card person-card');
    const top = el('div', undefined, 'person-top');

    const avatar = person.thumbnail_id
      ? el('img', undefined, 'avatar')
      : el('span', person.name.slice(0, 1), 'avatar');
    if (person.thumbnail_id) avatar.alt = `${person.name} 的参考头像`;

    const meta = el('div', undefined, 'person-meta');
    if (person.display_title) {
      meta.append(el('span', person.display_title, 'person-title-pill'));
    }
    meta.append(
      el('h3', person.name),
      el('span', `${person.active_sample_count} 张参考照`, 'quiet')
    );
    top.append(avatar, meta);

    const notes = el('p', person.notes || '暂未填写学院或研究方向备注', 'person-notes');

    const actions = el('div', undefined, 'actions');
    const addBtn = el('button', '补充照片', 'secondary small');
    addBtn.type = 'button';
    addBtn.onclick = () => openEnroll({ personId: person.id });

    const editBtn = el('button', '编辑档案', 'secondary small');
    editBtn.type = 'button';
    editBtn.onclick = () => openEdit(person.id).catch(err => toast(err.message));

    actions.append(addBtn, editBtn);
    card.append(top, notes, actions);
    target.append(card);

    if (person.thumbnail_id) {
      loadThumbnail(person.thumbnail_id, avatar, state.thumbnails, () => {
        avatar.replaceWith(el('span', person.name.slice(0, 1), 'avatar'));
      });
    }
  }
}

$('#people-search').addEventListener('input', renderPeople);
$('#filter-affiliation').addEventListener('change', renderPeople);
$('#filter-position').addEventListener('change', renderPeople);
$$('[data-view]').forEach(button => {
  button.addEventListener('click', () => {
    state.peopleView = button.dataset.view;
    $$('[data-view]').forEach(item => item.setAttribute('aria-pressed', String(item === button)));
    renderPeople();
  });
});

// 编辑人员弹窗
async function openEdit(id) {
  const person = await api(`/api/people/${id}`);
  $('#edit-id').value = String(person.id);
  $('#edit-name').value = person.name;
  $('#edit-affiliation').value = person.affiliation || '';
  $('#edit-position').value = person.position || '';
  $('#edit-notes').value = person.notes || '';
  $('#edit-error').textContent = '';

  const samples = $('#sample-list');
  samples.replaceChildren();
  if (!person.samples.length) {
    samples.append(el('p', '当前没有已收录照片，请点击「补充照片」添加。', 'help'));
  }
  for (const sample of person.samples) {
    const item = el('div', undefined, 'sample-item');
    if (sample.has_thumbnail) {
      const image = el('img');
      image.alt = `${person.name} 的参考照`;
      item.append(image);
      loadThumbnail(sample.id, image, state.thumbnails, () => {
        image.replaceWith(el('div', '已存特征（无缩略图）', 'sample-fallback'));
      });
    } else {
      item.append(el('div', '已存 128 维特征（早期导入）', 'sample-fallback'));
    }
    const delBtn = el('button', '移除此照', 'secondary small');
    delBtn.type = 'button';
    delBtn.onclick = () => {
      if (!confirm('确认移除这张照片对应的特征？')) return;
      buttonTask(delBtn, async () => {
        await api(`/api/samples/${sample.id}`, { method: 'DELETE' });
        await refresh();
        await openEdit(id);
        toast('已移除该照片样本');
      }, $('#edit-error'));
    };
    item.append(delBtn);
    samples.append(item);
  }
  if (!$('#edit-dialog').open) $('#edit-dialog').showModal();
}

$('#edit-form').addEventListener('submit', async event => {
  event.preventDefault();
  const id = $('#edit-id').value;
  await buttonTask(event.submitter, async () => {
    await api(`/api/people/${id}`, {
      method: 'PATCH',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        name: $('#edit-name').value,
        affiliation: $('#edit-affiliation').value,
        position: $('#edit-position').value,
        notes: $('#edit-notes').value,
      }),
    });
    $('#edit-dialog').close();
    toast('人员资料已更新');
    await refresh();
  }, $('#edit-error'));
});

$('#delete-person').addEventListener('click', event => {
  const id = $('#edit-id').value;
  const name = $('#edit-name').value;
  if (!confirm(`确认删除「${name}」及其全部人脸特征吗？此操作无法撤销。`)) return;
  buttonTask(event.target, async () => {
    await api(`/api/people/${id}`, { method: 'DELETE' });
    $('#edit-dialog').close();
    toast(`已删除 ${name}`);
    await refresh();
  }, $('#edit-error'));
});

// 备份与批量导入
function triggerDownload(blob, filename) {
  const url = URL.createObjectURL(blob);
  const link = el('a');
  link.href = url;
  link.download = filename;
  document.body.append(link);
  link.click();
  link.remove();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

$('#backup-button').addEventListener('click', event => {
  buttonTask(event.currentTarget, async () => {
    const blob = await api('/api/backup', {}, true);
    triggerDownload(blob, `facerecall-backup-${new Date().toISOString().slice(0, 10)}.sqlite3`);
    toast('人员库备份已下载');
  });
});

$('#template-button').addEventListener('click', () => {
  const csv = [
    '\ufeffperson_key,name,affiliation,position,photo,notes',
    'P001,张三,示例大学,教授,photos/person-001.jpg,学院与研究方向',
    'P002,李四,示例研究院,研究员,photos/person-002.jpg,会议交流相识',
  ].join('\n') + '\n';
  triggerDownload(new Blob([csv], { type: 'text/csv;charset=utf-8' }), 'manifest.csv');
});

$('#export-json-button').addEventListener('click', event => {
  buttonTask(event.currentTarget, async () => {
    const blob = await api('/api/export/json', {}, true);
    triggerDownload(blob, `facerecall-gallery-${new Date().toISOString().slice(0, 10)}.json`);
    toast('已导出 JSON 人员库');
  });
});

$('#import-file').addEventListener('change', event => {
  $('#import-name').textContent = event.target.files[0]?.name || 'ZIP 上限 32 MB（最多 300 条）· 支持直接导入特征库 JSON';
});

$('#import-form').addEventListener('submit', async event => {
  event.preventDefault();
  await buttonTask(event.submitter, async () => {
    const file = $('#import-file').files[0];
    if (!file) throw new Error('请先选择 ZIP 压缩包或 JSON 文件。');
    if (file.size > 32 * 1024 * 1024) throw new Error('文件大小不能超过 32 MB。');
    const body = new FormData();
    body.set('file', file);
    state.report = await api('/api/import', { method: 'POST', body });
    $('#import-report').hidden = false;
    $('#import-summary').textContent = `新增 ${state.report.created} 条 · 跳过 ${state.report.skipped} 条 · 需修正 ${state.report.failed} 条`;
    const tbody = $('#import-results');
    tbody.replaceChildren();
    const statusText = { created: '已入库', skipped: '已跳过', failed: '需修正' };
    for (const item of state.report.items) {
      const tr = el('tr');
      tr.append(
        el('td', String(item.line)),
        el('td', item.name || '—'),
        el('td', statusText[item.status] || item.status, `status-cell ${item.status}`),
        el('td', item.message)
      );
      tbody.append(tr);
    }
    await refresh();
    toast('批量导入核查完成');
  });
});

$('#report-button').addEventListener('click', () => {
  if (!state.report) return;
  triggerDownload(new Blob([JSON.stringify(state.report, null, 2)], { type: 'application/json' }), 'import-report.json');
});

// 运行状态
function renderSystem() {
  const status = state.status;
  if (!status) return;
  const target = $('#system-details');
  target.replaceChildren();
  const rows = [
    ['识别模型', status.model],
    ['运行状态', status.message],
    ['推理设备', `${status.device.toUpperCase()}（本地运行）`],
    ['人员 / 有效参考照', `${status.people_count} 位 / ${status.active_sample_count} 张`],
    ['余弦阈值 / 次优分差', `${status.threshold} / ${status.margin}（初始值）`],
    ['模型版本标记', status.model_id],
    ['运行数据目录', status.runtime_home],
  ];
  for (const [k, v] of rows) {
    target.append(el('dt', k), el('dd', v));
  }
}

$('#refresh-button').addEventListener('click', event => buttonTask(event.currentTarget, refresh));
$$('[data-page]').forEach(button => button.addEventListener('click', () => navigate(button.dataset.page)));

navigate(location.hash.slice(1));
refresh();

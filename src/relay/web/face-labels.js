/* Face coordinates are used for label placement only; the photograph stays intact. */
'use strict';
(function (root) {
  const overlaps = (a, b, gap = 0) => a.x < b.x + b.w + gap && a.x + a.w + gap > b.x && a.y < b.y + b.h + gap && a.y + a.h + gap > b.y;
  const clamp = (value, low, high) => Math.max(low, Math.min(high, value));
  function connector(face, label) {
    const cx = face.x + face.w / 2, cy = face.y + face.h / 2;
    const end = { x: clamp(cx, label.x, label.x + label.w), y: clamp(cy, label.y, label.y + label.h) };
    const dx = end.x - cx, dy = end.y - cy;
    const scale = Math.min(dx ? face.w / 2 / Math.abs(dx) : Infinity, dy ? face.h / 2 / Math.abs(dy) : Infinity);
    return { start: { x: cx + dx * scale, y: cy + dy * scale }, end };
  }
  function crossesFace(line, face) {
    let low = 0, high = 1;
    for (const [axis, size] of [['x', 'w'], ['y', 'h']]) {
      const delta = line.end[axis] - line.start[axis];
      if (Math.abs(delta) < 0.0001) {
        if (line.start[axis] < face[axis] || line.start[axis] > face[axis] + face[size]) return false;
      } else {
        let a = (face[axis] - line.start[axis]) / delta, b = (face[axis] + face[size] - line.start[axis]) / delta;
        if (a > b) [a, b] = [b, a];
        low = Math.max(low, a); high = Math.min(high, b);
        if (low > high) return false;
      }
    }
    return true;
  }
  function layout(width, height, faces, sizes) {
    const placed = [];
    return faces.map((face, index) => {
      const { w, h } = sizes[index], candidates = [];
      const add = (x, y, penalty = 0) => {
        const candidate = { x, y, w, h };
        if (x < 8 || y < 8 || x + w > width - 8 || y + h > height - 8) return;
        if (faces.some(other => overlaps(candidate, other, 8)) || placed.some(other => overlaps(candidate, other, 6))) return;
        const line = connector(face, candidate);
        if (faces.some((other, otherIndex) => otherIndex !== index && crossesFace(line, other))) return;
        const distance = Math.hypot(line.end.x - line.start.x, line.end.y - line.start.y);
        candidates.push({ ...candidate, line, cost: distance + penalty });
      };
      const middle = face.y + (face.h - h) / 2;
      for (const offset of [0, -h - 8, h + 8, -2 * (h + 8), 2 * (h + 8)]) {
        add(face.x + face.w + 14, middle + offset);
        add(face.x - w - 14, middle + offset);
      }
      // Search nearby free space only when the natural side positions are occupied.
      if (!candidates.length) {
        for (let y = 8; y <= height - h - 8; y += 16) {
          for (let x = 8; x <= width - w - 8; x += 16) add(x, y, 40);
        }
      }
      candidates.sort((a, b) => a.cost - b.cost);
      const best = candidates[0] || null;
      if (best) placed.push(best);
      return best;
    });
  }
  function caption(face) {
    if (face.status === 'matched' && face.person) return face.person.name;
    return { unknown: '未匹配', ambiguous: '待核验', quality_issue: '待核验', empty_gallery: '待录入' }[face.status] || '待核验';
  }
  function crop(image, bounds) {
    const canvas = document.createElement('canvas'); canvas.width = 112; canvas.height = 112;
    const [x, y, w, h] = bounds;
    const size = Math.min(Math.max(w * image.naturalWidth, h * image.naturalHeight) * 1.3, image.naturalWidth, image.naturalHeight);
    const sx = clamp((x + w / 2) * image.naturalWidth - size / 2, 0, image.naturalWidth - size);
    const sy = clamp((y + h / 2) * image.naturalHeight - size / 2, 0, image.naturalHeight - size);
    canvas.getContext('2d').drawImage(image, sx, sy, size, size, 0, 0, 112, 112);
    return canvas.toDataURL('image/jpeg', .85);
  }
  class View {
    constructor(stage, image, onSelect) {
      this.stage = stage; this.image = image; this.onSelect = onSelect; this.faces = []; this.active = null;
      this.layer = stage.querySelector('.face-label-layer');
      this.lines = stage.querySelector('.face-label-lines');
      this.overflow = document.querySelector('#face-label-overflow');
      this.observer = new ResizeObserver(() => this.render()); this.observer.observe(stage);
      image.addEventListener('load', () => this.render());
    }
    set(faces) { this.faces = faces; this.active = faces[0]?.id || null; this.render(); }
    select(id) {
      this.active = id;
      for (const button of [...this.layer.children, ...this.overflow.children]) button.setAttribute('aria-pressed', String(button.dataset.face === id));
      for (const line of this.lines.children) line.classList.toggle('active', line.dataset.face === id);
    }
    render() {
      this.layer.replaceChildren(); this.lines.replaceChildren(); this.overflow.replaceChildren(); this.overflow.hidden = true;
      if (!this.faces.length || !this.image.complete || !this.image.naturalWidth || !this.stage.clientWidth) return;
      const width = this.stage.clientWidth, height = this.stage.clientHeight;
      const style = getComputedStyle(this.image);
      const px = parseFloat(style.paddingLeft), py = parseFloat(style.paddingTop);
      const scale = Math.min((width - px * 2) / this.image.naturalWidth, (height - py * 2) / this.image.naturalHeight);
      const iw = this.image.naturalWidth * scale, ih = this.image.naturalHeight * scale;
      const rects = this.faces.map(face => ({ x: (width - iw) / 2 + face.bounds[0] * iw, y: (height - ih) / 2 + face.bounds[1] * ih, w: face.bounds[2] * iw, h: face.bounds[3] * ih }));
      const buttons = this.faces.map((face, index) => {
        const button = document.createElement('button'); button.type = 'button'; button.className = 'face-label'; button.dataset.face = face.id;
        const number = document.createElement('span'); number.className = 'face-label-number'; number.textContent = index + 1;
        const name = document.createElement('span'); name.className = 'face-label-name'; name.textContent = caption(face);
        button.append(number, name); button.title = caption(face);
        button.setAttribute('aria-label', `人物 ${index + 1}，${caption(face)}，查看匹配详情`); button.setAttribute('aria-controls', 'result');
        button.onclick = () => this.onSelect(face.id, true); this.layer.append(button); return button;
      });
      const positions = layout(width, height, rects, buttons.map(button => ({ w: button.offsetWidth, h: button.offsetHeight })));
      this.lines.setAttribute('viewBox', `0 0 ${width} ${height}`);
      positions.forEach((position, index) => {
        const button = buttons[index], face = this.faces[index];
        if (!position) {
          const thumbnail = document.createElement('img'); thumbnail.src = crop(this.image, face.bounds); thumbnail.alt = '';
          button.prepend(thumbnail); this.overflow.append(button); this.overflow.hidden = false; return;
        }
        button.style.left = `${position.x}px`; button.style.top = `${position.y}px`;
        const { start, end } = position.line;
        if (Math.hypot(end.x - start.x, end.y - start.y) > 20 || this.faces.length > 1) {
          const line = document.createElementNS('http://www.w3.org/2000/svg', 'line');
          for (const [attribute, value] of Object.entries({ x1: start.x, y1: start.y, x2: end.x, y2: end.y })) line.setAttribute(attribute, value);
          line.dataset.face = face.id; this.lines.append(line);
        }
      });
      this.select(this.active);
    }
  }
  root.FaceLabels = { layout, overlaps, caption, crop, View };
  if (typeof module !== 'undefined') module.exports = root.FaceLabels;
})(globalThis);

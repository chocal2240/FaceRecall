/* Respectful person cues: never draw rectangular boxes around faces.
 * Places subtle shoulder-side anchor dots, smooth curved leaders, soft radial focus halos,
 * and collision-free side badges strictly outside every face area. */
'use strict';
(function (root) {
  const overlaps = (a, b, gap = 0) =>
    a.x < b.x + b.w + gap &&
    a.x + a.w + gap > b.x &&
    a.y < b.y + b.h + gap &&
    a.y + a.h + gap > b.y;

  const clamp = (value, low, high) => Math.max(low, Math.min(high, value));

  function anchorFor(face, label) {
    const cx = face.x + face.w / 2;
    const cy = face.y + face.h / 2;
    const labelCx = label.x + label.w / 2;
    const labelCy = label.y + label.h / 2;
    const dx = labelCx - cx;
    const dy = labelCy - cy;
    const onRight = dx >= 0;
    const sideX = onRight ? face.x + face.w + 7 : face.x - 7;
    // Place anchor gently near the outer lower cheek / shoulder collar line instead of on the face.
    const anchorY = clamp(face.y + face.h * 0.86, face.y + face.h * 0.55, face.y + face.h + 8);
    if (Math.abs(dy) > Math.abs(dx) * 1.15) {
      const endX = clamp(sideX, label.x + 14, label.x + label.w - 14);
      const endY = dy < 0 ? label.y + label.h : label.y;
      return { start: { x: sideX, y: anchorY }, end: { x: endX, y: endY } };
    }
    const endX = onRight ? label.x : label.x + label.w;
    const endY = clamp(anchorY, label.y + 8, label.y + label.h - 8);
    return {
      start: { x: sideX, y: anchorY },
      end: { x: endX, y: labelCy === anchorY ? labelCy : endY },
    };
  }

  function crossesFace(line, face) {
    let low = 0;
    let high = 1;
    for (const [axis, size] of [['x', 'w'], ['y', 'h']]) {
      const delta = line.end[axis] - line.start[axis];
      if (Math.abs(delta) < 0.0001) {
        if (line.start[axis] < face[axis] || line.start[axis] > face[axis] + face[size]) {
          return false;
        }
      } else {
        let a = (face[axis] - line.start[axis]) / delta;
        let b = (face[axis] + face[size] - line.start[axis]) / delta;
        if (a > b) [a, b] = [b, a];
        low = Math.max(low, a);
        high = Math.min(high, b);
        if (low > high) return false;
      }
    }
    return true;
  }

  function layout(width, height, faces, sizes) {
    const placed = [];
    return faces.map((face, index) => {
      const { w, h } = sizes[index];
      const candidates = [];
      const add = (x, y, penalty = 0) => {
        const candidate = { x, y, w, h };
        if (x < 8 || y < 8 || x + w > width - 8 || y + h > height - 8) return;
        if (faces.some(other => overlaps(candidate, other, 10))) return;
        if (placed.some(other => overlaps(candidate, other, 7))) return;
        const line = anchorFor(face, candidate);
        if (faces.some((other, otherIndex) => otherIndex !== index && crossesFace(line, other))) return;
        const distance = Math.hypot(line.end.x - line.start.x, line.end.y - line.start.y);
        candidates.push({ ...candidate, line, cost: distance + penalty });
      };

      const shoulderY = face.y + face.h * 0.72 - h / 2;
      const middleY = face.y + (face.h - h) / 2;
      for (const baseY of [shoulderY, middleY]) {
        for (const offset of [0, -h - 8, h + 8, -2 * (h + 8), 2 * (h + 8)]) {
          add(face.x + face.w + 18, baseY + offset, baseY === shoulderY ? 0 : 4);
          add(face.x - w - 18, baseY + offset, baseY === shoulderY ? 0 : 4);
        }
      }
      // Prefer placing beneath the torso/shoulder area if side margins are tight.
      add(face.x + (face.w - w) / 2, face.y + face.h + 18, 14);
      add(face.x + (face.w - w) / 2, face.y - h - 18, 22);

      if (!candidates.length) {
        for (let y = 8; y <= height - h - 8; y += 16) {
          for (let x = 8; x <= width - w - 8; x += 16) {
            add(x, y, 42);
          }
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
    return {
      unknown: '未入库',
      ambiguous: '待核对',
      quality_issue: '不清晰',
      empty_gallery: '待录入',
    }[face.status] || '待核对';
  }

  function crop(image, bounds) {
    const canvas = document.createElement('canvas');
    canvas.width = 144;
    canvas.height = 144;
    const [x, y, w, h] = bounds;
    const size = Math.min(
      Math.max(w * image.naturalWidth, h * image.naturalHeight) * 1.45,
      image.naturalWidth,
      image.naturalHeight
    );
    const sx = clamp((x + w / 2) * image.naturalWidth - size / 2, 0, image.naturalWidth - size);
    const sy = clamp((y + h * 0.48) * image.naturalHeight - size / 2, 0, image.naturalHeight - size);
    canvas.getContext('2d').drawImage(image, sx, sy, size, size, 0, 0, 144, 144);
    return canvas.toDataURL('image/jpeg', 0.86);
  }

  function curvedPath(start, end) {
    const midX = (start.x + end.x) / 2;
    return `M ${start.x.toFixed(1)} ${start.y.toFixed(1)} Q ${midX.toFixed(1)} ${start.y.toFixed(1)}, ${end.x.toFixed(1)} ${end.y.toFixed(1)}`;
  }

  class View {
    constructor(stage, image, onSelect) {
      this.stage = stage;
      this.image = image;
      this.onSelect = onSelect;
      this.faces = [];
      this.active = null;
      this.focusLayer = stage.querySelector('.face-focus-layer');
      this.layer = stage.querySelector('.face-label-layer');
      this.lines = stage.querySelector('.face-label-lines');
      this.overflow = document.querySelector('#face-label-overflow');
      this.observer = new ResizeObserver(() => this.render());
      this.observer.observe(stage);
      image.addEventListener('load', () => this.render());
    }

    set(faces) {
      this.faces = faces;
      this.active = faces[0]?.id || null;
      this.render();
    }

    select(id) {
      this.active = id;
      for (const node of [...this.layer.querySelectorAll('.face-label'), ...this.overflow.querySelectorAll('.face-label')]) {
        node.setAttribute('aria-pressed', String(node.dataset.face === id));
      }
      for (const node of this.focusLayer.querySelectorAll('.face-aura')) {
        node.classList.toggle('active', node.dataset.face === id);
      }
      for (const node of this.lines.querySelectorAll('[data-face]')) {
        const isActive = node.dataset.face === id;
        node.classList.toggle('active', isActive);
        if (node.tagName === 'circle' && node.classList.contains('face-anchor-dot')) {
          node.setAttribute('r', isActive ? '4.8' : '3.6');
        }
      }
    }

    render() {
      this.focusLayer.replaceChildren();
      this.layer.replaceChildren();
      this.lines.replaceChildren();
      this.overflow.replaceChildren();
      this.overflow.hidden = true;

      if (!this.faces.length || !this.image.complete || !this.image.naturalWidth || !this.stage.clientWidth) {
        return;
      }

      const width = this.stage.clientWidth;
      const height = this.stage.clientHeight;
      const style = getComputedStyle(this.image);
      const px = parseFloat(style.paddingLeft) || 0;
      const py = parseFloat(style.paddingTop) || 0;
      const scale = Math.min(
        (width - px * 2) / this.image.naturalWidth,
        (height - py * 2) / this.image.naturalHeight
      );
      const iw = this.image.naturalWidth * scale;
      const ih = this.image.naturalHeight * scale;
      const ox = (width - iw) / 2;
      const oy = (height - ih) / 2;

      const rects = this.faces.map(face => ({
        x: ox + face.bounds[0] * iw,
        y: oy + face.bounds[1] * ih,
        w: face.bounds[2] * iw,
        h: face.bounds[3] * ih,
      }));

      // Soft radial focus halos and invisible click hotspots (zero rectangular frames)
      rects.forEach((rect, index) => {
        const face = this.faces[index];
        const isUnknown = face.status !== 'matched';
        const aura = document.createElement('div');
        aura.className = `face-aura${isUnknown ? ' unknown' : ''}`;
        aura.dataset.face = face.id;
        const diameter = Math.max(rect.w, rect.h) * 2.15;
        aura.style.left = `${rect.x + rect.w / 2}px`;
        aura.style.top = `${rect.y + rect.h / 2}px`;
        aura.style.width = `${diameter}px`;
        aura.style.height = `${diameter}px`;
        this.focusLayer.append(aura);

        const hotspot = document.createElement('button');
        hotspot.type = 'button';
        hotspot.className = 'face-hotspot';
        hotspot.dataset.face = face.id;
        hotspot.style.left = `${rect.x - rect.w * 0.1}px`;
        hotspot.style.top = `${rect.y - rect.h * 0.1}px`;
        hotspot.style.width = `${rect.w * 1.2}px`;
        hotspot.style.height = `${rect.h * 1.2}px`;
        hotspot.setAttribute('aria-label', `查看人物 ${index + 1}（${caption(face)}）档案`);
        hotspot.onclick = () => this.onSelect(face.id, true);
        this.layer.append(hotspot);
      });

      // Side name pills
      const buttons = this.faces.map((face, index) => {
        const isUnknown = face.status !== 'matched';
        const button = document.createElement('button');
        button.type = 'button';
        button.className = `face-label${isUnknown ? ' unknown' : ''}`;
        button.dataset.face = face.id;

        const number = document.createElement('span');
        number.className = 'face-label-number';
        number.textContent = String(index + 1);

        const name = document.createElement('span');
        name.className = 'face-label-name';
        name.textContent = caption(face);

        button.append(number, name);
        button.title = face.person?.display_title
          ? `${face.person.display_title} ${face.person.name}`
          : caption(face);
        button.setAttribute('aria-label', `人物 ${index + 1}，${caption(face)}，查看档案详情`);
        button.setAttribute('aria-controls', 'result');
        button.onclick = () => this.onSelect(face.id, true);
        this.layer.append(button);
        return button;
      });

      const positions = layout(
        width,
        height,
        rects,
        buttons.map(button => ({ w: button.offsetWidth, h: button.offsetHeight }))
      );

      this.lines.setAttribute('viewBox', `0 0 ${width} ${height}`);

      positions.forEach((position, index) => {
        const button = buttons[index];
        const face = this.faces[index];
        const isUnknown = face.status !== 'matched';

        if (!position) {
          const thumb = document.createElement('img');
          thumb.src = crop(this.image, face.bounds);
          thumb.alt = '';
          button.prepend(thumb);
          this.overflow.append(button);
          this.overflow.hidden = false;
          return;
        }

        button.style.left = `${position.x}px`;
        button.style.top = `${position.y}px`;

        const { start, end } = position.line;
        const path = document.createElementNS('http://www.w3.org/2000/svg', 'path');
        path.setAttribute('d', curvedPath(start, end));
        path.dataset.face = face.id;
        if (isUnknown) path.classList.add('unknown');
        this.lines.append(path);

        const halo = document.createElementNS('http://www.w3.org/2000/svg', 'circle');
        halo.setAttribute('cx', start.x.toFixed(1));
        halo.setAttribute('cy', start.y.toFixed(1));
        halo.setAttribute('r', '9.5');
        halo.dataset.face = face.id;
        halo.setAttribute('class', `face-anchor-halo${isUnknown ? ' unknown' : ''}`);
        this.lines.append(halo);

        const dot = document.createElementNS('http://www.w3.org/2000/svg', 'circle');
        dot.setAttribute('cx', start.x.toFixed(1));
        dot.setAttribute('cy', start.y.toFixed(1));
        dot.setAttribute('r', '3.6');
        dot.dataset.face = face.id;
        dot.setAttribute('class', `face-anchor-dot${isUnknown ? ' unknown' : ''}`);
        this.lines.append(dot);
      });

      this.select(this.active);
    }
  }

  root.FaceLabels = { layout, overlaps, caption, crop, View };
  if (typeof module !== 'undefined') module.exports = root.FaceLabels;
})(globalThis);

const { test } = require('node:test');
const assert = require('node:assert/strict');
const { layout, overlaps, caption } = require('../src/relay/web/face-labels.js');

function check(width, height, faces, sizes) {
  const results = layout(width, height, faces, sizes);
  const placed = results.filter(Boolean);
  for (const [index, label] of placed.entries()) {
    assert.ok(label.x >= 0 && label.y >= 0 && label.x + label.w <= width && label.y + label.h <= height);
    assert.ok(faces.every(face => !overlaps(label, face)), 'label obscures a face');
    assert.ok(placed.slice(index + 1).every(other => !overlaps(label, other)), 'labels overlap');
  }
  return results;
}
test('side placement, edge switching, and crowded fallback', () => {
  const sizes = [{ w: 120, h: 40 }];
  assert.ok(check(420, 400, [{ x: 280, y: 80, w: 130, h: 180 }], sizes)[0].x < 280);
  assert.equal(check(160, 140, [{ x: 0, y: 0, w: 160, h: 140 }], sizes)[0], null);
  const faces = [{ x: 40, y: 100, w: 70, h: 80 }, { x: 210, y: 100, w: 70, h: 80 }];
  assert.equal(check(400, 360, faces, [...sizes, ...sizes]).filter(Boolean).length, 2);
});
test('seed 42: mobile, wide photos and crowded groups keep all labels outside faces', () => {
  let seed = 42;
  const random = () => ((seed = (1664525 * seed + 1013904223) >>> 0) / 4294967296);
  for (let trial = 0; trial < 80; trial++) {
    const width = 240 + random() * 600, height = 300 + random() * 200;
    const faces = Array.from({ length: 1 + Math.floor(random() * 12) }, () => {
      const w = 25 + random() * 100, h = 35 + random() * 100;
      return { x: random() * (width - w), y: random() * (height - h), w, h };
    });
    check(width, height, faces, faces.map(() => ({ w: 75 + random() * 85, h: 40 })));
  }
});
test('uncertain identities use a status, never an unconfirmed name', () => {
  assert.equal(caption({ status: 'ambiguous', person: { name: '候选人' } }), '待核验');
  assert.equal(caption({ status: 'matched', person: { name: '人员甲' } }), '人员甲');
});

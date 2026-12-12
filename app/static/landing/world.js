// The landing page world: a site visit drawn as a 3D blueprint. Scrolling flies the camera
// through six sheets and plays a short example conversation.
//
// Performance: one renderer, a few thousand line segments, one instanced mesh, bloom at half
// resolution on desktop only, pixel ratio capped, the loop stops when the world is off-screen.
import * as THREE from 'three';
import { EffectComposer } from 'three/addons/postprocessing/EffectComposer.js';
import { RenderPass } from 'three/addons/postprocessing/RenderPass.js';
import { UnrealBloomPass } from 'three/addons/postprocessing/UnrealBloomPass.js';
import { OutputPass } from 'three/addons/postprocessing/OutputPass.js';
import { CSS2DRenderer, CSS2DObject } from 'three/addons/renderers/CSS2DRenderer.js';

const reduce = matchMedia('(prefers-reduced-motion: reduce)').matches;
const clamp = (v, a = 0, b = 1) => Math.max(a, Math.min(b, v));
const lerp = (a, b, t) => a + (b - a) * t;
const smooth = (t) => t * t * (3 - 2 * t);
const easeOut = (t) => 1 - Math.pow(1 - t, 3);
const easeIn = (t) => t * t * t;
const backOut = (t) => { const c = 1.7; return 1 + (c + 1) * Math.pow(t - 1, 3) + c * Math.pow(t - 1, 2); };
const band = (x, a, b) => clamp((x - a) / (b - a));
const esc = (s) => String(s ?? '').replace(/[&<>"]/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]));
const mmss = (s) => `${String(Math.floor(s / 60)).padStart(2, '0')}:${String(Math.floor(s % 60)).padStart(2, '0')}`;

const COL = { bg: 0x0B2747, line: 0xCFE8FF, soft: 0x6C9BCB, face: 0x3F86D1, fact: 0x5CF2B0, guess: 0xFFB547, bad: 0xFF5A5F, wish: 0xC3B2FF, stated: 0x9CC8EE, off: 0x8A9DB0 };
const KIND_TONE = { measured: 'fact', corrected: 'fact', stated: 'stated', wish: 'wish', guess: 'guess', hearsay: 'guess' };
const tone = (k) => KIND_TONE[k] || 'off';
const KIND_WORD = { measured: 'Measured', corrected: 'Corrected', stated: 'Stated', wish: 'Wish', guess: 'Guess', hearsay: 'Hearsay', suggestion: 'Suggestion', other_property: 'Not this house', other_person: 'Someone else' };
const kindWord = (k) => KIND_WORD[k] || String(k).replace(/_/g, ' ');

// ---------- Renderer, scene, camera ----------
const canvas = document.getElementById('gl');
const world = document.querySelector('.world');
let renderer;
try { renderer = new THREE.WebGLRenderer({ canvas, antialias: true, powerPreference: 'high-performance' }); }
catch (e) { document.body.classList.add('no-gl'); throw new Error('No WebGL here; the sheets still read without the drawing.'); }
const scene = new THREE.Scene();
scene.background = new THREE.Color(COL.bg);
scene.fog = new THREE.Fog(COL.bg, 38, 95);
const camera = new THREE.PerspectiveCamera(40, 1, 0.1, 400);
const labels = new CSS2DRenderer();
labels.domElement.style.position = 'absolute';
labels.domElement.style.inset = '0';
document.getElementById('labels').appendChild(labels.domElement);
const labelRoot = labels.domElement;

let composer = null, bloom = null, wide = true;

// ---------- Materials ----------
const lineMat = (color, opacity = 1) => new THREE.LineBasicMaterial({ color, transparent: true, opacity, depthWrite: false });
const faceMat = (color, opacity) => new THREE.MeshBasicMaterial({ color, transparent: true, opacity, side: THREE.DoubleSide, depthWrite: true, polygonOffset: true, polygonOffsetFactor: 1, polygonOffsetUnits: 1 });
const glowMat = (color, opacity) => new THREE.MeshBasicMaterial({ color, transparent: true, opacity, side: THREE.DoubleSide, depthWrite: false, blending: THREE.AdditiveBlending });

// Collects line segments, then builds one LineSegments. Sorting by height lets the house
// "plot" itself from the ground up.
class Lines {
  constructor() { this.s = []; }
  seg(a, b) { this.s.push([a, b]); return this; }
  poly(pts, closed = false) { for (let i = 0; i < pts.length - 1; i++) this.seg(pts[i], pts[i + 1]); if (closed) this.seg(pts[pts.length - 1], pts[0]); return this; }
  box(x0, y0, z0, x1, y1, z1) {
    const v = [[x0, y0, z0], [x1, y0, z0], [x1, y0, z1], [x0, y0, z1], [x0, y1, z0], [x1, y1, z0], [x1, y1, z1], [x0, y1, z1]];
    [[0, 1], [1, 2], [2, 3], [3, 0], [4, 5], [5, 6], [6, 7], [7, 4], [0, 4], [1, 5], [2, 6], [3, 7]].forEach(([a, b]) => this.seg(v[a], v[b]));
    return this;
  }
  rectZ(x0, x1, y0, y1, z, cross = false) { // a window or door on a wall facing z
    this.poly([[x0, y0, z], [x1, y0, z], [x1, y1, z], [x0, y1, z]], true);
    if (cross) { const xm = (x0 + x1) / 2, ym = (y0 + y1) / 2; this.seg([xm, y0, z], [xm, y1, z]).seg([x0, ym, z], [x1, ym, z]); this.seg([x0 - 0.12, y0 - 0.06, z], [x1 + 0.12, y0 - 0.06, z]); }
    return this;
  }
  rectX(z0, z1, y0, y1, x, cross = false) {
    this.poly([[x, y0, z0], [x, y0, z1], [x, y1, z1], [x, y1, z0]], true);
    if (cross) { const zm = (z0 + z1) / 2, ym = (y0 + y1) / 2; this.seg([x, y0, zm], [x, y1, zm]).seg([x, ym, z0], [x, ym, z1]); }
    return this;
  }
  circle(c, r, n = 32, plane = 'xz') {
    const pts = [];
    for (let i = 0; i <= n; i++) { const a = (i / n) * Math.PI * 2, u = Math.cos(a) * r, v = Math.sin(a) * r; pts.push(plane === 'xz' ? [c[0] + u, c[1], c[2] + v] : plane === 'xy' ? [c[0] + u, c[1] + v, c[2]] : [c[0], c[1] + u, c[2] + v]); }
    return this.poly(pts);
  }
  build(mat, sortY = false) {
    const s = sortY ? [...this.s].sort((p, q) => Math.min(p[0][1], p[1][1]) - Math.min(q[0][1], q[1][1]) || p[0][0] - q[0][0]) : this.s;
    const arr = new Float32Array(s.length * 6);
    s.forEach(([a, b], i) => arr.set([...a, ...b], i * 6));
    const g = new THREE.BufferGeometry();
    g.setAttribute('position', new THREE.BufferAttribute(arr, 3));
    const o = new THREE.LineSegments(g, mat);
    o.renderOrder = 2;
    return o;
  }
}
const edges = (geo, mat) => { const o = new THREE.LineSegments(new THREE.EdgesGeometry(geo, 20), mat); o.renderOrder = 2; return o; };

// ---------- Ground: an endless drafting grid that fades out ----------
const grid = new THREE.Mesh(new THREE.PlaneGeometry(400, 400), new THREE.ShaderMaterial({
  transparent: true, depthWrite: false,
  uniforms: { uCam: { value: new THREE.Vector3() }, uHole: { value: 0 }, uMinor: { value: new THREE.Color(0x2D5E8F) }, uMajor: { value: new THREE.Color(0x6FA3D6) } },
  vertexShader: 'varying vec3 vW; void main(){ vec4 w = modelMatrix * vec4(position,1.0); vW = w.xyz; gl_Position = projectionMatrix * viewMatrix * w; }',
  fragmentShader: `
    uniform vec3 uCam; uniform float uHole; uniform vec3 uMinor; uniform vec3 uMajor; varying vec3 vW;
    float gl1(vec2 p, float s, float w){ vec2 q = p / s; vec2 g = abs(fract(q - 0.5) - 0.5) / (fwidth(q) * w); return 1.0 - min(min(g.x, g.y), 1.0); }
    void main(){
      float minor = gl1(vW.xz, 1.0, 1.0), major = gl1(vW.xz, 5.0, 1.4);
      float d = length(vW.xz - uCam.xz);
      float fade = (1.0 - smoothstep(22.0, 78.0, d)) * (1.0 - smoothstep(14.0, 46.0, length(vW.xz)));
      float a = max(minor * 0.16, major * 0.42) * fade;
      vec2 h = step(vec2(-5.0, -4.0), vW.xz) * step(vW.xz, vec2(5.0, 4.0));
      a *= 1.0 - h.x * h.y * uHole;
      gl_FragColor = vec4(mix(uMinor, uMajor, major), a);
    }`,
}));
grid.rotation.x = -Math.PI / 2;
grid.renderOrder = -1;
scene.add(grid);

// A soft pool of light under the house.
const pool = new THREE.Mesh(new THREE.CircleGeometry(22, 48), new THREE.ShaderMaterial({
  transparent: true, depthWrite: false, blending: THREE.AdditiveBlending,
  vertexShader: 'varying vec2 vU; void main(){ vU = uv; gl_Position = projectionMatrix * modelViewMatrix * vec4(position,1.0); }',
  fragmentShader: 'varying vec2 vU; void main(){ float d = length(vU - 0.5) * 2.0; gl_FragColor = vec4(0.25, 0.5, 0.85, (1.0 - smoothstep(0.0, 1.0, d)) * 0.16); }',
}));
pool.rotation.x = -Math.PI / 2; pool.position.y = 0.01; pool.renderOrder = -1;
scene.add(pool);

// ---------- The house ----------
const EAVE_Y = 5.35, EAVE_Z = 4.5, PITCH = 28 * Math.PI / 180, RIDGE_Y = EAVE_Y + EAVE_Z * Math.tan(PITCH), RX = 5.4;
const house = new THREE.Group(); scene.add(house);
const hl = new Lines();
hl.box(-5, 0, -4, 5, 5.5, 4);
for (const x of [-5, 5]) hl.poly([[x, 5.5, 4], [x, RIDGE_Y - 0.12, 0], [x, 5.5, -4]]);
for (const z of [-EAVE_Z, EAVE_Z]) hl.seg([-RX, EAVE_Y, z], [RX, EAVE_Y, z]).seg([-RX, EAVE_Y - 0.18, z], [RX, EAVE_Y - 0.18, z]);
hl.seg([-RX, RIDGE_Y, 0], [RX, RIDGE_Y, 0]);
for (const x of [-RX, RX]) for (const z of [-EAVE_Z, EAVE_Z]) hl.seg([x, EAVE_Y, z], [x, RIDGE_Y, 0]).seg([x, EAVE_Y - 0.18, z], [x, EAVE_Y, z]);
// Front: door, windows
hl.rectZ(-1.9, -0.9, 0, 2.25, 4.01);
const door = new Lines().rectZ(0, 1, 0, 2.25, 0).rectZ(.12, .88, .2, 2, 0)
  .seg([.76, 1.1, .02], [.86, 1.1, .02]).build(lineMat(COL.line));
door.position.set(-1.9, 0, 4.02); house.add(door);
hl.rectZ(-2.2, -0.6, 2.25, 2.5, 4.01);
for (const [a, b] of [[-4.2, -2.8], [0.4, 1.8], [2.6, 4.0]]) hl.rectZ(a, b, 0.9, 2.2, 4.01, true);
for (const [a, b] of [[-4.2, -2.8], [-0.7, 0.7], [2.6, 4.0]]) hl.rectZ(a, b, 3.3, 4.6, 4.01, true);
for (const [a, b] of [[-3.6, -2.2], [1.6, 3.0]]) { hl.rectZ(a, b, 0.9, 2.2, -4.01, true); hl.rectZ(a, b, 3.3, 4.6, -4.01, true); }
for (const x of [-5.01, 5.01]) { hl.rectX(-2.5, -1.1, 3.3, 4.6, x, true); hl.rectX(1.1, 2.5, 0.9, 2.2, x, true); }
hl.box(-2.2, 0, 4, -0.6, 0.16, 4.7);
hl.box(2, 6.4, -1.7, 2.8, 9.1, -0.9).box(1.92, 8.95, -1.78, 2.88, 9.15, -0.82);
// Garage
hl.box(5, 0, -1, 10.5, 3, 4).box(4.95, 3, -1.25, 10.75, 3.28, 4.3);
hl.rectZ(5.8, 9.7, 0, 2.45, 4.01);
for (let y = 0.45; y < 2.45; y += 0.45) hl.seg([5.8, y, 4.02], [9.7, y, 4.02]);
// Ground: path, driveway, street
hl.poly([[-1.9, 0.01, 4.7], [-1.9, 0.01, 10.5], [-3.5, 0.01, 14]]).poly([[-0.6, 0.01, 4.7], [-0.6, 0.01, 10.5], [0.6, 0.01, 14]]);
hl.seg([5.6, 0.01, 4], [5.6, 0.01, 14]).seg([10, 0.01, 4], [10, 0.01, 14]);
const houseLines = hl.build(lineMat(COL.line, 0.95), true);
house.add(houseLines);

const street = new Lines();
street.seg([-60, 0.01, 14], [70, 0.01, 14]).seg([-60, 0.01, 19], [70, 0.01, 19]);
for (let x = -60; x < 70; x += 3) street.seg([x, 0.01, 16.5], [x + 1.5, 0.01, 16.5]);
house.add(street.build(lineMat(COL.soft, 0.55)));

// Property line, dash-dot like a real site plan.
const plotGeo = new THREE.BufferGeometry().setFromPoints([[-14, -11], [16, -11], [16, 13.4], [-14, 13.4], [-14, -11]].map(([x, z]) => new THREE.Vector3(x, 0.02, z)));
const plot = new THREE.Line(plotGeo, new THREE.LineDashedMaterial({ color: COL.soft, dashSize: 1.1, gapSize: 0.45, transparent: true, opacity: 0.7, depthWrite: false }));
plot.computeLineDistances(); house.add(plot);

// Faint faces so the drawing has volume and hides its own back lines.
const faces = faceMat(COL.face, 0.1);
const addFace = (geo, pos) => { const m = new THREE.Mesh(geo, faces); m.position.set(...pos); m.renderOrder = 0; house.add(m); return m; };
const exterior = addFace(new THREE.BoxGeometry(10, 5.5, 8), [0, 2.75, 0]);
exterior.material = faces.clone();
addFace(new THREE.BoxGeometry(5.5, 3, 5), [7.75, 1.5, 1.5]);
const roofLen = EAVE_Z / Math.cos(PITCH);
for (const side of [-1, 1]) {
  const m = addFace(new THREE.PlaneGeometry(RX * 2, roofLen), [0, (EAVE_Y + RIDGE_Y) / 2, side * EAVE_Z / 2]);
  m.rotation.x = side > 0 ? -(Math.PI / 2 - PITCH) : (Math.PI / 2 - PITCH);
}
const gable = new THREE.Shape([new THREE.Vector2(-4, 0), new THREE.Vector2(4, 0), new THREE.Vector2(0, RIDGE_Y - 5.6)]);
for (const x of [-5, 5]) { const m = addFace(new THREE.ShapeGeometry(gable), [x, 5.5, 0]); m.rotation.y = Math.PI / 2; }

// Trees, drawn as wire spheres.
const treeMat = lineMat(0x7FC8A9, 0.6);
for (const [x, z, r] of [[-9.5, -6.5, 1.7], [-11.5, 5.5, 1.4], [13, -7.5, 1.9], [-6.5, 10.5, 1.1]]) {
  const t = edges(new THREE.IcosahedronGeometry(r, 1), treeMat); t.position.set(x, 2 + r, z); house.add(t);
  house.add(new Lines().seg([x, 0, z], [x, 2.2, z]).build(treeMat));
}

// Dimension lines, only on the first sheet.
const dims = new THREE.Group(); scene.add(dims);
const dl = new Lines();
const tick = (p) => dl.seg([p[0] - 0.22, p[1], p[2] - 0.22], [p[0] + 0.22, p[1], p[2] + 0.22]);
dl.seg([-5, 0.02, 5.9], [5, 0.02, 5.9]); tick([-5, 0.02, 5.9]); tick([5, 0.02, 5.9]);
dl.seg([-5, 0.02, 4.1], [-5, 0.02, 6.2]).seg([5, 0.02, 4.1], [5, 0.02, 6.2]);
dl.seg([-6.6, 0, 4.6], [-6.6, RIDGE_Y, 4.6]).seg([-6.8, 0, 4.6], [-6.4, 0, 4.6]).seg([-6.8, RIDGE_Y, 4.6], [-6.4, RIDGE_Y, 4.6]);
dl.seg([-6.6, 0.02, -4], [-6.6, 0.02, 4]); tick([-6.6, 0.02, -4]); tick([-6.6, 0.02, 4]);
const dimLines = dl.build(lineMat(COL.soft, 0.9)); dims.add(dimLines);

// ---------- Roof tiles: beaver tails (the guess) and Frankfurt pans (the fact) ----------
const roofPt = (u, v, side) => { const z = side * (EAVE_Z - v * Math.cos(PITCH)), y = EAVE_Y + v * Math.sin(PITCH) + 0.04; return [u, y, z]; };
const beaver = new Lines(), pan = new Lines();
for (const side of [-1, 1]) {
  for (let v = 0.25, row = 0; v < roofLen - 0.15; v += 0.36, row++) {
    const off = row % 2 ? 0.17 : 0;
    for (let u = -RX + 0.05 + off; u < RX - 0.34; u += 0.34) {
      const pts = []; for (let k = 0; k <= 6; k++) { const a = Math.PI * (k / 6); pts.push(roofPt(u + 0.17 - Math.cos(a) * 0.16, v - Math.sin(a) * 0.17, side)); }
      beaver.poly(pts);
    }
  }
  for (let v = 0.3; v < roofLen - 0.1; v += 0.42) {
    const pts = []; for (let u = -RX; u <= RX + 0.001; u += 0.06) pts.push(roofPt(u, v + Math.sin(u * 10.5) * 0.07, side));
    pan.poly(pts);
  }
}
const beaverLines = beaver.build(lineMat(COL.guess, 0)), panLines = pan.build(lineMat(COL.fact, 0));
scene.add(beaverLines, panLines);

// The drone, its scan plane and the measured pitch.
const drone = new THREE.Group(); scene.add(drone);
const dmat = lineMat(COL.line, 1);
drone.add(edges(new THREE.BoxGeometry(0.6, 0.16, 0.6), dmat));
drone.add(new Lines().seg([-0.8, 0, -0.8], [0.8, 0, 0.8]).seg([-0.8, 0, 0.8], [0.8, 0, -0.8]).build(dmat));
const rotors = [];
for (const [x, z] of [[-0.8, -0.8], [0.8, 0.8], [-0.8, 0.8], [0.8, -0.8]]) {
  const r = new Lines().circle([0, 0, 0], 0.36, 20).seg([-0.36, 0, 0], [0.36, 0, 0]).build(dmat); r.position.set(x, 0.08, z); drone.add(r); rotors.push(r);
}
const scan = new THREE.Group(); scene.add(scan);
const scanPlane = new THREE.Mesh(new THREE.PlaneGeometry(11, 3.6), glowMat(COL.fact, 0.16)); scanPlane.rotation.y = Math.PI / 2; scanPlane.position.y = 6.6; scan.add(scanPlane);
scan.add(new Lines().poly([[0, 4.8, -5.5], [0, 8.4, -5.5], [0, 8.4, 5.5], [0, 4.8, 5.5]], true).build(lineMat(COL.fact, 0.9)));
const pitchL = new Lines();
pitchL.seg([-RX - 0.1, EAVE_Y, EAVE_Z], [-RX - 0.1, EAVE_Y, EAVE_Z - 2.6]);
const arcPts = []; for (let k = 0; k <= 24; k++) { const a = PITCH * k / 24; arcPts.push([-RX - 0.1, EAVE_Y + Math.sin(a) * 2.1, EAVE_Z - Math.cos(a) * 2.1]); }
pitchL.poly(arcPts);
const pitch = pitchL.build(lineMat(COL.fact, 0)); scene.add(pitch);
const pitchCount = pitch.geometry.attributes.position.count;

// ---------- Inside: floor, cellar, meter cabinet, fuse box (seen in x-ray) ----------
const inside = new Lines();
inside.box(-5, -2.6, -4, 5, 0, 4);
inside.poly([[-5, 2.75, -4], [5, 2.75, -4], [5, 2.75, 4], [-5, 2.75, 4]], true);
for (let i = 0; i < 9; i++) {
  const x = -4.6 + i * 0.3, y = -2.6 + i * 2.6 / 9;
  inside.seg([x, y, -3.9], [x, y, -2.85]);
  for (const z of [-3.9, -2.85]) inside.poly([[x, y, z], [x + 0.3, y, z], [x + 0.3, y + 2.6 / 9, z]]);
  if (i % 3 === 0) inside.seg([x, y, -2.85], [x, y + 0.9, -2.85]);
}
inside.seg([-4.6, -1.7, -2.85], [-1.9, 0.9, -2.85]).seg([-1.9, 0.9, -2.85], [-1.9, 0, -2.85]);
// The hallway frames the route to the stairs without obscuring the cutaway.
for (const x of [-2.4, -0.4]) {
  inside.seg([x, 0, 4], [x, 0, -2.5]).seg([x, 0, -2.5], [x, 2.75, -2.5]);
  inside.rectX(-1.6, -0.5, 0, 2.15, x);
}
inside.seg([-5, 0, 4], [-5, -2.6, 4]).seg([5, 0, 4], [5, -2.6, 4]);
const insideLines = inside.build(lineMat(COL.line, 0)); scene.add(insideLines);
const boiler = edges(new THREE.CylinderGeometry(0.45, 0.45, 1.7, 14), lineMat(COL.line, 0)); boiler.position.set(-2.6, -1.75, -2.8); scene.add(boiler);
const tank = edges(new THREE.CylinderGeometry(0.55, 0.55, 1.6, 14), lineMat(COL.line, 0)); tank.position.set(-1.0, -1.8, -2.9); scene.add(tank);
const hazard = (color, size, pos) => {
  const g = new THREE.Group(); g.position.set(...pos); scene.add(g);
  const geo = new THREE.BoxGeometry(...size);
  const face = new THREE.Mesh(geo, glowMat(color, 0)); const line = edges(geo, lineMat(color, 0));
  g.add(face, line); return { g, face, line };
};
const meter = hazard(COL.bad, [1.1, 1.5, 0.35], [2.0, -1.35, -3.75]);
const fuse = hazard(COL.guess, [0.5, 0.65, 0.3], [3.15, -1.2, -3.75]);
const asb = new Lines();
for (let x = 5; x < 10.75; x += 0.42) asb.seg([x, 3.3, -1.25], [Math.min(10.75, x + 1.4), 3.3, Math.min(4.3, -1.25 + 1.4 * 3.9)]);
const asbLines = asb.build(lineMat(COL.bad, 0)); scene.add(asbLines);

// ---------- People and the van ----------
const person = (color, jacket = false) => {
  const g = new THREE.Group(), wire = lineMat(color, 0.92), fill = faceMat(color, 0.24);
  const joint = (parent, x, y) => {
    const pivot = new THREE.Group();
    pivot.position.set(x, y, 0); parent.add(pivot); return pivot;
  };
  const part = (parent, geo, y, depth = 1) => {
    const mesh = new THREE.Mesh(geo, fill);
    mesh.add(edges(geo, wire)); mesh.position.y = y; mesh.scale.z = depth;
    parent.add(mesh); return mesh;
  };
  part(g, new THREE.CylinderGeometry(0.225, jacket ? 0.19 : 0.16, 0.56, 8), 1.13, 0.63);
  const head = joint(g, 0, 1.59);
  part(head, new THREE.IcosahedronGeometry(0.146, 0), 0).scale.y = 1.15;
  if (jacket) {
    part(head, new THREE.CylinderGeometry(.145, .16, .07, 8), .09);
    part(head, new THREE.BoxGeometry(.24, .018, .12), .06).position.z = .14;
    g.add(new Lines().seg([0, .86, .13], [0, 1.4, .15]).rectZ(.04, .135, 1.16, 1.26, .15).build(wire));
  } else {
    part(head, new THREE.DodecahedronGeometry(.1), .07).position.z = -.125;
    g.scale.setScalar(.96);
  }
  const limbs = [-1, 1].map(side => {
    const hip = joint(g, side * .105, .88), knee = joint(hip, 0, -.42);
    part(hip, new THREE.CylinderGeometry(.093, .073, .42, 5), -.21);
    part(knee, new THREE.CylinderGeometry(.074, .055, .39, 5), -.195);
    part(knee, new THREE.BoxGeometry(.135, .09, .235), -.415).position.z = .046;
    const arm = joint(g, side * .25, 1.36), elbow = joint(arm, 0, -.31);
    part(arm, new THREE.CylinderGeometry(.08, .061, .31, 5), -.155);
    part(elbow, new THREE.CylinderGeometry(.061, .046, .32, 5), -.16);
    return { side, hip, knee, arm, elbow };
  });
  g.userData = { limbs, head, stride: 0 };
  scene.add(g); return g;
};
const consultant = person(0xDDEEFF, true), owner = person(COL.wish);
const van = new THREE.Group(); scene.add(van);
const vl = new Lines();
vl.box(0, 0.38, -0.95, 3.5, 2.15, 0.95).box(3.5, 0.38, -0.95, 4.6, 1.55, 0.95);
vl.poly([[3.5, 1.55, 0.96], [3.5, 2.15, 0.96]]).rectZ(0.4, 3.1, 0.7, 1.9, 0.96).rectZ(3.65, 4.4, 0.85, 1.45, 0.96);
vl.seg([0, 1.15, 0.97], [4.6, 1.15, 0.97]);
van.add(vl.build(lineMat(COL.line, 1)));
const vfill = new THREE.Mesh(new THREE.BoxGeometry(3.5, 1.77, 1.9), faceMat(COL.face, 0.14)); vfill.position.set(1.75, 1.27, 0); van.add(vfill);
const wheels = [];
for (const x of [0.85, 3.7]) for (const z of [-0.97, 0.97]) {
  const w = new Lines().circle([0, 0, 0], 0.38, 18, 'xy').seg([-0.38, 0, 0], [0.38, 0, 0]).seg([0, -0.38, 0], [0, 0.38, 0]).build(lineMat(COL.line, 1));
  w.position.set(x, 0.38, z); van.add(w); wheels.push(w);
}
van.position.set(2.4, 0, 16.2);
const ring = new Lines().circle([0, 0, 0], 1, 64).build(lineMat(COL.fact, 0)); ring.position.set(4.4, 0.05, 16.2); scene.add(ring);

// Dust in the air, for depth.
const dustGeo = new THREE.BufferGeometry();
const dust = new Float32Array(700 * 3);
for (let i = 0; i < 700; i++) { dust[i * 3] = (Math.random() - 0.5) * 90; dust[i * 3 + 1] = Math.random() * 26; dust[i * 3 + 2] = (Math.random() - 0.5) * 90 - 8; }
dustGeo.setAttribute('position', new THREE.BufferAttribute(dust, 3));
const dustPts = new THREE.Points(dustGeo, new THREE.PointsMaterial({ color: 0x9CC8EE, size: 0.07, transparent: true, opacity: 0.55, depthWrite: false }));
scene.add(dustPts);

// ---------- Labels in the scene ----------
const label = (html, cls, pos) => {
  const el = document.createElement('div'); el.className = cls; el.innerHTML = html; el.style.opacity = '0';
  const o = new CSS2DObject(el); o.position.set(...pos); o.visible = false; scene.add(o); return o;
};
const show = (o, v) => { const on = v > 0.01; if (o.visible !== on) o.visible = on; const s = v.toFixed(2); if (o.element.style.opacity !== s) o.element.style.opacity = s; };
const setHTML = (o, html, cls) => { if (o.userData.html !== html) { o.element.innerHTML = html; o.userData.html = html; } if (cls && o.element.className !== cls) o.element.className = cls; };
const dialogue = document.querySelector('.dialogue');
const tileTag = label('', 'tag', [-0.5, RIDGE_Y + 1.5, 2.2]);
const pitchTag = label('28° pitch', 'tag t-fact', [-RX - 0.2, EAVE_Y + 1.6, EAVE_Z - 1.2]);
const meterTag = label('Replace cabinet', 'tag t-bad', [-0.6, -3.5, -2.4]);
const fuseTag = label('', 'tag t-guess', [1.2, -5.2, -0.6]);
const asbTag = label('Possible asbestos', 'tag t-bad', [6.4, 5.4, 2.6]);

// The consultant's phone, in hand. The panel on screen is what it shows.
const handPhone = new THREE.Mesh(new THREE.PlaneGeometry(0.17, 0.3), glowMat(0x9CC8EE, 0.95));
handPhone.position.set(0, -.36, 0); handPhone.rotation.x = 1.8;
consultant.userData.limbs[1].elbow.add(handPhone);
const flash = new THREE.Mesh(new THREE.SphereGeometry(1, 16, 12), glowMat(0xffffff, 0)); flash.position.copy(fuse.g.position); scene.add(flash);
ring.position.set(0, 0.05, 0);

// ---------- The story: a short example visit, played by the scroll ----------
// "at" is a position on the scroll in sheets. A line with a field flies into the phone and fills it.
KIND_TONE.open = 'guess'; KIND_WORD.open = 'Still open';
KIND_TONE.photo = 'fact'; KIND_WORD.photo = 'From the photo';
// Plain words for where an answer came from, shown next to it on the phone.
const source = (l) => l.warning || ({ photo: 'Seen in drone photo', measured: l.photo ? 'Read from photo' : 'Measured by drone', guess: 'Homeowner’s guess',
  wish: 'Homeowner wants', open: 'Photo needed' }[l.kind] || (l.who === 'owner' ? 'Homeowner said' : 'Consultant checked'));
const greetings = [
  { at: .3, who: 'consultant', text: 'Hello!' },
  { at: .43, who: 'owner', text: 'Hi! Come on in.' },
];
const STORY = [
  { at: 0.55, who: 'owner', text: 'We’d like solar and a heat pump.', field: 'interest', value: 'Solar and heat pump', kind: 'wish' },
  { at: 0.76, who: 'consultant', text: 'What heats the house now?' },
  { at: 0.93, who: 'owner', text: 'A gas boiler. It’s 22 years old.', field: 'heat', value: 'Gas boiler, 22 years', kind: 'stated' },
  { at: 1.16, who: 'owner', text: 'We use about 4,500 kWh a year.', field: 'use', value: '4,500 kWh a year', kind: 'stated' },
  { at: 1.48, who: 'consultant', text: 'What tiles do you have?' },
  { at: 1.75, who: 'owner', text: 'They’re beaver tails, I think.', field: 'tile', value: 'Beaver tail', kind: 'guess' },
  { at: 1.93, who: 'consultant', text: 'Let’s take a closer look.' },
  { at: 2.02, field: 'tile', value: 'Frankfurt pan', kind: 'photo', photo: 'roof', from: 'drone' },
  { at: 2.19, who: 'consultant', text: 'The drone says 28 degrees.', field: 'pitch', value: '28°', kind: 'measured' },
  { at: 2.43, who: 'consultant', text: 'Where’s the meter cabinet?' },
  { at: 2.63, who: 'owner', text: 'Downstairs. Follow me.' },
  { at: 2.93, who: 'consultant', text: 'I’ll photograph the boiler first.', photo: 'boiler' },
  { at: 3.15, who: 'consultant', text: 'This cabinet needs replacing.', field: 'meter', value: 'Needs replacing', kind: 'stated', photo: 'meter' },
  { at: 3.28, field: 'fuse', value: 'Rating hidden', kind: 'open' },
  { at: 3.38, who: 'owner', text: 'The garage roof is fibre cement from 1978.', field: 'garage', value: 'Fibre cement, 1978', kind: 'stated', warning: 'Check for asbestos' },
  { at: 3.53, who: 'consultant', text: 'I think we’ve got everything.' },
  { at: 3.84, who: 'consultant', text: 'Got it. 63 amps.', field: 'fuse', value: '63 A', kind: 'measured', photo: 'fuse' },
  { at: 4.19, who: 'owner', text: 'Thanks for coming by!' },
];
const FLY = [0.035, 0.12];
const PANEL = [
  ['Household', [['interest', 'Interested in'], ['heat', 'Heating today'], ['use', 'Electricity use']]],
  ['Roof', [['tile', 'Tile type'], ['pitch', 'Roof pitch'], ['garage', 'Garage roof']]],
  ['Electrics', [['meter', 'Meter cabinet'], ['fuse', 'Main fuse']]],
];
// Project the scene's wireframes once rather than rendering four extra cameras.
function thumbnail(object) {
  const vertices = object.geometry.attributes.position;
  const points = [], bounds = new THREE.Box2();
  for (let i = 0; i < vertices.count; i += 2) {
    const start = new THREE.Vector3().fromBufferAttribute(vertices, i);
    if (object === panLines && (start.z < 1 || start.z > 3 || Math.abs(start.x) > 1.6)) continue;
    for (const v of [start, new THREE.Vector3().fromBufferAttribute(vertices, i + 1)]) {
      const point = new THREE.Vector2(v.x - v.z * .42, -v.y + v.z * .48);
      bounds.expandByPoint(point); points.push(point);
    }
  }
  const center = bounds.getCenter(new THREE.Vector2()), size = bounds.getSize(new THREE.Vector2());
  const scale = Math.min(36 / size.x, 26 / size.y);
  const path = points.map((p, i) => {
    p.sub(center).multiplyScalar(scale);
    return `${i % 2 ? 'L' : 'M'}${(20 + p.x).toFixed(1)} ${(15 + p.y).toFixed(1)}`;
  }).join('');
  return `<path d="${path}" stroke-width="1"/>`;
}
const ICON = { roof: thumbnail(panLines), meter: thumbnail(meter.line), boiler: thumbnail(boiler), fuse: thumbnail(fuse.line) };
const subjects = { roof: new THREE.Vector3(0, 6.5, 2), meter: meter.g.position, boiler: boiler.position, fuse: fuse.g.position };
const photos = STORY.filter(l => l.photo);
const handheld = photos.filter(l => !l.from);
const fields = STORY.filter(l => l.field);
const sectionOf = Object.fromEntries(PANEL.flatMap(([name, entries]) => entries.map(([key]) => [key, name])));
const SLOTS = [['roof', 'Roof'], ['meter', 'Meter cabinet'], ['boiler', 'Boiler'], ['fuse', 'Main fuse']];

// Phone panel (HTML, crisp at any size).
const pp = document.getElementById('pp');
pp.innerHTML = `<header>Consultant’s phone<b id="pp-n"></b></header>
  <div class="recording">Listening<div class="wave">${Array.from({ length: 32 }, (_, i) => `<i style="height:${4 + (i * 7 % 16)}px;animation-delay:-${i * .13}s"></i>`).join('')}</div></div>
  <div class="pp-list">${PANEL.map(([sec, rows]) => `<div><h4>${sec}</h4>${rows.map(([k, t]) => `<div class="row" data-k="${k}"><span class="t">${t}</span><span class="v">Waiting</span></div>`).join('')}</div>`).join('')}
  </div>
  <div class="pp-gate"><big></big><p></p></div>
  <div class="pp-photos"><h4>Photos</h4><div class="slots">${SLOTS.map(([k, t]) => `<div class="slot" data-p="${k}"><svg viewBox="0 0 40 30">${ICON[k]}</svg><span>${t}</span></div>`).join('')}</div></div>`;
const slots = Object.fromEntries([...pp.querySelectorAll('.slot')].map(el => [el.dataset.p, { el, key: '' }]));
const handoff = document.querySelector('.handoff');
const finalAnswers = new Map(STORY.filter(l => l.field).map(l => [l.field, l]));
handoff.querySelector('dl').innerHTML = PANEL.flatMap(([, fields]) => fields)
  .filter(([key]) => ['heat', 'tile', 'pitch', 'garage', 'meter', 'fuse'].includes(key))
  .map(([key, name]) => {
    const { value, warning } = finalAnswers.get(key);
    return `<div><dt>${esc(name)}</dt><dd${warning ? ' class="warning"' : ''}>${esc(warning || value)}</dd></div>`;
  }).join('');
handoff.querySelector('.evidence').innerHTML = SLOTS.map(([k, name]) =>
  `<span><svg viewBox="0 0 40 30">${ICON[k]}</svg>${esc(name)}</span>`).join('');
const rows = Object.fromEntries([...pp.querySelectorAll('.row')].map(r => [r.dataset.k, { el: r, v: r.querySelector('.v'), key: '' }]));
const ppN = document.getElementById('pp-n'), gateBig = pp.querySelector('.pp-gate big'), gateP = pp.querySelector('.pp-gate p');
let ppMode = '', ppOn = -1, ppRecent = '';
function updatePanel(s) {
  const vis = band(s, 0.5, 0.58) * (1 - band(s, 4.3, 4.4)) * (1 - tracking);
  if (Math.abs(vis - ppOn) > 0.01) { pp.style.opacity = vis.toFixed(2); pp.style.visibility = vis > 0.01 ? 'visible' : 'hidden'; ppOn = vis; }
  let n = 0;
  const latest = fields.findLast(l => s >= l.at + FLY[1]);
  const section = sectionOf[latest?.field];
  const lastAt = [];
  for (const [k, r] of Object.entries(rows)) {
    const said = STORY.filter(l => l.field === k && s >= l.at + FLY[1]);
    const cur = said.at(-1), prev = said.length > 1 ? said.at(-2) : null;
    if (cur && cur.kind !== 'open') n++;
    if (cur && sectionOf[k] === section) lastAt.push([cur.at, k]);
    const key = cur ? `${cur.value}|${cur.kind}|${prev?.value || ''}` : '';
    if (key === r.key) continue;
    r.key = key;
    r.el.className = `row${cur ? ` on t-${tone(cur.kind)}` : ''}${r.el.classList.contains('recent') ? ' recent' : ''}`;
    r.v.innerHTML = cur ? `${prev && prev.value !== cur.value ? `<s>${esc(prev.value)}</s> ` : ''}${esc(cur.value)} <i>${esc(source(cur))}</i>` : 'Waiting';
    r.el.classList.toggle('t-bad', Boolean(cur?.warning));
    if (cur && !reduce) r.el.animate([{ opacity: .4 }, { opacity: 1 }], { duration: 320 });
  }
  for (const [k, sl] of Object.entries(slots)) {
    const got = STORY.some(l => l.photo === k && s >= l.at + FLY[1]);
    const need = !got && STORY.some(l => l.field === k && l.kind === 'open' && s >= l.at + FLY[1]);
    const key = got ? 'got' : need ? 'need' : '';
    if (key === sl.key) continue;
    sl.key = key; sl.el.className = `slot ${key}`;
    if (got && !reduce) sl.el.animate([{ transform: 'scale(1.25)' }, { transform: 'scale(1)' }], { duration: 450, easing: 'ease-out' });
  }
  const recent = lastAt.sort((a, b) => b[0] - a[0]).slice(0, wide ? 3 : 1).map(x => x[1]).join();
  if (recent !== ppRecent) { ppRecent = recent; const set = recent.split(','); for (const [k, r] of Object.entries(rows)) r.el.classList.toggle('recent', set.includes(k)); }
  setText(ppN, n ? `${n} saved` : '');
  const mode = s >= alertAt && s < 4.4 ? (s >= fuseSaved ? 'safe' : 'gate') : 'list';
  if (mode !== ppMode) {
    ppMode = mode;
    pp.className = `pp ${mode}`;
    if (mode === 'gate') { gateBig.textContent = 'One photo missing'; gateP.textContent = 'Photograph the main fuse rating.'; }
    if (mode === 'safe') { gateBig.textContent = 'Ready to leave'; gateP.textContent = 'All photos saved. Main fuse: 63\u00a0A.'; }
  }
  pp.classList.toggle('compact', !wide && mode === 'list' && !photos.some(l => s >= l.at && s < l.at + .26));
}
const setText = (node, t) => { if (node.textContent !== t) node.textContent = t; };

// Answers flying from the speaker into the phone.
const flights = [0, 1].map(() => {
  const o = label('', 'fly', [0, 0, 0]);
  const pts = new Float32Array(31 * 3);
  const g = new THREE.BufferGeometry(); g.setAttribute('position', new THREE.BufferAttribute(pts, 3));
  const wire = new THREE.Line(g, lineMat(COL.line, 0)); wire.renderOrder = 4; wire.frustumCulled = false; scene.add(wire);
  return { o, wire, pts, line: null };
});
const ndc = new THREE.Vector3(), from = new THREE.Vector3(), to = new THREE.Vector3(), mid = new THREE.Vector3(), tmp = new THREE.Vector3();
const curve = new THREE.QuadraticBezierCurve3(from, mid, to);
function screenToWorld(x, y, dist, out) {
  const r = canvas.getBoundingClientRect();
  ndc.set(((x - r.left) / r.width) * 2 - 1, -((y - r.top) / r.height) * 2 + 1, 0.5).unproject(camera);
  return out.copy(ndc).sub(camera.position).normalize().multiplyScalar(dist).add(camera.position);
}
function updateFlights(s) {
  const live = photos.filter(l => s > l.at + FLY[0] && s < l.at + FLY[1]);
  flights.forEach((f, i) => {
    const l = live[i];
    if (!l || !wide || reduce) { show(f.o, 0); f.wire.material.opacity = 0; return; }
    if (f.line !== l) {
      f.line = l;
      const color = l.photo ? 'fact' : tone(l.kind);
      setHTML(f.o, l.photo ? `<svg viewBox="0 0 40 30">${ICON[l.photo]}</svg>` : '•', `transfer t-${color}`);
      f.wire.material.color.setHex(COL[color]);
    }
    const u = band(s, l.at + FLY[0], l.at + FLY[1]), k = easeOut(u);
    if (l.photo) from.copy(subjects[l.photo]);
    else from.copy(l.who === 'owner' ? owner.position : consultant.position).y += 2.0;
    const target = slots[l.photo]?.el || rows[l.field]?.el || pp;
    // Land just left of the phone, at the row's height; the row lights up as the card fades.
    const rr = (target.offsetWidth ? target : pp).getBoundingClientRect(), edge = pp.getBoundingClientRect().left, cw = f.o.element.offsetWidth || 160;
    screenToWorld(edge - cw / 2 - 10, rr.top + rr.height / 2, camera.position.distanceTo(from) * 0.55, to);
    mid.copy(from).lerp(to, 0.5); mid.y += 2.2;
    curve.getPoint(k, tmp);
    f.o.position.copy(tmp);
    show(f.o, Math.min(1, u * 8, (1.06 - u) * 8));
    for (let j = 0; j <= 30; j++) { curve.getPoint(Math.min(k, j / 30), tmp); f.pts.set([tmp.x, tmp.y, tmp.z], j * 3); }
    f.wire.geometry.attributes.position.needsUpdate = true;
    f.wire.material.opacity = 0.5 * Math.min(1, (1.05 - u) * 6);
  });
}

// Who is where: keyframes on the scroll. Through the door, down the stairs, back out.
const P = { cDoor: [-2.6, 0, 6.6], oDoor: [-0.9, 0, 5.4], cVan: [5.9, 0, 14.95], hall: [-1.4, 0, 2.4], stTop: [-1.9, 0, -3.45], stBot: [-4.6, -2.6, -3.45] };
const PATH = {
  consultant: [[0.3, P.cDoor], [1.48, P.cDoor], [1.6, [-3.6, 0, 9.8]], [2.58, [-3.6, 0, 9.8]], [2.64, [-1.4, 0, 5.2]], [2.7, P.hall], [2.78, P.stTop], [2.86, P.stBot],
    [2.91, [-3.9, -2.6, -1.9]], [3.05, [-3.9, -2.6, -1.9]], [3.13, [0.9, -2.6, -2.5]],
    [3.49, [0.9, -2.6, -2.5]], [3.62, [-2.7, -2.6, -1.8]], [3.72, [-2.7, -2.6, -1.8]],
    [3.84, [3.1, -2.6, -2.45]], [4.01, [3.1, -2.6, -2.45]], [4.09, P.stBot], [4.15, P.stTop], [4.21, P.hall], [4.25, [-1.4, 0, 5.2]], [4.34, P.cVan]],
  owner: [[0.3, P.oDoor], [1.5, P.oDoor], [1.62, [-2.1, 0, 10.3]], [2.54, [-2.1, 0, 10.3]], [2.6, [-1.4, 0, 5.2]], [2.66, P.hall], [2.75, [-1.9, 0, -3.0]], [2.83, [-4.6, -2.6, -3.0]], [2.86, [-3.9, -2.6, -1.2]], [2.93, [0, -2.6, -1.2]],
    [3.92, [0, -2.6, -1.2]], [3.99, [-4.6, -2.6, -3.0]], [4.07, [-1.9, 0, -3.0]], [4.14, P.hall], [4.19, [-1.4, 0, 4.2]], [4.22, P.oDoor]],
};
function walk(fig, path, s) {
  let p = path[0][1], moving = false, dir = null;
  fig.userData.stride = 0;
  if (s >= path.at(-1)[0]) p = path.at(-1)[1];
  else for (let i = 0; i < path.length - 1; i++) {
    const [s0, a] = path[i], [s1, b] = path[i + 1];
    if (s >= s0 && s < s1) {
      const u = smooth((s - s0) / (s1 - s0));
      p = a.map((v, k) => lerp(v, b[k], u));
      dir = [b[0] - a[0], b[2] - a[2]];
      const steps = Math.round(Math.hypot(...dir) / .64);
      moving = steps > 0;
      fig.userData.stride = reduce ? 0 : Math.sin(u * steps * Math.PI);
      break;
    }
  }
  fig.position.set(...p);
  fig.userData.moving = moving;
  if (moving) fig.rotation.y = Math.atan2(...dir);
}
function pose(fig, other, s, lift, subject) {
  const { limbs, head, stride, moving } = fig.userData;
  const visitor = fig === consultant;
  const wave = !visitor && !reduce ? band(s, 4.18, 4.25) * (1 - band(s, 4.46, 4.56)) : 0;
  if (!moving) {
    const target = visitor && subject ? subject : other.position;
    fig.rotation.y = Math.atan2(target.x - fig.position.x, target.z - fig.position.z);
  }
  head.rotation.x = -.44 * band(s, 1.6, 1.78) * (1 - band(s, 2.34, 2.52));
  fig.position.y += Math.abs(stride) * .035;
  for (const { side, hip, knee, arm, elbow } of limbs) {
    const swing = side * stride;
    hip.rotation.x = swing * .48;
    knee.rotation.x = Math.max(0, -swing) * .45;
    arm.rotation.x = -swing * .32;
    arm.rotation.z = side * .09;
    elbow.rotation.x = -.23; elbow.rotation.z = 0;
    if (side === 1 && visitor) {
      arm.rotation.x = -.25 - lift * 1.12;
      elbow.rotation.x = -1.14 + lift * .6;
    } else if (side === 1 && wave) {
      arm.rotation.z += wave * 2.35;
      elbow.rotation.z = wave * (.7 + Math.sin(s * 66) * .45);
    }
  }
}

// ---------- Camera path: one key per sheet ----------
const KEYS = [
  { p: [25, 14, 29], t: [3.5, 3.2, 2], mob: { p: [24, 14, 29], t: [2, 3, 3] } },
  { p: [-4, 4, 21], t: [0.7, 2.1, 5], mob: { p: [-3, 5, 24], t: [-1.5, 2, 5] } },
  { p: [9, 16, 25], t: [3, 5.4, 3], mob: { p: [9, 16, 27], t: [0, 6, 3] } },
  { p: [14, 3, 17], t: [4, -0.6, -1], mob: { p: [13, 3, 16], t: [1, -1, -2] } },
  { p: [10, 2, 11], t: [3.5, -1.2, -2], mob: { p: [10, 2, 13], t: [1, -1.2, -1] } },
  { p: [26, 13, 30], t: [2, 2.6, 1] },
];
const vA = new THREE.Vector3(), vB = new THREE.Vector3(), tA = new THREE.Vector3(), tB = new THREE.Vector3(), look = new THREE.Vector3();
let pull = 1;
const fuseSaved = STORY.find(l => l.photo === 'fuse').at + FLY[1];
const alertAt = 3.64;
// Follow a few steps behind the visitors, then pull through the wall into the cutaway.
const follow = new THREE.CatmullRomCurve3([
  [-2, 3, 13], [-1.4, 1.8, 7], [-1.4, 1.7, 3], [-1.4, 1.6, -0.4], [-2, 1, -1.1], [-1.4, -.3, 4.2],
].map(p => new THREE.Vector3(...p)));
const focus = new THREE.CatmullRomCurve3([
  [-1.4, 1, 5], [-1.4, 1, 2], [-1.8, 1, -3], [-3.6, 0, -3.4], [-4, -1.5, -3.4], [-2.45, -1.5, -2.2],
].map(p => new THREE.Vector3(...p)));
let tracking = 0;
const followPoint = new THREE.Vector3();

// ---------- Sizing ----------
function resize() {
  const w = canvas.clientWidth, h = canvas.clientHeight;
  wide = w > 900;
  pull = w / h < 0.9 ? 1.55 : w / h < 1.3 ? 1.2 : 1;
  renderer.setPixelRatio(Math.min(devicePixelRatio, wide ? 1.6 : 1.35));
  renderer.setSize(w, h, false);
  camera.aspect = w / h;
  camera.fov = wide ? 40 : 50;
  if (wide) camera.setViewOffset(w, h, -w * 0.17, 0, w, h); else { camera.userData.yo = null; camera.clearViewOffset(); }
  camera.updateProjectionMatrix();
  labels.setSize(w, h);
  if (wide && !composer && !reduce) {
    composer = new EffectComposer(renderer);
    composer.addPass(new RenderPass(scene, camera));
    bloom = new UnrealBloomPass(new THREE.Vector2(w / 2, h / 2), 0.3, 0.32, 0.48);
    composer.addPass(bloom);
    composer.addPass(new OutputPass());
  }
  if (composer && wide) { composer.setPixelRatio(renderer.getPixelRatio()); composer.setSize(w, h); bloom.resolution.set(w / 2, h / 2); }
}
addEventListener('resize', resize);

// ---------- Scroll ----------
const N = KEYS.length - 1;
let sTarget = 0, sNow = 0, worldTop = 0, worldH = 1;
const bar = document.getElementById('bar');
const measure = () => { worldTop = world.offsetTop; worldH = world.offsetHeight; readScroll(); };
const readScroll = () => { sTarget = clamp((scrollY - worldTop) / (worldH - innerHeight)) * N; };
addEventListener('scroll', readScroll, { passive: true });
addEventListener('resize', measure);

// ---------- One frame ----------
let t0 = performance.now();
let greetingStep = -1;
let last = t0;
const home = new THREE.Vector3(), dp = new THREE.Vector3();
const ROOF_A = new THREE.Vector3(-6.5, 10.6, 1.4), ROOF_B = new THREE.Vector3(6.5, 10.6, 1.4);
const arc = (a, b, u, out) => out.copy(a).lerp(b, smooth(u)).setY(lerp(a.y, b.y, smooth(u)) + Math.sin(u * Math.PI) * 2.5);
function update(time, dt) {
  const T = reduce ? 7 : (time - t0) / 1000;
  sNow = reduce ? sTarget : sNow + (sTarget - sNow) * (1 - Math.exp(-dt * 5.5));
  const s = sNow;
  tracking = reduce ? 0 : smooth(band(s, 2.45, 2.65)) * (1 - smooth(band(s, 3.02, 3.14)));
  const next = tracking > .25 ? -1 : s >= 4.5 && s < 4.62 ? 4 : s >= 3.5 && s < alertAt ? 3 : Math.round(s);
  const alert = smooth(band(s, alertAt, 3.68)) * (1 - smooth(band(s, 3.78, 3.86)));
  canvas.style.filter = alert ? `brightness(${1 - alert * .48})` : '';
  if (next !== activeCard) {
    cards.forEach((card, i) => { card.hidden = i !== next; });
    handoff.hidden = next !== N;
    activeCard = next;
  }
  const w = (i) => clamp(1 - Math.abs(s - i));
  bar.style.transform = `scaleX(${(s / N).toFixed(4)})`;

  // Camera: fly between keys, hold near each sheet.
  const a = Math.min(N - 1, Math.floor(s));
  const f = a === 4 ? smooth(band(s, 4.02, 4.31)) : smooth(band(s - a, .18, .82));
  const K = (i) => (!wide && KEYS[i].mob) || KEYS[i];
  vA.fromArray(K(a).p); vB.fromArray(K(a + 1).p); tA.fromArray(K(a).t); tB.fromArray(K(a + 1).t);
  vA.lerp(vB, f); look.copy(tA.lerp(tB, f));
  const aerial = smooth(band(s, 1.56, 1.87)) * (1 - smooth(band(s, 2.22, 2.43)));
  const sweepOffset = 1 - 2 * smooth(band(s, 1.86, 2.04));
  vA.x += aerial * sweepOffset * 3;
  vA.y += aerial * 3;
  look.x += aerial * sweepOffset * 1.6;
  look.y += aerial * 1.6;
  const departing = smooth(band(s, 4.11, 4.31)) * (1 - smooth(band(s, 4.47, 4.67)));
  look.z += departing * 7;
  look.x += departing * 2;
  // Leave space between the fuse and the phone during the close-up.
  if (wide) look.x += 1.1 * smooth(band(s, 3.5, 3.72)) * (1 - smooth(band(s, 4, 4.17)));
  vA.z += departing * 8;
  const orbit = reduce ? 0 : Math.sin(T * 0.16) * 0.16 * w(0) + Math.sin(T * 0.11) * 0.03;
  vA.sub(look).multiplyScalar(pull).applyAxisAngle(THREE.Object3D.DEFAULT_UP, orbit).add(look);
  vA.y += reduce ? 0 : Math.sin(T * 0.4) * 0.12;
  if (tracking) {
    const progress = band(s, 2.6, 2.92);
    vA.lerp(follow.getPoint(progress, followPoint), tracking);
    look.lerp(focus.getPoint(progress, followPoint), tracking);
    if (!wide) vA.z += 4 * smooth(band(s, 2.85, 2.92)) * tracking;
  }
  camera.position.copy(vA); camera.lookAt(look);
  if (wide) {
    const cw = canvas.clientWidth, ch = canvas.clientHeight;
    const xo = Math.round(-cw * 0.17 * (1 - tracking));
    if (camera.view.offsetX !== xo) camera.setViewOffset(cw, ch, xo, 0, cw, ch);
  } else {
    const ch = canvas.clientHeight, cw = canvas.clientWidth;
    const yo = Math.round(ch * (-0.22 * w(0) - 0.04 * (w(1) + w(2) + w(3) + w(4))) * (1 - tracking));
    if (yo !== camera.userData.yo) { camera.userData.yo = yo; camera.setViewOffset(cw, ch, 0, yo, cw, ch); camera.updateProjectionMatrix(); }
  }
  camera.updateMatrixWorld();
  grid.material.uniforms.uCam.value.copy(camera.position);

  // Sheet 1: the house plots itself; the consultant arrives.
  const draw = reduce ? 1 : easeOut(Math.max(clamp((T - .2) / 2.8), band(s, 0, .3)));
  houseLines.geometry.setDrawRange(0, Math.floor(houseLines.geometry.attributes.position.count * draw / 2) * 2);
  dimLines.material.opacity = 0.32 * w(0) * draw;
  const arrival = reduce ? 1 : Math.max(smooth(band(T, .5, 2.7)), smooth(band(s, 0, .22)));
  const drive = easeIn(band(s, 4.34, 4.55));
  van.position.x = 2.4 - 26 * (1 - arrival) + drive * 45;
  wheels.forEach(wh => { wh.rotation.z = -(van.position.x - 2.4) / .38; });
  const welcome = reduce ? 1 : Math.max(band(T, 4.6, 5.9), band(s, .15, .3));
  const opening = Math.max(band(welcome, 0, .35) * (1 - band(s, .4, .6)),
    band(s, 2.5, 2.61) * (1 - band(s, 2.78, 2.86)), band(s, 4.1, 4.18) * (1 - band(s, 4.28, 4.4)));
  door.rotation.y = smooth(opening) * Math.PI * .49;
  door.material.opacity = draw * (1 - tracking * .7);

  // People
  if (s < 0.3) {
    const u = reduce ? 1 : Math.max(band(T, 2.8, 6.2), band(s, .1, .3)), u1 = smooth(clamp(u * 2)), u2 = smooth(clamp(u * 2 - 1));
    const p = u < 0.5 ? [lerp(P.cVan[0], -1.2, u1), 0, lerp(P.cVan[2], 11.6, u1)] : [lerp(-1.2, P.cDoor[0], u2), 0, lerp(11.6, P.cDoor[2], u2)];
    const moving = u > 0 && u < 1;
    consultant.position.set(...p);
    consultant.userData.moving = moving;
    consultant.userData.stride = Math.sin(u * Math.PI * 14);
    owner.userData.moving = false; owner.userData.stride = 0;
    consultant.rotation.y = moving ? (u < 0.5 ? Math.atan2(-1.2 - P.cVan[0], 11.6 - P.cVan[2]) : Math.atan2(P.cDoor[0] + 1.2, P.cDoor[2] - 11.6)) : Math.PI * 0.85;
    const stepOut = smooth(band(welcome, .35, 1));
    owner.position.set(lerp(-1.4, P.oDoor[0], stepOut), 0, lerp(3.7, P.oDoor[2], stepOut));
    owner.userData.stride = Math.sin(stepOut * Math.PI * 3);
  } else { walk(consultant, PATH.consultant, s); walk(owner, PATH.owner, s); }
  const capture = handheld.find(l => s >= l.at - .02 && s < l.at + .12);
  const lift = capture ? smooth(band(s, capture.at - .02, capture.at + .02)) *
    (1 - smooth(band(s, capture.at + .085, capture.at + .12))) : 0;
  pose(consultant, owner, s, lift, capture && subjects[capture.photo]); pose(owner, consultant, s, 0);
  consultant.visible = arrival >= .999 && s < 4.34;

  const shot = !reduce && photos.find(l => s >= l.at - .025 && s < l.at + .07);
  const pauseSpeech = s >= alertAt && s < fuseSaved;
  // Arrival and scrolling advance the same greeting; neither can restart it.
  const timedStep = reduce || T < 6.2 ? -1 : T < 8 ? 0 : T < 10 ? 1 : greetings.length;
  const scrollStep = s >= STORY[0].at ? greetings.length : greetings.findLastIndex(l => s >= l.at);
  greetingStep = Math.max(greetingStep, timedStep, scrollStep);
  const greeting = greetings[greetingStep];
  const line = pauseSpeech ? null : greeting || STORY.findLast(l => l.text && s >= l.at && s < l.at + 0.24);
  if (line !== currentLine) {
    currentLine = line;
    dialogue.hidden = !line;
    if (line) {
      dialogue.dataset.speaker = line.who;
      dialogue.firstElementChild.textContent = line.who === 'owner' ? 'Homeowner' : 'Consultant';
      dialogue.lastElementChild.textContent = line.text;
    }
  }
  updatePanel(s);

  // Sheet 3: the drone leaves the van, scans the roof, a guess becomes a fact.
  home.set(van.position.x + 1.75, 2.32, van.position.z);
  const up = band(s, 1.62, 1.8), sweep = band(s, 1.86, 2.04), back = band(s, 2.32, 2.5);
  if (back > 0) arc(ROOF_A, home, back, dp);
  else if (sweep > 0) dp.copy(ROOF_B).lerp(ROOF_A, smooth(sweep));
  else if (up > 0) arc(home, ROOF_B, up, dp);
  else dp.copy(home);
  const airborne = up > 0 && back < 1;
  drone.position.copy(dp); if (airborne) drone.position.y += Math.sin(T * 2) * 0.1;
  updateFlights(s);
  rotors.forEach((r, i) => { r.rotation.y = airborne ? T * (14 + i) : 0.4 * i; });
  const scanOn = band(sweep, 0, 0.08) * (1 - band(sweep, 0.92, 1));
  scan.position.x = dp.x; scan.visible = scanOn > 0.01;
  scanPlane.material.opacity = 0.16 * scanOn; scan.children[1].material.opacity = 0.9 * scanOn;
  const roofVis = clamp(w(2) * 1.8), guessOn = band(s, 1.84, 1.9), flip = smooth(band(s, 2.13, 2.19));
  beaverLines.material.opacity = guessOn * (1 - flip) * roofVis * 0.95;
  panLines.material.opacity = flip * Math.max(roofVis, s > 2 ? 0.28 : 0) * 0.95;
  pitch.geometry.setDrawRange(0, Math.ceil(pitchCount * band(s, 2.28, 2.38) / 2) * 2);
  pitch.material.opacity = roofVis;
  setHTML(tileTag, flip < 0.5 ? 'Beaver tail?' : 'Frankfurt pan', `tag ${flip < 0.5 ? 't-guess' : 't-fact'}`);
  const labelRoom = !shot && !currentLine ? 1 : 0;
  show(tileTag, labelRoom * roofVis * guessOn * (1 - band(s, 2.24, 2.3)));
  show(pitchTag, labelRoom * roofVis * band(s, 2.3, 2.36) * (1 - tracking));

  // Sheets 4 and 5: x-ray. They walk in, down to the cellar, and back out.
  const X = smooth(band(s, 2.6, 2.7)) * (1 - smooth(band(s, 4.21, 4.32)));
  grid.material.uniforms.uHole.value = X;
  const cabinetFocus = band(s, 3, 3.12) * (1 - band(s, 3.31, 3.4));
  exterior.material.opacity = .1 * draw * (1 - X);
  exterior.material.depthWrite = X < .2;
  faces.opacity = .1 * draw * (1 - X * .5);
  faces.depthWrite = X < .8;
  houseLines.material.opacity = .95 - X * .55 - cabinetFocus * .25;
  insideLines.material.opacity = X * 0.9; boiler.material.opacity = X * 0.8; tank.material.opacity = X * 0.8;
  const pulse = 0.6 + 0.4 * Math.sin(T * 4.2);
  const mOn = X * band(s, 3.05, 3.12), fOn = X * band(s, 3.26, 3.3), aOn = X * band(s, 3.38, 3.42);
  boiler.material.color.setHex(shot?.photo === 'boiler' ? COL.fact : COL.line);
  meter.line.material.color.setHex(shot?.photo === 'meter' ? COL.fact : COL.bad);
  const fixed = s >= fuseSaved;
  meter.line.material.opacity = mOn; meter.face.material.opacity = 0.28 * mOn * pulse;
  fuse.line.material.color.setHex(fixed ? COL.fact : COL.guess); fuse.face.material.color.setHex(fixed ? COL.fact : COL.guess);
  fuse.line.material.opacity = fOn; fuse.face.material.opacity = 0.3 * fOn * (fixed ? 1 : pulse);
  asbLines.material.opacity = aOn * (0.45 + 0.5 * pulse);
  // Once the phone takes over (gate, safe) it carries the message; the tags step back.
  show(meterTag, labelRoom * mOn * (1 - fOn));
  show(asbTag, labelRoom * aOn * (1 - band(s, 3.58, 3.68)));
  setHTML(fuseTag, 'Rating hidden', 'tag t-guess'); show(fuseTag, labelRoom * fOn * (1 - aOn));
  const fl = band(s, 3.86, 3.95);
  flash.material.opacity = fl > 0 && fl < 1 ? (1 - fl) * 0.7 : 0; flash.scale.setScalar(0.3 + fl * 2.6);
  const rk = band(s, 3.94, 4.12);
  ring.scale.setScalar(1 + easeOut(rk) * 13); ring.material.opacity = rk > 0 && rk < 1 ? (1 - rk) * 0.9 : 0;

  dustPts.rotation.y = T * 0.006;
}

function render() { if (composer && wide) composer.render(); else renderer.render(scene, camera); labels.render(scene, camera); keepInView(); }
// Labels stay clear of the text cards, and inside the screen on phones.
const cards = [...document.querySelectorAll('.sheet')];
let activeCard, currentLine;
// Pin captions only when the renderer is available. Otherwise keep the readable scroll layout.
document.querySelector('.stage').append(document.querySelector('.sheets'));
const speechAnchor = new THREE.Vector3();
function placeDialogue(phone, card) {
  const person = currentLine.who === 'owner' ? owner : consultant;
  const width = canvas.clientWidth, height = canvas.clientHeight;
  const bw = dialogue.offsetWidth, bh = dialogue.offsetHeight;
  speechAnchor.copy(person.position);
  speechAnchor.y += 1.85;
  speechAnchor.project(camera);
  const x = (speechAnchor.x + 1) * width / 2, y = (1 - speechAnchor.y) * height / 2;
  const heroAbove = !wide && activeCard === 0 && card;
  const bottom = !wide && card && !heroAbove ? card.top - 16 : height - 36;
  const above = y - bh - 14;
  // Keep the tail on the speaker. If the phone blocks the space above, try below their feet.
  speechAnchor.copy(person.position).project(camera);
  const below = (1 - speechAnchor.y) * height / 2 + 14;
  const fit = (top) => {
    let left = 12, right = width - 12;
    if (phone && top < phone.bottom + 10 && top + bh > phone.top - 10) right = phone.left - 12;
    if (wide && card && top < card.bottom + 10 && top + bh > card.top - 10) left = card.right + 12;
    if (right - left < bw || top < (heroAbove ? card.bottom + 10 : 76) || top + bh > bottom) return null;
    return Math.max(left, Math.min(x - bw / 2, right - bw));
  };
  let top = above, left = fit(top);
  if (left === null || x < left || x > left + bw) {
    const alt = fit(below);
    if (alt !== null) { left = alt; top = below; }
  }
  if (left === null) {
    top = bottom - bh;
    left = fit(top) ?? (width - bw) / 2;
  }
  dialogue.classList.toggle('below', top === below);
  dialogue.classList.toggle('detached', x < left || x > left + bw || (top !== above && top !== below));
  dialogue.style.setProperty('--tip', `${Math.max(15, Math.min(bw - 15, x - left))}px`);
  dialogue.style.transform = `translate(${Math.round(left)}px,${Math.round(top)}px)`;
}
function keepInView() {
  const W = canvas.clientWidth, pad = 6, boxes = [];
  const caption = cards[activeCard]?.getBoundingClientRect();
  if (caption?.height) boxes.push(caption);
  const ph = ppOn > 0.01 ? pp.getBoundingClientRect() : null;
  if (currentLine) {
    placeDialogue(ph, boxes[0]);
    boxes.push(dialogue.getBoundingClientRect());
  }
  for (const el of labelRoot.children) {
    const off = el.style.display === 'none' || !(parseFloat(el.style.opacity) > 0);
    const [dx0, dy0] = (el.dataset.d || '0,0').split(',').map(Number);
    let dx = 0, dy = 0, hide = false;
    if (!off) {
      const r = el.getBoundingClientRect(), L = r.left - dx0, R = r.right - dx0, T = r.top - dy0, B = r.bottom - dy0;
      if (!wide) dx = Math.round(L < pad ? pad - L : R > W - pad ? Math.max(pad - L, W - pad - R) : 0);
      for (const c of boxes) if (L + dx < c.right && R + dx > c.left && T < c.bottom && B > c.top) { dy = Math.round(c.top - 8 - B); if (T + dy < 64) hide = true; }
      if (ph && el.classList.contains('tag') && !el.classList.contains('say') && L + dx < ph.right && R + dx > ph.left && T + dy < ph.bottom && B + dy > ph.top) hide = true;
    }
    const d = `${dx},${dy}`;
    if (d !== (el.dataset.d || '0,0')) { el.style.translate = dx || dy ? `${dx}px ${dy}px` : ''; el.dataset.d = d; }
    if (el.classList.contains('tucked') !== hide) el.classList.toggle('tucked', hide);
  }
}

let running = false, raf = 0, clockOffset = 0, inView = true;
function loop(now) {
  raf = requestAnimationFrame(loop);
  // Throttle idle redraws, but keep scrolling responsive.
  if (Math.abs(sNow - sTarget) < .0001 && now - last < (reduce ? 120 : wide ? 32 : 48)) return;
  const dt = Math.min(0.05, (now - last) / 1000); last = now;
  update(now + clockOffset, dt); render();
}
const start = () => { if (!running && inView && !document.hidden) { running = true; last = performance.now(); raf = requestAnimationFrame(loop); } };
const stop = () => { running = false; cancelAnimationFrame(raf); };
new IntersectionObserver(([e]) => {
  inView = e.isIntersecting;
  if (inView) start(); else stop();
}).observe(world);
document.addEventListener('visibilitychange', () => (document.hidden ? stop() : start()));

// ---------- How we know it works: the practice visits with hidden traps ----------
const TRAP_WORDS = {
  asbestos_roof: 'Asbestos in an old roof', old_meter_cabinet: 'An outdated meter cabinet', hidden_main_fuse: 'Main fuse behind a closed cover',
  photo_contradicts_talk: 'A photo that contradicts the talk', other_property: 'Talk about a different house', homeowner_corrected: 'The homeowner corrects themselves',
  guess_then_measured: 'A guess, measured later', lookalike_number: 'Two numbers that look alike', glare_unreadable: 'A photo too blurry to read',
  suggestion_not_fact: 'A suggestion, not a fact', never_discussed: 'Something nobody mentioned', late_change: 'A change of mind at the end',
};
async function loadContent() {
  try {
    const r = await fetch('/api/lab/synth');
    if (!r.ok) throw new Error('no run');
    const d = await r.json();
    const kinds = Object.entries(d.by_trap).map(([k, [hit, n]]) => ({ k, hit, n })).sort((a, b) => (a.hit < a.n) - (b.hit < b.n) || b.n - a.n);
    const hit = kinds.reduce((t, x) => t + x.hit, 0), n = kinds.reduce((t, x) => t + x.n, 0), visits = d.visits.length;
    const fields = d.visits.reduce((t, v) => t + Object.values(v.counts).reduce((a, b) => a + b, 0), 0);
    document.getElementById('grade-h').textContent = `Test results · ${visits} simulated visits`;
    document.getElementById('grade-text').textContent = `${hit} of ${n} planted issues caught.`;
    document.getElementById('traps').innerHTML = kinds.map(x => `<li class="${x.hit === x.n ? 'ok' : 'miss'}"><span>${esc(TRAP_WORDS[x.k] || x.k.replace(/_/g, ' '))}</span><b>${x.hit} of ${x.n}</b></li>`).join('');
    document.getElementById('grade-note').textContent = `${fields} fields · ${Math.round(d.accuracy * 100)}% correct · ${d.invented} unsupported answers`;
    document.getElementById('results').hidden = false;
  } catch { /* Omit optional results when no scores are available. */ }
}

document.querySelector('.replay').addEventListener('click', event => {
  event.preventDefault();
  history.replaceState(null, '', '#top');
  scrollTo({ top: worldTop, behavior: 'instant' });
  sNow = sTarget = clockOffset = 0;
  greetingStep = -1;
  t0 = last = performance.now();
  update(t0, 0); render();
  document.querySelector('.hero .btn').focus({ preventScroll: true });
});

resize(); measure();
sNow = sTarget;
loadContent();
start();
if (reduce) { update(performance.now(), 0); render(); }

// Test hook: jump to a point in the story and draw it at once.
window.__world = {
  go(s, extraSeconds = 0) {
    scrollTo({ top: worldTop + (s / N) * (worldH - innerHeight), behavior: 'instant' });
    readScroll(); sNow = sTarget;
    clockOffset = 5000 + extraSeconds * 1000;
    update(performance.now() + clockOffset, 0); render();
  },
};

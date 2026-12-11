// SVG para Pin 3D — lógica da interface.
// Fala com o Python por window.pywebview.api (ver main.py, classe Api).
import * as THREE from 'three';
import { OrbitControls } from './vendor/OrbitControls.js';
import { t, setLang, getLang, translateDom } from './i18n.js';

const $ = (s) => document.querySelector(s);
const $$ = (s) => [...document.querySelectorAll(s)];

// ------------------------------------------------------------------ configuração
const FIELDS = [
  { key: 'base_mm',          group: 'heights', min: 0.6, max: 8,   step: 0.1, def: 2.5 },
  { key: 'relief_mm',        group: 'heights', min: 0,   max: 5,   step: 0.1, def: 1 },
  { key: 'size_mm',          group: 'size',    min: 10,  max: 120, step: 1,   def: 40 },
  { key: 'hole_diameter_mm', group: 'hole',    min: 0,   max: 25,  step: 0.5, def: 8 },
  { key: 'hole_depth_mm',    group: 'hole',    min: 0,   max: 4,   step: 0.1, def: 1 },
];
const COLORS = { floor: 0x8e959e, relief: 0xf08a24, hole: 0xd94848 };

// Atalhos padrão (ação → tecla). Formato: "Ctrl+Shift+S", "1", "F", "Tab"...
const DEFAULT_KEYS = {
  tool_chao: '1', tool_relevo: '2', tool_ignorar: '3',
  toggle_view: 'V', fit: 'F', center_hole: 'C',
  open: 'Ctrl+O', export_3mf: 'Ctrl+S', export_stl: 'Ctrl+Shift+S',
};
const ACTIONS = {
  tool_chao: () => setTool('chao'),
  tool_relevo: () => setTool('relevo'),
  tool_ignorar: () => setTool('ignorar'),
  toggle_view: () => S.doc && setView(S.view === '2d' ? '3d' : '2d'),
  fit: () => (S.view === '2d' ? fit2D() : fit3D()),
  center_hole: () => centerHole(),
  open: () => openDialog(),
  export_3mf: () => doExport('3mf'),
  export_stl: () => doExport('stl'),
};

// ------------------------------------------------------------------ estado
const S = {
  api: null,
  doc: null,              // { name, bounds, shapes[] }
  states: [],             // 'chao' | 'relevo' | 'ignorar' por forma
  tool: 'relevo',
  params: Object.fromEntries(FIELDS.map((f) => [f.key, f.def])),
  hole: null,             // [x, y] em coordenadas do SVG, ou null = centro automático
  build: null,            // última resposta de api.build
  buildError: null,
  loadWarnings: [],
  view: '2d',
  vb: null,               // viewBox atual do 2D
  keys: { ...DEFAULT_KEYS },
  sideWidth: null,
};

// ------------------------------------------------------------------ util
let toastTimer;
function toast(msg, isError = false) {
  const el = $('#toast');
  el.textContent = msg;
  el.classList.toggle('error', isError);
  el.classList.remove('hidden');
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => el.classList.add('hidden'), isError ? 6000 : 3500);
}
const fmt = (n, d = 1) => {
  const s = Number(n).toFixed(d);
  return getLang() === 'pt' ? s.replace('.', ',') : s;
};
function saveSettings() {
  S.api?.settings_save({ lang: getLang(), keys: S.keys, sideWidth: S.sideWidth });
}

// ------------------------------------------------------------------ idioma
function applyLanguage(lang) {
  setLang(lang);
  document.documentElement.lang = lang === 'pt' ? 'pt-BR' : 'en';
  translateDom();
  for (const f of FIELDS) {
    $(`label[for="n-${f.key}"]`).textContent = t(`f_${f.key}`);
    $(`#r-${f.key}`).setAttribute('aria-label', t(`f_${f.key}`));
  }
  $$('.lang-seg button').forEach((b) => b.classList.toggle('on', b.dataset.lang === lang));
  renderFileName();
  renderDims();
  setView(S.view);
  renderKeyList();
  if ($('#presetsDd').classList.contains('open')) refreshPresets();
}

async function changeLanguage(lang) {
  applyLanguage(lang);
  if (!S.api) return;
  await S.api.settings_save({ lang, keys: S.keys, sideWidth: S.sideWidth });
  if (S.doc) {  // avisos vindos do Python no novo idioma
    S.loadWarnings = await S.api.load_warnings();
    renderWarnings();
    scheduleBuild(0);
  }
}

// ------------------------------------------------------------------ campos
function buildFields() {
  for (const f of FIELDS) {
    const wrap = document.createElement('div');
    wrap.className = 'field';
    wrap.innerHTML = `
      <label for="n-${f.key}"></label>
      <div class="num"><input type="number" id="n-${f.key}" step="${f.step}" min="0"><span class="unit">mm</span></div>
      <input type="range" id="r-${f.key}" min="${f.min}" max="${f.max}" step="${f.step}">`;
    $(`.fields[data-group="${f.group}"]`).appendChild(wrap);
    const num = wrap.querySelector('input[type=number]');
    const range = wrap.querySelector('input[type=range]');
    range.addEventListener('input', () => setParam(f.key, parseFloat(range.value)));
    num.addEventListener('input', () => {
      const v = parseFloat(num.value.replace(',', '.'));
      if (Number.isFinite(v) && v >= 0) setParam(f.key, v, { fromNumber: true });
    });
    num.addEventListener('blur', () => syncField(f.key));
  }
  FIELDS.forEach((f) => syncField(f.key));
}

function syncField(key, { skipNumber = false } = {}) {
  const f = FIELDS.find((x) => x.key === key);
  const v = S.params[key];
  const range = $(`#r-${key}`);
  range.value = v;
  range.style.setProperty('--p', `${(Math.min(Math.max(v, f.min), f.max) - f.min) / (f.max - f.min) * 100}%`);
  if (!skipNumber) $(`#n-${key}`).value = +v.toFixed(2);
}

function setParam(key, value, { fromNumber = false } = {}) {
  S.params[key] = value;
  syncField(key, { skipNumber: fromNumber });
  if (key.startsWith('hole')) drawHole();
  scheduleBuild();
}

function applyParams(params) {
  for (const f of FIELDS) {
    if (Number.isFinite(params[f.key])) S.params[f.key] = params[f.key];
    syncField(f.key);
  }
  drawHole();
  scheduleBuild();
}

// ------------------------------------------------------------------ carregar SVG
function renderFileName() {
  const el = $('#fileName');
  el.textContent = S.doc ? t('file_info', { name: S.doc.name, n: S.doc.shapes.length }) : t('no_file');
  el.title = S.doc ? S.doc.name : '';
}

function handleLoaded(res) {
  if (!res) return;
  if (res.error) { toast(res.error, true); return; }
  S.doc = res;
  S.states = res.shapes.map((s) => s.state);
  S.hole = null;
  S.build = null;
  S.buildError = null;
  S.loadWarnings = res.warnings || [];
  three.needsFit = true;
  renderFileName();
  $('#empty').classList.add('hidden');
  $('#exportBtn').disabled = false;
  render2D();
  setView('2d');
  updateCounts();
  renderWarnings();
  scheduleBuild(0);
}

async function openDialog() {
  if (!S.api) return;
  handleLoaded(await S.api.open_dialog());
}

// arrastar arquivo para a janela
let dragDepth = 0;
const hasFiles = (e) => [...(e.dataTransfer?.types || [])].includes('Files');
window.addEventListener('dragenter', (e) => { if (hasFiles(e)) { dragDepth++; $('#dropOverlay').classList.remove('hidden'); } });
window.addEventListener('dragleave', () => { if (--dragDepth <= 0) { dragDepth = 0; $('#dropOverlay').classList.add('hidden'); } });
window.addEventListener('dragover', (e) => { if (hasFiles(e)) e.preventDefault(); });
window.addEventListener('drop', async (e) => {
  e.preventDefault();
  dragDepth = 0;
  $('#dropOverlay').classList.add('hidden');
  const file = [...(e.dataTransfer?.files || [])][0];
  if (!file || !S.api) return;
  if (!/\.svg$/i.test(file.name)) { toast(t('not_svg'), true); return; }
  handleLoaded(await S.api.load_text(file.name, await file.text()));
});

// ------------------------------------------------------------------ 2D
const svg = $('#view2d');
const NS = 'http://www.w3.org/2000/svg';

function render2D() {
  const g = $('#shapes');
  g.replaceChildren();
  S.doc.shapes.forEach((s, i) => {
    const p = document.createElementNS(NS, 'path');
    p.setAttribute('d', s.d);
    p.dataset.i = i;
    const title = document.createElementNS(NS, 'title');
    title.textContent = s.name;
    p.appendChild(title);
    g.appendChild(p);
    paintShape(i);
  });
  fit2D();
}

function shapeEl(i) { return $(`#shapes path[data-i="${i}"]`); }

function paintShape(i) {
  const p = shapeEl(i);
  if (p) p.setAttribute('class', `s-${S.states[i]}` + (i === hoverIndex ? ' hover' : ''));
}

function setVB(vb) {
  S.vb = vb;
  svg.setAttribute('viewBox', `${vb.x} ${vb.y} ${vb.w} ${vb.h}`);
}

function fit2D() {
  if (!S.doc) return;
  const [x0, y0, x1, y1] = S.doc.bounds;
  const pad = Math.max(x1 - x0, y1 - y0) * 0.08;
  setVB({ x: x0 - pad, y: y0 - pad, w: x1 - x0 + 2 * pad, h: y1 - y0 + 2 * pad });
  drawHole();
}

function svgPoint(e) {
  const pt = svg.createSVGPoint();
  pt.x = e.clientX; pt.y = e.clientY;
  return pt.matrixTransform(svg.getScreenCTM().inverse());
}

/**
 * Forma sob o cursor (a de cima primeiro). Com Chão/Relevo vale a de cima, mesmo
 * ignorada, para dar para des-ignorar clicando nela. Com Ignorar, as que já estão
 * ignoradas são puladas, para alcançar a forma ativa que está embaixo.
 */
function pickShape(x, y) {
  const hits = document.elementsFromPoint(x, y)
    .filter((el) => el.tagName === 'path' && el.dataset.i !== undefined)
    .map((el) => +el.dataset.i);
  if (S.tool === 'ignorar') return hits.find((i) => S.states[i] !== 'ignorar') ?? null;
  return hits[0] ?? null;
}

let hoverIndex = null;
function setHover(i) {
  if (i === hoverIndex) return;
  const old = hoverIndex;
  hoverIndex = i;
  if (old !== null) paintShape(old);
  if (i !== null) paintShape(i);
}

function setShapeState(i) {
  if (i === null || S.states[i] === S.tool) return;
  S.states[i] = S.tool;
  paintShape(i);
  updateCounts();
  scheduleBuild();
}

let mode = null;       // 'paint' | 'pan' | 'hole'
let panStart = null;
const isHoleHandle = (el) => el.id === 'holeHit' || el.id === 'holeDot';
svg.addEventListener('contextmenu', (e) => e.preventDefault());
svg.addEventListener('pointerdown', (e) => {
  if (!S.doc) return;
  const picked = e.button === 0 ? pickShape(e.clientX, e.clientY) : null;
  if (e.button === 0 && isHoleHandle(e.target)) {
    mode = 'hole';
    svg.setPointerCapture(e.pointerId);
  } else if (picked !== null) {
    mode = 'paint';
    setShapeState(picked);
  } else if (e.button <= 2) {
    mode = 'pan';
    panStart = { x: e.clientX, y: e.clientY, vb: { ...S.vb } };
    svg.classList.add('panning');
    svg.setPointerCapture(e.pointerId);
  }
});
svg.addEventListener('pointermove', (e) => {
  if (mode === 'pan') {
    const r = svg.getBoundingClientRect();
    const k = Math.max(S.vb.w / r.width, S.vb.h / r.height);
    setVB({ ...panStart.vb, x: panStart.vb.x - (e.clientX - panStart.x) * k, y: panStart.vb.y - (e.clientY - panStart.y) * k });
  } else if (mode === 'hole') {
    const p = svgPoint(e);
    S.hole = [p.x, p.y];
    drawHole();
  } else {
    const i = isHoleHandle(e.target) ? null : pickShape(e.clientX, e.clientY);
    setHover(i);
    if (mode === 'paint') setShapeState(i);
  }
});
svg.addEventListener('pointerleave', () => { if (mode !== 'hole') setHover(null); });
window.addEventListener('pointerup', () => {
  if (mode === 'hole') scheduleBuild();
  mode = null;
  svg.classList.remove('panning');
});
svg.addEventListener('wheel', (e) => {
  if (!S.vb) return;
  e.preventDefault();
  const p = svgPoint(e);
  const f = Math.exp(e.deltaY * 0.0015);
  setVB({ x: p.x - (p.x - S.vb.x) * f, y: p.y - (p.y - S.vb.y) * f, w: S.vb.w * f, h: S.vb.h * f });
  drawHole();
}, { passive: false });

function drawHole() {
  const layer = $('#holeLayer');
  const c = S.hole || S.build?.holeCenter || null;
  const k = S.build?.mmPerUnit;
  const d = S.params.hole_diameter_mm;
  if (!S.doc || !c || !k || d <= 0 || S.params.hole_depth_mm <= 0) { layer.classList.add('hidden'); return; }
  layer.classList.remove('hidden');
  const r = d / 2 / k;
  for (const id of ['holeRing', 'holeHit']) {
    const el = $(`#${id}`);
    el.setAttribute('cx', c[0]); el.setAttribute('cy', c[1]); el.setAttribute('r', r);
  }
  const dot = $('#holeDot');
  dot.setAttribute('cx', c[0]); dot.setAttribute('cy', c[1]);
  dot.setAttribute('r', Math.max(r * 0.12, (S.vb?.w || 100) * 0.006));
}

function centerHole() {
  if (!S.doc) return;
  S.hole = null;
  drawHole();
  scheduleBuild();
}
$('#centerHoleBtn').addEventListener('click', centerHole);

// ------------------------------------------------------------------ 3D
const three = { ready: false, needsFit: false };

function init3D() {
  if (three.ready) return;
  const host = $('#view3d');
  const renderer = new THREE.WebGLRenderer({ antialias: true, alpha: true });
  renderer.setPixelRatio(window.devicePixelRatio);
  host.appendChild(renderer.domElement);

  const scene = new THREE.Scene();
  const camera = new THREE.PerspectiveCamera(35, 1, 0.1, 5000);
  camera.up.set(0, 0, 1);
  camera.position.set(0, -80, 80);

  scene.add(new THREE.HemisphereLight(0xffffff, 0x3a4250, 1.4));
  const key = new THREE.DirectionalLight(0xffffff, 2.2);
  key.position.set(-40, -60, 100);
  scene.add(key);
  const rim = new THREE.DirectionalLight(0xbcd0ff, 0.7);
  rim.position.set(50, 70, -40);
  scene.add(rim);

  const controls = new OrbitControls(camera, renderer.domElement);
  controls.addEventListener('change', render3D);

  // chão (com o rebaixo do pino pintado de vermelho) e relevo são malhas separadas
  const floorMesh = new THREE.Mesh(new THREE.BufferGeometry(),
    new THREE.MeshStandardMaterial({ vertexColors: true, roughness: 0.55, metalness: 0.04 }));
  const reliefMesh = new THREE.Mesh(new THREE.BufferGeometry(),
    new THREE.MeshStandardMaterial({ color: COLORS.relief, roughness: 0.5, metalness: 0.04 }));
  scene.add(floorMesh, reliefMesh);

  Object.assign(three, { ready: true, host, renderer, scene, camera, controls, floorMesh, reliefMesh, grid: null });
  new ResizeObserver(resize3D).observe(host);
  resize3D();
}

function resize3D() {
  if (!three.ready) return;
  const { clientWidth: w, clientHeight: h } = three.host;
  if (!w || !h) return;
  three.renderer.setSize(w, h, false);
  three.renderer.domElement.style.width = '100%';
  three.renderer.domElement.style.height = '100%';
  three.camera.aspect = w / h;
  three.camera.updateProjectionMatrix();
  render3D();
}

function render3D() {
  if (three.ready) three.renderer.render(three.scene, three.camera);
}

/** Malha não indexada (normais por face = arestas nítidas), deslocada por (dx, dy). */
function makeGeometry(part, dx, dy, colorOf) {
  const geo = new THREE.BufferGeometry();
  if (!part) return geo;
  const v = part.vertices, tr = part.triangles;
  const n = tr.length / 3;
  const pos = new Float32Array(n * 9);
  const col = colorOf ? new Float32Array(n * 9) : null;
  for (let i = 0; i < n; i++) {
    let zmax = -Infinity, cx = 0, cy = 0;
    for (let k = 0; k < 3; k++) {
      const vi = tr[i * 3 + k] * 3;
      pos.set([v[vi] + dx, v[vi + 1] + dy, v[vi + 2]], i * 9 + k * 3);
      zmax = Math.max(zmax, v[vi + 2]); cx += v[vi] / 3; cy += v[vi + 1] / 3;
    }
    if (col) {
      const c = colorOf(cx, cy, zmax);
      for (let k = 0; k < 3; k++) col.set([c.r, c.g, c.b], i * 9 + k * 3);
    }
  }
  geo.setAttribute('position', new THREE.BufferAttribute(pos, 3));
  if (col) geo.setAttribute('color', new THREE.BufferAttribute(col, 3));
  geo.computeVertexNormals();
  return geo;
}

function update3D() {
  const b = S.build;
  if (!three.ready || !b) return;
  const cFloor = new THREE.Color(COLORS.floor), cHole = new THREE.Color(COLORS.hole);
  const [hx, hy, hr] = b.holeMm || [0, 0, -1];
  // superfícies do rebaixo: até a profundidade dele e dentro do círculo
  const floorColor = (cx, cy, zmax) =>
    (hr > 0 && zmax <= b.holeDepthMm + 1e-3 && Math.hypot(cx - hx, cy - hy) <= hr + 1e-3) ? cHole : cFloor;
  const dx = -b.width / 2, dy = -b.height / 2;  // centraliza para girar em torno do meio
  for (const [mesh, geo] of [[three.floorMesh, makeGeometry(b.floor, dx, dy, floorColor)],
                             [three.reliefMesh, makeGeometry(b.relief, dx, dy, null)]]) {
    mesh.geometry.dispose();
    mesh.geometry = geo;
  }

  // grade de 5 mm no chão
  const size = Math.ceil(Math.max(b.width, b.height) * 1.6 / 10) * 10;
  if (!three.grid || three.grid.userData.size !== size) {
    if (three.grid) { three.scene.remove(three.grid); three.grid.geometry.dispose(); }
    three.grid = new THREE.GridHelper(size, size / 5, 0x4a4f57, 0x2f3338);
    three.grid.rotation.x = Math.PI / 2;
    three.grid.position.z = -0.02;
    three.grid.userData.size = size;
    three.scene.add(three.grid);
  }
  if (three.needsFit) fit3D();
  render3D();
}

function fit3D() {
  const b = S.build;
  if (!three.ready || !b) return;
  const d = Math.max(b.width, b.height) * 1.9;
  three.camera.position.set(0, -d * 0.75, d * 0.85);
  three.controls.target.set(0, 0, b.total / 2);
  three.controls.update();
  three.needsFit = false;
  render3D();
}

// ------------------------------------------------------------------ visões
function setView(v) {
  S.view = v;
  $$('.view-toggle button').forEach((b) => b.classList.toggle('on', b.dataset.view === v));
  $('#view2d').classList.toggle('hidden', v !== '2d');
  $('#view3d').classList.toggle('hidden', v !== '3d');
  if (v === '3d') { init3D(); resize3D(); update3D(); }
  const hint = $('#hint');
  hint.textContent = t(`hint_${v}`);
  hint.classList.toggle('hidden', !S.doc);
}
$$('.view-toggle button').forEach((b) => b.addEventListener('click', () => setView(b.dataset.view)));
$('#fitBtn').addEventListener('click', () => ACTIONS.fit());

// ------------------------------------------------------------------ ferramenta (chão/relevo/ignorar)
function setTool(tool) {
  S.tool = tool;
  $$('.tool-seg button').forEach((x) => x.classList.toggle('on', x.dataset.tool === tool));
  if (S.doc && S.view !== '2d') setView('2d');  // selecionar é no 2D
}
$$('.tool-seg button').forEach((b) => b.addEventListener('click', () => setTool(b.dataset.tool)));

function updateCounts() {
  for (const k of ['chao', 'relevo', 'ignorar']) $(`#cnt-${k}`).textContent = S.states.filter((s) => s === k).length;
}

// ------------------------------------------------------------------ gerar modelo
let buildTimer, buildSeq = 0;
function scheduleBuild(delay = 180) {
  if (!S.doc || !S.api) return;
  clearTimeout(buildTimer);
  buildTimer = setTimeout(runBuild, delay);
}

async function runBuild() {
  const seq = ++buildSeq;
  $('#busy').classList.remove('hidden');
  const res = await S.api.build(S.states, S.params, S.hole);
  if (seq !== buildSeq) return;  // já tem um pedido mais novo
  $('#busy').classList.add('hidden');
  if (res.error) {
    S.build = null;
    S.buildError = res.error;
  } else {
    S.build = res;
    S.buildError = null;
  }
  renderDims();
  renderWarnings();
  drawHole();
  if (S.build && S.view === '3d') update3D();
}

function renderDims() {
  const b = S.build;
  $('#dims').innerHTML = b ? t('dims', { w: fmt(b.width), h: fmt(b.height), t: fmt(b.total, 2) }) : '—';
}

function renderWarnings() {
  const all = [...S.loadWarnings, ...(S.buildError ? [S.buildError] : S.build?.warnings || [])];
  const box = $('#warnings');
  box.classList.toggle('hidden', !all.length);
  box.replaceChildren();
  if (!all.length) return;
  const ul = document.createElement('ul');
  for (const w of all) { const li = document.createElement('li'); li.textContent = w; ul.appendChild(li); }
  box.appendChild(ul);
}

// ------------------------------------------------------------------ menus (presets / exportar)
function toggleMenu(dd, open) {
  $$('.dropdown').forEach((d) => { if (d !== dd) d.classList.remove('open'); });
  dd.classList.toggle('open', open ?? !dd.classList.contains('open'));
}
function closeMenus() { $$('.dropdown').forEach((d) => d.classList.remove('open')); }
document.addEventListener('pointerdown', (e) => { if (!e.target.closest('.dropdown')) closeMenus(); });

async function refreshPresets() { if (S.api) renderPresets(await S.api.presets_list()); }
$('#presetsBtn').addEventListener('click', () => {
  toggleMenu($('#presetsDd'));
  if ($('#presetsDd').classList.contains('open')) refreshPresets();
});
$('#exportBtn').addEventListener('click', () => toggleMenu($('#exportDd')));

function renderPresets(list) {
  const box = $('#presetList');
  box.replaceChildren();
  for (const p of list) {
    const name = p.builtin ? t('preset_default') : p.name;
    const row = document.createElement('div');
    row.className = 'preset-row';
    const btn = document.createElement('button');
    btn.className = 'menu-item';
    btn.innerHTML = '<b></b><span></span>';
    btn.querySelector('b').textContent = name;
    btn.querySelector('span').textContent = `${fmt(p.params.size_mm, 0)} mm`;
    btn.addEventListener('click', () => { applyParams(p.params); closeMenus(); toast(t('preset_applied', { name })); });
    row.appendChild(btn);
    if (!p.builtin) {
      const del = document.createElement('button');
      del.className = 'preset-del';
      del.title = t('preset_delete');
      del.textContent = '✕';
      del.addEventListener('click', async () => renderPresets(await S.api.preset_delete(p.name)));
      row.appendChild(del);
    }
    box.appendChild(row);
  }
}
$('#presetForm').addEventListener('submit', async (e) => {
  e.preventDefault();
  const name = $('#presetName').value.trim();
  if (!name || !S.api) return;
  renderPresets(await S.api.preset_save(name, S.params));
  $('#presetName').value = '';
  toast(t('preset_saved', { name }));
});

async function doExport(fmtName) {
  closeMenus();
  if (!S.doc || !S.api) return;
  const res = await S.api.export(fmtName, S.states, S.params, S.hole);
  if (res.cancelled) return;
  if (res.error) { toast(res.error, true); return; }
  toast(t('saved', { path: res.path }));
}
$$('#exportMenu .menu-item').forEach((b) => b.addEventListener('click', () => doExport(b.dataset.fmt)));

// ------------------------------------------------------------------ opções: idioma e atalhos
let capturing = null;  // ação esperando uma tecla nova

function openOptions() {
  closeMenus();
  capturing = null;
  renderKeyList();
  $('#optionsModal').classList.remove('hidden');
}
function closeOptions() {
  capturing = null;
  $('#optionsModal').classList.add('hidden');
}
$('#optionsBtn').addEventListener('click', openOptions);
$('#closeOptionsBtn').addEventListener('click', closeOptions);
$('#optionsModal').addEventListener('pointerdown', (e) => { if (e.target.id === 'optionsModal') closeOptions(); });
$$('.lang-seg button').forEach((b) => b.addEventListener('click', () => changeLanguage(b.dataset.lang)));
$('#resetKeysBtn').addEventListener('click', () => {
  S.keys = { ...DEFAULT_KEYS };
  capturing = null;
  renderKeyList();
  saveSettings();
});

function renderKeyList() {
  const box = $('#keyList');
  box.replaceChildren();
  for (const action of Object.keys(DEFAULT_KEYS)) {
    const row = document.createElement('div');
    row.className = 'key-row';
    const label = document.createElement('span');
    label.textContent = t(`act_${action}`);
    const btn = document.createElement('button');
    const combo = S.keys[action];
    btn.className = 'kbd' + (capturing === action ? ' capturing' : combo ? '' : ' none');
    btn.textContent = capturing === action ? t('press_key') : combo || t('key_none');
    btn.addEventListener('click', () => { capturing = capturing === action ? null : action; renderKeyList(); });
    row.append(label, btn);
    box.appendChild(row);
  }
}

/** Converte um evento de teclado em texto tipo "Ctrl+Shift+S" (null se só modificador). */
function comboFromEvent(e) {
  if (['Control', 'Shift', 'Alt', 'Meta', 'AltGraph'].includes(e.key)) return null;
  let key;
  if (/^Key[A-Z]$/.test(e.code)) key = e.code.slice(3);
  else if (/^Digit\d$/.test(e.code)) key = e.code.slice(5);
  else if (/^Numpad\d$/.test(e.code)) key = e.code.slice(6);
  else if (e.key === ' ') key = 'Space';
  else key = e.key.length === 1 ? e.key.toUpperCase() : e.key;
  const mods = [];
  if (e.ctrlKey || e.metaKey) mods.push('Ctrl');
  if (e.altKey) mods.push('Alt');
  if (e.shiftKey) mods.push('Shift');
  return [...mods, key].join('+');
}

window.addEventListener('keydown', (e) => {
  // trocando um atalho na janela de opções
  if (capturing) {
    e.preventDefault();
    if (e.key === 'Escape') { capturing = null; renderKeyList(); return; }
    if (e.key === 'Backspace' || e.key === 'Delete') {
      S.keys[capturing] = '';
    } else {
      const combo = comboFromEvent(e);
      if (!combo) return;
      for (const a of Object.keys(S.keys)) if (S.keys[a] === combo) S.keys[a] = '';  // tira de quem já usava
      S.keys[capturing] = combo;
    }
    capturing = null;
    renderKeyList();
    saveSettings();
    return;
  }
  if (e.key === 'Escape') {
    if (!$('#optionsModal').classList.contains('hidden')) closeOptions();
    closeMenus();
    return;
  }
  if (!$('#optionsModal').classList.contains('hidden')) return;
  if (e.target instanceof Element && e.target.closest('input, textarea, select')) return;  // digitando num campo
  const combo = comboFromEvent(e);
  const action = combo && Object.keys(S.keys).find((a) => S.keys[a] === combo);
  if (action) {
    e.preventDefault();
    ACTIONS[action]();
  }
});

// ------------------------------------------------------------------ divisória arrastável
function setSideWidth(w) {
  S.sideWidth = w;
  document.documentElement.style.setProperty('--side-w', `${w}px`);
}
(() => {
  const sp = $('#splitter');
  sp.addEventListener('pointerdown', (e) => { sp.setPointerCapture(e.pointerId); sp.classList.add('drag'); });
  sp.addEventListener('pointermove', (e) => {
    if (!sp.classList.contains('drag')) return;
    setSideWidth(Math.round(Math.min(Math.max(window.innerWidth - e.clientX - 12 - 5, 290), Math.min(640, window.innerWidth - 380))));
  });
  sp.addEventListener('pointerup', () => { sp.classList.remove('drag'); saveSettings(); });
})();

// ------------------------------------------------------------------ início
$('#openBtn').addEventListener('click', openDialog);
buildFields();
applyLanguage('pt');

async function connect() {
  S.api = window.pywebview.api;
  const s = await S.api.settings_get();
  S.keys = { ...DEFAULT_KEYS, ...s.keys };
  if (s.sideWidth) setSideWidth(s.sideWidth);
  applyLanguage(s.lang);
}
if (window.pywebview?.api) connect(); else window.addEventListener('pywebviewready', connect);

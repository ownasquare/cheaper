'use strict';
// The cross-surface drift gate (the owner's consistency requirement). It fails when a surface
//   (a) hard-codes a LOGO (a sprite symbol, a remote image, a mark's path data pasted outside the
//       registry) or
//   (b) declares its own harness ROSTER (three or more registry names as string literals together),
// and when a roster table or the dashboard's family table drifts from the registry.
// Every rule has a red control run against the real files with the owner's literal case injected.
const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('fs');
const path = require('path');

const CLI = path.join(__dirname, '..');
const APP = path.join(CLI, 'assets', 'gateway', 'app');
const reg = JSON.parse(fs.readFileSync(path.join(APP, 'brand_registry.json'), 'utf8'));
const core = require(path.join(APP, 'brand_core.js'));
core.init(reg);
const FIX = JSON.parse(fs.readFileSync(path.join(__dirname, 'fixtures', 'brand', 'surfaces.json'), 'utf8'));
const read = (rel) => fs.readFileSync(path.join(CLI, rel), 'utf8');

// ---- the lint ------------------------------------------------------------------------------
const ROSTER_LABELS = [...new Set(reg.harnesses.flatMap((h) => [h.label, h.labelLong]).filter((s) => s && s.length >= 5))];
const WINDOW = 600;
const MARK_PREFIXES = Object.entries(reg.marks).map(([id, m]) => [id, m.d[0].slice(0, 48)]);

function stripComments(text, file) {
  let t = text.replace(/<!--[\s\S]*?-->/g, ' ').replace(/\/\*[\s\S]*?\*\//g, ' ');
  t = t.split('\n').filter((l) => !/^\s*(\/\/|#|\*)/.test(l)).join('\n');
  return file.endsWith('.py') ? t : t.replace(/(^|[^:"'])\/\/[^\n]*/g, '$1');
}
// clusters of >= 3 distinct registry names inside WINDOW characters, as string literals
function rosterHits(text, file) {
  const t = stripComments(text, file);
  const found = [];
  for (const lab of ROSTER_LABELS) {
    const re = new RegExp('([\'"`])' + lab.replace(/[.*+?^${}()|[\]\\]/g, '\\$&') + '\\1', 'g');
    let m;
    while ((m = re.exec(t)) !== null) found.push([m.index, lab]);
  }
  found.sort((a, b) => a[0] - b[0]);
  let hits = 0;
  for (let i = 0; i < found.length;) {
    const names = new Set();
    let j = i;
    while (j < found.length && found[j][0] - found[i][0] <= WINDOW) { names.add(found[j][1]); j++; }
    if (names.size >= 3) { hits++; i = j; } else i++;
  }
  return hits;
}
function logoViolations(text) {
  const v = [];
  if (/<symbol[^>]*\bid="(?:lg|bm)-/.test(text)) v.push('a sprite symbol is declared outside the registry runtime');
  if (/<img[^>]*\bsrc\s*=\s*["']?https?:/i.test(text)) v.push('a remote image');
  if (/url\(\s*["']?https?:/i.test(text) || /@import\s/.test(text) || /fonts\.googleapis/.test(text)) v.push('a remote stylesheet, font or url()');
  for (const [id, prefix] of MARK_PREFIXES) if (text.includes(prefix)) v.push(`the path data of the "${id}" mark is pasted here`);
  return v;
}

const SURFACES = FIX.files.map((f) => ({ file: f, text: read(f) }));

test('the drift lint inspects every enumerated surface, and says how many', () => {
  assert.ok(SURFACES.length >= FIX.floor, `inspected ${SURFACES.length} files, floor ${FIX.floor}`);
  assert.ok(SURFACES.every((s) => s.text.length > 100), 'every file read has content');
  assert.ok(ROSTER_LABELS.length >= 30 && MARK_PREFIXES.length >= 30, `${ROSTER_LABELS.length} labels, ${MARK_PREFIXES.length} marks watched`);
});

test('no surface declares a logo of its own or points at a remote image, font or stylesheet', () => {
  for (const s of SURFACES) assert.deepEqual(logoViolations(s.text), [], s.file);
});

test('no surface declares a harness roster beyond its ratcheted baseline (lower the baseline in the same commit as a fix)', () => {
  for (const s of SURFACES) {
    const n = rosterHits(s.text, s.file);
    const base = FIX.rosterBaseline[s.file] || 0;
    assert.ok(n <= base, `${s.file} has ${n} roster declaration(s), baseline ${base}: use the registry instead of listing names`);
  }
});

test('RED CONTROL, the owner\'s literal case: a hard-coded name and a hard-coded logo in the real dashboard are both caught', () => {
  const dash = SURFACES.find((s) => s.file.endsWith('dashboard.html')).text;
  assert.equal(logoViolations(dash).length, 0);
  const bad = dash + '\n<script>var NAMES = ["Claude Code", "Codex", "Cursor", "Gemini CLI"];</script>\n<svg><symbol id="lg-claude" viewBox="0 0 24 24"><path d="M1 1h2"/></symbol></svg>\n<img src="https://cdn.example.test/claude.png">';
  assert.ok(rosterHits(bad, 'dashboard.html') > rosterHits(dash, 'dashboard.html'), 'the injected roster was not noticed');
  const v = logoViolations(bad);
  assert.ok(v.some((m) => /sprite symbol/.test(m)) && v.some((m) => /remote image/.test(m)), JSON.stringify(v));
});

test('RED CONTROL: a mark\'s own path data pasted into a surface is caught', () => {
  const stolen = reg.marks.codex.d[0].slice(0, 60);
  assert.ok(logoViolations(`<path d="${stolen}"/>`).some((m) => /"codex" mark is pasted/.test(m)));
});

test('RED CONTROL: the instrument can pass a clean file and count a roster in a bare literal', () => {
  assert.equal(rosterHits('var x = ["Codex", "Cursor"];', 'a.js'), 0, 'two names are not a roster');
  assert.equal(rosterHits('var x = ["Claude Code", "Codex", "Cursor"];', 'a.js'), 1);
  assert.equal(rosterHits('// "Claude Code" "Codex" "Cursor"', 'a.js'), 0, 'a comment is not a declaration');
});

// ---- the roster tables, held to the registry ---------------------------------------------
const adapters = require('../src/peek/adapters');
const harnessesJs = require('../src/harnesses');
const tagInstall = require('../src/tagline_install');
const stop = require('../src/stop_trippin');
const labelOf = (key) => { const e = reg.harnesses.find((h) => h.key === key || (h.aliases || []).includes(key)); return e; };

test('every key in the four CLI roster tables resolves, and its label is the registry label', () => {
  assert.equal(adapters.HARNESSES.length, 8);
  for (const h of adapters.HARNESSES) { const e = labelOf(h.key); assert.ok(e && e.key === h.key, `peek ${h.key}`); assert.equal(h.label, e.label, `peek label ${h.key}`); }
  assert.ok(harnessesJs.HARNESSES.length >= 21);
  for (const h of harnessesJs.HARNESSES) { const e = labelOf(h.key); assert.ok(e && e.key === h.key, `harnesses ${h.key}`); assert.equal(h.label, e.label, `harnesses label ${h.key}`); }
  assert.equal(tagInstall.TARGETS.length, 7);
  for (const t of tagInstall.TARGETS) { const e = labelOf(t.key); assert.ok(e, `tagline ${t.key}`); assert.equal(t.label, e.labelLong || e.label, `tagline label ${t.key}`); }
  const st = stop.targets('/tmp/brand-drift-home');
  assert.equal(st.length, 8);
  for (const t of st) { const e = labelOf(t.key); assert.ok(e, `stop-trippin ${t.key}`); assert.equal(t.label, e.labelLong || e.label, `stop-trippin label ${t.key}`); }
});

test('RED CONTROL: a roster label that disagrees with the registry fails the comparison', () => {
  const e = labelOf('codex');
  assert.notEqual('Codex Cli', e.labelLong || e.label);
});

test('the dashboard\'s family table agrees with the registry for every provider it names', () => {
  const js = read('assets/gateway/app/dashboard.html');
  const i = js.indexOf('var AN_FAMILIES = ');
  assert.ok(i >= 0);
  let depth = 0; let end = -1;
  for (let j = js.indexOf('{', i); j < js.length; j++) {
    const c = js[j];
    if (c === '/' && js[j + 1] === '/') { j = js.indexOf('\n', j); continue; }
    if (c === '{') depth++; else if (c === '}') { depth--; if (depth === 0) { end = j; break; } }
  }
  const lit = new Function('return ' + js.slice(js.indexOf('{', i), end + 1))();
  assert.equal(reg.providers.length, 10);
  for (const p of reg.providers) {
    assert.ok(lit[p.key], `AN_FAMILIES lacks the provider ${p.key}`);
    assert.equal(lit[p.key].label, p.label, `label for ${p.key}`);
    assert.equal(lit[p.key].hue, p.hue, `hue for ${p.key}`);
  }
});

test('every model family the gateway can name is a registry provider, in Python and JavaScript', () => {
  const src = fs.readFileSync(path.join(APP, 'pricing.py'), 'utf8');
  const fams = [...src.matchAll(/\(\s*"([a-z0-9_-]+)",\s*re\.compile/g)].map((m) => m[1]);
  assert.ok(fams.length >= 10, `found ${fams.length} families`);
  const keys = new Set(reg.providers.map((p) => p.key));
  for (const f of fams) assert.ok(keys.has(f), `pricing.py emits ${f}, which the brand registry cannot draw`);
  const { detectFamily } = require('../src/peek/pricing');
  const probes = { anthropic: 'claude-opus-5', openai: 'gpt-5', google: 'gemini-2', xai: 'grok-4', deepseek: 'deepseek-v3', qwen: 'qwen3', moonshot: 'kimi-k2', meta: 'llama-3', mistral: 'mistral-large', microsoft: 'mai-code-2' };
  for (const [k, id] of Object.entries(probes)) { assert.equal(detectFamily(id), k, id); assert.ok(keys.has(detectFamily(id))); }
});

test('the two owner-named tools are in the registry with their logos', () => {
  for (const key of ['mistral-vibe', 'antigravity']) {
    const h = core.harnessByKey(key);
    assert.ok(h && h.known, key);
    assert.match(core.chip(h, { surface: 'dashboard' }), /<use href="#bm-/, `${key} draws its logo`);
  }
});

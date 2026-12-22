#!/usr/bin/env node
'use strict';
// Mutation harness for the brand gates (a PR checklist item, not part of `npm test`).
// For each named mutation it copies the brand files to a temporary tree, breaks exactly one
// thing, runs the gate that must notice, and requires it to go RED. The unmutated copy must
// be GREEN first, so a red can only come from the mutation. Nothing in the real tree changes.
//
//   node scripts/check-brand-mutations.js        exit 0 only if every mutation was caught

const fs = require('fs');
const os = require('os');
const path = require('path');
const { spawnSync } = require('child_process');

const REPO = path.join(__dirname, '..', '..');
const FILES = [
  'cli/src/brand', 'cli/src/brand.js', 'cli/src/peek/marks.js', 'cli/src/peek/marks.data.js',
  'cli/assets/gateway/app/brand_core.js', 'cli/assets/gateway/app/brand_registry.json',
  'cli/scripts/sync-brand.js', 'cli/scripts/brand-intake.js', 'cli/test/fixtures/brand', 'docs/branding',
  'cli/test/brand_registry.test.js', 'cli/test/brand_marks_intake.test.js', 'cli/test/brand_parity.test.js',
  'cli/test/brand_core.test.js', 'cli/test/brand_contrast.test.js', 'cli/test/brand_terminal.test.js',
];

const T = (f) => `test/${f}`;
const once = (text, find, replace) => {
  const i = text.indexOf(find);
  if (i < 0) return text; // the harness reports "not applied" when nothing changed
  return text.slice(0, i) + replace + text.slice(i + find.length);
};
const MUTATIONS = [
  { id: 'M1 duplicate a monogram', file: 'cli/src/brand/registry.json', apply: (t) => once(t, '"mono": "CX"', '"mono": "CC"'), gate: T('brand_registry.test.js') },
  { id: 'M2 drop provider microsoft', file: 'cli/src/brand/registry.json', apply: (t) => once(t, '"key": "microsoft"', '"key": "microsoft-gone"'), gate: T('brand_registry.test.js') },
  { id: 'M3 norm stops lowercasing', file: 'cli/assets/gateway/app/brand_core.js', apply: (t) => once(t, 'if (c >= 65 && c <= 90) c += 32; // ASCII A-Z only', ''), gate: T('brand_parity.test.js') },
  { id: 'M4 user-agent matching widened to a prefix', file: 'cli/assets/gateway/app/brand_core.js',
    apply: (t) => once(t, "if (tok && Object.prototype.hasOwnProperty.call(IDX.tokens, tok)) { out.key = IDX.tokens[tok].key; out.basis = 'reported'; }",
      "var hit = Object.keys(IDX.tokens).filter(function (u) { return tok.indexOf(u) === 0; })[0]; if (tok && hit) { out.key = IDX.tokens[hit].key; out.basis = 'reported'; }"),
    gate: T('brand_parity.test.js') },
  { id: 'M5 the sanitiser accepts any path attribute and any text', file: 'cli/src/brand/sanitize.js',
    apply: (t) => t.replace(/ *for \(const k of Object\.keys\(a\)\) if \(!\['d', 'fill', 'fill-rule', 'clip-rule'\]\.includes\(k\)\) fail\([^\n]*\n/, '').replace(/ *if \(\/javascript:[^\n]*\n/, ''),
    gate: T('brand_marks_intake.test.js') },
  { id: 'M6 a copy string is edited and the projections regenerated', file: 'cli/src/brand/registry.json', apply: (t) => once(t, '"routedTo": "Routed to"', '"routedTo": "Sent to"'), gate: T('brand_core.test.js'), regenerate: true },
  { id: 'M7 a terminal cell goes non-ASCII', file: 'cli/src/peek/marks.js', apply: (t) => once(t, "return kind === 'provider' ? `(${e.m})` : `[${e.m}]`;", "return kind === 'provider' ? `(${e.m})` : `\\u2022${e.m}\\u2022`;"), gate: T('brand_terminal.test.js') },
  { id: 'M8 a dark tile loses contrast', file: 'cli/assets/gateway/app/brand_core.js', apply: (t) => once(t, 'dark: { bg: [38, 20], fg: [85, 82], bd: [40, 42] }', 'dark: { bg: [38, 70], fg: [85, 82], bd: [40, 42] }'), gate: T('brand_contrast.test.js') },
  { id: 'M9 a generated file is edited by hand', file: 'cli/assets/gateway/app/brand_registry.json', apply: (t) => once(t, '"schema":1', '"schema":1 '), gate: T('brand_registry.test.js') },
  { id: 'M10 chip labels stop being escaped', file: 'cli/assets/gateway/app/brand_core.js', apply: (t) => once(t, ".replace(/</g, '&lt;')", ''), gate: T('brand_core.test.js') },
  { id: 'M11 a mark is edited after approval', file: 'cli/src/brand/marks/codex.svg', apply: (t) => once(t, 'M', 'm'), gate: T('brand_marks_intake.test.js') },
];

function copyTree(dest) {
  for (const rel of FILES) {
    const from = path.join(REPO, rel);
    const to = path.join(dest, rel);
    fs.mkdirSync(path.dirname(to), { recursive: true });
    fs.cpSync(from, to, { recursive: true });
  }
}
function node(dir, args) {
  const r = spawnSync(process.execPath, args, { cwd: path.join(dir, 'cli'), encoding: 'utf8' });
  return { code: r.status, out: (r.stdout || '') + (r.stderr || '') };
}
function failedNames(out) { return [...out.matchAll(/^✖ (.+?) \(/gm)].map((m) => m[1]).slice(0, 3); }

function main() {
  const base = fs.mkdtempSync(path.join(os.tmpdir(), 'brand-mut-'));
  let bad = 0;
  try {
    const control = path.join(base, 'control');
    copyTree(control);
    const gates = [...new Set(MUTATIONS.map((m) => m.gate))];
    const c = node(control, ['--test', ...gates]);
    process.stdout.write(`control (unmutated, ${gates.length} gate files): ${c.code === 0 ? 'GREEN' : 'RED'}\n`);
    if (c.code !== 0) { process.stdout.write(c.out.split('\n').slice(-30).join('\n') + '\n'); return 1; }
    for (const m of MUTATIONS) {
      const dir = path.join(base, m.id.split(' ')[0]);
      copyTree(dir);
      const file = path.join(dir, m.file);
      const before = fs.readFileSync(file, 'utf8');
      const after = m.apply(before);
      if (after === before) { process.stdout.write(`${m.id}: NOT APPLIED (the anchor was not found; the mutation proves nothing)\n`); bad++; continue; }
      fs.writeFileSync(file, after);
      if (m.regenerate) {
        const g = node(dir, ['scripts/sync-brand.js']);
        if (g.code !== 0) { process.stdout.write(`${m.id}: the generator refused the mutated source: ${g.out.trim().split('\n')[0]}\n`); bad++; continue; }
      }
      const r = node(dir, ['--test', m.gate]);
      const caught = r.code !== 0;
      process.stdout.write(`${m.id}: ${caught ? 'caught' : 'MISSED'} by ${m.gate}${caught ? ' [' + failedNames(r.out).join(' | ') + ']' : ''}\n`);
      if (!caught) bad++;
    }
  } finally {
    fs.rmSync(base, { recursive: true, force: true });
  }
  process.stdout.write(bad ? `${bad} mutation(s) not caught\n` : `all ${MUTATIONS.length} mutations caught\n`);
  return bad ? 1 : 0;
}

if (require.main === module) process.exit(main());
module.exports = { MUTATIONS, main };

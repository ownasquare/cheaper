#!/usr/bin/env node
'use strict';
// Mutation harness for the brand gates (a PR checklist item, not part of `npm test`).
// It copies the cli folder and the brand docs ONCE to a temporary tree, then for each named
// mutation breaks exactly one thing, runs the gate that must notice, requires it to go RED and
// restores the file. The unmutated copy must be GREEN first, so a red can only come from the
// mutation. Nothing in the real tree changes.
//
//   node scripts/check-brand-mutations.js        exit 0 only if every mutation was caught

const fs = require('fs');
const os = require('os');
const path = require('path');
const { spawnSync } = require('child_process');

const REPO = path.join(__dirname, '..', '..');
const COPY = ['cli', 'docs/branding'];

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
  { id: 'M12 the peek header is not widened for the cell', file: 'cli/src/peek/render.js', apply: (t) => once(t, "pad('harness', 16 + (markOn ? marks.MARK_W : 0))", "pad('harness', 16)"), gate: T('brand_cli_cells.test.js') },
  { id: 'M13 logs always shows a Reasoning column', file: 'cli/src/logs.js', apply: (t) => once(t, "const hasReasoning = brand.ready() && rows.some((r) => r.brand && r.brand.effort && r.brand.effort.requested);", 'const hasReasoning = brand.ready();'), gate: T('brand_cli_cells.test.js') },
  { id: 'M14 the reports heading goes back to a fixed noun', file: 'cli/src/reports.js', apply: (t) => once(t, 'c.dim(`   (by ${DIM_NOUN[dim] || dim})`)', "c.dim('   (by served model)')"), gate: T('brand_cli_cells.test.js') },
  { id: 'M15 a logo is hard-coded into the printed report', file: 'cli/assets/gateway/app/report.html', apply: (t) => t.replace('</body>', '<svg><symbol id="lg-claude" viewBox="0 0 24 24"></symbol></svg></body>'), gate: T('brand_drift.test.js') },
  { id: 'M16 the dashboard roster is hard-coded', file: 'cli/assets/gateway/app/dashboard.html', apply: (t) => once(t, '  var BR = null;', '  var NAMES = ["Claude Code", "Codex", "Cursor", "Gemini CLI"];\n  var BR = null;'), gate: T('brand_drift.test.js') },
  { id: 'M17 the reasoning tooltip stops saying the applied level is not recorded', file: 'cli/assets/gateway/app/dashboard.html', apply: (t) => once(t, "' · ' + C.appliedNotRecorded)", "'')"), gate: T('dashboard_brand.test.js') },
  { id: 'M18 the end-of-chat clause is on by default', file: 'cli/src/peek/tagline.js', apply: (t) => once(t, 'const CONTEXT_DEFAULT = false;', 'const CONTEXT_DEFAULT = true;'), gate: T('tagline_context.test.js') },
  { id: 'M19 an unrecognised source gets a registered brand in the dashboard', file: 'cli/assets/gateway/app/dashboard.html', apply: (t) => once(t, "return BR.chip(BR.unknown('harness', raw), { surface: 'dashboard' })", "return BR.chip(BR.harnessByKey('codex'), { surface: 'dashboard' })"), gate: T('dashboard_brand.test.js') },
  { id: 'M20 a bucketed high is shown as plain high', file: 'cli/assets/gateway/app/brand_core.js', apply: (t) => once(t, 'return compact ? S.highBucketShort : S.highBucket;', 'return k;'), gate: T('brand_failopen.test.js') },
  { id: 'M21 the fail-open guard stops catching', file: 'cli/assets/gateway/app/brand_core.js', apply: (t) => once(t, "try { return fn.apply(this, arguments); } catch (e) { return typeof fallback === 'function' ? fallback.apply(this, arguments) : fallback; }", 'return fn.apply(this, arguments);'), gate: T('brand_failopen.test.js') },
  { id: 'M22 the forced-colors rule loses its extra specificity', file: 'cli/assets/gateway/app/brand_core.js', apply: (t) => once(t, ':root:root:root:root .bm.bm{background:Canvas', '.bm{background:Canvas'), gate: T('brand_failopen.test.js') },
  { id: 'M23 the terminal cell is hue-coloured again', file: 'cli/src/peek/marks.js', apply: (t) => once(t, 'return `\\x1b[1m${t}\\x1b[0m`;', 'return `\\x1b[38;5;99m${t}\\x1b[0m`;'), gate: T('brand_terminal.test.js') },
  { id: 'M24 the raw svg sources ship in the package again', file: 'cli/package.json', apply: (t) => once(t, '    "!src/brand/marks/*.svg",\n', ''), gate: T('brand_packaging.test.js') },
  { id: 'M25 a built-in name resolves to a harness', file: 'cli/assets/gateway/app/brand_core.js', apply: (t) => once(t, 'function bare() { return Object.create(null); }', 'function bare() { return {}; }'), gate: T('brand_failopen.test.js') },
  { id: 'M26 an unknown registry schema is accepted', file: 'cli/assets/gateway/app/brand_core.js', apply: (t) => once(t, 'reg.schema === 1 &&', 'true &&'), gate: T('brand_failopen.test.js') },
];

function node(dir, args) {
  const r = spawnSync(process.execPath, args, { cwd: path.join(dir, 'cli'), encoding: 'utf8' });
  return { code: r.status, out: (r.stdout || '') + (r.stderr || '') };
}
function failedNames(out) { return [...out.matchAll(/^✖ (.+?) \(/gm)].map((m) => m[1]).slice(0, 3); }

function main() {
  const base = fs.mkdtempSync(path.join(os.tmpdir(), 'brand-mut-'));
  let bad = 0;
  try {
    const dir = path.join(base, 'tree');
    for (const rel of COPY) { fs.mkdirSync(path.dirname(path.join(dir, rel)), { recursive: true }); fs.cpSync(path.join(REPO, rel), path.join(dir, rel), { recursive: true }); }
    const gates = [...new Set(MUTATIONS.map((m) => m.gate))];
    const c = node(dir, ['--test', ...gates]);
    process.stdout.write(`control (unmutated, ${gates.length} gate files): ${c.code === 0 ? 'GREEN' : 'RED'}\n`);
    if (c.code !== 0) { process.stdout.write(c.out.split('\n').slice(-30).join('\n') + '\n'); return 1; }
    for (const m of MUTATIONS) {
      const file = path.join(dir, m.file);
      const before = fs.readFileSync(file, 'utf8');
      const after = m.apply(before);
      if (after === before) { process.stdout.write(`${m.id}: NOT APPLIED (the anchor was not found; the mutation proves nothing)\n`); bad++; continue; }
      fs.writeFileSync(file, after);
      let regenerated = null;
      if (m.regenerate) {
        const g = node(dir, ['scripts/sync-brand.js']);
        if (g.code !== 0) { fs.writeFileSync(file, before); process.stdout.write(`${m.id}: the generator refused the mutated source: ${g.out.trim().split('\n')[0]}\n`); bad++; continue; }
        regenerated = true;
      }
      const r = node(dir, ['--test', m.gate]);
      const caught = r.code !== 0;
      process.stdout.write(`${m.id}: ${caught ? 'caught' : 'MISSED'} by ${m.gate}${caught ? ' [' + failedNames(r.out).join(' | ') + ']' : ''}\n`);
      if (!caught) bad++;
      fs.writeFileSync(file, before);
      if (regenerated) node(dir, ['scripts/sync-brand.js']); // put the generated files back
    }
  } finally {
    fs.rmSync(base, { recursive: true, force: true });
  }
  process.stdout.write(bad ? `${bad} mutation(s) not caught\n` : `all ${MUTATIONS.length} mutations caught\n`);
  return bad ? 1 : 0;
}

if (require.main === module) process.exit(main());
module.exports = { MUTATIONS, main };

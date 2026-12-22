#!/usr/bin/env node
'use strict';
// Red-green-red for the feature-evidence CLI (`cheaper features`, `cheaper chats`, the dashboard block).
//
//   node scripts/attribution_cli_mutation_check.js [--skip-importers]
//
// 1. GREEN: the three attribution test files and the importer tests it names pass on the real tree.
// 2. For each mutation below, a COPY of cli/ gets one planted defect, the SAME three test files run
//    on the copy, and every test the mutation is named for must turn red. A mutation whose text is
//    not found exactly once is a failure of THIS script (a vacuous mutation proves nothing).
// The tracked sources are never touched: only a temp copy is edited.

const fs = require('fs');
const os = require('os');
const path = require('path');
const { spawnSync } = require('child_process');

const CLI = path.join(__dirname, '..');
const OWN = ['test/attribution.test.js', 'test/attribution_render.test.js', 'test/attribution_cli.test.js'];
const IMPORTERS = ['test/cli_help.test.js', 'test/monitor.test.js', 'test/reports.test.js', 'test/peek_privacy.test.js',
  'test/freshness.test.js'];

const T = {
  flag: 'the evidence routes are requested only when /healthz says attribution is true',
  query: 'filters become the exact query string the gateway receives',
  json: '--json is the gateway payload and nothing invented',
  unknown: 'explain of an unknown id says so and exits 1; a known id exits 0',
  block: 'the dashboard features block has no total key and sums nothing',
  small: 'small contracts: api keeps an error body only on request, `features open` uses the Features tab, the package ships the files',
  words: 'every value range is preceded by the word estimated, labelled a price range, and no "sav" stem appears',
  lab: 'colour: only a measured or lab grade may be green; waiting is grey; none when colour is off',
  flags: 'flags: every error is a plain sentence and every accepted form is parsed',
  iso: 'the tests run inside a sandbox HOME, never the real ~/.cheaper',
  sum: 'nothing is summed across features and there is no total row',
  unk0: 'unknown stays unknown: an unpriced stratum is not 0 and a missing record is not 0',
  esc: 'server text cannot put an escape sequence on the terminal',
  chats: 'chats: columns, inferred markers, and never any text',
  helpers: 'number and time helpers, known answers',
  pipe: 'the dispatcher prints the table, explain and chats, and prints no colour into a pipe',
  cells: 'hand-derived cells: calls seen, fire rate and the estimated range for each fixture row',
};

const M = (id, file, find, replace, red) => ({ id, file, find, replace, red });
const MUTATIONS = [
  M('drop the /healthz flag check', 'src/attribution.js', "if (!h.body || h.body.attribution !== true) return nothing('gateway_too_old');", '', [T.flag]),
  M('print a total row', 'src/attribution_render.js', "lines.push('', '  ' + p.dim(NOTICE));",
    "lines.push('', '  Total estimated: ' + F.pct(rows.reduce((s, r) => s + ((r.effect && r.effect.spend_fraction && r.effect.spend_fraction.hi) || 0), 0)));", [T.sum]),
  M('add a total key to the dashboard block', 'src/attribution.js', 'verdict_families: families,', 'verdict_families: families, total_features: rows.length,', [T.block]),
  M('remove the word estimated', 'src/attribution_render.js', "return 'estimated ' + F.pct(sf.lo)", 'return F.pct(sf.lo)', [T.words, T.cells]),
  M('send --model under the wrong name', 'src/attribution_args.js', 'p.served = o.model;', 'p.model = o.model;', [T.query, T.pipe]),
  M('colour even into a pipe', 'src/attribution_fmt.js', 'return !!(s && s.isTTY);', 'return true;', [T.pipe, T.helpers]),
  M('--json adds a key', 'src/attribution.js', 'if (o.json) { out(JSON.stringify(shown, null, 2)); return 0; }',
    'if (o.json) { out(JSON.stringify(Object.assign({ ok: true }, shown), null, 2)); return 0; }', [T.json]),
  M('a sav- word appears beside an estimate', 'src/attribution_render.js', "return 'no value record';", "return 'no value saved';", [T.words, T.cells]),
  M('the price range label is dropped', 'src/attribution_render.js', "const VALUE_LABEL = 'price range (estimator error not included)';", "const VALUE_LABEL = 'range';", [T.words]),
  M('rank-by is sent as the old parameter name', 'src/attribution_args.js', 'p.rank_by = o.rankBy;', 'p.profile = o.rankBy;', [T.query]),
  M('a lab result is counted as contributing', 'src/attribution_render.js', "return v.code === 'lab_effective' ? 'lab_only' : v.family;", 'return v.family;', [T.lab]),
  M('the dashboard block is keyed by a total-like name', 'src/attribution.js', "top_contributors: {", "top_contributors_total: {", [T.block]),
  M('an unpriced stratum prints as 0%', 'src/attribution_render.js', "return 'not priced';", "return '0%';", [T.unk0]),
  M('server text may carry an escape', 'src/attribution_fmt.js', ".replace(/[\\u0000-\\u001f\\u007f-\\u009f\\u2028\\u2029]/g, ' ')", '', [T.esc]),
  M('a chat id leaks into the chats table', 'src/attribution_detail.js', "(F.clean(c.harness) || 'unknown')", "(F.clean(c.harness) || 'unknown') + ' ' + F.clean(c.chat_ref)", [T.chats]),
  M('today is read in UTC, not locally', 'src/attribution_fmt.js', "timeZone: tz || undefined, year: 'numeric'", "timeZone: 'UTC', year: 'numeric'", [T.query, T.helpers]),
  M('api keeps an error body for everyone', 'src/api.js', 'if (opts.keepErrorBody) {', 'if (true) {', [T.small]),
  M('--sunset keeps every row', 'src/attribution.js', 'const candidate = (r) => !!(r && r.verdict && r.verdict.sunset_candidate === true);', 'const candidate = () => true;', [T.json]),
  M('an unknown id exits 0', 'src/attribution.js', "      return 1;\n    }\n    out(o.json ? JSON.stringify(body", "      return 0;\n    }\n    out(o.json ? JSON.stringify(body", [T.unknown]),
];

function run(root, files) {
  const r = spawnSync(process.execPath, ['--test', '--test-reporter=tap', ...files], { cwd: root, encoding: 'utf8', timeout: 900000, maxBuffer: 1 << 28 });
  const out = (r.stdout || '') + (r.stderr || '');
  const failed = [...out.matchAll(/^\s*not ok \d+ - (.+?)(?: # .*)?$/gm)].map((m) => m[1]);
  const n = (k) => Number((out.match(new RegExp('^# ' + k + ' (\\d+)', 'm')) || [0, NaN])[1]);
  return { failed, tests: n('tests'), pass: n('pass'), fail: n('fail'), out };
}

function main() {
  let bad = 0;
  const real = run(CLI, OWN.concat(process.argv.includes('--skip-importers') ? [] : IMPORTERS));
  console.log(`GREEN real tree: tests ${real.tests}, pass ${real.pass}, fail ${real.fail}`);
  if (!(real.tests > 0 && real.fail === 0)) { console.log('NOT GREEN: ' + real.failed.join(' | ')); return 1; }
  const tmp = fs.mkdtempSync(path.join(os.tmpdir(), 'attr-cli-mut-'));
  const root = path.join(tmp, 'cli');
  fs.cpSync(CLI, root, { recursive: true, filter: (p) => !p.split(path.sep).includes('node_modules') });
  try {
    const base = run(root, OWN);
    console.log(`GREEN copy:      tests ${base.tests}, pass ${base.pass}, fail ${base.fail}`);
    if (!(base.tests > 0 && base.fail === 0)) { console.log('NOT GREEN: ' + base.failed.join(' | ')); return 1; }
    for (const m of MUTATIONS) {
      const f = path.join(root, m.file);
      const original = fs.readFileSync(path.join(CLI, m.file), 'utf8');
      const hits = original.split(m.find).length - 1;
      if (hits !== 1) { console.log(`VACUOUS  ${m.id}: the text occurs ${hits} times`); bad++; continue; }
      fs.writeFileSync(f, original.replace(m.find, () => m.replace));
      if (fs.readFileSync(f, 'utf8') === original) { console.log(`VACUOUS  ${m.id}: nothing changed`); bad++; continue; }
      const r = run(root, OWN);
      fs.writeFileSync(f, original);
      const missed = m.red.filter((name) => !r.failed.includes(name));
      console.log(`${missed.length ? 'NOT RED ' : 'RED ok  '} ${m.id}: ${r.failed.length} red [${r.failed.join(' | ')}]`
        + (missed.length ? `  EXPECTED RED BUT GREEN: ${missed.join(' | ')}` : ''));
      if (missed.length) bad++;
    }
    const after = run(root, OWN);
    console.log(`GREEN again:     tests ${after.tests}, pass ${after.pass}, fail ${after.fail}`);
    if (after.fail !== 0) bad++;
  } finally { fs.rmSync(tmp, { recursive: true, force: true }); }
  console.log(bad ? `FAILED: ${bad} problem(s)` : `OK: ${MUTATIONS.length} mutations each turned their named tests red`);
  return bad ? 1 : 0;
}

process.exitCode = main();

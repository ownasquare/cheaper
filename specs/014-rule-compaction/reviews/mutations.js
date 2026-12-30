'use strict';
// The planted faults of tasks.md (T001, T002, T004, T005, T013): each is put into the source, the task's tests run,
// at least one must fail, and the source is restored. Run from the root of a throwaway copy (heavy-run makes one).
// `--check` only checks the anchors.
const fs = require('fs');
const path = require('path');
const { spawnSync } = require('child_process');

const L = 'cli/src/rule_ledger.js';
const G = 'cli/assets/plugin/hooks/rule_guard.js';
const C = 'cli/src/rule_compact.js';
const W = 'cli/src/rule_work.js';
const A = 'cli/src/rule_watch.js';
const t = (n) => `cli/test/${n}.test.js`;
// The write of the place and its read-back, whatever its arguments are.
const PLACE = /  putFile\(place, item\.copy,.*\n(?:.*\n){3}/;

// [name, file, [[from, to], ...], tests]
const LIST = [
  ['T001 the reader search returns nothing', L, [['search = quotedHits', 'search = () => []']], [t('rule_ledger')]],
  ['T001 the except class is ignored', L, [['except: /\\b(?:unless|except|without|other than)\\b/i', 'except: /(?!)/']], [t('rule_ledger')]],
  ['T002 the source digest is not compared', G, [['sha(source) === entry.sha', 'source.length > 0']], [t('rule_guard')]],
  ['T002 the copy digest check is skipped', G, [['copy && sha(copy) === entry.copySha', 'copy']], [t('rule_guard')]],
  ['T004 settings written before the places', C, 'move-place', [t('rule_compact_install')]],
  ['T004 places removed without reading back', C, [['if (why || stillWired(p, m)) {', 'if (false) {']], [t('rule_compact_install')]],
  ['T005 a word match is taken as a quote', W, [["return range.includes(quote) ? 'same' : 'missing';", "return quote.split(/\\s+/).some((x) => range.includes(x)) ? 'same' : 'missing';"]], [t('rule_work')]],
  ['T005 a line comes back without its heading', W, [['if (!above) { back.add(head.j); more = true; }', '']], [t('rule_work')]],
  ['T013 a missing answer is the same', W, [["if (got.length !== 1) return 'missing';", "if (got.length !== 1) return 'same';"]], [t('rule_writer'), t('rule_work')]],
  ['T013 no daily limit', A, [['if (!run.hand && usedToday(x) + estimate(src.chars) > DAY_TOKENS)', 'if (false)'], ['over: run.hand ? undefined : (n) => usedToday(x) + n >= DAY_TOKENS,', 'over: undefined,']], [t('rule_watch')]],
];

const run = (files) => {
  const r = spawnSync(process.execPath, ['--test', '--test-reporter=tap', ...files], { encoding: 'utf8', timeout: 600000 });
  const text = r.stdout || '';
  return {
    total: Number((/^# tests (\d+)/m.exec(text) || [])[1] || 0),
    red: [...text.matchAll(/^ *not ok \d+ - (.*)$/gm)].map((m) => m[1]).filter((x) => !x.endsWith('.test.js')),
  };
};

const check = process.argv.includes('--check');
let bad = 0;
for (const [name, file, pairs, files] of LIST) {
  const src = fs.readFileSync(path.resolve(file), 'utf8');
  let next = src;
  let found = true;
  let edits = pairs;
  if (pairs === 'move-place') {
    const block = (PLACE.exec(src) || [''])[0];
    edits = [[block, ''], ["\n  step('settings');\n  ", `\n  step('settings');\n${block}  `]];
    found = Boolean(block);
  }
  for (const [from, to] of edits) {
    if (next.split(from).length !== 2) found = false;
    next = next.replace(from, () => to);
  }
  if (!found) { console.log(`ANCHOR   ${name}`); bad++; continue; }
  if (check) continue;
  fs.writeFileSync(file, next);
  let r;
  try { r = run(files); } finally { fs.writeFileSync(file, src); }
  const ok = r.total > 0 && r.red.length > 0;
  if (!ok) bad++;
  console.log(`${ok ? 'killed  ' : 'SURVIVED'} ${name}  [${r.total} tests, ${r.red.length} red] ${r.red.slice(0, 4).join(' | ')}`);
}
console.log(`faults ${LIST.length}, not killed ${bad}`);
process.exitCode = bad ? 1 : 0;

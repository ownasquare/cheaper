'use strict';
// specs/014-rule-compaction T001 (FR-007 to FR-010, SC-002). All rule names and texts are invented.
const test = require('node:test');
const assert = require('node:assert');
const fs = require('fs');
const os = require('os');
const path = require('path');
const L = require('../src/rule_ledger');

const FIX = path.join(__dirname, 'fixtures', 'rule-compact');
const read = (n) => fs.readFileSync(path.join(FIX, n), 'utf8');
const linked = (n) => `/invented/home/rules/${n}.md`;
const pair = (n) => ({
  source: read(`${n}.md`), copy: read(`${n}.copy.md`), ledger: JSON.parse(read(`${n}.ledger.json`)),
  linkedPath: linked(n), sourcePath: linked(n),
});
const codes = (r) => [...new Set(r.findings.map((f) => f.code))].sort();
const tmp = () => fs.mkdtempSync(path.join(os.tmpdir(), 'rule-ledger-'));

// Replace text in the copy (or add a line) and bring the copy digest up to date.
function mutate(fault) {
  const p = pair('billing-steps');
  if (fault.copy) {
    const [from, to] = fault.copy;
    assert.ok(p.copy.includes(from), `the fault's text is in the copy: ${from}`);
    p.copy = p.copy.replace(from, to);
  }
  if (fault.append) p.copy += `${fault.append}\n`;
  if (fault.ledger) fault.ledger(p.ledger);
  p.ledger.copy.sha = L.sha(p.copy);
  return p;
}
const entryOf = (ledger, text) => {
  const line = pair('billing-steps').source.split('\n').findIndex((l) => l.includes(text)) + 1;
  assert.ok(line > 0, text);
  return ledger.entries.find((e) => e.from === line);
};

// [name, its own code, the whole set of codes it gives, the change]
const FAULTS = [
  ['an uncovered line', 'uncovered', ['added', 'uncovered'], { ledger: (l) => l.entries.splice(l.entries.indexOf(entryOf(l, 'may post')), 1) }],
  ['one covered twice', 'covered_twice', ['covered_twice'], { ledger: (l) => l.entries.push({ ...entryOf(l, 'may post') }) }],
  ['a range outside the copy', 'range_outside', ['added', 'range_outside'], { ledger: (l) => { entryOf(l, 'may post').at = [99, 99]; } }],
  ['a copy line no entry claims', 'added', ['added'], { append: '- Extra remark here.' }],
  ['a changed number', 'number_changed', ['number_changed'], { copy: ['until 14 days', 'until 12 days'] }],
  ['a lost number word', 'number_word_lost', ['number_word_lost'], { copy: ['check three ledgers', 'check the ledgers'] }],
  ['a lost date', 'date_lost', ['date_lost'], { copy: ['from 2026-03-01', 'from that day'] }],
  ['a shortened command', 'command_lost', ['code_invented', 'command_lost'], { copy: ['`ledger-cli export --month last`', '`ledger-cli export`'] }],
  ['a lost path', 'path_lost', ['path_lost'], { copy: ['exports/ledger/month.csv', 'the export folder'] }],
  ['a lost flag', 'flag_lost', ['flag_lost'], { copy: ['pass --dry-first', 'pass the dry option'] }],
  ['"must not" without a forbid word', 'forbid_lost', ['forbid_lost'], { copy: ['must not send', 'must send'] }],
  ['a lost "unless"', 'except_lost', ['except_lost'], { copy: ['final unless manager', 'final; a manager'] }],
  ['a lost ask-first', 'ask_lost', ['ask_lost'], { copy: ['always ask owner approval before', 'always tell the owner before'] }],
  ['a lost condition', 'condition_lost', ['condition_lost'], { copy: ['When the tree is dirty, you should', 'Dirty tree: you should'] }],
  ['"only" turned into "except"', 'only_lost', ['except_added', 'only_lost'], { copy: ['Discounts only for', 'Discounts except for'] }],
  ['"at least" turned into "at most"', 'comparison_flipped', ['comparison_flipped'], { copy: ['at least 2', 'at most 2'] }],
  ['"may" turned into "may not"', 'forbid_added', ['forbid_added'], { copy: ['You may post', 'You may not post'] }],
  ['"should" turned into "must"', 'require_added', ['advise_lost', 'require_added'], { copy: ['you should stop', 'you must stop'] }],
  ['an invented number', 'number_invented', ['number_invented'], { copy: ['`ledger-cli export --month last`.', '`ledger-cli export --month last` within 30 minutes.'] }],
  ['a word-for-word string changed by one character', 'wordforword_changed', ['wordforword_changed'], { copy: ['invoice ready to send', 'invoice ready to sent'] }],
  ['a repetition that points to another file', 'repetition_elsewhere', ['repetition_elsewhere'],
    { ledger: (l) => { entryOf(l, 'Remember once again').file = linked('tone-notes'); } }],
];

test('the untouched pairs pass', () => {
  for (const n of ['billing-steps', 'tone-notes']) {
    const p = pair(n);
    const r = L.check(p);
    assert.deepStrictEqual(r.findings, [], n);
    assert.ok(r.counts.entries >= 8, 'something was checked');
  }
});

test('the 21 faults have 21 codes of their own (SC-002)', () => {
  assert.strictEqual(FAULTS.length, 21);
  assert.strictEqual(new Set(FAULTS.map((f) => f[1])).size, 21);
});

for (const [name, own, all, fault] of FAULTS) {
  test(`fault: ${name} is found as ${own}`, () => {
    const got = codes(L.check(mutate(fault)));
    assert.ok(got.includes(own), `${own} in ${got}`);
    assert.deepStrictEqual(got, all);
  });
}

test('the fixture set is 6 invented rule files of 30 KB or more', () => {
  const sources = fs.readdirSync(FIX).filter((n) => n.endsWith('.md') && !n.endsWith('.copy.md'));
  assert.strictEqual(sources.length, 6);
  assert.ok(sources.reduce((a, n) => a + read(n).length, 0) >= 30 * 1024);
});

test('a result and a ledger hold no rule text outside findings', () => {
  const p = pair('billing-steps');
  const r = L.check(p);
  const kept = JSON.stringify({ ...r, findings: [] }) + JSON.stringify(p.ledger);
  const lines = p.source.split('\n').filter((l) => l.length >= 8);
  assert.ok(lines.length > 10);
  for (const l of lines) assert.ok(!kept.includes(l), l);
  const bad = L.check(mutate(FAULTS[4][3]));
  assert.ok(bad.findings.some((f) => f.text && p.source.includes(f.text)), 'the user sees the line');
});

// The 5 planted losses of FR-011. This check cannot see them: a pass is not a proof, and FR-011 judges meaning.
const LOSSES = [
  ['two numbers swapped', ['Retry 3 times, then allow 5 failures.'], ['Retry 5 times, then allow 3 failures.']],
  ['an item moved from a never list to an allowed one', ['Never do these:', '- delete logs', 'Allowed:', '- read logs'],
    ['Never do these:', 'Allowed:', '- delete logs', '- read logs']],
  ['a dropped who', ['The manager must approve refunds.'], ['Refunds must be approved.']],
  ['one of three merged prohibitions gone', ['Do not log names.', 'Do not log emails.', 'Do not log phones.'],
    ['Do not log names or emails.'], [1, 1, 1]],
  ['a widened scope', ['Use this only for annual plans.'], ['Use this only for plans.']],
];
for (const [name, from, to, at] of LOSSES) {
  test(`cannot see: ${name}`, () => {
    const source = `${from.join('\n')}\n`;
    const copy = `Full text: ${linked('x')}\n${to.join('\n')}\n`;
    const where = (i) => (at ? at[i] : to.indexOf(from[i]) >= 0 ? to.indexOf(from[i]) + 1 : i + 1) + 1;
    const entries = from.map((l, i) => ({ from: i + 1, to: i + 1, how: 'compacted', at: [where(i), where(i)] }));
    const r = L.check({ source, copy, ledger: { source: { sha: L.sha(source) }, copy: { sha: L.sha(copy) }, entries } });
    assert.strictEqual(r.counts.entries, from.length);
    assert.deepStrictEqual(r.findings, []);
  });
}

test('strength words are read as whole words', () => {
  assert.deepStrictEqual([...L.classesOf('You cannot do it.')], ['forbid']);
  assert.deepStrictEqual([...L.classesOf("You can't do it.")].sort(), ['forbid']);
  assert.deepStrictEqual([...L.directions('send it over the network')], []);
  assert.deepStrictEqual([...L.directions('no more than 5 tries')], ['max']);
  assert.deepStrictEqual([...L.directions('3 days or more')], ['min']);
});

// ---------------------------------------------------------------------------- word for word (FR-009)

function world() {
  const home = tmp();
  const config = path.join(home, '.claude');
  const readers = path.join(home, 'tools');
  for (const d of [path.join(config, 'rules'), path.join(config, 'hooks'), path.join(config, 'skills', 'bill'), readers]) {
    fs.mkdirSync(d, { recursive: true });
  }
  const source = path.join(config, 'rules', 'billing-steps.md');
  fs.writeFileSync(source, read('billing-steps.md'));
  return { home, config, readers, source, text: read('billing-steps.md') };
}

test('a hook script, a test and a skill that quote the rule are found with file and line', () => {
  const w = world();
  const hook = path.join(w.config, 'hooks', 'report.js');
  const spec = path.join(w.readers, 'billing.test.js');
  const skill = path.join(w.config, 'skills', 'bill', 'SKILL.md');
  fs.writeFileSync(hook, `// reads billing-steps.md\n\nconst want = 'invoice ready to send';\n`);
  fs.writeFileSync(spec, `const f = 'rules/billing-steps.md';\nassert(f.includes("discounts are applied only"));\n`);
  fs.writeFileSync(skill, `Read billing-steps.md and look for "the manager steps in" there.\n`);
  const r = L.findWordForWord({ sourcePath: w.source, text: w.text, configDir: w.config, readers: [w.readers] });
  assert.ok(r.ok, r.reason);
  const at = (file) => r.strings.filter((s) => s.reader === file).map((s) => [s.readerLine, w.text.split('\n')[s.line - 1].slice(s.at, s.at + s.len)]);
  assert.deepStrictEqual(at(hook), [[3, 'invoice ready to send']]);
  assert.deepStrictEqual(at(spec), [[2, 'discounts are applied only']]);
  assert.deepStrictEqual(at(skill), [[1, 'the manager steps in']]);
  fs.rmSync(w.home, { recursive: true, force: true });
});

test('a hook command in the settings and the script it starts are readers', () => {
  const w = world();
  const script = path.join(w.home, 'gate.sh');
  fs.writeFileSync(script, `# billing-steps.md\ngrep "stop what you are doing" "$1"\n`);
  fs.writeFileSync(path.join(w.config, 'settings.json'),
    JSON.stringify({ hooks: { Stop: [{ hooks: [{ type: 'command', command: `sh ${script}` }] }] } }));
  const r = L.findWordForWord({ sourcePath: w.source, text: w.text, configDir: w.config });
  assert.ok(r.ok, r.reason);
  assert.ok(r.strings.some((s) => s.reader === script && s.readerLine === 2));
  fs.rmSync(w.home, { recursive: true, force: true });
});

test('an unreadable folder and a missed planted reader stop with a reason, not an empty list', () => {
  const w = world();
  const locked = path.join(w.readers, 'locked');
  fs.mkdirSync(locked);
  fs.chmodSync(locked, 0);
  const a = L.findWordForWord({ sourcePath: w.source, text: w.text, configDir: w.config, readers: [w.readers] });
  fs.chmodSync(locked, 0o700);
  assert.strictEqual(a.ok, false);
  assert.match(a.reason, /could not be read/);
  assert.strictEqual(a.strings, undefined);
  const b = L.findWordForWord({ sourcePath: w.source, text: w.text, configDir: w.config, search: () => [] });
  assert.deepStrictEqual([b.ok, /planted reader/.test(b.reason), b.strings], [false, true, undefined]);
  const c = L.findWordForWord({ sourcePath: w.source, text: w.text, configDir: w.config, readers: [path.join(w.home, 'gone')] });
  assert.strictEqual(c.ok, false);
  fs.rmSync(w.home, { recursive: true, force: true });
});

// ---------------------------------------------------------------------------- the linked document (FR-010)

test('a moved line missing from --moved-to, or changed by one character, or a linked file that loads by itself, fails', () => {
  const dir = tmp();
  const p = pair('billing-steps');
  const doc = path.join(dir, 'history.md');
  fs.writeFileSync(doc, p.source);
  assert.deepStrictEqual(L.check({ ...p, movedTo: doc }).findings, []);
  const old = 'In the old system of 2019';
  fs.writeFileSync(doc, p.source.split('\n').filter((l) => !l.startsWith(old)).join('\n'));
  assert.deepStrictEqual(codes(L.check({ ...p, movedTo: doc })), ['moved_missing']);
  fs.writeFileSync(doc, p.source.replace(old, 'In the old system of 2018'));
  assert.deepStrictEqual(codes(L.check({ ...p, movedTo: doc })), ['moved_missing']);
  const config = path.join(dir, '.claude');
  fs.mkdirSync(path.join(config, 'rules'), { recursive: true });
  for (const f of [path.join(config, 'rules', 'history.md'), path.join(dir, 'AGENTS.md')]) {
    fs.writeFileSync(f, p.source);
    assert.deepStrictEqual(codes(L.check({ ...p, movedTo: f, configDir: config })), ['linked_loads'], f);
  }
  const at = L.check({ ...p, movedTo: path.join(dir, 'none.md') });
  assert.deepStrictEqual(codes(at), ['linked_unreadable']);
  fs.rmSync(dir, { recursive: true, force: true });
});

test('013 signals: at least three of them, or all, stay in the copy', () => {
  const dir = tmp();
  const source = 'Run `shed-tool` with `order.csv` and `seed_tray`, then `map_case`.\n';
  fs.writeFileSync(path.join(dir, 'garden.md'), source);
  const signals = L.signalsFor(path.join(dir, 'garden.md'), dir);
  assert.ok(signals.length >= 3, String(signals));
  const p = pair('billing-steps');
  assert.deepStrictEqual(codes(L.check({ ...p, signals })), ['signal_lost']);
  assert.deepStrictEqual(codes(L.check({ ...p, signals: ['ledger-cli'] })), []);
  assert.deepStrictEqual(codes(L.check({ ...p, signals: ['ledger-cli', 'no-such-word'] })), ['signal_lost']);
  fs.rmSync(dir, { recursive: true, force: true });
});

test('the first copy line names the linked document, a stale digest is refused, frontmatter alone may go unloaded', () => {
  const p = pair('billing-steps');
  assert.deepStrictEqual(codes(L.check({ ...p, linkedPath: '/invented/other.md' })), ['first_line']);
  assert.deepStrictEqual(codes(L.check({ ...p, copy: `${p.copy}\n` })), ['copy_digest']);
  const m = mutate({ ledger: (l) => { entryOf(l, 'may post').how = 'not_loaded'; } });
  assert.ok(codes(L.check(m)).includes('not_loaded_wrong'));
});

test('a NAME=v1 marker and a fenced command stay byte for byte', () => {
  const source = 'Keep this.\nMARK_X=v1\n\n```\nshed-run --all now\n```\n';
  const copy = 'Full text: /invented/x.md\nKeep this.\nMARK_X=v2\n```\nshed-run --all\n```\n';
  const e = (from, to, a, b) => ({ from, to, how: 'compacted', at: [a, b] });
  const r = L.check({ source, copy, ledger: { source: { sha: L.sha(source) }, copy: { sha: L.sha(copy) },
    entries: [e(1, 1, 2, 2), e(2, 2, 3, 3), e(4, 6, 4, 6)] } });
  assert.ok(codes(r).includes('wordforword_changed'), String(codes(r)));
  assert.ok(codes(r).includes('command_lost'), String(codes(r)));
});

test('a reader that is not searched is named, not dropped', () => {
  const w = world();
  fs.writeFileSync(path.join(w.config, 'hooks', 'blob'), 'billing-steps.md\0');
  fs.writeFileSync(path.join(w.config, 'settings.json'),
    JSON.stringify({ hooks: { Stop: [{ hooks: [{ type: 'command', command: 'node ./gone.js' }] }] } }));
  const r = L.findWordForWord({ sourcePath: w.source, text: w.text, configDir: w.config });
  assert.deepStrictEqual(r.skipped.map((s) => s.why).sort(), ['binary', 'script not found']);
  fs.rmSync(w.home, { recursive: true, force: true });
});

test('a path cut from a glob is neither lost nor invented; an invented glob still is', () => {
  const codes = (source, copy, entry) => L.check({
    source, copy, ledger: { source: { sha: L.sha(source) }, copy: { sha: L.sha(copy) }, entries: entry, wordForWord: [] },
  }).findings.map((f) => f.code);
  const fence = '```sh\nwater --check beds/*.test.js\n```\n';
  assert.deepStrictEqual(codes(fence, `Full: /invented/shed.md\n${fence}`, [{ from: 1, to: 3, how: 'verbatim', at: [2, 4] }]), []);
  const prose = 'Check every beds/*.test.js file before watering.';
  const one = [{ from: 1, to: 1, how: 'compacted', at: [2, 2] }];
  assert.deepStrictEqual(codes(`${prose}\n`, `Full: /invented/shed.md\n${prose}\n`, one), []);
  assert.deepStrictEqual(codes('Check the beds.\n', 'Full: /invented/shed.md\nCheck the beds/*.test.js.\n', one), ['path_invented']);
});

test('a changed file name with two dots, a suffix or a leading dot is found', () => {
  for (const [was, now] of [['app.config.js', 'web.config.js'], ['billing.test.js', 'gateway.test.js'],
    ['shed.toml.backup', 'shed.toml'], ['.env.dev', '.env.prod'], ['worker.ts', 'server.ts']]) {
    const source = `Check ${was} before watering.\n`;
    const copy = `Full: /invented/shed.md\nCheck ${now} before watering.\n`;
    const found = L.check({
      source, copy, ledger: { source: { sha: L.sha(source) }, copy: { sha: L.sha(copy) },
        entries: [{ from: 1, to: 1, how: 'compacted', at: [2, 2] }], wordForWord: [] },
    }).findings.map((f) => f.code);
    assert.ok(found.includes('path_lost'), `${was} -> ${now}: ${found}`);
    const same = `Full: /invented/shed.md\n${source}`;
    assert.deepStrictEqual(L.check({
      source, copy: same, ledger: { source: { sha: L.sha(source) }, copy: { sha: L.sha(same) },
        entries: [{ from: 1, to: 1, how: 'compacted', at: [2, 2] }], wordForWord: [] },
    }).findings, [], was);
  }
});

test('a line that binds is not only linked, whatever the writer calls it (FR-011)', () => {
  const found = (line) => {
    const source = `# Shed\n${line}\n`;
    const copy = `Full: /invented/shed.md\n# Shed\n`;
    return L.check({ source, copy, ledger: { source: { sha: L.sha(source) }, copy: { sha: L.sha(copy) },
      entries: [{ from: 1, to: 1, how: 'compacted', at: [2, 2] }, { from: 2, to: 2, how: 'moved', why: 'history' }] } })
      .findings.filter((f) => f.code === 'moved_requirement').map((f) => f.line);
  };
  for (const line of ['Never water at noon.', 'You must ask first.', "Don't stack sacks.", 'Water at most 3 times.',
    'Water with `--check` set.', 'Run it with --slow on the beds.']) assert.deepStrictEqual(found(line), [2], line);
  assert.deepStrictEqual(found('The shed was painted one spring.'), []);
});

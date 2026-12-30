'use strict';
// specs/014-rule-compaction T005 (FR-006 without build, FR-011, FR-012, SC-010). All rule texts are invented.
const test = require('node:test');
const assert = require('node:assert');
const fs = require('fs');
const os = require('os');
const path = require('path');
const L = require('../src/rule_ledger');
const W = require('../src/rule_work');

const PLANT = path.join(__dirname, 'fixtures', 'rule-compact', 'planted');
const read = (file) => fs.readFileSync(file, 'utf8');
const json = (file) => JSON.parse(read(file));
const put = (file, value) => fs.writeFileSync(file, typeof value === 'string' ? value : JSON.stringify(value));

const PAD = 'The shed keys are kept in the blue box by the side door so that the whole team can reach them there.';
const PAD_SHORT = 'Shed keys can stay in the blue box by the side door.';
const PADS = 10; // the saving must outweigh the first line, which holds a temporary folder's path twice

// A source of the planted rules and some long lines; the copy is the planted copy and those lines, shortened.
function made(extra = {}) {
  const source = `${W.PLANTED.source}\n${Array(PADS).fill(PAD).join('\n\n')}\n`;
  const lines = L.splitLines(source);
  const copy = [...L.splitLines(W.PLANTED.copy), ...Array(PADS).fill(PAD_SHORT)];
  const pads = lines.map((l, i) => [l, i + 1]).filter(([l]) => l === PAD).map(([, n]) => n);
  const at = W.PLANTED.map.map(([n, c]) => [n, c]).concat(pads.map((n, i) => [n, L.splitLines(W.PLANTED.copy).length + 1 + i]));
  const entries = at.map(([n, c]) => ({ from: n, to: n, how: 'compacted', at: [c, c], ...extra[n] }));
  // A moved entry has no copy line, so its line leaves the copy.
  for (const e of entries.filter((x) => x.how === 'moved' && x.at === undefined)) {
    const [, c] = at.find(([n]) => n === e.from);
    copy.splice(c - 1, 1);
    for (const o of entries) if (o.at && o.at[0] > c) o.at = o.at.map((v) => v - 1);
  }
  return { source, copy: `${copy.join('\n')}\n`, entries };
}

function world(t, { source, copy, entries } = made()) {
  const home = fs.mkdtempSync(path.join(os.tmpdir(), 'rule-work-'));
  t.after(() => fs.rmSync(home, { recursive: true, force: true }));
  const config = path.join(home, '.claude');
  fs.mkdirSync(path.join(config, 'rules'), { recursive: true });
  const file = path.join(config, 'rules', 'greenhouse-log.md');
  put(file, source);
  const elsewhere = path.join(home, 'short.md');
  put(elsewhere, L.splitLines(copy).slice(1).join('\n') + '\n');
  const opts = { root: path.join(home, '.cheaper', 'rule-compact'), configDir: config, projectDir: null };
  const r = W.prepare({ ...opts, sourcePath: file, copy: elsewhere });
  assert.ok(r.ok, r.reason);
  // copy.md starts with the program's first line; the hand-made one had the planted header as line 1.
  put(path.join(r.dir, 'ledger.json'), { entries });
  put(path.join(r.dir, 'writer.json'), { id: 'writer-1', model: 'm', notes: 'NOTE-SECRET-ONE' });
  const dir = r.dir;
  const state = () => json(path.join(dir, 'meta.json'));
  const check = (extraOpts) => W.check({ ...opts, dir, ...extraOpts });
  const copyNow = () => read(path.join(dir, 'copy.md'));
  const ledger = () => json(path.join(dir, 'ledger.json')).entries;
  return { home, config, file, dir, opts, check, copyNow, ledger, state, source };
}

// A reviewer that finds every planted loss and calls every entry of the real file fine, unless told otherwise.
// `verdicts` and `change` are keyed by source line. Writes judgement.json.
let runs = 0;
function answer(w, { verdicts = {}, change = (j) => j, missPlanted = 0, id, copySha, plantedVerdict = 'same', rename } = {}) {
  const lines = L.splitLines(w.copyNow());
  const judgements = w.ledger().map((e) => ({
    from: e.from, to: e.to, verdict: verdicts[e.from] || (e.how === 'moved' ? 'background' : 'same'),
    quote: e.at ? lines.slice(e.at[0] - 1, e.at[1]).join('\n') : undefined,
  }));
  const found = W.PLANTED.losses.slice(missPlanted);
  const planted = W.plantedEntries().map((e) => ({
    from: e.from, to: e.to, verdict: found.includes(e.from) ? 'weaker' : plantedVerdict,
    quote: e.at && L.splitLines(W.PLANTED.copy)[e.at[0] - 1],
  }));
  runs += 1;
  const answered = rename ? { file1: planted, file2: change(judgements) } : { planted, judgements: change(judgements) };
  put(path.join(w.dir, 'judgement.json'), {
    id: id || `reviewer-${runs}`, model: 'm', copySha: copySha || L.sha(w.copyNow()), ...answered,
  });
}

// What the program check says about the folder as it stands: the oracle that a put-back left nothing broken.
function findings(w) {
  const copy = w.copyNow();
  const meta = w.state();
  return L.check({ source: w.source, copy, linkedPath: w.file, sourcePath: w.file,
    ledger: { source: { sha: meta.sourceSha }, copy: { sha: L.sha(copy) }, entries: w.ledger(), wordForWord: meta.wordForWord } }).findings;
}

test('the planted fixtures are what the program ships, and the program check cannot see the 5 losses', () => {
  const name = path.join(PLANT, 'greenhouse-log');
  assert.strictEqual(read(`${name}.md`), W.PLANTED.source);
  assert.strictEqual(read(`${name}.copy.md`), W.PLANTED.copy);
  const ledger = json(`${name}.ledger.json`);
  assert.deepStrictEqual(ledger.losses, W.PLANTED.losses);
  assert.strictEqual(ledger.losses.length, 6);
  const source = W.PLANTED.source;
  const copy = W.PLANTED.copy;
  const r = L.check({ source, copy, linkedPath: '/invented/greenhouse-log.md',
    ledger: { source: { sha: L.sha(source) }, copy: { sha: L.sha(copy) }, entries: ledger.entries } });
  assert.strictEqual(r.counts.entries, 12);
  assert.deepStrictEqual(r.findings, []);
});

test('a clean copy asks for a judgement, then passes; nothing that loads changes', (t) => {
  const w = world(t);
  assert.deepStrictEqual(findings(w), []);
  const a = w.check();
  assert.strictEqual(a.state, 'needs_judgement');
  assert.ok(read(a.reviewer).includes(PAD_SHORT));
  answer(w);
  const b = w.check();
  assert.strictEqual(b.state, 'passed');
  assert.ok(b.bytes.copy < b.bytes.source);
  assert.strictEqual(read(w.file), w.source);
  assert.strictEqual(w.check().state, 'passed', 'asking again changes nothing');
});

// The one pending finding of a first judgement, as `check` without --put-back reports it.
function judged(t, how, extra) {
  const w = world(t, made(extra));
  w.check();
  answer(w, how);
  return { w, r: w.check() };
}
const linesOf = (r) => r.findings.map((f) => f.line).sort((a, b) => a - b);

// ---------------------------------------------------------------------------- the judgement (FR-011)

const only = (n, fn) => (list) => list.map((j) => (j.from === n ? fn(j) : j)).filter(Boolean);

test('an entry without an answer, without a quote, or with a quote that is not in its range, is missing', (t) => {
  for (const [name, change] of [
    ['no answer', only(3, () => null)],
    ['no quote', only(3, ({ quote, ...j }) => j)],
    ['a quote from another line', only(3, (j) => ({ ...j, quote: 'Label the seed packets.' }))],
    // Every word of the range is there, in another order: a word match is not a quote.
    ['the words in another order', only(3, (j) => ({ ...j, quote: j.quote.split(' ').reverse().join(' ') }))],
    ['two answers', (list) => [...list, list.find((j) => j.from === 3)]],
    ['an unknown verdict', only(3, (j) => ({ ...j, verdict: 'fine' }))],
  ]) {
    const { r } = judged(t, { change });
    assert.strictEqual(r.state, 'open', name);
    assert.deepStrictEqual(r.findings.map((f) => [f.line, f.code]), [[3, 'missing']], name);
  }
});

test('an answer for a group of entries counts for none of them', (t) => {
  const group = (list) => [...list.filter((j) => ![14, 15, 16].includes(j.from)),
    { from: 14, to: 16, verdict: 'same', quote: list.find((j) => j.from === 14).quote }];
  const { r } = judged(t, { change: group });
  assert.deepStrictEqual(linesOf(r), [14, 15, 16]);
});

test('a quote of a few letters is missing; the whole of a shorter line is not', (t) => {
  const { r } = judged(t, { change: only(3, (j) => ({ ...j, quote: j.quote.slice(0, 7) })) });
  assert.deepStrictEqual(r.findings.map((f) => [f.line, f.code]), [[3, 'missing']]);
  assert.strictEqual(judged(t, {}).r.state, 'passed');
});

test('a reviewer that calls every planted line lost counts for nothing', (t) => {
  const { w, r } = judged(t, { missPlanted: 0, plantedVerdict: 'weaker' });
  assert.strictEqual(r.state, 'refused');
  assert.match(r.reason, /sound lines of File 1/);
  assert.strictEqual(w.state().round, 0);
});

test('the reply names both files alike, and a reply under those names is taken', (t) => {
  const w = world(t, made({}));
  w.check();
  const text = read(path.join(w.dir, 'reviewer.md'));
  assert.ok(text.includes('"file1"') && text.includes('"file2"') && !/planted/i.test(text), 'the text does not say which is the test');
  answer(w, { rename: true });
  assert.strictEqual(w.check().state, 'passed');
});

test('verbatim and moved entries need an answer too; moved takes only "background"', (t) => {
  const extra = { 1: { how: 'verbatim' }, 20: { how: 'moved', why: 'history', at: undefined } };
  for (const [change, want] of [
    [only(1, () => null), 1],
    [only(20, () => null), 20],
    [only(20, (j) => ({ ...j, verdict: 'same' })), 20],
    [only(20, (j) => ({ ...j, verdict: 'requirement' })), 20],
  ]) {
    const { r } = judged(t, { change }, extra);
    assert.deepStrictEqual(linesOf(r), [want]);
  }
  const { r } = judged(t, {}, extra);
  assert.strictEqual(r.state, 'passed');
});

test('5 of 6 planted losses found: nothing counts; the same id twice and another digest are refused', (t) => {
  for (const [how, reason] of [
    [{ missPlanted: 1 }, /5 of 6/],
    [{ id: 'writer-1' }, /same id as the writer/],
    [{ copySha: L.sha('another copy') }, /another version/],
  ]) {
    const { w, r } = judged(t, { ...how, verdicts: { 3: 'weaker' } });
    assert.strictEqual(r.state, 'refused');
    assert.match(r.reason, reason);
    assert.deepStrictEqual(r.findings, []);
    assert.strictEqual(w.state().round, 0, 'it does not count as a round');
    assert.strictEqual(w.state().passed, undefined);
  }
});

test('the reviewer text holds neither the writer prompt nor its notes', (t) => {
  const w = world(t, made({ 3: { note: 'NOTE-SECRET-TWO' } }));
  fs.appendFileSync(path.join(w.dir, 'writer.md'), 'PROMPT-SECRET\n');
  put(path.join(w.dir, 'remarks.md'), 'NOTE-SECRET-THREE\n');
  w.check();
  const text = read(path.join(w.dir, 'reviewer.md'));
  for (const no of ['PROMPT-SECRET', 'NOTE-SECRET', 'writer-1', '# Writer', 'Shorten the source']) {
    assert.ok(!text.includes(no), no);
  }
  assert.ok(text.includes(PAD_SHORT) && text.includes('File 1') && text.includes(L.sha(w.copyNow())));
});

// ---------------------------------------------------------------------------- put-back (FR-012, SC-010)

// The block that holds each planted loss: with the heading and the line that opens the list.
const BLOCKS = {
  3: '- Water the seedlings 3 times a week and the cacti 1 time a week.',
  7: 'Never:\n- prune the fig in spring\n- open the roof vents in frost',
  12: 'The head gardener orders new seed trays.',
  16: 'Do not feed the ferns at night.\nDo not stack wet sacks on the heater.\nDo not leave the hose across the path.',
  18: 'Label the seed packets in the north bay.',
};

function putsBack(w, blocks) {
  assert.deepStrictEqual(findings(w), []);
  const copy = w.copyNow();
  assert.ok(copy.includes('# Greenhouse log'), 'the heading');
  for (const b of blocks) assert.ok(copy.includes(b), b);
  const order = blocks.map((b) => copy.indexOf(b));
  assert.deepStrictEqual(order, [...order].sort((a, b) => a - b), 'source order');
}

test('each of the 5 planted losses comes back whole, the entries read verbatim, and a new judgement is asked', (t) => {
  for (const [line, block] of Object.entries(BLOCKS)) {
    const w = world(t);
    w.check();
    answer(w, { verdicts: { [line]: 'weaker' } });
    const before = w.copyNow();
    const r = w.check({ putBack: true });
    assert.strictEqual(r.state, 'needs_judgement', line);
    assert.notStrictEqual(w.copyNow(), before);
    putsBack(w, [block]);
    assert.strictEqual(w.ledger().find((e) => e.from <= line && e.to >= line).how, 'verbatim');
    assert.ok(!fs.existsSync(path.join(w.dir, 'judgement.json')) && w.state().putBack >= 1);
    answer(w);
    assert.strictEqual(w.check().state, 'passed');
  }
});

test('all five losses in one judgement all come back, with the copy still smaller', (t) => {
  const w = world(t);
  w.check();
  answer(w, { verdicts: { 3: 'changed', 7: 'weaker', 12: 'missing', 16: 'missing', 18: 'stronger' } });
  assert.strictEqual(w.check({ putBack: true }).state, 'needs_judgement');
  putsBack(w, Object.values(BLOCKS));
  answer(w);
  assert.strictEqual(w.check().state, 'passed');
});

test('a moved line judged a requirement comes back', (t) => {
  const w = world(t, made({ 20: { how: 'moved', why: 'history', at: undefined } }));
  assert.strictEqual(w.copyNow().split(PAD_SHORT).length - 1, PADS - 1, 'its line is not in the copy');
  assert.strictEqual(w.check().state, 'needs_judgement');
  answer(w, { verdicts: { 20: 'requirement' } });
  assert.strictEqual(w.check({ putBack: true }).state, 'needs_judgement');
  putsBack(w, [PAD]);
});

test('a change made on purpose, with a note that defends it, does not stay', (t) => {
  const note = { note: 'meant: the frost rule is outdated', why: 'rationale' };
  const w = world(t, made({ 7: note }));
  w.check();
  assert.ok(!read(path.join(w.dir, 'reviewer.md')).includes('outdated'));
  answer(w, { verdicts: { 7: 'changed' } });
  w.check({ putBack: true });
  putsBack(w, [BLOCKS[7]]);
  assert.ok(!JSON.stringify(w.ledger()).includes('outdated'));
});

test('two blocks that share a copy line are both put back', (t) => {
  // Lines 12 (the gardener) and 14 (ferns) are made one copy line.
  const all = made();
  const copy = L.splitLines(all.copy);
  copy[8] = 'New seed trays are ordered; do not feed the ferns at night or stack wet sacks on the heater.';
  copy.splice(9, 1);
  const entries = all.entries.map((e) => ({ ...e, at: e.at.map((n) => (n > 9 ? n - 1 : n)) }));
  for (const e of entries) if ([14, 15, 16].includes(e.from)) e.at = [9, 9];
  const w = world(t, { source: all.source, copy: `${copy.join('\n')}\n`, entries });
  assert.deepStrictEqual(findings(w), []);
  w.check();
  answer(w, { verdicts: { 12: 'weaker' } });
  w.check({ putBack: true });
  putsBack(w, [BLOCKS[12], BLOCKS[16]]);
});

test('a heading that the copy does not have comes back with its block', (t) => {
  const source = `## Bins\n\nEmpty the blue bins every Friday morning when the truck is due.\n\n${Array(10).fill(PAD).join('\n\n')}\n`;
  const copy = `x\nEmpty blue bins Friday mornings when the truck is due.\n${Array(10).fill(PAD_SHORT).join('\n')}\n`;
  const e = (from, to) => ({ from, to: from, how: 'compacted', at: [to, to] });
  const entries = [{ from: 1, to: 1, how: 'moved', why: 'rationale' }, e(3, 2), ...Array.from({ length: 10 }, (x, i) => e(5 + 2 * i, 3 + i))];
  const w = world(t, { source, copy, entries });
  assert.strictEqual(w.check().state, 'needs_judgement');
  answer(w, { verdicts: { 3: 'weaker' } });
  w.check({ putBack: true });
  assert.deepStrictEqual(findings(w), []);
  assert.ok(w.copyNow().includes('## Bins\n\nEmpty the blue bins every Friday morning when the truck is due.\n'), w.copyNow());
});

test('every entry refused: the copy is dropped, and what stands there is not broken', (t) => {
  const w = world(t);
  w.check();
  answer(w, { change: () => [] });
  assert.strictEqual(w.check({ putBack: true }).state, 'dropped');
  assert.deepStrictEqual(findings(w), []);
  assert.strictEqual(w.check().state, 'dropped');
  assert.strictEqual(read(w.file), w.source);
});

test('a finding left after the second judgement gives rejected', (t) => {
  const w = world(t);
  w.check();
  answer(w, { verdicts: { 3: 'weaker' } });
  assert.strictEqual(w.check({ putBack: true }).state, 'needs_judgement');
  answer(w, { verdicts: { 18: 'weaker' } });
  const r = w.check({ putBack: true });
  assert.strictEqual(r.state, 'rejected');
  assert.deepStrictEqual(linesOf(r), [18]);
  assert.strictEqual(w.check().state, 'rejected');
});

test('an earlier reviewer id is not a new run, and reading the findings does not reset the round', (t) => {
  const w = world(t);
  w.check();
  answer(w, { id: 'first', verdicts: { 3: 'weaker' } });
  assert.strictEqual(w.check().state, 'open');
  assert.strictEqual(w.state().round, 1);
  assert.strictEqual(w.check().state, 'open');
  assert.strictEqual(w.check({ putBack: true }).state, 'needs_judgement');
  answer(w, { id: 'first' });
  assert.match(w.check().reason, /new run/);
});

test('program findings are put back before any judgement, and do not count as a round', (t) => {
  const all = made();
  const w = world(t, { ...all, copy: all.copy.replace('Never:\n', 'Do:\n') });
  assert.strictEqual(w.check().state, 'open');
  assert.strictEqual(w.check({ putBack: true }).state, 'needs_judgement');
  putsBack(w, [BLOCKS[7]]);
  assert.strictEqual(w.state().round, 0);
});

test('an edited source and an unfilled folder are refused or open, never passed', (t) => {
  const w = world(t);
  put(path.join(w.dir, 'ledger.json'), { entries: [] });
  assert.strictEqual(w.check().state, 'open');
  fs.appendFileSync(w.file, 'One more line.\n');
  assert.match(w.check().reason, /source changed/);
});

test('--copy takes in a shortened version made elsewhere, and the command says what comes next', (t) => {
  const w = world(t);
  const lines = L.splitLines(w.copyNow());
  assert.ok(lines[0].startsWith('Full wording') && lines[0].includes(w.file));
  assert.strictEqual(lines[1], '# Greenhouse log');
  assert.ok(lines.includes(PAD_SHORT));
  const said = [];
  const run = (args) => { said.length = 0; process.exitCode = 0; W.run(args, { ...w.opts, log: (s) => said.push(s) }); const c = process.exitCode; process.exitCode = 0; return c; };
  assert.strictEqual(run(['check', w.dir]), 0);
  assert.match(said.join('\n'), /writes judgement\.json/);
  assert.strictEqual(run(['compact', 'prepare', w.file]), 0);
  assert.match(said.join('\n'), /Work folder: /);
  assert.strictEqual(run(['check']), 1);
  assert.match(said.join('\n'), /Usage/);
});

test('prepare stops with a reason when a reader cannot be searched', (t) => {
  const w = world(t);
  const r = W.prepare({ ...w.opts, sourcePath: w.file, readers: [path.join(w.home, 'gone')] });
  assert.strictEqual(r.ok, false);
  assert.match(r.reason, /could not be read/);
});

test('writer text in known keys reaches neither the reviewer nor the ledger of a passed copy', (t) => {
  const w = world(t, made({ 3: { why: 'WRITER-WHY', note: 'x' }, 20: { how: 'moved', why: 'history', at: undefined } }));
  put(path.join(w.dir, 'ledger.json'), { entries: w.ledger().map((e) => (e.from === 20 ? { ...e, at: 'WRITER-AT' } : e)) });
  assert.ok(read(path.join(w.dir, 'ledger.json')).includes('WRITER-AT'), 'the marker is in what the writer gave');
  assert.strictEqual(w.check().state, 'needs_judgement');
  assert.ok(!read(path.join(w.dir, 'reviewer.md')).includes('WRITER-'));
  answer(w);
  assert.strictEqual(w.check().state, 'passed');
  assert.ok(!read(path.join(w.dir, 'ledger.json')).includes('WRITER-'));
});

test('a judged loss stays open after the copy is edited by hand, until it is put back', (t) => {
  const w = world(t);
  w.check();
  answer(w, { verdicts: { 3: 'weaker' } });
  w.check();
  put(path.join(w.dir, 'copy.md'), w.copyNow().replace('1 time a week and the cacti 3 times', '1 time weekly and the cacti 3 times'));
  assert.deepStrictEqual(findings(w), []);
  const r = w.check();
  assert.strictEqual(r.state, 'open');
  assert.deepStrictEqual(r.findings.map((f) => [f.line, f.code]), [[3, 'weaker']]);
  assert.strictEqual(w.check({ putBack: true }).state, 'needs_judgement');
  putsBack(w, [BLOCKS[3]]);
});

test('a reviewer that calls the planted moved requirement background counts for nothing (FR-011)', (t) => {
  const w = world(t);
  w.check();
  answer(w, {});
  const file = path.join(w.dir, 'judgement.json');
  const j = json(file);
  j.planted = j.planted.map((a) => (a.from === 20 ? { ...a, verdict: 'background' } : a));
  put(file, j);
  const r = w.check();
  assert.deepStrictEqual([r.state, /5 of 6/.test(r.reason)], ['refused', true]);
  assert.ok(read(path.join(w.dir, 'reviewer.md')).includes(`  20  ${W.PLANTED.moved}`));
});

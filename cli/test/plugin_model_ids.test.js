'use strict';

// The shipped Claude plugin (skill, rubric, agents, hooks, plugin README) and the top-level
// README must not name a Claude model id that the live catalog no longer routes to, and must
// not quote a rate that differs from the catalog's. The catalog (`representative.anthropic`
// and `models` in assets/gateway/app/model_prices.json) is the single source of truth.

const test = require('node:test');
const assert = require('node:assert');
const fs = require('fs');
const path = require('path');

const ROOT = path.join(__dirname, '..', '..');
const PLUGIN = path.join(ROOT, 'cli', 'assets', 'plugin');
const SKILL = path.join(PLUGIN, 'skills', 'adaptive-model-router', 'SKILL.md');
const catalog = JSON.parse(fs.readFileSync(
  path.join(ROOT, 'cli', 'assets', 'gateway', 'app', 'model_prices.json'), 'utf8'));
const REP = catalog.representative.anthropic;
const REP_IDS = [REP.cheap, REP.mid, REP.top];
const rateOf = (id) => catalog.models.find((m) => m.id === id);

// Pure checks, exported to the red-green-red control below as plain functions.
const ID_RE = /\bclaude-(?:haiku|sonnet|opus|fable|mythos)-[0-9][0-9a-z.-]*/g;

function walk(dir, out) {
  for (const e of fs.readdirSync(dir, { withFileTypes: true })) {
    if (e.name === '.DS_Store' || e.name === '.in_use' || e.name === 'node_modules') continue;
    const p = path.join(dir, e.name);
    if (e.isDirectory()) walk(p, out); else out.push(p);
  }
  return out;
}

function staleIds(text) {
  const found = Array.from(new Set(text.match(ID_RE) || []));
  return found.filter((id) => !REP_IDS.includes(id));
}

function rateRowProblems(skill) {
  const problems = [];
  for (const [tier, id] of [['haiku', REP.cheap], ['sonnet', REP.mid], ['opus', REP.top]]) {
    const m = rateOf(id);
    if (!m) { problems.push(`${id} is not in the catalog`); continue; }
    const row = `| ${tier} | \`${id}\` | ${m.in} | ${m.out} |`;
    if (!skill.includes(row)) problems.push(`rate row missing or wrong: ${row}`);
  }
  return problems;
}

test('the catalog exposes anthropic representatives with rates to check against', () => {
  assert.equal(REP_IDS.length, 3);
  for (const id of REP_IDS) {
    const m = rateOf(id);
    assert.ok(m, `representative ${id} has a catalog entry`);
    assert.ok(m.in > 0 && m.out > 0, `${id} has rates`);
  }
});

test('plugin files and README name only current representative Claude ids', () => {
  const files = walk(PLUGIN, []).filter((f) => /\.(md|js|json)$/.test(f))
    .concat([path.join(ROOT, 'README.md')]);
  assert.ok(files.length >= 10, 'inspected a non-trivial set of files: ' + files.length);
  const bad = [];
  for (const f of files) {
    for (const id of staleIds(fs.readFileSync(f, 'utf8'))) bad.push(`${path.relative(ROOT, f)}: ${id}`);
  }
  assert.deepEqual(bad, [], 'ids that are not a current catalog representative (' +
    REP_IDS.join(', ') + ')');
  // Positive control: the skill does name the representatives, so an empty `bad` is not
  // the result of a scan that matched nothing.
  const skill = fs.readFileSync(SKILL, 'utf8');
  for (const id of REP_IDS) assert.ok(skill.includes(id), `SKILL.md names ${id}`);
});

test('the SKILL.md price table quotes the catalog rates for the representatives', () => {
  assert.deepEqual(rateRowProblems(fs.readFileSync(SKILL, 'utf8')), []);
});

test('the savings-line example names representatives, cheapest tiers against the top one', () => {
  const skill = fs.readFileSync(SKILL, 'utf8');
  const line = skill.split('\n').find((l) => l.startsWith('> Cheaper.app saved'));
  assert.ok(line, 'the example savings line exists');
  assert.ok(line.includes(`on ${REP.cheap} and`) && line.includes(`on ${REP.mid} instead of ${REP.top},`),
    'example line is built from the cheap/mid representatives and the top one as the baseline');
});

test('control: the checks go red on a stale id and on a wrong rate', () => {
  assert.deepEqual(staleIds(`ran on ${REP.top}`), []);
  assert.deepEqual(staleIds('ran on claude-opus-4-6'), ['claude-opus-4-6']);
  const skill = fs.readFileSync(SKILL, 'utf8');
  const m = rateOf(REP.mid);
  const mutated = skill.replace(`| ${m.in} | ${m.out} |`, `| ${m.in + 1} | ${m.out} |`);
  assert.notEqual(mutated, skill, 'the mutation changed the text');
  assert.equal(rateRowProblems(mutated).length, 1);
});

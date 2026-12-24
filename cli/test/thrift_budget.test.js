'use strict';
// Token budgets for the token-thrift guidance. Guidance that saves tokens must not
// itself grow into a cost: the policy and the skill description are paid on every
// session, the instruction block on every request in hookless harnesses. Each
// budget below is the measured size at 0.4.0 plus roughly 10% headroom; growing
// past it should be a decision, made by editing the number here with a reason.
//
// Sizes use chars/3.5, the same pessimistic estimate thrift.js prints (no tokenizer
// is available offline). Real tokenizer counts for English run ~15% lower.

const test = require('node:test');
const assert = require('node:assert');
const fs = require('fs');
const path = require('path');

const PLUGIN = path.join(__dirname, '..', 'assets', 'plugin');
const est = (s) => Math.ceil(s.length / 3.5);
const read = (...p) => fs.readFileSync(path.join(PLUGIN, ...p), 'utf8');

const BUDGET = {
  skillBody: 800,
  skillDescription: 64,
  policy: 1150,
  instructionBlock: 380,
  compactGuide: 200,
};

test('the token-thrift skill stays inside its budget', () => {
  const skill = read('skills', 'token-thrift', 'SKILL.md');
  const desc = (skill.match(/^description: (.+)$/m) || [])[1];
  assert.ok(desc, 'SKILL.md has a description line');
  assert.ok(skill.length > 1000, 'non-vacuity: the skill has real content');
  assert.ok(est(desc) <= BUDGET.skillDescription,
    `description ~${est(desc)} tokens > ${BUDGET.skillDescription}; it sits in every session's skill list`);
  assert.ok(est(skill) <= BUDGET.skillBody, `skill ~${est(skill)} tokens > ${BUDGET.skillBody}`);
});

test('the always-on policy stays inside its budget and carries the thrift rules', () => {
  const policy = read('hooks', 'context', 'router-policy.md');
  assert.ok(est(policy) <= BUDGET.policy, `policy ~${est(policy)} tokens > ${BUDGET.policy}`);
  for (const rule of [/fewest words/, /targeted diffs/, /line ranges/, /in parallel/, /Never poll/, /conclusions, not dumps/]) {
    assert.match(policy, rule);
  }
});

test('the hookless-harness instruction block stays inside its budget', () => {
  const T = require('../src/stop_trippin');
  const body = T.thriftBody();
  assert.ok(body.length > 600, 'non-vacuity');
  assert.ok(est(body) <= BUDGET.instructionBlock, `block ~${est(body)} tokens > ${BUDGET.instructionBlock}`);
  assert.ok(T.blockBody().endsWith(body) && T.blockBody().startsWith(T.ruleBody()),
    'markdown targets carry the rules followed by the thrift section');
  assert.ok(!T.ruleBody().includes('Spend fewer tokens'),
    'the Claude rules file (loaded on every request) does not duplicate what the plugin delivers');
});

test('the compaction guide stays inside its budget', () => {
  const { COMPACT_GUIDE } = require(path.join(PLUGIN, 'hooks', 'thrift.js'));
  assert.ok(est(COMPACT_GUIDE) <= BUDGET.compactGuide);
});

test('the policy debounce saves more than the thrift rules added to the policy cost', () => {
  // Before 0.4.0 the policy was injected at session start AND on every prompt, and
  // each injection stays in the transcript. Now: once at session start, then a short
  // reminder every CHEAPER_POLICY_REFRESH (25) prompts. The policy grew by the thrift section, so
  // the comparison uses the NEW (larger) size for the new scheme and the OLD size
  // for the old one.
  const policy = est(read('hooks', 'context', 'router-policy.md'));
  const thriftAdded = est('Spend fewer tokens; output costs ~5x input. Answer in the fewest words that are complete: no preamble, recap or restated question, one answer not alternatives. Edit with targeted diffs; never rewrite whole files or echo code the user already has. Read line ranges, not whole files. Run independent tool calls in parallel in one turn. Never poll whether background work is done; wait for its notice. Brief subagents in a few lines and ask for conclusions, not dumps. Lower effort for mechanical work. Detail: the token-thrift skill.\n');
  const oldPolicy = policy - thriftAdded;
  for (const prompts of [3, 10, 50]) {
    const oldCost = oldPolicy * (1 + prompts);
    const { REMINDER } = require(path.join(PLUGIN, 'hooks', 'thrift.js'));
    const newCost = policy + est(REMINDER) * Math.floor(prompts / 25);
    assert.ok(newCost < oldCost, `${prompts} prompts: new ${newCost} >= old ${oldCost}`);
  }
});

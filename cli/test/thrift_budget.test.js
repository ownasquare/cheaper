'use strict';
// Token budgets for the token-thrift guidance. Guidance that saves tokens must not
// itself grow into a cost: the policy and the skill description are paid on every
// session, the instruction block on every request in hookless harnesses. Each
// budget below is the measured size at 0.5.0 plus roughly 10% headroom; growing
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

test('the always-on policy stays inside its budget', () => {
  const policy = read('hooks', 'context', 'router-policy.md');
  assert.ok(est(policy) <= BUDGET.policy, `policy ~${est(policy)} tokens > ${BUDGET.policy}`);
  assert.match(policy, /in parallel/);
  assert.match(policy, /Never poll/);
});

test('the hookless-harness instruction block stays inside its budget', () => {
  const T = require('../src/stop_trippin');
  const body = T.thriftBody();
  assert.ok(body.length > 600, 'non-vacuity');
  assert.ok(est(body) <= BUDGET.instructionBlock, `block ~${est(body)} tokens > ${BUDGET.instructionBlock}`);
  assert.equal(T.blockBody(), T.ruleBody(), 'by default markdown targets carry the rules only');
  assert.ok(T.blockBody(true).endsWith(body) && T.blockBody(true).startsWith(T.ruleBody()),
    'chosen with --thrift: the rules followed by the thrift section');
  assert.ok(!T.ruleBody().includes('Spend fewer tokens'),
    'the Claude rules file (loaded on every request) does not duplicate what the plugin delivers');
});

test('the compaction guide stays inside its budget', () => {
  const { COMPACT_GUIDE } = require(path.join(PLUGIN, 'hooks', 'thrift.js'));
  assert.ok(est(COMPACT_GUIDE) <= BUDGET.compactGuide);
});

test('the script runner instruction stays inside its budget', () => {
  const script = require(path.join(PLUGIN, 'hooks', 'script_rule.js'));
  const text = script.rule('adaptive-model-router:' + script.AGENT_NAME);
  assert.ok(text.length > 400, 'non-vacuity');
  assert.ok(text.length <= 800, `instruction ${text.length} characters > 800 (spec 016 FR-004)`);
  assert.ok(script.OFF_LINE.length <= 160, 'withdrawal');
});

test('the policy debounce costs less than the policy at every prompt', () => {
  // Before 0.5.0 the policy was injected at session start AND on every prompt. Now: once at session start, then a
  // short reminder every CHEAPER_POLICY_REFRESH (25) prompts.
  const policy = est(read('hooks', 'context', 'router-policy.md'));
  const { REMINDER } = require(path.join(PLUGIN, 'hooks', 'thrift.js'));
  for (const prompts of [3, 10, 50]) {
    const newCost = policy + est(REMINDER) * Math.floor(prompts / 25);
    assert.ok(newCost < policy * (1 + prompts), `${prompts} prompts: ${newCost}`);
  }
});

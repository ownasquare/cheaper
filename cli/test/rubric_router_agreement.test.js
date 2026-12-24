'use strict';

// The rubric quotes how often its own worked examples get the same tier from the gateway
// router. This runs the shipped router.py over those examples and requires the table to match,
// so a router change cannot leave a measured figure in the plugin that is no longer true.

const test = require('node:test');
const assert = require('node:assert');
const fs = require('fs');
const path = require('path');
const { spawnSync } = require('child_process');

const ASSETS = path.join(__dirname, '..', 'assets');
const APP = path.join(ASSETS, 'gateway', 'app');
const RUBRIC = path.join(ASSETS, 'plugin', 'skills', 'adaptive-model-router', 'references',
  'complexity-rubric.md');

function workedExamples(doc) {
  const body = doc.split('## Tier 1')[1].split('## Tie-breakers')[0].replace(/\n {2,}/g, ' ');
  return Array.from(body.matchAll(/^- "(.*?)" → (HANDLED|ESCALATE (sonnet|opus))/gm),
    (m) => ({ text: m[1], tier: m[3] || 'haiku' }));
}

const PROBE = `
import json, sys
sys.path.insert(0, sys.argv[1]); sys.dont_write_bytecode = True
import router
cfg = router.RouterConfig()
ids = json.load(open(sys.argv[1] + '/model_prices.json'))['representative']['anthropic']
req = json.load(sys.stdin)
print(json.dumps({name: [router.decide({'model': ids[key], 'messages': [{'role': 'user', 'content': e['text']}]}, cfg).tier
                         for e in req]
                  for name, key in (('Haiku', 'cheap'), ('Sonnet', 'mid'), ('Opus', 'top'))}))
`;

test('the rubric table matches what the shipped router does with the rubric examples', (t) => {
  const doc = fs.readFileSync(RUBRIC, 'utf8');
  const examples = workedExamples(doc);
  assert.equal(examples.length, 10, 'every worked example was parsed');

  const r = spawnSync('python3', ['-I', '-c', PROBE, APP],
    { input: JSON.stringify(examples), encoding: 'utf8', timeout: 30000 });
  if (r.error && r.error.code === 'ENOENT') return t.skip('python3 is not installed');
  assert.equal(r.status, 0, r.stderr);
  const got = JSON.parse(r.stdout);

  const rank = { haiku: 0, sonnet: 1, opus: 2 };
  for (const [caller, tiers] of Object.entries(got)) {
    const agree = tiers.filter((x, i) => x === examples[i].tier).length;
    const below = tiers.filter((x, i) => rank[x] < rank[examples[i].tier]).length;
    const row = `| ${caller}-tier caller | ${agree}/${examples.length} | ${below}/${examples.length} |`;
    assert.ok(doc.includes(row), 'rubric table is stale; the router now gives: ' + row);
  }
});

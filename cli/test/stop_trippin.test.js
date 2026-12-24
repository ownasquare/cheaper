'use strict';

const test = require('node:test');
const assert = require('node:assert');
const fs = require('fs');
const os = require('os');
const path = require('path');
const { spawnSync } = require('child_process');

const T = require('../src/stop_trippin');
const BIN = path.join(__dirname, '..', 'bin', 'cheaper.js');

function scratch() {
  return fs.mkdtempSync(path.join(os.tmpdir(), 'st-'));
}

function runCli(args, home) {
  const r = spawnSync(process.execPath, [BIN, ...args], {
    stdio: ['ignore', 'pipe', 'pipe'],
    encoding: 'utf8',
    timeout: 30000,
    env: Object.assign({}, process.env, {
      HOME: home,
      USERPROFILE: home,
      CLAUDE_CONFIG_DIR: path.join(home, '.claude'),
    }),
  });
  return { status: r.status, out: (r.stdout || '') + (r.stderr || '') };
}

test('managed block is idempotent and preserves surrounding content', () => {
  const dir = scratch();
  const file = path.join(dir, 'AGENTS.md');
  fs.writeFileSync(file, '# My own notes\n\nKeep me.\n');

  T.upsertMdBlock(file, T.ruleBody());
  T.upsertMdBlock(file, T.ruleBody());

  const s = fs.readFileSync(file, 'utf8');
  assert.equal(s.split(T.START).length - 1, 1, 'exactly one start marker');
  assert.equal(s.split(T.END).length - 1, 1, 'exactly one end marker');
  assert.ok(s.includes('# My own notes'), 'user heading preserved');
  assert.ok(s.includes('Keep me.'), 'user content preserved');
  fs.rmSync(dir, { recursive: true, force: true });
});

test('writes into a file that does not exist yet', () => {
  const dir = scratch();
  const file = path.join(dir, 'nested', 'AGENTS.md');
  T.upsertMdBlock(file, T.ruleBody());
  assert.ok(fs.existsSync(file), 'created through a missing parent directory');
  assert.ok(fs.readFileSync(file, 'utf8').includes('Never assume'));
  fs.rmSync(dir, { recursive: true, force: true });
});

test('remove takes the block out and leaves user content', () => {
  const dir = scratch();
  const file = path.join(dir, 'AGENTS.md');
  fs.writeFileSync(file, '# Mine\n\nBefore.\n');
  T.upsertMdBlock(file, T.ruleBody());
  const removed = T.removeTarget({ file, format: 'md' });

  const s = fs.readFileSync(file, 'utf8');
  assert.equal(removed, true, 'reports it removed something');
  assert.ok(!s.includes(T.START), 'start marker gone');
  assert.ok(!s.includes(T.END), 'end marker gone');
  assert.ok(s.includes('Before.'), 'user content survived');
  fs.rmSync(dir, { recursive: true, force: true });
});

test('remove on an absent block is a no-op, not an error', () => {
  const dir = scratch();
  const file = path.join(dir, 'AGENTS.md');
  fs.writeFileSync(file, '# Nothing of ours here\n');
  assert.equal(T.removeTarget({ file, format: 'md' }), false);
  assert.equal(T.removeTarget({ file: path.join(dir, 'missing.md'), format: 'md' }), false);
  fs.rmSync(dir, { recursive: true, force: true });
});

test('a malformed block fails closed on every reinstall and preserves every byte', () => {
  const dir = scratch();
  const file = path.join(dir, 'AGENTS.md');
  const original = T.START + '\n\nhalf a block\n\n# Important user section\n';
  fs.writeFileSync(file, original);

  assert.throws(() => T.upsertMdBlock(file, T.ruleBody()), /malformed managed block/i);
  assert.equal(fs.readFileSync(file, 'utf8'), original, 'first refusal changed user content');
  assert.throws(() => T.upsertMdBlock(file, T.ruleBody()), /malformed managed block/i);
  assert.equal(fs.readFileSync(file, 'utf8'), original, 'second refusal changed user content');
  fs.rmSync(dir, { recursive: true, force: true });
});

test('remove refuses malformed markers without deleting intervening user text', () => {
  const dir = scratch();
  const file = path.join(dir, 'AGENTS.md');
  const original = T.START + '\n\nhalf a block\n\n# Important user section\n';
  fs.writeFileSync(file, original);

  assert.throws(() => T.removeTarget({ file, format: 'md' }), /malformed managed block/i);
  assert.equal(fs.readFileSync(file, 'utf8'), original);
  fs.rmSync(dir, { recursive: true, force: true });
});

test('duplicate managed blocks are malformed rather than paired across user text', () => {
  const dir = scratch();
  const file = path.join(dir, 'AGENTS.md');
  const block = T.START + '\n\nold\n\n' + T.END;
  const original = block + '\n\n# Important user section\n\n' + block + '\n';
  fs.writeFileSync(file, original);

  assert.throws(() => T.upsertMdBlock(file, T.ruleBody()), /malformed managed block/i);
  assert.equal(fs.readFileSync(file, 'utf8'), original);
  fs.rmSync(dir, { recursive: true, force: true });
});

test('owned formats are whole files and delete cleanly', () => {
  const dir = scratch();
  const mdc = path.join(dir, 'rules', 'never-assume-verify-first.mdc');
  T.writeOwnedFile(mdc, T.mdcBody());
  const s = fs.readFileSync(mdc, 'utf8');
  assert.ok(s.startsWith('---'), 'mdc carries frontmatter');
  assert.ok(s.includes('alwaysApply: true'), 'cursor rule is always applied');
  assert.equal(T.removeTarget({ file: mdc, format: 'mdc' }), true);
  assert.ok(!fs.existsSync(mdc), 'owned file deleted outright');
  fs.rmSync(dir, { recursive: true, force: true });
});

test('only harnesses present on the machine are selected by default', () => {
  const home = scratch();
  fs.mkdirSync(path.join(home, '.codex'), { recursive: true });
  fs.mkdirSync(path.join(home, '.cursor'), { recursive: true });

  const chosen = T.selectTargets([], home).map((t) => t.key).sort();
  assert.deepEqual(chosen, ['codex', 'cursor'], 'absent harnesses are not written to');

  const all = T.selectTargets(['--all-harnesses'], home).map((t) => t.key);
  assert.ok(all.length > chosen.length, '--all-harnesses widens the selection');

  const one = T.selectTargets(['--harness', 'cursor'], home).map((t) => t.key);
  assert.deepEqual(one, ['cursor'], '--harness targets exactly one');
  fs.rmSync(home, { recursive: true, force: true });
});

test('explicit harness selection rejects missing, flag-shaped, conflicting, and unknown values', () => {
  const home = scratch();
  fs.mkdirSync(path.join(home, '.codex'), { recursive: true });

  assert.throws(() => T.selectTargets(['--harness'], home), /requires a value/i);
  assert.throws(() => T.selectTargets(['--harness', '--remove'], home), /requires a value/i);
  assert.throws(
    () => T.selectTargets(['--harness', 'codex', '--all-harnesses'], home),
    /cannot be combined/i,
  );
  assert.throws(() => T.selectTargets(['--harness', 'codexx'], home), /unknown harness/i);
  fs.rmSync(home, { recursive: true, force: true });
});

test('CLI harness errors exit nonzero and write nothing; a valid target stays scoped', () => {
  for (const args of [
    ['stop-trippin', '--harness'],
    ['stop-trippin', '--harness', 'codexx'],
    ['stop-trippin', '--harness', 'codex', '--all-harnesses'],
  ]) {
    const home = scratch();
    fs.mkdirSync(path.join(home, '.codex'), { recursive: true });
    fs.mkdirSync(path.join(home, '.grok'), { recursive: true });
    const r = runCli(args, home);
    assert.equal(r.status, 1, `${args.join(' ')}\n${r.out}`);
    assert.ok(!fs.existsSync(path.join(home, '.codex', 'AGENTS.md')), r.out);
    assert.ok(!fs.existsSync(path.join(home, '.grok', 'AGENTS.md')), r.out);
    fs.rmSync(home, { recursive: true, force: true });
  }

  const home = scratch();
  fs.mkdirSync(path.join(home, '.codex'), { recursive: true });
  fs.mkdirSync(path.join(home, '.grok'), { recursive: true });
  const r = runCli(['stop-trippin', '--harness', 'codex'], home);
  assert.equal(r.status, 0, r.out);
  assert.ok(fs.existsSync(path.join(home, '.codex', 'AGENTS.md')), r.out);
  assert.ok(!fs.existsSync(path.join(home, '.grok', 'AGENTS.md')), r.out);
  fs.rmSync(home, { recursive: true, force: true });

  const allHome = scratch();
  const allResult = runCli(['stop-trippin', '--all-harnesses'], allHome);
  assert.equal(allResult.status, 0, allResult.out);
  for (const target of T.targets(allHome)) {
    assert.ok(fs.existsSync(target.file), '--all-harnesses omitted ' + target.key + '\n' + allResult.out);
  }
  fs.rmSync(allHome, { recursive: true, force: true });
});

test('the harness table covers the major agent tools and includes Claude', () => {
  const keys = T.targets('/tmp/fake-home').map((t) => t.key);
  for (const k of ['claude', 'cursor', 'codex', 'grok', 'copilot']) {
    assert.ok(keys.includes(k), 'covers ' + k);
  }
});

test('the rule text is workspace-agnostic', () => {
  // The whole point of shipping this in a general CLI: it must be correct in any
  // repository, so no project, product, vendor, cloud or framework vocabulary.
  const body = (T.ruleBody() + T.mdcBody()).toLowerCase();
  const forbidden = [
    'beladed', 'wrangler', 'cloudflare', 'ownasquare', 'jest', 'vitest', 'cypress',
    'react', 'npm run', 'd1 ', 'r2 ', 'durable object',
  ];
  for (const word of forbidden) {
    assert.ok(!body.includes(word), 'rule text must not mention "' + word.trim() + '"');
  }
});

test('the rule text carries the operative parts, not just prose', () => {
  const body = T.ruleBody();
  assert.ok(body.includes('Trigger index'), 'has a trigger index so it fires at the right moment');
  assert.ok(body.toLowerCase().includes('pre-existing'), 'covers the dominant failure');
  assert.ok(body.includes('Acknowledgement is not effect'), 'covers 200/exit-0 traps');
  assert.ok(body.includes('unverified'), 'gives the honest fallback when no control was run');
  assert.ok(body.length > 2000, 'substantive, not a stub');
});

test('current Codex message envelopes yield narrative without admitting tool payloads', () => {
  const codexAssistant = {
    type: 'response_item',
    payload: {
      type: 'message', role: 'assistant',
      content: [{ type: 'output_text', text: 'Actually, this is a correction.' }],
    },
  };
  const codexUser = {
    type: 'response_item',
    payload: {
      type: 'message', role: 'user',
      content: [{ type: 'input_text', text: 'I assumed the old behavior.' }],
    },
  };
  assert.deepEqual(T.narrativeFrom(codexAssistant), ['Actually, this is a correction.']);
  assert.deepEqual(T.narrativeFrom(codexUser), ['I assumed the old behavior.']);

  const rejected = [
    { type: 'response_item', payload: { type: 'message', role: 'developer', content: [{ type: 'input_text', text: 'secret' }] } },
    { type: 'response_item', payload: { type: 'function_call', arguments: 'TOOL_SECRET' } },
    { type: 'response_item', payload: { type: 'function_call_output', output: 'TOOL_SECRET' } },
    { message: { role: 'assistant', content: [{ type: 'tool_use', input: 'TOOL_SECRET' }] } },
    { message: { role: 'user', content: [{ type: 'tool_result', content: 'TOOL_SECRET' }] } },
  ];
  for (const record of rejected) assert.deepEqual(T.narrativeFrom(record), []);
});

test('scan reads current Codex corrections and never emits tool payload text', () => {
  const home = scratch();
  const sessions = path.join(home, '.codex', 'sessions');
  fs.mkdirSync(sessions, { recursive: true });
  const records = [
    {
      type: 'response_item',
      payload: {
        type: 'message', role: 'assistant',
        content: [{
          type: 'output_text',
          text: 'Actually, the current Codex envelope works. API_TOKEN=secretvalue123456',
        }],
      },
    },
    {
      type: 'response_item',
      payload: { type: 'function_call_output', output: 'TOOL_SECRET_MUST_NOT_APPEAR' },
    },
  ];
  fs.writeFileSync(path.join(sessions, 'rollout.jsonl'), records.map(JSON.stringify).join('\n'));

  const lines = [];
  const originalLog = console.log;
  console.log = (...args) => lines.push(args.join(' '));
  try {
    assert.equal(T.scan(['--json'], home), 0);
  } finally {
    console.log = originalLog;
  }
  const report = JSON.parse(lines.join('\n'));
  assert.equal(report.items, 1, JSON.stringify(report));
  assert.match(report.findings[0], /current Codex envelope works/);
  assert.match(report.findings[0], /\[redacted-credential-assignment\]/);
  assert.ok(!JSON.stringify(report).includes('secretvalue123456'));
  assert.ok(!JSON.stringify(report).includes('TOOL_SECRET_MUST_NOT_APPEAR'));
  fs.rmSync(home, { recursive: true, force: true });
});

test('programmatic apply and status prove install, exact readback, and removal', () => {
  const home = scratch();
  fs.mkdirSync(path.join(home, '.codex'), { recursive: true });

  assert.equal(T.status(home).installed, false);
  const installed = T.apply(['--harness', 'codex'], home);
  assert.equal(installed.failed, 0, JSON.stringify(installed));
  assert.equal(T.status(home).installed, true);

  const file = path.join(home, '.codex', 'AGENTS.md');
  fs.appendFileSync(file, '\n# outside managed block\n');
  assert.equal(T.status(home).installed, true, 'surrounding user text does not make the block stale');

  const removed = T.apply(['--remove', '--harness', 'codex'], home);
  assert.equal(removed.failed, 0, JSON.stringify(removed));
  assert.equal(T.status(home).installed, false);
  assert.ok(fs.readFileSync(file, 'utf8').includes('# outside managed block'));
  fs.rmSync(home, { recursive: true, force: true });
});

// ---------------------------------------------------------------------------- the thrift choice (spec 007 T032)

const thriftHome = (t) => {
  const home = fs.mkdtempSync(path.join(os.tmpdir(), 'stop-thrift-'));
  t.after(() => fs.rmSync(home, { recursive: true, force: true }));
  for (const d of ['.codex', '.cursor']) fs.mkdirSync(path.join(home, d));
  return home;
};

test('an update removes the old "Spend fewer tokens" part inside the markers only', (t) => {
  const home = thriftHome(t);
  const file = path.join(home, '.codex', 'AGENTS.md');
  // Written by an earlier version: rules and thrift section, no mark. The person also pasted the section outside.
  const before = '# Mine\n\n' + T.thriftBody() + '\n\n';
  const after = '\n\nMy own last line.\n';
  fs.writeFileSync(file, before + T.START + '\n\n' + T.ruleBody() + '\n\n' + T.thriftBody() + '\n\n' + T.END + after);
  assert.equal(T.status(home).targets.find((x) => x.key === 'codex').state, 'stale');
  T.apply([], home);
  assert.equal(fs.readFileSync(file, 'utf8'), before + T.START + '\n\n' + T.ruleBody() + '\n\n' + T.END + after);
});

test('--thrift is opt-in, survives a later install, and --no-thrift removes it', (t) => {
  const home = thriftHome(t);
  const files = ['.codex/AGENTS.md', '.cursor/rules/never-assume-verify-first.mdc'].map((f) => path.join(home, f));
  const has = () => files.map((f) => fs.readFileSync(f, 'utf8').includes('# Spend fewer tokens'));
  T.apply([], home);
  assert.deepEqual(has(), [false, false]);
  T.apply(['--thrift'], home);
  assert.deepEqual(has(), [true, true]);
  T.apply([], home);
  assert.deepEqual(has(), [true, true], 'an install keeps what the person chose');
  assert.ok(T.status(home).installed, 'a chosen section counts as current');
  T.apply(['--no-thrift'], home);
  assert.deepEqual(has(), [false, false]);
});

test('the command warns when the choice is made', (t) => {
  const home = thriftHome(t);
  const said = [];
  const log = console.log;
  console.log = (s) => said.push(String(s));
  try { T.run(['--thrift'], home); } finally { console.log = log; }
  assert.ok(said.join('\n').includes('Answers can be worse'), said.join('\n'));
});

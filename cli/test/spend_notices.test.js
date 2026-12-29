'use strict';
// Spec 011 spend notices in cli/assets/plugin/hooks/thrift.js (FR-002 to FR-010, SC-001, SC-002). Every test
// runs against a throwaway HOME, CLAUDE_CONFIG_DIR, state directory and features store.

const test = require('node:test');
const assert = require('node:assert');
const fs = require('fs');
const os = require('os');
const path = require('path');

const T = require('../assets/plugin/hooks/thrift.js');

const ENV_KEYS = ['HOME', 'CLAUDE_CONFIG_DIR', 'CHEAPER_HOOK_STATE', 'CLAUDE_PLUGIN_DATA', 'CHEAPER_POLICY_REFRESH',
  'CHEAPER_COMPACT_AT', 'CHEAPER_STALE_MINUTES', 'CHEAPER_SESSION_TOKEN_CAP', 'CHEAPER_IDLE_ADVISOR',
  'CHEAPER_FEATURES_FILE', 'CHEAPER_RECON_NOTICE', 'CHEAPER_FULL_READ_NOTICE', 'CHEAPER_RECON_SEARCHES',
  'CHEAPER_FULL_READ_TOKENS', 'CHEAPER_PARALLEL_NOTICE', 'CHEAPER_PARALLEL_SESSIONS', 'CHEAPER_PARALLEL_MINUTES',
  'CHEAPER_PLAN_GATE'];
const NOW = Date.parse('2026-12-29T12:00:00Z');
const CWD = '/work/repo/app';

function sandbox(t) {
  const root = fs.mkdtempSync(path.join(os.tmpdir(), 'spend-'));
  const saved = {};
  for (const k of ENV_KEYS) { saved[k] = process.env[k]; delete process.env[k]; }
  process.env.HOME = path.join(root, 'home');
  process.env.CLAUDE_CONFIG_DIR = path.join(root, 'home', '.claude');
  process.env.CHEAPER_HOOK_STATE = path.join(root, 'state');
  process.env.CHEAPER_FEATURES_FILE = path.join(root, 'features.json');
  process.env.CHEAPER_POLICY_REFRESH = '0';
  process.env.CHEAPER_COMPACT_AT = '0';
  process.env.CHEAPER_IDLE_ADVISOR = 'off';
  fs.mkdirSync(process.env.CLAUDE_CONFIG_DIR, { recursive: true });
  t.after(() => {
    for (const k of ENV_KEYS) { if (saved[k] === undefined) delete process.env[k]; else process.env[k] = saved[k]; }
    fs.rmSync(root, { recursive: true, force: true });
  });
  return root;
}

const store = (overrides) => fs.writeFileSync(process.env.CHEAPER_FEATURES_FILE, JSON.stringify({ version: 1, overrides }));
const turnOn = () => store({ recon_notice: 'on', full_read_notice: 'on' });

let ids = 0;
const call = (name, input, text, over) => {
  const id = 'toolu_' + (++ids);
  return [
    Object.assign({ type: 'assistant', message: { role: 'assistant', content: [{ type: 'tool_use', id, name, input }] } }, over),
    Object.assign({ type: 'user', message: { role: 'user', content: [{ type: 'tool_result', tool_use_id: id, content: text === undefined ? 'x'.repeat(350) : text }] } }, over),
  ];
};
const searches = (n, input) => [].concat(...Array.from({ length: n }, () => call('Grep', input || { pattern: 'secretPattern' })));
// Exactly `tokens` estimated tokens (chars / 3.5, rounded up).
const body = (tokens) => 'y'.repeat(Math.floor(tokens * 3.5));
const readOf = (tokens, input, file) => call('Read', Object.assign({ file_path: file || '/work/repo/app/src/big_file.py' }, input), body(tokens));

// A session: the first prompt sets the starting point, then `run` appends a turn and prompts again.
function session(root, sid) {
  const file = path.join(root, sid + '.jsonl');
  fs.writeFileSync(file, JSON.stringify({ type: 'user', message: { content: 'hello' } }) + '\n');
  const ask = (extra) => T.handle(Object.assign({ hook_event_name: 'UserPromptSubmit', session_id: sid, cwd: CWD, transcript_path: file, prompt: 'next' }, extra), NOW);
  T.handle({ hook_event_name: 'SessionStart', session_id: sid, source: 'startup', cwd: CWD }, NOW);
  ask();
  const add = (lines) => fs.appendFileSync(file, lines.map((e) => JSON.stringify(e)).join('\n') + '\n');
  return { file, ask, add, run: (lines) => { add(lines); return ask(); }, state: () => fs.readFileSync(path.join(root, 'state', 'session-' + sid + '.json'), 'utf8') };
}
const message = (out) => (out ? JSON.parse(out).systemMessage : '');
const farOver = () => searches(20).concat(readOf(50000));

test('switches off or no store: a turn far over both thresholds gives no output and no collector (SC-001)', (t) => {
  const root = sandbox(t);
  let made = 0;
  const real = T.COLLECT.make;
  T.COLLECT.make = () => { made++; return real(); };
  t.after(() => { T.COLLECT.make = real; });
  assert.equal(session(root, 'none').run(farOver()), '');
  store({ recon_notice: 'off', full_read_notice: 'off' });
  assert.equal(session(root, 'off').run(farOver()), '');
  assert.equal(made, 0);
  turnOn();
  assert.ok(message(session(root, 'on').run(farOver())), 'non-vacuity: the same turn is seen when on');
  assert.equal(made, 1);
});

test('recon notice at 6 repo-wide searches and not at 5 (SC-002)', (t) => {
  const root = sandbox(t);
  store({ recon_notice: 'on' });
  assert.equal(session(root, 'five').run(searches(5)), '');
  const out = JSON.parse(session(root, 'six').run(searches(6)));
  assert.equal(out.systemMessage, 'Cheaper: The last turn ran 6 repo-wide searches, which added ~600 tokens that later turns send again. '
    + 'If you know the folder or file, name it in the prompt; the model then does not see matches elsewhere.');
  assert.equal(out.decision, undefined, 'never blocks');
  assert.equal(out.hookSpecificOutput, undefined, 'never reaches the model');
  assert.equal(session(root, 'folder').run(searches(20, { pattern: 'a', path: CWD + '/src' })), '');
});

test('full read notice at 10,000 estimated tokens and not at 9,999 (SC-002)', (t) => {
  const root = sandbox(t);
  store({ full_read_notice: 'on' });
  assert.equal(session(root, 'under').run(readOf(9999)), '');
  assert.equal(message(session(root, 'at').run(readOf(10000))), 'Cheaper: The last turn read 1 file whole (~10k tokens, largest big_file.py ~10k), '
    + 'and later turns send that text again. Asking for the part you need is smaller; the model then does not see the rest of the file.');
  const two = message(session(root, 'two').run(readOf(12000, {}, '/x/small.py').concat(readOf(19000, {}, '/x/app.py'))));
  assert.match(two, /read 2 files whole \(~31k tokens, largest app\.py ~19k\)/);
});

test('a partial read, an error result and a non-text result are not whole reads', (t) => {
  const root = sandbox(t);
  store({ full_read_notice: 'on' });
  const s = session(root, 'partial');
  assert.equal(s.run([].concat(readOf(20000, { limit: 2000 }), readOf(20000, { offset: 1 }), readOf(20000, { pages: '1-3' }))), '');
  const bad = readOf(20000);
  bad[1].message.content[0].is_error = true;
  assert.equal(s.run(bad), '');
  const image = readOf(20000);
  image[1].message.content[0].content = [{ type: 'image', source: { data: body(20000) } }];
  assert.equal(s.run(image), '');
  const blocks = readOf(20000);
  blocks[1].message.content[0].content = [{ type: 'text', text: body(20000) }];
  assert.match(message(s.run(blocks)), /~20k tokens/);
});

test('subagent lines are not counted', (t) => {
  const root = sandbox(t);
  turnOn();
  const side = [].concat(...Array.from({ length: 10 }, () => call('Grep', { pattern: 'a' }, 'r', { isSidechain: true })));
  assert.equal(session(root, 'side').run(side), '');
});

test('which searches are repo-wide: Grep and Glob', (t) => {
  const root = sandbox(t);
  store({ recon_notice: 'on' });
  process.env.CHEAPER_RECON_SEARCHES = '1';
  let n = 0;
  const counted = (name, input) => Boolean(session(root, 'g' + (n++)).run(call(name, input)));
  for (const input of [{ pattern: 'a' }, { pattern: 'a', path: CWD }, { pattern: 'a', path: '/work' }, { pattern: 'a', path: '.' }]) {
    assert.ok(counted('Grep', input), JSON.stringify(input));
  }
  for (const input of [{ pattern: 'a', glob: '*.js' }, { pattern: 'a', type: 'js' }, { pattern: 'a', path: 'src' }, { pattern: 'a', path: '/work/other' }]) {
    assert.ok(!counted('Grep', input), JSON.stringify(input));
  }
  assert.ok(counted('Glob', { pattern: '**/*.js' }));
  assert.ok(!counted('Glob', { pattern: 'src/**/*.js' }));
  assert.ok(!counted('Glob', { pattern: '**/*.js', path: 'src' }));
});

test('which searches are repo-wide: Bash', () => {
  for (const cmd of ['rg foo', 'rg -n foo .', 'rg --files', 'git grep foo', 'grep -r foo', 'grep -Rn foo /work/repo', 'find . -name x',
    'find -L / -type f', 'ls -R', 'ls -laR ~', 'rg foo 2>/dev/null', 'rg foo . > out.txt', 'echo x; rg foo', 'rg -e foo', 'rg -A 3 foo',
    'true && grep -r "a b" .', 'rg foo | head']) {
    assert.ok(T.bashSearchesRepo(cmd, CWD), cmd);
  }
  for (const cmd of ['rg foo src', 'grep foo file.txt', 'grep -r foo src', 'cat x | rg foo', 'ls | grep -r foo', 'cd x && rg y', 'cd .. && cd x && rg y', 'rg "foo',
    'rg -g "*.js" foo', 'rg -t py foo', 'grep -r --include=*.js foo .', 'find . -maxdepth 1', 'find src -name x', 'ls -la', 'echo "rg foo"',
    'rg foo $DIR', 'npm test', 'git log']) {
    assert.ok(!T.bashSearchesRepo(cmd, CWD), cmd);
  }
});

test('one tool call counts once, however many searches its command holds', (t) => {
  const root = sandbox(t);
  store({ recon_notice: 'on' });
  const lines = [].concat(...Array.from({ length: 5 }, () => call('Bash', { command: 'rg a; rg b; rg c' })));
  assert.equal(session(root, 'once').run(lines), '');
});

test('the first prompt is silent and a turn is never reported twice', (t) => {
  const root = sandbox(t);
  turnOn();
  const file = path.join(root, 'first.jsonl');
  fs.writeFileSync(file, farOver().map((e) => JSON.stringify(e)).join('\n') + '\n');
  T.handle({ hook_event_name: 'SessionStart', session_id: 'first', source: 'startup' }, NOW);
  const ask = () => T.handle({ hook_event_name: 'UserPromptSubmit', session_id: 'first', cwd: CWD, transcript_path: file }, NOW);
  assert.equal(ask(), '');
  assert.equal(ask(), '');
  const s = session(root, 'twice');
  assert.ok(s.run(farOver()));
  assert.equal(s.ask(), '');
  const resumed = session(root, 'resumed');
  resumed.add(farOver());
  T.handle({ hook_event_name: 'SessionStart', session_id: 'resumed', source: 'resume', transcript_path: resumed.file }, NOW);
  assert.equal(resumed.ask(), '', 'a turn already scanned on resume gives no notice');
});

test('a search and a read in one turn give two sentences in one message', (t) => {
  const root = sandbox(t);
  turnOn();
  const text = message(session(root, 'both').run(farOver()));
  assert.match(text, /^Cheaper: The last turn ran 20 repo-wide searches.* The last turn read 1 file whole/);
});

test('a stored off beats an environment on; a broken or missing store leaves the environment', (t) => {
  const root = sandbox(t);
  process.env.CHEAPER_RECON_NOTICE = 'TRUE';
  assert.equal(T.switches().recon_notice, true);
  store({ recon_notice: 'off' });
  assert.equal(T.switches().recon_notice, false);
  assert.equal(session(root, 'storedoff').run(searches(9)), '');
  fs.writeFileSync(process.env.CHEAPER_FEATURES_FILE, '{not json');
  assert.equal(T.switches().recon_notice, true);
  delete process.env.CHEAPER_RECON_NOTICE;
  assert.equal(T.switches().recon_notice, false);
  process.env.CHEAPER_LAYERS_DISABLE = '1';
  t.after(() => { delete process.env.CHEAPER_LAYERS_DISABLE; });
  store({ recon_notice: 'on' });
  assert.equal(T.switches().recon_notice, true, 'the layer kill switch does not apply');
});

test('a threshold of 0 disables its notice', (t) => {
  const root = sandbox(t);
  turnOn();
  process.env.CHEAPER_RECON_SEARCHES = '0';
  process.env.CHEAPER_FULL_READ_TOKENS = '0';
  assert.equal(session(root, 'zero').run(farOver()), '');
});

// Another session's transcript, last changed `minutes` ago by the real clock (the listing uses Date.now()).
function other(name, minutes, extra) {
  const file = path.join(process.env.CLAUDE_CONFIG_DIR, 'projects', 'p-' + (extra || 'one'), name + '.jsonl');
  fs.mkdirSync(path.dirname(file), { recursive: true });
  fs.writeFileSync(file, '{}\n');
  const at = new Date(Date.now() - (minutes || 0) * 60000);
  fs.utimesSync(file, at, at);
  return file;
}

test('parallel notice off: the projects folder is not listed', (t) => {
  const root = sandbox(t);
  turnOn();
  ['a', 'b', 'c', 'd'].forEach((n) => other(n));
  const s = session(root, 'nolist');
  const real = fs.readdirSync;
  const listed = [];
  fs.readdirSync = (dir, ...rest) => { listed.push(String(dir)); return real(dir, ...rest); };
  t.after(() => { fs.readdirSync = real; });
  assert.equal(s.ask(), '');
  assert.deepEqual(listed.filter((d) => d.includes('projects')), []);
  store({ parallel_sessions_notice: 'on' });
  assert.ok(s.ask());
  assert.ok(listed.filter((d) => d.includes('projects')).length > 0, 'non-vacuity: the spy sees the listing');
});

test('parallel notice at 3 other sessions and not at 2 (SC-002); own, old and subfolder files do not count', (t) => {
  const root = sandbox(t);
  const s = session(root, 'mine');
  store({ parallel_sessions_notice: 'on' });
  other('mine');
  other('a');
  other('b', 0, 'two');
  other('old', 6);
  other('one/subagents/x');
  assert.equal(s.ask(), '');
  other('c', 4);
  assert.equal(message(s.ask()), 'Cheaper: 3 other Claude Code sessions wrote to their transcript in the last 5 min. '
    + 'Each sends its own context again on every turn. Closing one you no longer need stops that; its context is then gone.');
});

test('parallel notice is shown once, again after falling below, and /clear resets it', (t) => {
  const root = sandbox(t);
  const s = session(root, 'again');
  store({ parallel_sessions_notice: 'on' });
  const files = ['a', 'b', 'c'].map((n) => other(n));
  assert.ok(s.ask());
  other('d');
  assert.equal(s.ask(), '');
  files.forEach((f) => fs.rmSync(f));
  assert.equal(s.ask(), '');
  ['e', 'f'].forEach((n) => other(n));
  assert.ok(s.ask(), 'risen again');
  assert.equal(s.ask(), '');
  T.handle({ hook_event_name: 'SessionStart', session_id: 'again', source: 'clear' }, NOW);
  assert.ok(s.ask(), '/clear resets it');
});

test('a very large newest transcript does not hide the other sessions', (t) => {
  const root = sandbox(t);
  const s = session(root, 'big');
  store({ parallel_sessions_notice: 'on' });
  other('a', 2);
  other('b', 2);
  const big = other('huge', 1);
  fs.truncateSync(big, 20 * 1024 * 1024);
  const now = new Date();
  fs.utimesSync(big, now, now);
  assert.match(message(s.ask()), /^Cheaper: 3 other/);
});

test('the state file holds no path, file name, command or pattern (FR-010)', (t) => {
  const root = sandbox(t);
  turnOn();
  const s = session(root, 'private');
  assert.ok(s.run(farOver().concat(call('Bash', { command: 'rg secretCommand' }))));
  const state = s.state();
  for (const text of ['big_file', 'secretPattern', 'secretCommand', '/work']) assert.ok(!state.includes(text), text);
});

test('a cd into the session folder still counts as a repo-wide search', () => {
  const { bashSearchesRepo } = require('../assets/plugin/hooks/thrift.js');
  const cwd = '/work/repo';
  assert.equal(bashSearchesRepo('cd /work/repo && ls && find . -name x.js', cwd), true);
  assert.equal(bashSearchesRepo('cd /work && grep -rn TODO .', cwd), true);
  assert.equal(bashSearchesRepo('cd /work/repo/src && find . -name x.js', cwd), false);
});

test('heredoc bodies, help calls and rg reading a file are not repo-wide searches', () => {
  const { bashSearchesRepo } = require('../assets/plugin/hooks/thrift.js');
  const no = ["cat > run.sh <<'EOF'\nrg foo\nEOF", 'cat <<-END > a\n\tgrep -rn x .\n\tEND\necho ok', 'rg --version', 'find --help',
    'rg --type-list', 'rg foo < notes.txt'];
  for (const c of no) assert.equal(bashSearchesRepo(c, '/work/repo'), false, c);
  for (const c of ['cat <<EOF\nx\nEOF\nrg foo', 'rg foo', 'grep -rn x . < /dev/null', 'cat <<<word; rg foo']) {
    assert.equal(bashSearchesRepo(c, '/work/repo'), true, c);
  }
});

test('Bash searches count toward the notice', (t) => {
  const root = sandbox(t);
  store({ recon_notice: 'on' });
  const bash = [].concat(...Array.from({ length: 6 }, () => call('Bash', { command: 'rg foo' })));
  assert.match(message(session(root, 'bash').run(bash)), /ran 6 repo-wide searches/);
});

test('searches and reads before a compaction are not reported', (t) => {
  const root = sandbox(t);
  turnOn();
  const boundary = { type: 'system', subtype: 'compact_boundary' };
  assert.equal(session(root, 'compacted').run(farOver().concat(boundary)), '');
  assert.match(message(session(root, 'after').run(farOver().concat(boundary, searches(6)))), /ran 6 repo-wide searches/);
});

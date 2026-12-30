'use strict';
// A temporary home with invented rules and a stand-in `claude` that answers both model calls from fixed text and
// behaves like the real program in the install's self-check. It never reaches a model.
const fs = require('fs');
const os = require('os');
const path = require('path');

const made = [];
const cleanup = () => made.forEach((d) => fs.rmSync(d, { recursive: true, force: true }));
const read = (f) => (fs.existsSync(f) ? fs.readFileSync(f, 'utf8') : null);
const put = (f, body, mode) => { fs.mkdirSync(path.dirname(f), { recursive: true }); fs.writeFileSync(f, body, mode ? { mode } : undefined); return f; };

// About 19,000 bytes: two of them pass the 10,000-token floor.
const ruleText = (name, lines = 220) => `# ${name}\n\n- Send the ${name} invoice on day 3 of each month.\n\n`
  + `History of ${name}: ${'agreed after a long talk in the spring meeting and written down for the curious. '.repeat(lines)}\n`;

const STANDIN = `#!/usr/bin/env node
const fs = require('fs'), path = require('path'), cp = require('child_process');
const HERE = __dirname;
const argv = process.argv.slice(2);
const ctl = (() => { try { return JSON.parse(fs.readFileSync(path.join(HERE, 'control.json'), 'utf8')); } catch { return {}; } })();
if (argv[0] === '--version') { console.log('9.9.9 (Claude Code)'); process.exit(0); }
const arg = (n) => argv[argv.indexOf(n) + 1];
if (!argv.includes('--json-schema')) {
  const dir = process.env.CLAUDE_CONFIG_DIR;
  let s = {};
  try { s = JSON.parse(fs.readFileSync(path.join(dir, 'settings.json'), 'utf8')); } catch {}
  for (const g of (s.hooks || {}).SessionStart || []) for (const h of g.hooks) cp.execSync(h.command);
  const walk = (d) => { let n = []; try { n = fs.readdirSync(d, { withFileTypes: true }); } catch {} return n.flatMap((e) => (e.isDirectory() ? walk(path.join(d, e.name)) : [path.join(d, e.name)])); };
  const files = [path.join(dir, 'CLAUDE.md'), ...walk(path.join(dir, 'rules'))].filter((f) => !(s.claudeMdExcludes || []).includes(f));
  const body = files.map((f) => { try { return fs.readFileSync(f, 'utf8'); } catch { return ''; } }).join('');
  fetch(process.env.ANTHROPIC_BASE_URL + '/v1/messages', { method: 'POST', body }).then((r) => r.text()).then(() => process.exit(1));
} else {
  const input = fs.readFileSync(0, 'utf8');
  const writer = JSON.parse(arg('--json-schema')).required.includes('copy');
  fs.appendFileSync(path.join(HERE, 'calls.jsonl'), JSON.stringify({ argv, child: process.env.CHEAPER_RULE_COMPACT_CHILD, address: process.env.ANTHROPIC_BASE_URL || null, role: writer ? 'writer' : 'reviewer', input, pid: process.pid }) + '\\n');
  const reply = () => {
    if (ctl.fail) process.exit(1);
    if (ctl.garbage) { console.log('not json'); return; }
    let data;
    if (writer) {
      const first = /Line 1 of copy\\.md is fixed: (.*)/.exec(input)[1];
      const name = /\\n\\s+1  # (\\S+)/.exec(input)[1];
      if (ctl.touch) fs.appendFileSync(ctl.touch, 'Added while the build ran.\\n');
      data = { copy: first + '\\n# ' + name + '\\n- Send ' + name + ' invoice day 3 of each month.\\n', entries: [
        { from: 1, to: 1, how: 'verbatim', at: [2, 2] }, { from: 3, to: 3, how: 'compacted', at: [3, 3] },
        { from: 5, to: 5, how: 'moved', why: 'history' }] };
      // A line added after the history is kept as it is.
      for (const m of input.split('## word-for-word.json')[0].matchAll(/\\n\\s*(\\d+)  (- [^\\n]*)/g)) {
        if (Number(m[1]) <= 5) continue;
        data.copy += m[2] + '\\n';
        const at = data.copy.split('\\n').length - 1;
        data.entries.push({ from: Number(m[1]), to: Number(m[1]), how: 'verbatim', at: [at, at] });
      }
    } else {
      const list = (n) => JSON.parse(new RegExp('## File ' + n + ': entries\\\\n\\\\n(.*)').exec(input)[1]);
      const answer = (e, verdict) => ({ from: e.from, to: e.to, verdict, quote: 'invoice day 3' });
      const planted = list(1).map((e) => answer(e, [3, 7, 12, 16, 18, 20].includes(e.from) ? 'changed' : 'same'));
      let judgements = list(2).map((e) => answer(e, e.how === 'moved' ? 'background' : 'same'));
      if (ctl.refuse && input.includes('# ' + ctl.refuse)) judgements = judgements.map((j) => (j.from === 1 ? { ...j, verdict: 'weaker' } : j));
      if (ctl.omit) judgements = judgements.filter((j) => j.from !== 3);
      data = { judgements, planted };
    }
    // As the real program prints it (seen in 2.1.346 and 2.1.358): modelUsage is keyed by the model asked for;
    // only the assistant message names the model that answered.
    const result = { type: 'result', is_error: false, structured_output: data,
      modelUsage: { 'claude-opus-test': { outputTokens: 5 } }, usage: { input_tokens: ctl.usage || 100, output_tokens: 5 } };
    const answered = { type: 'assistant', message: { model: ctl.model || 'claude-opus-test', content: [] } };
    const out = arg('--output-format') === 'stream-json' ? [{ type: 'system', subtype: 'init', model: 'claude-opus-test' }, answered, result] : [result];
    process.stdout.write(out.map((l) => JSON.stringify(l)).join('\\n') + '\\n');
    if (ctl.linger) setTimeout(() => {}, 60000); // the real program has stayed alive after its result
  };
  if (ctl.hang) setTimeout(() => {}, 60000);
  else if (ctl.off) { fs.writeFileSync(ctl.off, JSON.stringify({ version: 1, overrides: { rule_compact: 'off' } })); setTimeout(reply, 60000); }
  else reply();
}
`;

function world(names = ['billing-steps', 'tone-notes']) {
  const home = fs.realpathSync(fs.mkdtempSync(path.join(os.tmpdir(), 'rcw-')));
  made.push(home);
  const claude = path.join(home, '.claude');
  const project = path.join(home, 'proj');
  fs.mkdirSync(project);
  put(path.join(claude, 'settings.json'), '{\n  "theme": "dark"\n}\n');
  const bin = path.join(home, 'bin');
  const claudeBin = put(path.join(bin, 'claude'), STANDIN, 0o755);
  const t = { now: Date.now() };
  const env = { PATH: [path.dirname(process.execPath), '/usr/bin', '/bin'].join(path.delimiter), CHEAPER_RULE_COMPACT: '1' };
  const w = {
    home, claude, project, bin, t, env, settings: path.join(claude, 'settings.json'),
    features: path.join(home, '.cheaper', 'features.json'), dir: path.join(home, '.cheaper', 'rule-compact'),
    o: { home, env, claudeDir: claude, cheaperDir: path.join(home, '.cheaper'), projectDir: project, claude: claudeBin,
      managedFile: path.join(home, 'managed.json'), clock: () => t.now, pollMs: 50, log: () => {} },
  };
  // A rule saved `minutes` before the test's clock.
  w.rule = (name, text = ruleText(name), minutes = 60) => {
    const f = put(path.join(claude, 'rules', `${name}.md`), text);
    const at = new Date(t.now - minutes * 60000);
    fs.utimesSync(f, at, at);
    return f;
  };
  w.files = Object.fromEntries(names.map((n) => [n, w.rule(n)]));
  w.control = (c) => put(path.join(bin, 'control.json'), JSON.stringify(c));
  w.calls = () => (read(path.join(bin, 'calls.jsonl')) || '').split('\n').filter(Boolean).map((l) => JSON.parse(l));
  w.place = (name) => path.join(claude, 'rules', 'cheaper-compact', 'rules', `${name}.md`);
  w.installed = () => Object.keys((JSON.parse(read(path.join(claude, 'cheaper-rules', 'manifest.json')) || '{}').sources) || {}).sort();
  w.stored = () => (JSON.parse(read(w.features) || '{}').overrides || {}).rule_compact;
  return w;
}

module.exports = { world, ruleText, read, put, cleanup };

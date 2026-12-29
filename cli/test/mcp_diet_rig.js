'use strict';
// Shared setup of the MCP diet tests: a temporary home, one project with a `.mcp.json` of invented servers, and
// sessions that had them. Not a test file.

const test = require('node:test');
const fs = require('fs');
const os = require('os');
const path = require('path');
const cp = require('child_process');

const M = require('../src/mcp_diet');
const core = require('../src/diet_core');

const DAY = 86400000;
const made = [];
test.after(() => made.forEach((d) => fs.rmSync(d, { recursive: true, force: true })));

const say = (content) => ({ type: 'assistant', message: { role: 'assistant', content } });
const prose = (t) => say([{ type: 'text', text: t }]);
const call = (name, input) => say([{ type: 'tool_use', id: 't1', name, input: input || {} }]);
const user = (content, extra) => Object.assign({ type: 'user', message: { role: 'user', content } }, extra || {});
const had = (...servers) => ({ type: 'attachment', attachment: { type: 'deferred_tools_delta', addedNames: servers.map((s) => M.prefixOf(s) + 'find') } });
const instructions = (name, block) => ({ type: 'attachment', attachment: { type: 'mcp_instructions_delta', addedNames: [name], addedBlocks: [block || 'x'.repeat(70)] } });

const git = (dir, ...args) => cp.execFileSync('git', ['-C', dir, '-c', 'user.name=t', '-c', 'user.email=t@example.invalid', ...args], { stdio: 'pipe' });

const SERVERS = ['parcel-tracker', 'tide-tables'];

// `over.servers` go in the project's .mcp.json; `over.mode` is the switch.
function rig(over) {
  const o2 = over || {};
  const home = fs.realpathSync(fs.mkdtempSync(path.join(os.tmpdir(), 'md-')));
  made.push(home);
  const claudeDir = path.join(home, '.claude');
  fs.mkdirSync(claudeDir, { recursive: true });
  const put = (file, data) => { fs.mkdirSync(path.dirname(file), { recursive: true }); fs.writeFileSync(file, typeof data === 'string' ? data : JSON.stringify(data, null, 2)); };
  const claudeJson = path.join(home, '.claude.json');
  const def = { command: '/opt/invented/bin', args: [], env: { TOKEN: 'planted-token-zzz' }, url: 'https://planted.invalid' };
  const env = { CHEAPER_MCP_DIET: o2.mode || 'shadow' };
  const names = o2.servers || SERVERS;
  const project = (name) => {
    const dir = path.join(home, name || 'shop');
    fs.mkdirSync(dir, { recursive: true });
    if (names.length) put(path.join(dir, '.mcp.json'), { mcpServers: Object.fromEntries(names.map((n) => [n, def])) });
    const folder = path.join(claudeDir, 'projects', core.encode(dir));
    const write = (file, records, age) => {
      put(file, records.map((r) => JSON.stringify(r)).join('\n') + '\n');
      const at = new Date(Date.now() - (age || 0) * DAY);
      fs.utimesSync(file, at, at);
      return file;
    };
    const session = (i, records, age) => write(path.join(folder, 's' + i + '.jsonl'), records, age === undefined ? i : age);
    const sessions = (n, records, age) => { for (let i = 0; i < (n || 10); i++) session(i, records || [had(...names), prose('hello')], age ? age(i) : i); };
    const sub = (records) => write(path.join(folder, 's0', 'subagents', 'a.jsonl'), records, 0);
    const o = { home, claudeDir, projectDir: dir, env, now: Date.now() + 8 * DAY };
    return { dir, folder, session, sessions, sub, write, o, file: path.join(dir, '.claude', 'settings.local.json') };
  };
  return { home, claudeDir, claudeJson, project, put, env };
}

const verdicts = (report) => Object.fromEntries(report.servers.map((s) => [s.name, s.verdict]));

module.exports = { rig, verdicts, say, prose, call, user, had, instructions, git, DAY, SERVERS };

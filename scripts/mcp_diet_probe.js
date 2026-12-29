#!/usr/bin/env node
'use strict';
// Spec 015 T001: which settings keys make Claude Code leave an MCP server out of a new session?
//
// A dummy stdio server, a throwaway project and a throwaway HOME and config folder, so nothing of the user's is read
// or written. The model API is a stand-in on 127.0.0.1 with an invented key, so nothing is paid for: it keeps each
// request, which shows whether the tool and the server's instructions were sent, also in a session that was already
// running when the key was written. Only server names, their status, `mcp__` tool names and yes/no are printed. The result table is docs/plugin/2026-12-29-mcp-diet.md.
//
//   node scripts/mcp_diet_probe.js            run every case
//   CHEAPER_PROBE_CLAUDE=<path>               the claude binary (default `claude`)

const fs = require('fs');
const http = require('http');
const os = require('os');
const path = require('path');
const cp = require('child_process');

const SERVER = 'parcel-tracker';
const TOOL = 'find_parcel';
const NOTE = 'Invented parcel lookup, for a probe only.';

// ---------------------------------------------------------------------------- reading the init event

// The first init event of stream-json output, or `measured: false`. No init event is "not measured", never "gone".
function readInit(text) {
  for (const line of String(text || '').split('\n')) {
    let e;
    try { e = JSON.parse(line); } catch { continue; }
    if (!e || e.type !== 'system' || e.subtype !== 'init') continue;
    const tools = (Array.isArray(e.tools) ? e.tools : []).filter((t) => String(t).startsWith('mcp__'));
    const servers = {};
    for (const s of Array.isArray(e.mcp_servers) ? e.mcp_servers : []) if (s && s.name) servers[s.name] = String(s.status);
    return { measured: true, tools, servers };
  }
  return { measured: false, tools: [], servers: {} };
}

// What the key did to the server, against the run without it. `started` says whether the dummy server process ran.
// Answers are 'yes' (gone), 'no' (still there) or 'not measured' (the baseline did not show it, or no init event).
function compare(base, variant, prefix, serverName) {
  const has = (r) => r.tools.some((t) => t.startsWith(prefix));
  if (!base.measured || !variant.measured || !has(base)) return { tools: 'not measured', listed: 'not measured', connection: 'not measured' };
  return {
    tools: has(variant) ? 'no' : 'yes',
    listed: variant.servers[serverName] === undefined ? 'yes' : 'no',
    connection: !base.started ? 'not measured' : (variant.started ? 'no' : 'yes'),
  };
}

// ---------------------------------------------------------------------------- the dummy server

const serverSource = (marker) => `'use strict';
require('fs').appendFileSync(${JSON.stringify(marker)}, 'started\\n');
let buf = '';
const send = (m) => process.stdout.write(JSON.stringify(m) + '\\n');
process.stdin.on('data', (d) => {
  buf += d;
  let i;
  while ((i = buf.indexOf('\\n')) !== -1) {
    const line = buf.slice(0, i); buf = buf.slice(i + 1);
    let m; try { m = JSON.parse(line); } catch { continue; }
    if (m.id === undefined) continue;
    if (m.method === 'initialize') send({ jsonrpc: '2.0', id: m.id, result: { protocolVersion: m.params.protocolVersion,
      capabilities: { tools: {} }, serverInfo: { name: ${JSON.stringify(SERVER)}, version: '1.0.0' },
      instructions: ${JSON.stringify(NOTE)} } });
    else if (m.method === 'tools/list') send({ jsonrpc: '2.0', id: m.id, result: { tools: [{ name: ${JSON.stringify(TOOL)},
      description: 'Invented.', inputSchema: { type: 'object', properties: {} } }] } });
    else send({ jsonrpc: '2.0', id: m.id, result: {} });
  }
});
`;

// ---------------------------------------------------------------------------- cases

const put = (file, data) => { fs.mkdirSync(path.dirname(file), { recursive: true }); fs.writeFileSync(file, typeof data === 'string' ? data : JSON.stringify(data, null, 2)); };

// Builds the throwaway home and project for one server kind and one settings key.
function build(root, kind, key) {
  const home = path.join(root, 'home');
  const config = path.join(home, '.claude');
  const project = path.join(root, 'project');
  const marker = path.join(root, 'started');
  fs.mkdirSync(config, { recursive: true });
  fs.mkdirSync(project, { recursive: true });
  const script = path.join(root, 'server.js');
  put(script, serverSource(marker));
  const def = { command: process.execPath, args: [script] };
  const args = [];
  let prefix = 'mcp__' + SERVER + '__';
  let serverName = SERVER;
  if (kind === 'project') put(path.join(project, '.mcp.json'), { mcpServers: { [SERVER]: def } });
  if (kind === 'user') put(path.join(config, '.claude.json'), { mcpServers: { [SERVER]: def } });
  if (kind === 'plugin') {
    const dir = path.join(root, 'lamp');
    put(path.join(dir, '.claude-plugin', 'plugin.json'), { name: 'lamp', version: '1.0.0', description: 'Invented.' });
    put(path.join(dir, '.mcp.json'), { mcpServers: { [SERVER]: def } });
    args.push('--plugin-dir', dir);
    prefix = 'mcp__plugin_lamp_' + SERVER + '__';
    serverName = 'plugin:lamp:' + SERVER;
  }
  const local = {};
  if (key === 'permissions.deny') local.permissions = { deny: [prefix.slice(0, -2)] };
  if (key === 'disabledMcpjsonServers') local.disabledMcpjsonServers = [SERVER];
  if (key === 'deniedMcpServers') local.deniedMcpServers = [{ serverName: SERVER }];
  local.enableAllProjectMcpServers = true;
  put(path.join(project, '.claude', 'settings.local.json'), local);
  return { home, config, project, marker, args, prefix, serverName };
}

// ---------------------------------------------------------------------------- the stand-in API

const sse = (events) => events.map((e) => 'event: ' + e.type + '\ndata: ' + JSON.stringify(e) + '\n\n').join('');
const reply = () => sse([
  { type: 'message_start', message: { id: 'msg_probe', type: 'message', role: 'assistant', model: 'probe', content: [],
    stop_reason: null, stop_sequence: null, usage: { input_tokens: 1, output_tokens: 1 } } },
  { type: 'content_block_start', index: 0, content_block: { type: 'text', text: '' } },
  { type: 'content_block_delta', index: 0, delta: { type: 'text_delta', text: 'ok' } },
  { type: 'content_block_stop', index: 0 },
  { type: 'message_delta', delta: { stop_reason: 'end_turn', stop_sequence: null }, usage: { output_tokens: 1 } },
  { type: 'message_stop' },
]);

function standIn(bodies) {
  const server = http.createServer((req, res) => {
    let body = '';
    req.on('data', (d) => { body += d; });
    req.on('end', () => {
      if (req.url.startsWith('/v1/messages') && !req.url.includes('count_tokens')) {
        bodies.push(body);
        res.writeHead(200, { 'content-type': 'text/event-stream' });
        res.end(reply());
      } else { res.writeHead(200, { 'content-type': 'application/json' }); res.end('{"input_tokens":1}'); }
    });
  });
  return new Promise((resolve) => server.listen(0, '127.0.0.1', () => resolve(server)));
}

// Was the tool, and were the instructions, in this request? null when no request was made. The session's main request
// is the longest one.
function sent(bodies, prefix) {
  if (!bodies.length) return { tool: null, instructions: null };
  const main = bodies.reduce((a, b) => (b.length > a.length ? b : a));
  return { tool: main.includes(prefix + TOOL), instructions: main.includes(NOTE) };
}

// One session of one or two turns. `between` runs after the first answer, while the session is still up.
async function session(s, claude, between) {
  const bodies = [];
  const server = await standIn(bodies);
  const env = { PATH: process.env.PATH, HOME: s.home, CLAUDE_CONFIG_DIR: s.config, TMPDIR: s.home,
    ANTHROPIC_BASE_URL: 'http://127.0.0.1:' + server.address().port, ANTHROPIC_API_KEY: 'probe-invented-key',
    CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC: '1' };
  const child = cp.spawn(claude, ['-p', '--input-format', 'stream-json', '--output-format', 'stream-json', '--verbose', ...s.args],
    { cwd: s.project, env, stdio: ['pipe', 'pipe', 'ignore'], detached: true });
  child.stdin.on('error', () => {});
  let out = '';
  const turns = () => out.split('\n').filter((l) => l.startsWith('{"type":"result"')).length;
  child.stdout.on('data', (d) => { out += d; });
  const wait = async (n) => { for (let i = 0; i < 600 && turns() < n && child.exitCode === null; i += 1) await new Promise((r) => setTimeout(r, 100)); };
  const say = (text) => child.stdin.write(JSON.stringify({ type: 'user', message: { role: 'user', content: text } }) + '\n');
  say('reply with ok');
  await wait(1);
  const first = bodies.slice();
  let second = [];
  if (between) {
    between();
    await new Promise((r) => setTimeout(r, 4000));
    const from = bodies.length;
    say('reply with ok again');
    await wait(2);
    second = bodies.slice(from);
  }
  try { process.kill(-child.pid, 'SIGKILL'); } catch { /* already gone */ }
  server.close();
  const res = readInit(out);
  res.started = fs.existsSync(s.marker);
  res.first = sent(first, s.prefix);
  if (between) res.second = sent(second, s.prefix);
  return res;
}

const CASES = [
  ['project', ['permissions.deny', 'disabledMcpjsonServers', 'deniedMcpServers']],
  ['user', ['permissions.deny', 'disabledMcpjsonServers', 'deniedMcpServers']],
  ['plugin', ['permissions.deny', 'disabledMcpjsonServers', 'deniedMcpServers']],
];

async function main() {
  const claude = process.env.CHEAPER_PROBE_CLAUDE || 'claude';
  const top = fs.realpathSync(fs.mkdtempSync(path.join(os.tmpdir(), 'mcp-probe-')));
  try {
    console.log('claude ' + cp.execFileSync(claude, ['--version'], { encoding: 'utf8' }).trim());
    let n = 0;
    for (const [kind, keys] of CASES) {
      const base = await session(build(path.join(top, String(n += 1)), kind, null), claude);
      console.log(kind + ' baseline: ' + JSON.stringify(base));
      for (const key of keys) {
        const s = build(path.join(top, String(n += 1)), kind, key);
        const res = await session(s, claude);
        console.log(kind + ' ' + key + ': ' + JSON.stringify(compare(base, res, s.prefix, s.serverName))
          + ' sent=' + JSON.stringify(res.first) + ' ' + JSON.stringify({ tools: res.tools, servers: res.servers, started: res.started }));
        // The same key written while a session that started without it is running.
        const live = build(path.join(top, String(n += 1)), kind, null);
        const later = fs.readFileSync(path.join(build(path.join(top, String(n += 1)), kind, key).project, '.claude', 'settings.local.json'), 'utf8');
        const run = await session(live, claude, () => fs.writeFileSync(path.join(live.project, '.claude', 'settings.local.json'), later));
        console.log(kind + ' ' + key + ' running session: before=' + JSON.stringify(run.first) + ' after=' + JSON.stringify(run.second));
      }
    }
  } finally {
    fs.rmSync(top, { recursive: true, force: true });
  }
}

module.exports = { readInit, compare };
if (require.main === module) main();

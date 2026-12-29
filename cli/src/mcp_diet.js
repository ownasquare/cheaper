'use strict';
// `cheaper mcp`: the MCP diet (specs/015-mcp-diet, docs/plugin/2026-12-29-mcp-diet.md).
//
// Finds which MCP servers a project's own history never calls or names, reports them (switch `shadow`) and, with the
// switch `on`, leaves them out of new sessions of that project through `.claude/settings.local.json`.
//
// RULES THAT MATTER
//   * Never writes `~/.claude.json`, the user or shared settings, or `enabledPlugins`. Under `off` nothing is scanned.
//   * Only a way of switching off that the probe (scripts/mcp_diet_probe.js) proved is used; every other server is
//     only reported.
//   * Stored data is server names, verdicts, counts, sizes, digests of transcript paths and project folders. Never a
//     server's address, command, environment, instructions text, or any prompt.

const fs = require('fs');
const os = require('os');
const path = require('path');
const { c } = require('./util');
const { readJson, writeJsonAtomic } = require('./tool_diet');
const core = require('./diet_core');

const { DAY_MS, transcripts } = core;
const MIN_SESSIONS = 10;        // proposed thresholds (FR-005)
const MIN_SPAN_DAYS = 7;
const FORGET_PROJECT_DAYS = 90;
const CHARS_PER_TOKEN = 3.5;
const DENY = ['permissions', 'deny'];
const DISABLED = ['disabledMcpjsonServers'];

// Spec 015 T001, Claude Code 2.1.346: the list that takes each kind of server's tools off a new session. A kind that
// is not here is only reported. A name defined in more than one place uses `permissions.deny`.
const PROVEN = { project: DISABLED, user: DENY, plugin: DENY, several: DENY };
// Desktop-app servers whose switch T001 has proven. None yet, so every one of them is only reported.
const DESKTOP = [];

// ---------------------------------------------------------------------------- where things are

function resolvePaths(opts) {
  const p = core.basePaths(opts);
  return Object.assign(p, {
    // Read only. With a config folder of its own, Claude Code keeps this file inside it.
    claudeJson: p.env.CLAUDE_CONFIG_DIR ? path.join(p.claudeDir, '.claude.json') : path.join(p.home, '.claude.json'),
    record: path.join(p.cheaperDir, 'mcp-diet.json'),
    scan: path.join(p.cheaperDir, 'mcp-diet-scan.json'),
    backups: path.join(p.cheaperDir, 'mcp-diet-backups'),
  });
}

// FR-001: the kill switch, the stored choice, the variable (`shadow` and `on` only), off.
const mode = (opts) => core.mode(resolvePaths(opts), 'mcp_diet', 'CHEAPER_MCP_DIET');

// ---------------------------------------------------------------------------- servers

const clean = (s) => String(s).replace(/[^A-Za-z0-9_-]/g, '_');

// `plugin:<plugin>:<server>` for a plugin's server, the server's own name otherwise.
function prefixOf(name) {
  const m = /^plugin:([^:]+):(.+)$/.exec(name);
  return m ? 'mcp__plugin_' + clean(m[1]) + '_' + clean(m[2]) + '__' : 'mcp__' + clean(name) + '__';
}

// The longest known prefix of a tool name, never a split by pattern.
function serverOf(tool, servers) {
  let best = null;
  for (const s of servers) if (String(tool).startsWith(s.prefix) && (!best || s.prefix.length > best.prefix.length)) best = s;
  return best;
}

const obj = (v) => (v && typeof v === 'object' && !Array.isArray(v) ? v : {});
const arr = (v) => (Array.isArray(v) ? v : []);
const json = (file) => { const r = readJson(file); return r.exists && r.ok ? r.data : {}; };

function settingsFiles(p) {
  return [
    path.join(p.claudeDir, 'settings.json'), path.join(p.claudeDir, 'settings.local.json'),
    path.join(p.root, '.claude', 'settings.json'), core.settingsFile(p),
  ];
}

function enabledPlugins(p) {
  const on = new Map();
  for (const f of settingsFiles(p)) for (const [id, v] of Object.entries(obj(json(f).enabledPlugins))) on.set(id, v === true);
  return [...on].filter(([, v]) => v).map(([id]) => id);
}

// Names only of the servers each place defines: {name: Set of kinds}. Nothing else of a definition is kept.
function definitions(p) {
  const out = new Map();
  const add = (name, kind) => { if (!out.has(name)) out.set(name, new Set()); out.get(name).add(kind); };
  for (const n of Object.keys(obj(json(path.join(p.root, '.mcp.json')).mcpServers))) add(n, 'project');
  const user = json(p.claudeJson);
  for (const n of Object.keys(obj(user.mcpServers))) add(n, 'user');
  for (const n of Object.keys(obj(obj(obj(user.projects)[p.root]).mcpServers))) add(n, 'user');
  const installed = obj(json(path.join(p.claudeDir, 'plugins', 'installed_plugins.json')).plugins);
  for (const id of enabledPlugins(p)) {
    const plugin = id.split('@')[0];
    for (const at of arr(installed[id])) {
      if (!at || typeof at.installPath !== 'string') continue;
      const mcp = json(path.join(at.installPath, '.mcp.json'));
      const manifest = obj(json(path.join(at.installPath, '.claude-plugin', 'plugin.json')).mcpServers);
      for (const n of Object.keys(Object.assign({}, obj(mcp.mcpServers || mcp), manifest))) add('plugin:' + plugin + ':' + n, 'plugin');
    }
  }
  return out;
}

// Every known server: the defined ones and those a session record named.
function knownServers(p, discovered) {
  const defs = definitions(p);
  const plugins = new Set(enabledPlugins(p).map((id) => id.split('@')[0]));
  const names = new Set([...defs.keys(), ...discovered]);
  return [...names].sort().map((name) => {
    const kinds = defs.get(name) || new Set();
    const plugin = /^plugin:([^:]+):/.exec(name);
    let kind = kinds.size > 1 ? 'several' : [...kinds][0];
    if (!kind && plugin && plugins.has(plugin[1])) kind = 'plugin';
    if (!kind && name.startsWith('claude.ai ')) kind = 'connector';
    if (!kind && DESKTOP.includes(name)) kind = 'desktop';
    return { name, kind: kind || 'unknown', prefix: prefixOf(name) };
  });
}

// ---------------------------------------------------------------------------- signs of use (FR-003, FR-004)

function strings(value, out) {
  if (typeof value === 'string') out.push(value);
  else if (value && typeof value === 'object') for (const v of Object.values(value)) strings(v, out);
}

// What one record shows the model or the user doing: {tools: called tool names, values: whole strings inside tool
// inputs, typed: text the user typed}. Assistant prose, attachments and tool results give nothing.
function signs(rec, sub) {
  const out = { tools: [], values: [], typed: [] };
  if (!rec || typeof rec !== 'object') return out;
  const content = rec.message && rec.message.content;
  if (rec.type === 'assistant') {
    for (const b of arr(content)) {
      if (!b || b.type !== 'tool_use') continue;
      if (typeof b.name === 'string') out.tools.push(b.name);
      strings(b.input, out.values);
      // A tool search for named tools carries them as one comma-separated string.
      if (b.name === 'ToolSearch' && b.input && typeof b.input.query === 'string' && b.input.query.startsWith('select:')) {
        out.tools.push(...b.input.query.slice(7).split(',').map((x) => x.trim()));
      }
    }
  } else if (rec.type === 'user' && !sub) {
    const origin = rec.origin && typeof rec.origin === 'object' ? rec.origin.kind : rec.origin;
    if (rec.isMeta || rec.isCompactSummary || rec.isSidechain || rec.toolUseResult !== undefined) return out;
    if (origin !== undefined && origin !== null && origin !== 'human') return out;
    const bare = (t) => t.replace(/<system-reminder>[\s\S]*?(<\/system-reminder>|$)/g, '');
    if (typeof content === 'string') out.typed.push(bare(content));
    else if (Array.isArray(content) && !content.some((b) => b && b.type === 'tool_result')) {
      for (const b of content) if (b && b.type === 'text' && typeof b.text === 'string') out.typed.push(bare(b.text));
    }
  }
  return out;
}

const spaced = (s) => String(s).toLowerCase().replace(/[-_\s]+/g, ' ');

// The name the user would type: the server part of a plugin's or a connector's name.
function typedPattern(name) {
  const own = name.replace(/^plugin:[^:]+:/, '').replace(/^claude\.ai /, '');
  return new RegExp('(^|[^a-z0-9])' + spaced(own).replace(/[^a-z0-9 ]/g, '\\$&') + '($|[^a-z0-9])');
}

// Adds to `found` the servers this record shows in use.
function usedIn(rec, sub, servers, found) {
  const s = signs(rec, sub);
  for (const tool of s.tools) { const hit = serverOf(tool, servers); if (hit) found.add(hit.name); }
  if (!s.values.length && !s.typed.length) return;
  const typed = spaced(s.typed.join('\n'));
  for (const x of servers) {
    if (found.has(x.name)) continue;
    if (s.values.some((v) => v === x.name || v === x.prefix) || (typed && typedPattern(x.name).test(typed))) found.add(x.name);
  }
}

// What a session record says the session had or could not reach: {had: {name: characters seen}, down, names}.
function attachment(rec, servers) {
  const a = rec && rec.type === 'attachment' && rec.attachment;
  const out = { had: {}, down: [], names: [] };
  if (!a || typeof a !== 'object') return out;
  const names = (v) => arr(v).map((x) => (typeof x === 'string' ? x : x && x.name)).filter((x) => typeof x === 'string');
  const add = (name, n) => { out.had[name] = Math.max(out.had[name] || 0, n); };
  if (a.type === 'mcp_instructions_delta') {
    names(a.addedNames).forEach((name, i) => {
      out.names.push(name);
      const block = arr(a.addedBlocks)[i];
      add(name, typeof block === 'string' ? block.length : 0);
    });
  } else if (a.type === 'deferred_tools_delta') {
    for (const tool of names(a.addedNames)) { const hit = serverOf(tool, servers); if (hit) add(hit.name, tool.length); }
    out.down = names(a.failedMcpServers).concat(names(a.needsAuthMcpServers));
    out.names.push(...out.down);
  }
  return out;
}

// ---------------------------------------------------------------------------- saved state

function loadRecord(p) {
  const d = json(p.record);
  return { version: 1, epoch: Number.isInteger(d.epoch) ? d.epoch : 0, projects: obj(d.projects) };
}

const loadScan = (p) => ({ version: 1, roots: obj(json(p.scan).roots) });

const emptyRoot = () => ({ gen: 0, servers: {}, files: {} });

// The server names that session records in the window named.
const discovered = (state) => [...new Set(Object.values(state.files).flatMap((e) => e.names || []))];

// A new server takes a new number, so transcripts read before it was known no longer cover it.
function syncServers(state, servers) {
  const fresh = servers.filter((s) => !state.servers[s.name]);
  if (fresh.length) {
    state.gen += 1;
    for (const s of fresh) state.servers[s.name] = { gen: state.gen };
  }
  const names = new Set(servers.map((s) => s.name));
  for (const n of Object.keys(state.servers)) if (!names.has(n)) delete state.servers[n];
}

const covers = (state, t, name) => {
  const e = state.files[t.key];
  return !!e && e.size === t.size && e.gen >= state.servers[name].gen;
};

function usedNames(state) {
  const seen = new Set();
  for (const e of Object.values(state.files)) {
    for (const n of e.used || []) if (state.servers[n] && e.gen >= state.servers[n].gen) seen.add(n);
  }
  return seen;
}

function pruneFiles(state, list) {
  const live = new Map(list.map((t) => [t.key, t]));
  for (const [k, e] of Object.entries(state.files)) {
    // A transcript missing from an incomplete list may still be there: its signs are kept.
    if (live.has(k) ? e.size > live.get(k).size : !list.incomplete) delete state.files[k];
  }
}

// The MCP diet's part of the shared read pass (diet_core.scan).
function scanner(state, servers) {
  const used = usedNames(state);
  const open = () => servers.filter((s) => !used.has(s.name));
  return {
    // With no server known yet, every transcript is still read once: that is where names are met.
    finished: () => servers.length > 0 && !open().length,
    needs: (t) => (state.files[t.key] || {}).size !== t.size || !open().every((s) => covers(state, t, s.name)),
    open(t) {
      const found = new Set();
      const had = {};
      const down = new Set();
      const names = new Set();
      let any = false;
      return {
        wants: (text) => text.includes('"type":"assistant"') || text.includes('"type":"user"')
          || text.includes('deferred_tools_delta') || text.includes('mcp_instructions_delta'),
        record(rec) {
          if (rec.type === 'assistant' || rec.type === 'user') {
            any = true;
            usedIn(rec, t.sub, servers, found);
            return;
          }
          const a = attachment(rec, servers);
          for (const [n, size] of Object.entries(a.had)) had[n] = (had[n] || 0) + size;
          a.down.forEach((n) => down.add(n));
          a.names.forEach((n) => names.add(n));
        },
        end(done) {
          const prior = state.files[t.key];
          if (!done && prior) for (const n of prior.used || []) found.add(n);
          // A transcript read in part never covers a server (size -1), and its signs still count.
          state.files[t.key] = {
            size: done ? t.size : -1, day: t.day, mtime: t.mtime, counted: !!(t.counted && !t.sub && (any || (prior && prior.counted))),
            gen: state.gen, used: [...found], had, down: [...down], names: [...names],
          };
          for (const n of found) used.add(n);
        },
      };
    },
  };
}

// ---------------------------------------------------------------------------- what the user's settings say

const rulesOf = (data, key) => arr(obj(data.permissions)[key]).filter((x) => typeof x === 'string');

// Every `.md` below `dir`, through symlinked folders too (skills are often linked in).
function markdown(dir, out, seen) {
  const done = seen || new Set();
  let names = [];
  try {
    const real = fs.realpathSync(dir);
    if (done.has(real)) return;
    done.add(real);
    names = fs.readdirSync(dir);
  } catch { return; }
  for (const n of names) {
    const f = path.join(dir, n);
    let st;
    try { st = fs.statSync(f); } catch { continue; }
    if (st.isDirectory()) markdown(f, out, done);
    else if (n.endsWith('.md')) out.push(f);
  }
}

// The server names an agent lists under `mcpServers:` in its frontmatter (`- name`, `- name: {…}` or `[a, b]`).
function agentServers(text) {
  const head = /^---\n([\s\S]*?)\n---/.exec(text);
  const block = head && /^mcpServers:(.*)((?:\n[ \t-].*)*)/m.exec(head[1]);
  if (!block) return [];
  const inline = block[1].replace(/[[\]]/g, '').split(',');
  const items = [...block[2].matchAll(/^[ \t]*-[ \t]+([^:\n]+)/gm)].map((m) => m[1]);
  return [...inline, ...items].map((x) => x.trim().replace(/^["']|["']$/g, '')).filter(Boolean);
}

// Every text that can name a server's prefix on purpose: allow and ask rules, hook matchers, CLAUDE.md, agents,
// skills and commands of the user and the project.
function settingsText(p) {
  const parts = [];
  for (const f of settingsFiles(p)) {
    const d = json(f);
    parts.push(...rulesOf(d, 'allow'), ...rulesOf(d, 'ask'));
    for (const list of Object.values(obj(d.hooks))) {
      for (const h of arr(list)) {
        if (h && typeof h.matcher === 'string') parts.push(h.matcher);
        // An `mcp_tool` hook names its server, not a tool prefix.
        for (const x of arr(h && h.hooks)) if (x && typeof x.server === 'string') parts.push(prefixOf(x.server));
      }
    }
  }
  const files = [path.join(p.claudeDir, 'CLAUDE.md'), path.join(p.root, 'CLAUDE.md'), path.join(p.root, '.claude', 'CLAUDE.md')];
  for (const base of [p.claudeDir, path.join(p.root, '.claude')]) for (const d of ['agents', 'skills', 'commands']) markdown(path.join(base, d), files);
  for (const f of files) {
    try {
      const text = fs.readFileSync(f, 'utf8');
      parts.push(text, ...agentServers(text).map(prefixOf));
    } catch { /* none */ }
  }
  return parts.join('\n');
}

// The prefix as a whole word: followed by `__` or by nothing that could continue a name.
const named = (text, server) => new RegExp(server.prefix.slice(0, -2) + '(__|(?![A-Za-z0-9_-]))').test(text);

// Servers the user has already switched off. Entries Cheaper recorded are not the user's.
function userOff(p, servers, ours) {
  const mine = new Set(ours.map((x) => x.list.join('.') + '\n' + x.value));
  const deny = [];
  const disabled = [];
  for (const f of settingsFiles(p)) {
    const d = json(f);
    const own = f === core.settingsFile(p);
    for (const x of rulesOf(d, 'deny')) if (!(own && mine.has('permissions.deny\n' + x))) deny.push(x);
    for (const x of arr(d.disabledMcpjsonServers)) if (!(own && mine.has('disabledMcpjsonServers\n' + x))) disabled.push(x);
    for (const x of arr(d.deniedMcpServers)) if (x && typeof x.serverName === 'string') disabled.push(x.serverName);
  }
  const project = obj(obj(json(p.claudeJson).projects)[p.root]);
  disabled.push(...arr(project.disabledMcpServers), ...arr(project.disabledMcpjsonServers));
  return new Set(servers.filter((s) => {
    const base = s.prefix.slice(0, -2);
    return disabled.includes(s.name) || deny.some((x) => x === base || x === base + '__*'
      || (x.startsWith('mcp__') && x.endsWith('*') && !x.slice(0, -1).includes('*') && s.prefix.startsWith(x.slice(0, -1))));
  }).map((s) => s.name));
}

// ---------------------------------------------------------------------------- verdicts (FR-005, FR-006)

const OPAQUE = /[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}|^[0-9a-f]{24,}$/i;

// Why a server is never a candidate by its own kind or name, or null.
function protectedReason(server, servers) {
  if (/^ccd_/.test(server.name)) return 'a session-control server of the desktop app';
  if (/cheaper|adaptive-model-router/i.test(server.name)) return "Cheaper's own";
  if (OPAQUE.test(server.name)) return 'its name is an opaque id';
  if (server.kind === 'unknown') return 'no known definition';
  if (!PROVEN[server.kind]) return 'no proven way to switch off a ' + server.kind + ' server';
  const others = servers.filter((o) => o !== server);
  if (others.some((o) => o.prefix === server.prefix)) return 'another server has the same tool prefix';
  if (others.some((o) => o.prefix.startsWith(server.prefix))) return "its prefix begins another server's prefix";
  return null;
}

// Counted sessions that had the server, or, for a server of the project or user file that no session record names,
// the counted sessions since Cheaper first saw it.
function sessionsOf(state, list, server, firstSeen) {
  const entries = list.map((t) => state.files[t.key]).filter((e) => e && e.counted);
  const has = (e) => !!e.had && e.had[server.name] !== undefined;
  let mine = [];
  if (Object.values(state.files).some(has)) mine = entries.filter(has);
  else if (['project', 'user', 'several'].includes(server.kind) && firstSeen) {
    mine = entries.filter((e) => e.day >= Math.floor(Date.parse(firstSeen) / DAY_MS));
  }
  const days = mine.map((e) => e.day);
  return { sessions: mine.length, days: days.length ? Math.max(...days) - Math.min(...days) : 0 };
}

// The newest transcript that says anything about the server says it failed or waits for sign-in.
function down(state, name) {
  let last = null;
  for (const e of Object.values(state.files)) {
    const had = !!e.had && e.had[name] !== undefined;
    const failed = (e.down || []).includes(name);
    if ((had || failed) && (!last || e.mtime > last.mtime)) last = { mtime: e.mtime, down: failed && !had };
  }
  return !!last && last.down;
}

function judge(p, servers, state, list, entry) {
  const used = usedNames(state);
  const text = settingsText(p);
  const off = userOff(p, servers, (entry.applied && entry.applied.entries) || []);
  // A settings file that cannot be read may name the server: nothing new is judged unused.
  const broken = settingsFiles(p).find((f) => !readJson(f).ok);
  const out = {};
  for (const s of servers) {
    const why = protectedReason(s, servers);
    let v;
    if (why) v = { verdict: 'protected', reason: why };
    else if (named(text, s)) v = { verdict: 'named in your settings' };
    else if ((entry.keep || []).includes(s.name)) v = { verdict: 'kept' };
    else if (used.has(s.name)) v = { verdict: 'used' };
    else if (down(state, s.name)) v = { verdict: 'not connected' };
    else if (off.has(s.name)) v = { verdict: 'already off' };
    else if (broken) v = { verdict: 'not checked', reason: broken + ' cannot be read' };
    else if (list.incomplete || list.some((t) => !covers(state, t, s.name))) v = { verdict: 'still reading' };
    else {
      const h = sessionsOf(state, list, s, entry.firstSeen && entry.firstSeen[s.name]);
      v = h.sessions < MIN_SESSIONS || h.days < MIN_SPAN_DAYS
        ? { verdict: 'not enough history', reason: h.sessions + ' session(s) over ' + h.days + ' day(s) had it' }
        : { verdict: 'candidate', reason: 'no sign of use in ' + h.sessions + ' session(s)' };
    }
    out[s.name] = v;
  }
  return out;
}

// Verdicts that take an entry back. A server that is off cannot show a call, so silence never does.
const HEAL = ['used', 'kept', 'protected', 'named in your settings'];

// ---------------------------------------------------------------------------- the project's settings file

// Which folders held this project's history before, so a removed worktree's transcripts still count (digests only).
function folders(p) {
  const root = loadScan(p).roots[p.root];
  return (root && root.folders) || [];
}

const DIET = {
  label: 'MCP diet',
  command: 'cheaper mcp',
  folders,
  lists: [DISABLED, DENY],
  paths: resolvePaths,
  mode,
  load: loadRecord,
  prepare,
  items: (a) => a.entries,
  retain: (a, keep) => Object.assign({}, a, { entries: a.entries.filter((x, i) => keep.has(i)) }),
  createdKeys: (a) => a.createdKeys || [],
  addCreated(a, keys) { a.createdKeys = [...new Set((a.createdKeys || []).concat(keys))]; },
  made: (file, notes) => ({ file, entries: [], createdKeys: [], createdFile: notes.createdFile, createdDir: notes.createdDir }),
  add(a, x) { a.entries.push({ name: x.name, list: x.list, value: x.value }); },
};

const itemFor = (s) => {
  const list = PROVEN[s.kind];
  return { name: s.name, list, value: list === DISABLED ? s.name : s.prefix.slice(0, -2) };
};

function reconcile(p, entry, servers, verdicts, persist) {
  const wanted = servers.filter((s) => verdicts[s.name].verdict === 'candidate').map(itemFor);
  return core.reconcile(p, DIET, entry, wanted, (x) => !verdicts[x.name] || HEAL.includes(verdicts[x.name].verdict), persist);
}

const removeEverywhere = (p, rec, names) => core.removeEverywhere(p, DIET, rec, names);
const byUser = (o, change) => core.byUser(DIET, o, change);
const restore = (opts) => byUser(opts, { run: (p, rec) => core.removeEverywhere(p, DIET, rec, undefined, !!(opts && opts.forgetMissing)) });
const recordCount = (opts) => core.recordCount(DIET, opts);

// The stored name that the user's word means: `-`, `_`, space and case are equal, and the server part of a plugin's or
// a connector's name will do when only one has it. Null when the word means no server here.
function findName(names, word) {
  const short = (n) => spaced(n.replace(/^plugin:[^:]+:/, '').replace(/^claude\.ai /, ''));
  const hits = names.filter((n) => short(n) === spaced(word));
  return names.find((n) => n === word) || names.find((n) => spaced(n) === spaced(word)) || (hits.length === 1 ? hits[0] : null);
}

// `keep` and `unkeep` hold for one project.
function keep(word, opts) {
  return byUser(opts, { creates: true, run: (p, rec) => {
    const entry = rec.projects[p.root] || { at: new Date().toISOString() };
    const scan = Object.assign(emptyRoot(), loadScan(p).roots[p.root]);
    const names = [...new Set([...knownServers(p, discovered(scan)).map((s) => s.name), ...Object.keys(entry.verdicts || {}),
      ...((entry.applied && entry.applied.entries) || []).map((x) => x.name), ...(entry.keep || [])])];
    const name = findName(names, word);
    if (!name) return { error: 'no MCP server called ' + word + ' here; servers: ' + (names.join(', ') || 'none') };
    entry.keep = [...new Set([...(entry.keep || []), name])];
    rec.projects[p.root] = entry;
    const held = entry.applied ? entry.applied.entries.filter((x) => x.name === name) : [];
    if (!held.length) return [];
    const why = core.removeEntries(p, DIET, entry, new Set(held.map((x) => x.list.join('.') + '\n' + x.value)));
    return [{ root: p.root, action: why ? 'left' : 'restored', reason: why || undefined }];
  } });
}

function unkeep(word, opts) {
  return byUser(opts, { run: (p, rec) => {
    const entry = rec.projects[p.root];
    if (!entry) return [];
    const name = findName([...(entry.keep || []), ...(entry.declined || [])], word) || word;
    entry.keep = (entry.keep || []).filter((x) => x !== name);
    entry.declined = (entry.declined || []).filter((x) => x !== name);
    return [];
  } });
}

// ---------------------------------------------------------------------------- status and sync

// Characters of tool names and instructions that sessions showed for a server, as tokens; null when none did.
function sizeOf(state, name) {
  const seen = Object.values(state.files).map((e) => (e.had ? e.had[name] : undefined)).filter((n) => n > 0);
  return seen.length ? Math.ceil(Math.max(...seen) / CHARS_PER_TOKEN) : null;
}

function report(p, state, servers, verdicts, scan, entry) {
  const excluded = new Set(((entry.applied && entry.applied.entries) || []).map((x) => x.name));
  return {
    ok: true, state, root: p.root,
    candidates: { seen: Object.keys(entry.candidates || {}).length, usedAfter: Object.values(entry.candidates || {}).filter((x) => x.usedAfter).length },
    servers: servers.map((s) => ({
      name: s.name, kind: s.kind, verdict: (verdicts[s.name] || {}).verdict, reason: (verdicts[s.name] || {}).reason,
      tokens: sizeOf(scan, s.name), excluded: excluded.has(s.name),
      // With `permissions.deny` the server still starts and its instructions are still sent (T001).
      instructionsStay: PROVEN[s.kind] === DENY,
    })),
  };
}

function status(opts) {
  const o = opts || {};
  const p = resolvePaths(o);
  const state = mode(o);
  const scan = Object.assign(emptyRoot(), loadScan(p).roots[p.root]);
  const entry = loadRecord(p).projects[p.root] || {};
  const servers = knownServers(p, discovered(scan));
  let verdicts = {};
  if (state === 'off') for (const s of servers) verdicts[s.name] = { verdict: 'not checked' };
  else {
    p.folders = new Set(folders(p));
    const list = transcripts(p, o.now || Date.now());
    syncServers(scan, servers);
    pruneFiles(scan, list);
    verdicts = judge(p, servers, scan, list, entry);
  }
  const out = report(p, state, servers, verdicts, scan, entry);
  if (state === 'on') out.refused = core.addRefusal(p, DIET.lists, DIET.label) || undefined;
  return out;
}

// The MCP diet's run: what it needs before the read pass, and what it writes after it.
function prepare(p, now, list) {
  const all = loadScan(p);
  const root = Object.assign(emptyRoot(), all.roots[p.root]);
  all.roots[p.root] = root;
  const servers = knownServers(p, discovered(root));
  syncServers(root, servers);
  pruneFiles(root, list);
  root.folders = [...new Set([...(root.folders || []), ...list.folders])].slice(-200);
  root.at = now;
  for (const [key, r] of Object.entries(all.roots)) {
    if (!r.at) r.at = now;
    else if (now - r.at > FORGET_PROJECT_DAYS * DAY_MS) delete all.roots[key];
  }
  let current = list;
  return {
    scanner: scanner(root, servers),
    save: () => writeJsonAtomic(p.scan, all, null, 0o600),
    // The transcripts that changed during the scan are read again before anything is added (FR-010).
    relist(again) { current = again; pruneFiles(root, again); },
    commit(rec, at, state) {
      const entry = rec.projects[p.root] || {};
      const today = new Date(at).toISOString().slice(0, 10);
      const first = entry.firstSeen || {};
      // With the names this pass met for the first time (they have no definition here, so they are only reported).
      const known = knownServers(p, discovered(root));
      syncServers(root, known);
      entry.firstSeen = {};
      for (const s of known) entry.firstSeen[s.name] = first[s.name] || today;
      const verdicts = judge(p, known, root, current, entry);
      // SC-006: which candidates were used afterwards. Names and days only.
      const candidates = entry.candidates || {};
      const usedNow = usedNames(root);
      for (const s of known) {
        if (verdicts[s.name].verdict === 'candidate' && !candidates[s.name]) candidates[s.name] = { since: today };
        if (candidates[s.name] && usedNow.has(s.name)) candidates[s.name].usedAfter = candidates[s.name].usedAfter || today;
      }
      entry.candidates = candidates;
      const persist = () => { rec.projects[p.root] = entry; core.saveRecord(p, rec); };
      const refused = state === 'on' ? reconcile(p, entry, known, verdicts, persist) : null;
      rec.projects[p.root] = Object.assign(entry, { at: new Date(at).toISOString(), verdicts });
      for (const [key, v] of Object.entries(rec.projects)) {
        if (!v.applied && !(v.keep || []).length && at - Date.parse(v.at || '') > FORGET_PROJECT_DAYS * DAY_MS) delete rec.projects[key];
      }
      core.saveRecord(p, rec);
      return Object.assign(report(p, state, known, verdicts, root, entry), { refused: refused || undefined });
    },
  };
}

const sync = (opts) => core.sync([DIET], opts)[0];

// ---------------------------------------------------------------------------- output

function render(s) {
  const lines = ['', '  ' + c.bold('MCP diet') + '  ' + (s.state === 'off' ? c.dim('off') : c.green(s.state))];
  lines.push('  ' + c.dim('project  ' + s.root));
  if (s.refused) lines.push('  ' + c.amber('! nothing is switched off here: ' + s.refused));
  if (!s.servers.length) lines.push('  no MCP servers seen');
  for (const x of s.servers) {
    lines.push('    ' + x.name.padEnd(32) + (x.excluded ? 'off here' : x.verdict).padEnd(24)
      + c.dim(x.tokens === null ? 'size unknown' : '~' + x.tokens + ' tokens (estimate)') + (x.reason ? c.dim('  ' + x.reason) : ''));
  }
  if (s.servers.some((x) => x.instructionsStay)) {
    lines.push('  ' + c.dim('sizes are names and instructions seen. A server switched off by permissions.deny still starts and still sends its instructions.'));
  }
  if (s.candidates.seen) lines.push('  ' + c.dim('candidates so far: ' + s.candidates.seen + ', used afterwards: ' + s.candidates.usedAfter));
  if (s.servers.some((x) => x.excluded)) lines.push('  ' + c.dim('a switched-off server cannot show a call, so it stays off until you type its name or run `cheaper mcp keep <name>`.'));
  lines.push('');
  return lines.join('\n');
}

function flag(argv, name) { const i = argv.indexOf(name); return i === -1 ? null : (argv[i + 1] && !argv[i + 1].startsWith('--') ? argv[i + 1] : true); }

const USAGE = '  usage: cheaper mcp [status|sync|restore [--forget-missing]|keep <name>|unkeep <name>] [--json] [--project <dir>]';

function said(r, text) {
  if (r.error) console.log('  ' + c.red('✗ ') + r.error);
  for (const x of r.results) if (x.action === 'left') console.log('  ' + c.red('✗ ') + x.root + ': ' + x.reason);
  if (!r.ok) process.exitCode = 1;
  else console.log('  ' + c.green('✓ ') + text);
}

function printSync(s, a) {
  if (a.includes('--json')) console.log(JSON.stringify(s, null, 2));
  else if (s.restored && s.skipped) console.log('  ' + c.dim('restored the servers in ' + s.restored.filter((x) => x.action === 'restored').length + ' project(s)'));
  else if (s.skipped) console.log('  ' + c.dim('nothing done: ' + (s.skipped === 'off' ? 'the MCP diet switch is off' : s.skipped)));
  else console.log(render(s));
}

function options(argv, opts) {
  const o = Object.assign({}, opts || {});
  const pd = flag(argv, '--project');
  if (typeof pd === 'string') o.projectDir = pd;
  if (argv.includes('--restore-only')) o.restoreOnly = true;
  if (argv.includes('--auto')) { o.auto = true; try { os.setPriority(19); } catch { /* best effort */ } }
  return o;
}

function run(argv, opts) {
  const a = argv || [];
  const sub = a[0] && !a[0].startsWith('--') ? a[0] : 'status';
  const o = options(a, opts);
  if (sub === 'status') {
    const s = status(o);
    console.log(a.includes('--json') ? JSON.stringify(s, null, 2) : render(s));
    return;
  }
  if (sub === 'sync') { printSync(sync(o), a); return; }
  if (sub === 'restore') {
    o.forgetMissing = a.includes('--forget-missing');
    const r = restore(o);
    said(r, (r.results.length ? 'restored the servers in ' + r.results.filter((x) => x.action === 'restored').length + ' project(s); new sessions load them' : 'nothing to restore')
      + (mode(o) === 'on' ? '\n  the switch is still on: the next sync switches them off again; set it to off to keep them on' : ''));
    return;
  }
  if (sub === 'keep' || sub === 'unkeep') {
    const name = a[1];
    if (!name || name.startsWith('--')) { console.log(USAGE); process.exitCode = 1; return; }
    const r = sub === 'keep' ? keep(name, o) : unkeep(name, o);
    said(r, sub === 'keep' ? name + ' is kept here; a new session loads it' : name + ' can be switched off again');
    return;
  }
  console.log(USAGE);
  process.exitCode = 1;
}

// The hook's internal run when both diets are due: one read of each transcript for both.
function runBoth(argv) {
  core.sync([require('./rule_diet').DIET, DIET], options(argv || []));
}

module.exports = {
  run, runBoth, status, sync, mode, resolvePaths, keep, unkeep, restore, recordCount, loadRecord, loadScan, definitions,
  knownServers, prefixOf, serverOf, signs, attachment, render, DIET, PROVEN,
};

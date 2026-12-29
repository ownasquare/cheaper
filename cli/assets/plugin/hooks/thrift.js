#!/usr/bin/env node
'use strict';
// Cheaper.app — token-thrift hooks for Claude Code. One script, dispatched by the
// hook_event_name Claude Code sends on stdin, so every event costs one node spawn
// and the logic shares one state file per session.
//
//   SessionStart      inject the routing policy (catalog #43, #49); once a day,
//                     audit always-loaded memory size (#44, #107, #111) and
//                     enabled-but-unused MCP servers and plugins (#42, #108).
//   UserPromptSubmit  send nothing for the policy on most prompts; every
//                     POLICY_REFRESH prompts a <300-byte reminder (#49, #77); nudge to compact past a context
//                     threshold (#32, #33) or to start fresh after the prompt cache
//                     expired (#104); opt-in session token cap (#79).
//                     The idle notice (also shown on resume) and one thread-choice line
//                     in the policy are the `idle_thread_advisor` switch, on by default.
//   (Pre/PostToolUse are registered only while their limit is on: hooks/limit-*.json.)
//   PreToolUse        tool-call cap per user prompt, so a runaway loop stops (#79).
//   PostToolUse       cap oversized Bash / MCP output with a "more available"
//                     marker (#41, #38).
//   PreCompact        only with CHEAPER_COMPACT_GUIDE=1: compaction instructions that
//                     keep decisions and drop tool output (#32, #34, #56).
//
// WHY NUDGES GO IN systemMessage. A systemMessage is shown to the user and never
// enters the model's context, so a nudge costs zero tokens. Only the policy (which
// must steer the model) and the tool-cap reason (which the model must obey) are
// model-visible.
//
// CONTRACT: never throws, always exits 0 (an uncaught error, a broken pipe, bad
// stdin and an unwritable state directory all end in exit 0 and no output). It can
// only block, deny or rewrite when the user opts in: the tool-call cap
// (CHEAPER_MAX_TOOL_CALLS), the output cap (CHEAPER_TOOL_OUTPUT_CAP) and the session
// token cap (CHEAPER_SESSION_TOKEN_CAP) are ALL OFF unless set to a positive number.
// By default the only things it does are inject context and show nudges. No default text asks
// the model to read, write or think less (spec 007 FR-019, cli/test/loss_policy_text.test.js). It makes no
// network call and writes only inside the plugin data directory (CLAUDE_PLUGIN_DATA,
// or CHEAPER_HOOK_STATE for tests); with neither set it writes nothing at all. It
// never logs or stores prompt text. Reads ~/.cheaper/features.json for that one switch,
// and ~/.claude.json and settings.json for KEY NAMES only; never prints
// a value from them. Self-contained on purpose: hooks.json names the file, and a
// require() into a sibling would crash every turn in a copy that shipped one file
// without the other (see stop-tagline.js for the same reasoning).

const fs = require('fs');
const os = require('os');
const path = require('path');

const num = (name, dflt) => {
  const raw = process.env[name];
  if (raw === undefined || raw === '') return dflt;
  const n = Number(raw);
  return Number.isFinite(n) && n >= 0 ? n : dflt;
};

const CFG = () => ({
  policyRefresh: num('CHEAPER_POLICY_REFRESH', 25),
  compactAt: num('CHEAPER_COMPACT_AT', 100000),
  compactStep: 50000,
  staleMinutes: num('CHEAPER_STALE_MINUTES', -1), // -1: the session's own cache lifetime; 0: no notice
  staleMinContext: 40000,
  maxToolCalls: num('CHEAPER_MAX_TOOL_CALLS', 0), // opt-in: a deny can stop a legitimate long run
  sessionTokenCap: num('CHEAPER_SESSION_TOKEN_CAP', 0),
  outputCap: num('CHEAPER_TOOL_OUTPUT_CAP', 0), // opt-in: truncation is lossy (12000 is a sensible value)
  memoryBudget: num('CHEAPER_MEMORY_BUDGET', 8000),
  unusedDays: 14,
  auditEveryMs: 24 * 3600 * 1000,
});

// chars/3.5 — a deliberately pessimistic estimate (English prose runs ~4 chars a
// token). There is no tokenizer offline; every figure this script prints says "~".
const estTokens = (chars) => Math.ceil(chars / 3.5);
const k = (n) => (n >= 1000 ? Math.round(n / 1000) + 'k' : String(n));

function claudeHome() {
  return process.env.CLAUDE_CONFIG_DIR || path.join(os.homedir(), '.claude');
}

// The plugin data directory is the only place this script writes. null = no place
// to write, so every state-dependent behaviour is skipped.
function stateDir() {
  return process.env.CHEAPER_HOOK_STATE || process.env.CLAUDE_PLUGIN_DATA || null;
}

function stateFile(sid) {
  if (!stateDir()) return null;
  return path.join(stateDir(), 'session-' + String(sid || 'unknown').replace(/[^A-Za-z0-9_-]/g, '_') + '.json');
}

function readJson(file, dflt) {
  if (!file) return dflt;
  try { return JSON.parse(fs.readFileSync(file, 'utf8')); } catch { return dflt; }
}

function writeJson(file, obj) {
  if (!file) return;
  try {
    fs.mkdirSync(path.dirname(file), { recursive: true });
    const tmp = file + '.' + process.pid + '.tmp';
    fs.writeFileSync(tmp, JSON.stringify(obj));
    fs.renameSync(tmp, file);
  } catch { /* state is an optimisation; losing it only makes the hooks chattier */ }
}

// What the refresh re-sends. The full policy goes out once per session (and again
// after compaction, which re-runs SessionStart); a long session only needs a
// pointer back to it. Held under 300 bytes by cli/test/thrift_hooks.test.js.
const REMINDER = '[Cheaper reminder] The policy from session start still applies: risky work goes to a stronger model, '
  + 'correctness outranks cost, end with the injected savings line if any.';

function policyText() {
  try { return fs.readFileSync(path.join(__dirname, 'context', 'router-policy.md'), 'utf8'); } catch { return ''; }
}

// What the model is told while the switch is on: it decides whether to reload a thread.
const THREAD_RULE = '[Cheaper threads] Cheapest first: a background shell command, then a subagent or fork, then a new '
  + 'thread. A thread or agent idle past its prompt-cache lifetime (5 or 60 min) re-reads everything: prefer a fresh '
  + 'one with a short brief unless the task needs what it holds.';

// The Features tab's `idle_thread_advisor` switch, read with features.py's precedence: stored override,
// then CHEAPER_IDLE_ADVISOR, then a chosen Quality profile (holds it off), then on. A store that exists
// but cannot be read is off: it may hold the operator's "off".
function advisorOn() {
  const env = process.env.CHEAPER_IDLE_ADVISOR;
  const fromEnv = env === undefined ? null : /^(1|true|yes|on)$/i.test(env.trim());
  const file = process.env.CHEAPER_FEATURES_FILE || path.join(os.homedir(), '.cheaper', 'features.json');
  try {
    const doc = JSON.parse(fs.readFileSync(file, 'utf8'));
    if (doc.version !== 1 || !doc.overrides || typeof doc.overrides !== 'object') return fromEnv ?? false;
    const chosen = doc.overrides.idle_thread_advisor;
    if (chosen === 'on' || chosen === 'off') return chosen === 'on';
    if (chosen !== undefined) return fromEnv ?? false;
    const quality = doc.profile && doc.profile.id === 'quality' && typeof doc.profile.members === 'object';
    return fromEnv ?? !quality;
  } catch (e) {
    return fromEnv ?? (e.code === 'ENOENT');
  }
}

// The idle notice, once per idle gap. It reads numbers the transcript reported, never an estimate of money.
function idleNote(s, cfg, now) {
  const minutes = cfg.staleMinutes >= 0 ? cfg.staleMinutes : (s.ttl || 60);
  const idleMs = s.lastAt ? now - s.lastAt : 0;
  if (!minutes || idleMs <= minutes * 60000 || s.context < cfg.staleMinContext || s.staleNoticeFor === s.lastAt) return null;
  if (!advisorOn()) return null;
  s.staleNoticeFor = s.lastAt;
  const rate = s.ttl ? ' (cache writes bill at ' + (s.ttl === 60 ? '2x' : '1.25x') + ' the input rate)' : '';
  const fresh = s.base && s.base < s.context ? ' A fresh session started at ~' + k(s.base) + ' here, plus a short brief.' : '';
  return 'This session sat idle ' + Math.round(idleMs / 60000) + ' min, past the prompt-cache lifetime, so the next turn re-bills ~'
    + k(s.context) + ' tokens of context' + rate + '.' + fresh + ' If the task does not need what this session has read, a fresh session is cheaper, '
    + 'but the model then no longer sees the file contents and tool output of this one.';
}

// --- transcript: incremental usage totals, last context size, last reply time ---
//
// Only bytes appended since the previous call are read, so the cost per prompt is
// proportional to the new turn, not the session. Only `message.usage` numbers and
// `timestamp` are taken from each line; message text and tool output are ignored.
function scanTranscript(file, st) {
  const out = { context: st.context || 0, lastAt: st.lastAt || 0, total: st.total || 0, offset: st.offset || 0,
    ttl: st.ttl || 0, base: st.base || 0 };
  if (!file) return out;
  let fd;
  try {
    fd = fs.openSync(file, 'r');
    const size = fs.fstatSync(fd).size;
    if (size < out.offset) Object.assign(out, { context: 0, lastAt: 0, total: 0, offset: 0, ttl: 0, base: 0 }); // rewritten
    const MAX = 8 * 1024 * 1024; // bound one read; a huge backlog is skipped to its tail
    let from = out.offset;
    if (size - from > MAX) from = size - MAX;
    const buf = Buffer.alloc(size - from);
    fs.readSync(fd, buf, 0, buf.length, from);
    const text = buf.toString('utf8');
    const lastNl = text.lastIndexOf('\n');
    if (lastNl === -1) return out;
    for (const line of text.slice(0, lastNl).split('\n')) {
      if (!line.includes('"usage"')) continue;
      let e;
      try { e = JSON.parse(line); } catch { continue; }
      const u = e && e.message && e.message.usage;
      if (!u || e.isSidechain) continue;
      const inp = u.input_tokens || 0;
      const cr = u.cache_read_input_tokens || 0;
      const cw = u.cache_creation_input_tokens || 0;
      out.context = inp + cr + cw;
      if (!out.base && from === 0) out.base = out.context; // the session's first request
      const made = u.cache_creation || {};
      if (made.ephemeral_1h_input_tokens > 0) out.ttl = 60;
      else if (made.ephemeral_5m_input_tokens > 0) out.ttl = 5;
      // Cache reads bill at ~1/10 of input, so they count at 1/10 here.
      out.total += inp + cw + Math.round(cr / 10) + (u.output_tokens || 0);
      const t = Date.parse(e.timestamp || '');
      if (Number.isFinite(t)) out.lastAt = t;
    }
    out.offset = from + Buffer.byteLength(text.slice(0, lastNl + 1), 'utf8');
  } catch { /* unreadable transcript: no nudges */ } finally {
    if (fd !== undefined) try { fs.closeSync(fd); } catch { /* ignore */ }
  }
  return out;
}

// --- SessionStart audit --------------------------------------------------------

function frontmatterHasPaths(text) {
  if (!text.startsWith('---')) return false;
  const end = text.indexOf('\n---', 3);
  return end !== -1 && /^paths\s*:/m.test(text.slice(3, end));
}

// Files Claude Code loads into every request at launch (docs: memory, 2026-12).
function alwaysLoadedMemory(cwd) {
  const files = [path.join(claudeHome(), 'CLAUDE.md')];
  const rulesIn = (dir) => {
    try {
      for (const f of fs.readdirSync(dir)) if (f.endsWith('.md')) files.push(path.join(dir, f));
    } catch { /* none */ }
  };
  rulesIn(path.join(claudeHome(), 'rules'));
  if (cwd) {
    let dir = path.resolve(cwd);
    for (;;) {
      files.push(path.join(dir, 'CLAUDE.md'), path.join(dir, 'CLAUDE.local.md'), path.join(dir, '.claude', 'CLAUDE.md'));
      const up = path.dirname(dir);
      if (up === dir) break;
      dir = up;
    }
    rulesIn(path.join(path.resolve(cwd), '.claude', 'rules'));
  }
  const seen = new Set();
  const out = [];
  for (const f of files) {
    if (seen.has(f)) continue;
    seen.add(f);
    let text;
    try { text = fs.readFileSync(f, 'utf8'); } catch { continue; }
    if (f.includes(path.sep + 'rules' + path.sep) && frontmatterHasPaths(text)) continue; // loads on demand
    out.push({ file: f, tokens: estTokens(text.length) });
  }
  return out;
}

function memoryNotice(cwd, cfg) {
  const files = alwaysLoadedMemory(cwd);
  const total = files.reduce((s, f) => s + f.tokens, 0);
  if (!cfg.memoryBudget || total <= cfg.memoryBudget) return null;
  const top = files.sort((a, b) => b.tokens - a.tokens).slice(0, 3)
    .map((f) => path.basename(path.dirname(f.file)) + '/' + path.basename(f.file) + ' ~' + k(f.tokens));
  return 'Always-loaded instructions are ~' + k(total) + ' tokens, re-sent on every request (largest: '
    + top.join(', ') + '). Move detail into files loaded on demand: a rules file with `paths:` frontmatter, '
    + 'or a doc the main file links to. The model then does not see that text until it reads the file.';
}

function recentTranscripts(days, maxBytes) {
  const root = path.join(claudeHome(), 'projects');
  const since = Date.now() - days * 86400000;
  const found = [];
  let dirs = [];
  try { dirs = fs.readdirSync(root); } catch { return { files: [], oldest: Date.now() }; }
  for (const d of dirs) {
    let names = [];
    try { names = fs.readdirSync(path.join(root, d)); } catch { continue; }
    for (const n of names) {
      if (!n.endsWith('.jsonl')) continue;
      const f = path.join(root, d, n);
      try {
        const s = fs.statSync(f);
        if (s.mtimeMs >= since) found.push({ f, m: s.mtimeMs, size: s.size });
      } catch { /* gone */ }
    }
  }
  found.sort((a, b) => b.m - a.m);
  const files = [];
  let used = 0;
  for (const x of found) {
    if (used + x.size > maxBytes) break;
    used += x.size;
    files.push(x);
  }
  return { files, oldest: files.length ? files[files.length - 1].m : Date.now() };
}

function enabledMcpServers(cwd) {
  const cfg = readJson(path.join(os.homedir(), '.claude.json'), {}) || {};
  const names = new Set(Object.keys(cfg.mcpServers || {}));
  const proj = cfg.projects && cwd && cfg.projects[path.resolve(cwd)];
  if (proj && proj.mcpServers) for (const n of Object.keys(proj.mcpServers)) names.add(n);
  const mcpJson = cwd ? readJson(path.join(cwd, '.mcp.json'), {}) : {};
  for (const n of Object.keys((mcpJson && mcpJson.mcpServers) || {})) names.add(n);
  const disabled = new Set([].concat((proj && proj.disabledMcpServers) || [], cfg.disabledMcpServers || []));
  return [...names].filter((n) => !disabled.has(n));
}

function enabledPlugins() {
  const s = readJson(path.join(claudeHome(), 'settings.json'), {}) || {};
  return Object.entries(s.enabledPlugins || {}).filter(([, on]) => on).map(([id]) => id.split('@')[0])
    .filter((p) => p !== 'adaptive-model-router'); // this plugin works through hooks, so it never shows as "used"
}

function unusedNotice(cwd, cfg) {
  const servers = enabledMcpServers(cwd);
  const plugins = enabledPlugins();
  if (!servers.length && !plugins.length) return null;
  const { files, oldest } = recentTranscripts(cfg.unusedDays, 16 * 1024 * 1024);
  // Not enough history to call anything unused: say nothing rather than guess.
  if (files.length < 5 || Date.now() - oldest < 3 * 86400000) return null;
  const norm = (s) => s.replace(/[^A-Za-z0-9_-]/g, '_');
  const needles = new Map();
  for (const s of servers) needles.set('mcp:' + s, ['mcp__' + s + '__', 'mcp__' + norm(s) + '__']);
  for (const p of plugins) needles.set('plugin:' + p, ['"' + p + ':', 'mcp__plugin_' + p + '_', 'mcp__plugin_' + norm(p) + '_']);
  const pending = new Set(needles.keys());
  const deadline = Date.now() + 4000; // the hook timeout is 15 s; stop well before it
  for (const { f } of files) {
    if (!pending.size) break;
    if (Date.now() > deadline) return null; // a partial scan would call used servers unused: say nothing
    let text;
    try { text = fs.readFileSync(f, 'utf8'); } catch { continue; }
    for (const key of [...pending]) if (needles.get(key).some((n) => text.includes(n))) pending.delete(key);
  }
  if (!pending.size) return null;
  const unusedServers = [...pending].filter((x) => x.startsWith('mcp:')).map((x) => x.slice(4));
  const unusedPlugins = [...pending].filter((x) => x.startsWith('plugin:')).map((x) => x.slice(7));
  const parts = [];
  if (unusedServers.length) parts.push('MCP servers ' + unusedServers.join(', '));
  if (unusedPlugins.length) parts.push('plugins ' + unusedPlugins.join(', '));
  return 'Enabled but unused in ' + files.length + ' recent sessions: ' + parts.join('; ')
    + '. Each enabled server adds its tool schemas to every request; disable the ones you do not need (/mcp, /plugin). The model then cannot call their tools.';
}

function audit(cwd, cfg, now) {
  if (!stateDir()) return []; // no data dir: cannot record "ran today", so do not run at all
  const file = path.join(stateDir(), 'audit.json');
  const st = readJson(file, {}) || {};
  if (st.lastRun && now - st.lastRun < cfg.auditEveryMs) return [];
  writeJson(file, { lastRun: now });
  const notes = [];
  for (const fn of [memoryNotice, unusedNotice]) {
    try { const n = fn(cwd, cfg); if (n) notes.push(n); } catch { /* skip */ }
  }
  return notes;
}

// --- event handlers. Each returns { stdout } (plain text or a JSON string). ---------

function emit(event, context, notices) {
  const msg = (notices || []).filter(Boolean);
  if (!msg.length) return context || '';
  const out = { systemMessage: 'Cheaper: ' + msg.join(' ') };
  if (context) out.hookSpecificOutput = { hookEventName: event, additionalContext: context };
  return JSON.stringify(out);
}

// The two tool-call hooks are registered only while their limit is on (the installer
// names the file in plugin.json), so a limit set after the last install has no hook.
const LIMIT_HOOKS = [
  ['maxToolCalls', 'limit-tool-calls.json', 'CHEAPER_MAX_TOOL_CALLS'],
  ['outputCap', 'limit-tool-output.json', 'CHEAPER_TOOL_OUTPUT_CAP'],
];

function unenforcedLimits(cfg) {
  const on = LIMIT_HOOKS.filter(([key]) => cfg[key] > 0);
  if (!on.length) return '';
  const pj = readJson(path.join(__dirname, '..', '.claude-plugin', 'plugin.json'), null);
  if (!pj) return ''; // cannot tell, so claim nothing
  const listed = [].concat(pj.hooks || []).map(String);
  const names = on.filter(([, file]) => !listed.some((h) => h.endsWith('/' + file))).map(([, , name]) => name);
  if (!names.length) return '';
  return names.join(' and ') + (names.length > 1 ? ' are' : ' is')
    + ' set but not enforced until `cheaper install plugin` has run.';
}

function onSessionStart(ev, cfg, now) {
  const st = readJson(stateFile(ev.session_id), {}) || {};
  st.policyAtPrompt = st.prompts || 0;
  st.toolCalls = 0;
  if (ev.source === 'clear') Object.assign(st, { context: 0, total: 0, offset: 0, lastAt: 0, nudgedBand: 0, ttl: 0, base: 0 });
  // On resume the notice comes before anything is typed, so the reload is not yet paid for.
  let idle = null;
  if (ev.source === 'resume' && stateFile(ev.session_id)) {
    Object.assign(st, scanTranscript(ev.transcript_path, st));
    idle = idleNote(st, cfg, now);
  }
  writeJson(stateFile(ev.session_id), st);
  const notes = ev.source === 'startup' || ev.source === undefined ? audit(ev.cwd, cfg, now) : [];
  const policy = advisorOn() ? policyText() + '\n' + THREAD_RULE : policyText();
  return emit('SessionStart', policy, [unenforcedLimits(cfg), idle].concat(notes));
}

function onUserPrompt(ev, cfg, now) {
  const file = stateFile(ev.session_id);
  if (!file) return ''; // nowhere to keep state: SessionStart already injected the policy
  const st = readJson(file, null);
  const fresh = !st; // no SessionStart seen (plugin enabled mid-session): inject now
  const s = st || { prompts: 0, policyAtPrompt: 0 };
  s.prompts = (s.prompts || 0) + 1;
  s.toolCalls = 0;
  const t = scanTranscript(ev.transcript_path, s);
  Object.assign(s, t);

  if (cfg.sessionTokenCap && t.total >= cfg.sessionTokenCap) {
    writeJson(file, s);
    return JSON.stringify({ decision: 'block', reason: 'Cheaper session token cap reached: ~' + k(t.total)
      + ' tokens used (cap ' + k(cfg.sessionTokenCap) + ', CHEAPER_SESSION_TOKEN_CAP). Start a fresh session, or raise the cap.' });
  }

  let context = '';
  if (fresh) {
    context = policyText();
    s.policyAtPrompt = s.prompts;
  } else if (cfg.policyRefresh && s.prompts - (s.policyAtPrompt || 0) >= cfg.policyRefresh) {
    context = cfg.policyRefresh === 1 ? policyText() : REMINDER; // 1 = the old every-prompt behaviour
    s.policyAtPrompt = s.prompts;
  }

  const notes = [];
  const idle = idleNote(s, cfg, now);
  if (idle) notes.push(idle);
  if (cfg.compactAt && t.context >= cfg.compactAt) {
    const band = 1 + Math.floor((t.context - cfg.compactAt) / cfg.compactStep);
    if (band > (s.nudgedBand || 0)) {
      s.nudgedBand = band;
      notes.push('Context is ~' + k(t.context) + ' tokens and every turn re-sends all of it. Run /compact now '
        + '(or /clear if the task changed) instead of waiting for the automatic limit. Afterwards the model can no longer see '
        + 'the file contents and tool output that were dropped.');
    }
  } else if (s.nudgedBand) {
    s.nudgedBand = 0; // compacted: re-arm
  }
  writeJson(file, s);
  return emit('UserPromptSubmit', context, notes);
}

function onPreToolUse(ev, cfg) {
  if (!cfg.maxToolCalls) return '';
  const file = stateFile(ev.session_id);
  if (!file) return '';
  const s = readJson(file, {}) || {};
  s.toolCalls = (s.toolCalls || 0) + 1;
  writeJson(file, s);
  if (s.toolCalls <= cfg.maxToolCalls) return '';
  return JSON.stringify({ hookSpecificOutput: {
    hookEventName: 'PreToolUse', permissionDecision: 'deny',
    permissionDecisionReason: 'Cheaper tool-call cap: ' + cfg.maxToolCalls + ' tool calls since the last user prompt. '
      + 'Stop, report progress and what is left, and let the user decide (cap: CHEAPER_MAX_TOOL_CALLS, 0 disables).',
  } });
}

function truncateText(text, cap) {
  if (typeof text !== 'string' || text.length <= cap) return null;
  const head = Math.floor(cap * 2 / 3);
  const tail = cap - head;
  const omitted = text.length - head - tail;
  const lines = text.slice(head, text.length - tail).split('\n').length - 1;
  return text.slice(0, head) + '\n[cheaper: ' + omitted + ' chars (~' + lines + ' lines) omitted from the middle; more available — '
    + 're-run narrower (line range, grep, head/tail) if you need them]\n' + text.slice(text.length - tail);
}

function onPostToolUse(ev, cfg) {
  if (!cfg.outputCap) return '';
  const name = String(ev.tool_name || '');
  const r = ev.tool_response;
  if (name === 'Bash' && r && typeof r === 'object') {
    const stdout = truncateText(r.stdout, cfg.outputCap);
    if (!stdout) return '';
    return JSON.stringify({ hookSpecificOutput: { hookEventName: 'PostToolUse', updatedToolOutput: Object.assign({}, r, { stdout }) } });
  }
  if (name.startsWith('mcp__')) {
    let changed = false;
    let next = r;
    if (typeof r === 'string') {
      const t = truncateText(r, cfg.outputCap);
      if (t) { next = t; changed = true; }
    } else if (Array.isArray(r) || (r && Array.isArray(r.content))) {
      const blocks = Array.isArray(r) ? r : r.content;
      const total = blocks.reduce((s, b) => s + (b && typeof b.text === 'string' ? b.text.length : 0), 0);
      if (total > cfg.outputCap) {
        let budget = cfg.outputCap;
        const out = blocks.map((b) => {
          if (!b || typeof b.text !== 'string') return b;
          const share = Math.max(500, Math.floor(cfg.outputCap * b.text.length / total));
          const t = truncateText(b.text, Math.min(share, Math.max(budget, 500)));
          budget -= t ? t.length : b.text.length;
          return t ? Object.assign({}, b, { text: t }) : b;
        });
        next = Array.isArray(r) ? out : Object.assign({}, r, { content: out });
        changed = true;
      }
    }
    if (!changed) return '';
    return JSON.stringify({ hookSpecificOutput: { hookEventName: 'PostToolUse', updatedMCPToolOutput: next } });
  }
  return '';
}

const COMPACT_GUIDE = [
  'Cheaper compaction guide (keeps the summary short, so every later turn is cheaper):',
  '- Keep: the task, decisions and their reasons, exact file paths and line numbers, commands that worked, open questions, what is left to do.',
  '- Drop: raw tool output, file contents, logs and stack traces (keep only the one line that mattered), superseded plans, pleasantries.',
  '- Write a pointer instead of content: "see <path>:<lines>" for anything that is on disk and can be re-read.',
].join('\n');

function onPreCompact(ev) {
  // The guide makes the summary drop file contents and tool output, so it is sent only when chosen
  // (spec 007 FR-019). A user who typed /compact <instructions> chose their own; do not compete.
  if (process.env.CHEAPER_COMPACT_GUIDE !== '1') return '';
  if (ev.custom_instructions && String(ev.custom_instructions).trim()) return '';
  return COMPACT_GUIDE;
}

function handle(ev, now) {
  const cfg = CFG();
  const t = now || Date.now();
  switch (ev && ev.hook_event_name) {
    case 'SessionStart': return onSessionStart(ev, cfg, t);
    case 'UserPromptSubmit': return onUserPrompt(ev, cfg, t);
    case 'PreToolUse': return onPreToolUse(ev, cfg);
    case 'PostToolUse': return onPostToolUse(ev, cfg);
    case 'PreCompact': return onPreCompact(ev);
    default: return '';
  }
}

function main() {
  process.exitCode = 0;
  process.on('uncaughtException', () => process.exit(0));
  process.stdout.on('error', () => process.exit(0));
  let ev = {};
  try { ev = JSON.parse(fs.readFileSync(0, 'utf8') || '{}'); } catch { ev = {}; }
  // A bare `node thrift.js SessionStart` (no stdin) still injects the policy.
  if (!ev.hook_event_name && process.argv[2]) ev.hook_event_name = process.argv[2];
  let out = '';
  try { out = handle(ev); } catch { out = ev.hook_event_name === 'SessionStart' ? policyText() : ''; }
  if (out) process.stdout.write(out.endsWith('\n') ? out : out + '\n');
  process.exitCode = 0;
}

if (require.main === module) main();

module.exports = { THREAD_RULE, advisorOn, REMINDER, handle, truncateText, scanTranscript, alwaysLoadedMemory, estTokens, COMPACT_GUIDE, CFG };

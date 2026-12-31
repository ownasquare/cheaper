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
//                     Spend notices (spec 011), all off by default: repo-wide searches and large whole-file
//                     reads in the last turn, counted from the transcript bytes added since the previous prompt,
//                     and several other sessions writing to their transcript (file names and times only).
//                     Plan gate (`plan_gate`, off by default): a typed speckit-analyze or speckit-implement
//                     command starts `cheaper plan-score` once (4 s limit, the only process this script
//                     starts) and gives the model its findings. It blocks nothing. The prompt is only
//                     matched against the command and never stored.
//                     Rule diet (`rule_diet`, off by default, spec 013): at startup, at most once a day per project,
//                     starts `cheaper rules sync` detached; says in one line which rules are not loaded here.
//                     Script runner (`script_runner`, on by default, spec 016): one instruction to hand script runs to
//                     the cheapest-model helper; one withdrawal line at the next prompt once it is off (script_rule.js).
//   (Pre/PostToolUse are registered only while their limit is on: hooks/limit-*.json.)
//   PreToolUse        tool-call cap per user prompt, so a runaway loop stops (#79).
//   PostToolUse       cap oversized Bash / MCP output with a "more available"
//                     marker (#41, #38).
//                     Rule compaction (`rule_compact`, spec 014): at startup, tells the user before the first run and
//                     after each run, and starts `cheaper rules compact sync` detached, or hands the look to the
//                     diet run above (one process at most). Nothing at a prompt.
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
// never logs or stores prompt text, a file name, a path or a command. Reads
// ~/.cheaper/features.json for its switches, and ~/.claude.json and settings.json for
// KEY NAMES only; never prints a value from them. Self-contained on purpose: hooks.json names the file, and a
// require() into a sibling would crash every turn in a copy that shipped one file
// without the other (see stop-tagline.js for the same reasoning).

const crypto = require('crypto');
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
  // Spend notices (spec 011 FR-009): `proposed`, nobody has calibrated them. 0 disables a notice.
  reconSearches: num('CHEAPER_RECON_SEARCHES', 6),
  fullReadTokens: num('CHEAPER_FULL_READ_TOKENS', 10000),
  parallelSessions: num('CHEAPER_PARALLEL_SESSIONS', 3),
  parallelMinutes: num('CHEAPER_PARALLEL_MINUTES', 5),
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

// True when the file was written.
function writeJson(file, obj) {
  if (!file) return false;
  try {
    fs.mkdirSync(path.dirname(file), { recursive: true });
    const tmp = file + '.' + process.pid + '.tmp';
    fs.writeFileSync(tmp, JSON.stringify(obj));
    fs.renameSync(tmp, file);
    return true;
  } catch { return false; /* state is an optimisation; losing it only makes the hooks chattier */ }
}

// Spec 016: the shared script_rule.js holds the text, the switch and the table of what each event gets. The plugin
// names its agent with the plugin's prefix, as Claude Code lists it.
const SCRIPT_AGENT = 'adaptive-model-router:cheaper-script-runner';

// {give, text}; the decision is recorded in `s.scriptTold`. A failure of any kind gives nothing, and so does an event
// without a session id, whose state file is shared by every such session and could not be withdrawn from.
function scriptStep(ev, s) {
  const none = { give: '', text: '' };
  if (!ev.session_id) return none;
  try {
    const script = require('./script_rule');
    const next = script.step(ev, s.scriptTold, script.isOn(process.env));
    if (next.told !== undefined) s.scriptTold = next.told;
    const text = next.give === 'rule' ? script.rule(SCRIPT_AGENT) : next.give === 'off' ? script.OFF_LINE : '';
    return { give: next.give, text };
  } catch { return none; }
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
  + 'one unless the task needs what it holds.';

// The `block_handover` switch (spec 012, off by default): a hook cannot start or archive a session, so it
// tells the model to. Each block then starts in a clean thread that reads a short brief, not the old history.
const BLOCK_RULE = '[Cheaper block handover] The user turned this on. When a block of a long-running task is done, do not '
  + 'start the next one here. Commit and push. Write a brief under 2 KB to ~/.cheaper/handover/<title-slug>.md: goal, '
  + 'standing rules, folder and branch, what is done, the next block. Start a fresh-context session with this exact '
  + 'title whose prompt is to read that file and do that block; it must not live in this session\'s worktree. Once it is '
  + 'listed as running, update any list that names this session\'s id, tell the user this chat can be archived, and end. '
  + 'Do not archive it yourself. If starting is refused or unavailable, reply HANDOVER <brief path> and end. '
  + 'No work left: no handover.';

// `inAgent`: the block rule is for the session alone; an agent told it would start a new session and end.
const startPolicy = (inAgent) => [policyText(), advisorOn() && THREAD_RULE, !inAgent && switches().block_handover && BLOCK_RULE]
  .filter(Boolean).join('\n');

// The Features tab's `idle_thread_advisor` switch, read with features.py's precedence: stored override,
// then CHEAPER_IDLE_ADVISOR, then a chosen Quality profile (holds it off), then on. A store that exists
// but cannot be read is off: it may hold the operator's "off".
function advisorOn() {
  const env = process.env.CHEAPER_IDLE_ADVISOR;
  const fromEnv = env === undefined ? null : /^(1|true|yes|on)$/i.test(env.trim());
  const file = featuresFile();
  try {
    const doc = require('./rule_guard').storeDoc(fs.readFileSync(file)); // one reading of the store for both
    if (!doc) return fromEnv ?? false;
    const chosen = doc.overrides.idle_thread_advisor;
    if (chosen === 'on' || chosen === 'off') return chosen === 'on';
    if (chosen !== undefined) return fromEnv ?? false;
    const quality = doc.profile && doc.profile.id === 'quality' && typeof doc.profile.members === 'object';
    return fromEnv ?? !quality;
  } catch (e) {
    return fromEnv ?? (e.code === 'ENOENT');
  }
}

function featuresFile() {
  return process.env.CHEAPER_FEATURES_FILE || path.join(os.homedir(), '.cheaper', 'features.json');
}

// --- rule diet (spec 013) and MCP diet (spec 015), off by default ------------------
// The CLI (cli/src/rule_diet.js, mcp_diet.js) does the work. These lines repeat its switch and project root rules,
// and a test runs both on the same cases.

function dietMode(id, variable) {
  if (/^(1|true|yes|on)$/i.test(String(process.env.CHEAPER_LAYERS_DISABLE || '').trim())) return 'off';
  try {
    const doc = JSON.parse(fs.readFileSync(featuresFile(), 'utf8'));
    const chosen = doc.version === 1 && doc.overrides && typeof doc.overrides === 'object' ? doc.overrides[id] : undefined;
    if (chosen === 'off' || chosen === 'shadow' || chosen === 'on') return chosen;
  } catch { /* the variable alone */ }
  const v = String(process.env[variable] || '').trim().toLowerCase();
  return v === 'shadow' || v === 'on' ? v : 'off';
}
const ruleDietMode = () => dietMode('rule_diet', 'CHEAPER_RULE_DIET');
const mcpDietMode = () => dietMode('mcp_diet', 'CHEAPER_MCP_DIET');

// The main checkout's root: a worktree's `.git` file points into it.
function resolveRoot(cwd) {
  const start = path.resolve(cwd || '.');
  let dir = start;
  for (;;) {
    const dot = path.join(dir, '.git');
    let st = null;
    try { st = fs.statSync(dot); } catch { /* not here */ }
    if (st) {
      if (st.isDirectory()) return dir;
      let m = null;
      try { m = fs.readFileSync(dot, 'utf8').match(/^gitdir:\s*(.+?)\s*$/m); } catch { /* unreadable */ }
      const w = m && path.resolve(dir, m[1]).match(/^(.*)[\\/]\.git[\\/]worktrees[\\/][^\\/]+$/);
      return w ? w[1] : dir;
    }
    const up = path.dirname(dir);
    if (up === dir) return start;
    dir = up;
  }
}

const dietRecord = (file) => {
  const r = readJson(path.join(os.homedir(), '.cheaper', file), null);
  return r && r.projects && typeof r.projects === 'object' ? r.projects : {};
};
const ruleRecord = () => dietRecord('rule-diet.json');
const mcpRecord = () => dietRecord('mcp-diet.json');

const DAY_MS = 24 * 3600 * 1000;

// Replaced by tests to see what would be started without starting it.
const SYNC = { start(command, args) {
  const { spawn } = require('child_process');
  const child = spawn(command, args, { detached: true, stdio: 'ignore', env: { ...process.env, CHEAPER_QUIET: '1' } });
  child.on('error', () => { /* no CLI: nothing to scan with */ });
  child.unref();
} };

// Each diet is due at most once a day per project. With entries on record and its switch not `on`, it is due at every
// start, so they are taken back without waiting a day. With its switch off and none on record it is never due.
function dietDue(mode, record, stampFile, root, now) {
  const state = mode();
  const held = Object.values(record()).some((v) => v && v.applied);
  if (state === 'off' && !held) return false;
  const restore = state !== 'on' && held;
  const file = path.join(stateDir(), stampFile);
  const stamps = readJson(file, {}) || {};
  const key = crypto.createHash('sha256').update(root).digest('hex').slice(0, 16);
  // Scanned today already: under `shadow` only the restore is still wanted, not another scan.
  if (now - stamps[key] < DAY_MS) return restore && 'restore';
  for (const [k2, at] of Object.entries(stamps)) if (!(now - at < 7 * DAY_MS)) delete stamps[k2];
  stamps[key] = now;
  writeJson(file, stamps);
  return 'full';
}

// At most one process: with both diets due, one pass reads each transcript once for both, and a due rule
// compaction look (spec 014) goes with them.
function startDietSync(cwd, now, compact) {
  if (!stateDir()) return;
  const root = resolveRoot(cwd);
  const rules = dietDue(ruleDietMode, ruleRecord, 'rule-diet-started.json', root, now);
  const mcp = dietDue(mcpDietMode, mcpRecord, 'mcp-diet-started.json', root, now);
  const look = compact && compact.look;
  if (!rules && !mcp && !look) return;
  const noticed = look && compact.noticed ? ['--noticed'] : [];
  const sibling = path.join(path.dirname(process.execPath), 'cheaper');
  const bin = process.env.CHEAPER_BIN || (fs.existsSync(sibling) ? sibling : null);
  const args = rules || mcp
    ? [rules && mcp ? 'diets' : rules ? 'rules' : 'mcp', 'sync', '--project', root, '--auto', ...(look ? ['--compact'] : []), ...noticed]
    : ['rules', 'compact', 'sync', '--auto', ...noticed, '--project', root];
  if ((rules || mcp) && rules !== 'full' && mcp !== 'full') args.push('--restore-only');
  SYNC.start(bin ? process.execPath : 'cheaper', bin ? [bin, ...args] : args);
}

const RULE_LINE_MAX = 600;

// One line for the model while Cheaper's exclusions apply to this project; whole names only.
function ruleLine(cwd) {
  const entry = ruleRecord()[resolveRoot(cwd)];
  const names = entry && entry.applied && Array.isArray(entry.applied.names)
    ? entry.applied.names.map((n) => String(n).replace(/[\x00-\x1f\x7f]/g, '')) : [];
  if (!names.length) return '';
  const build = (shown) => {
    const more = names.length - shown.length;
    return '[Cheaper rules] Not loaded in this project, no sign of use in its history: ' + shown.join(', ')
      + (more ? (shown.length ? ' and ' : '') + more + ' more (cheaper rules status)' : '')
      + '. If the task touches one, read ' + path.join(claudeHome(), 'rules') + path.sep + '<name>.md first.';
  };
  const shown = names.slice();
  while (shown.length && build(shown).length > RULE_LINE_MAX) shown.pop();
  return build(shown).slice(0, RULE_LINE_MAX);
}

const MCP_LINE_MAX = 400;

// The same for the MCP servers Cheaper switched off in this project.
function mcpLine(cwd) {
  const entry = mcpRecord()[resolveRoot(cwd)];
  const names = entry && entry.applied && Array.isArray(entry.applied.entries)
    ? entry.applied.entries.map((e) => String(e && e.name).replace(/[\x00-\x1f\x7f]/g, '')) : [];
  if (!names.length) return '';
  const build = (shown) => {
    const more = names.length - shown.length;
    return '[Cheaper mcp] Off in this project, never called in its history: ' + shown.join(', ')
      + (more ? (shown.length ? ' and ' : '') + more + ' more (cheaper mcp status)' : '')
      + '. If the task needs one, run "cheaper mcp keep <name>" and tell the user; it may need a new session.';
  };
  const shown = names.slice();
  while (shown.length && build(shown).length > MCP_LINE_MAX) shown.pop();
  return build(shown).slice(0, MCP_LINE_MAX);
}

// --- rule compaction (spec 014 T007) ----------------------------------------------
// The CLI (cli/src/rule_watch.js) does the work; this only tells the user and starts the look. It reads
// ~/.cheaper/rule-compact/ and writes only its own stamp in the plugin data folder.

const COMPACT_FLOOR = 10000; // estimated tokens of swappable rule text, as in rule_watch.js
const HOUR_MS = 3600 * 1000;
// `defaultOn` and `guard` are replaced by tests; in use the guard's own default applies.
const COMPACT = {
  defaultOn: undefined,
  guard: () => { try { return require('./rule_guard'); } catch { return null; } },
};

const plain = (s) => String(s).replace(/[\x00-\x1f\x7f]/g, '').slice(0, 120);
const compactFile = (name) => path.join(os.homedir(), '.cheaper', 'rule-compact', name);
const underHome = (f) => plain(path.relative(claudeHome(), f));

// The user CLAUDE.md and user rules a copy can stand in for, by the guard's test of each file (as the CLI does).
function swappableRules(guard, skip) {
  const files = [path.join(claudeHome(), 'CLAUDE.md')];
  const walked = new Set();
  const walk = (dir) => {
    try {
      const real = fs.realpathSync(dir);
      if (walked.has(real)) return;
      walked.add(real);
      for (const f of fs.readdirSync(dir)) {
        const full = path.join(dir, f);
        try { // a link that points nowhere costs only itself
          if (fs.statSync(full).isDirectory()) { if (f !== 'cheaper-compact') walk(full); } else if (f.endsWith('.md')) files.push(full);
        } catch { /* gone */ }
      }
    } catch { /* none */ }
  };
  walk(path.join(claudeHome(), 'rules'));
  const excluded = excludeMatcher(null);
  const out = [];
  const rules = path.join(claudeHome(), 'rules') + path.sep;
  for (const f of files) {
    const name = path.basename(f);
    if (excluded(f) || name === 'MEMORY.md' || name === 'CLAUDE.local.md' || skip.includes(f)) continue;
    if (guard.sourceRefusal(os.homedir(), f, f.startsWith(rules))) continue;
    let text;
    try { text = fs.readFileSync(f, 'utf8'); } catch { continue; }
    out.push({ file: f, tokens: estTokens(text.length) });
  }
  return out;
}

function firstNotice(chosenOn, guard, skip) {
  const files = swappableRules(guard, skip);
  const total = files.reduce((n, f) => n + f.tokens, 0);
  if (total < COMPACT_FLOOR) return null;
  const top = files.sort((a, b) => b.tokens - a.tokens).slice(0, 3).map((f) => underHome(f.file) + ' ~' + k(f.tokens));
  return 'Rule compaction is on. Your CLAUDE.md and rule files are ~' + k(total) + ' tokens (largest: ' + top.join(', ')
    + '). ' + (chosenOn ? 'At once' : 'Not before 24 hours from now') + ', Cheaper asks your own claude (Opus) to write shorter copies, '
    + 'which uses your tokens (by itself at most ' + k(COMPACT_DAY_TOKENS) + ' a day), checks them, then adds the keys claudeMdExcludes and hooks.SessionStart to '
    + plain(path.join(claudeHome(), 'settings.json')) + ' and loads the copies instead. Your files are not changed. '
    + 'To stop it: cheaper rules compact off';
}

// FR-020: the user files of other harnesses that are new or changed since the user was last told. `seen` is the stamp's.
function harnessNotice(guard, seen) {
  const now = {};
  const lines = [];
  for (const [, rel] of guard.HARNESS_FILES) {
    let body;
    try { body = fs.readFileSync(path.join(os.homedir(), ...rel.split('/'))); } catch { continue; }
    now[rel] = crypto.createHash('sha256').update(body).digest('hex').slice(0, 16);
    if (seen[rel] !== now[rel]) lines.push('~/' + rel + ' (' + (seen[rel] ? 'changed' : 'new') + ', ' + body.length + ' bytes)');
  }
  return lines.length ? { text: 'Watched only, never compacted: ' + lines.join(', ') + '.', now } : null;
}

// Automatic runs not yet told: files, sizes, tokens and what was refused.
function runNotice(after) {
  const rows = readJson(compactFile('runs.json'), []);
  const fresh = (Array.isArray(rows) ? rows : []).filter((r) => r && !r.hand && r.at > after && r.path);
  if (!fresh.length) return null;
  const parts = fresh.slice(-5).map((r) => underHome(r.path) + (r.result === 'installed'
    ? ' ' + r.bytesBefore + ' to ' + r.bytesAfter + ' bytes'
    : ' not compacted (' + plain(r.why || r.result).slice(0, 60) + ')') + ', ' + (r.tokens || 0) + ' tokens');
  if (fresh.length > 5) parts.push('and ' + (fresh.length - 5) + ' more (cheaper rules compact status)');
  return { text: 'Rule compaction ran: ' + parts.join('; ') + '. To stop it: cheaper rules compact off',
    upTo: Math.max(...fresh.map((r) => r.at)) };
}

// `CLAUDE_CODE_ENTRYPOINT` of a session a person reads; `claude -p` is `sdk-cli`.
const WATCHED = ['cli', 'claude-desktop', 'claude-vscode'];
// As rule_watch.js; a test holds the two together.
const COMPACT_DAY_TOKENS = 300000;

// At a session start: {note} for the user, {look} when a look is due, {noticed} when `note` is the first notice.
function ruleCompact(now) {
  const none = { note: null, look: false, noticed: false };
  if (!stateDir() || process.env.CHEAPER_RULE_COMPACT_CHILD) return none;
  const guard = COMPACT.guard();
  if (!guard) return none;
  const on = guard.stateOf('rule_compact', process.env, COMPACT.defaultOn === undefined ? guard.DEFAULT : COMPACT.defaultOn);
  const stored = ((readJson(featuresFile(), {}) || {}).overrides || {}).rule_compact;
  const installed = fs.existsSync(path.join(claudeHome(), 'cheaper-rules', 'manifest.json'));
  const state = readJson(compactFile('watch.json'), {}) || {};
  const due = !(now - (state.lookAt || 0) < HOUR_MS);
  // A loaded set is looked after even while the switch is off: that look builds nothing.
  if (!on) return { ...none, look: due && installed };

  const stampFile = path.join(stateDir(), 'rule-compact.json');
  const stamp = readJson(stampFile, {}) || {};
  const chosenOn = stored === 'on'
    || (stored === undefined && /^(1|true|yes|on)$/i.test(String(process.env.CHEAPER_RULE_COMPACT || '').trim()));
  // FR-003: told means shown to this folder's user. An unattended session shows `note` to nobody, so it neither
  // gives the notice nor uses it up. What it does not recognise counts as unattended.
  const watched = WATCHED.includes(process.env.CLAUDE_CODE_ENTRYPOINT);
  const usual = path.resolve(claudeHome()) === path.join(os.homedir(), '.claude');
  const noticed = Boolean(usual ? state.noticeAt : (state.noticeIn || {})[path.resolve(claudeHome())]);
  let note = null;
  let first = false;
  if (watched && !(now - (stamp.shownAt || 0) < DAY_MS)) {
    if (!noticed) {
      note = firstNotice(chosenOn, guard, Array.isArray(state.skip) ? state.skip : []);
      first = Boolean(note);
    } else {
      const run = runNotice(stamp.toldUpTo || 0);
      if (run) { note = run.text; stamp.toldUpTo = run.upTo; }
    }
    // Not before the first notice: under the size floor there is none at all (spec, "on by default").
    const other = first || noticed ? harnessNotice(guard, stamp.harness || {}) : null;
    if (other) {
      note = note ? note + ' ' + other.text : other.text;
      stamp.harness = other.now;
    }
    if (note) writeJson(stampFile, { ...stamp, shownAt: now });
  }
  // Without a first notice nothing is looked at by itself, unless the user chose it (FR-003).
  return { note, noticed: first, look: first || (due && (noticed || chosenOn || installed)) };
}

// --- spend notices (spec 011), all off by default --------------------------------

const SWITCH_ENV = {
  recon_notice: 'CHEAPER_RECON_NOTICE',
  full_read_notice: 'CHEAPER_FULL_READ_NOTICE',
  parallel_sessions_notice: 'CHEAPER_PARALLEL_NOTICE',
  plan_gate: 'CHEAPER_PLAN_GATE',
  block_handover: 'CHEAPER_BLOCK_HANDOVER',
};

// The plain on/off rule of features.py: the stored choice, then the environment, then off. A store that is
// missing or unreadable leaves only the environment. One read covers every switch here.
function switches() {
  let stored = {};
  try {
    const doc = JSON.parse(fs.readFileSync(featuresFile(), 'utf8'));
    if (doc.version === 1 && doc.overrides && typeof doc.overrides === 'object') stored = doc.overrides;
  } catch { /* environment only */ }
  const out = {};
  for (const [id, env] of Object.entries(SWITCH_ENV)) {
    const chosen = stored[id];
    out[id] = chosen === 'on' || chosen === 'off' ? chosen === 'on'
      : /^(1|true|yes|on)$/i.test(String(process.env[env] || '').trim());
  }
  return out;
}

const textOf = (content) => {
  if (typeof content === 'string') return content;
  if (!Array.isArray(content) || !content.length) return null;
  if (content.some((b) => !b || b.type !== 'text' || typeof b.text !== 'string')) return null;
  return content.map((b) => b.text).join('');
};

// Pairs the turn's tool_use and tool_result blocks by id. Lives in memory only; never stored.
function turnCollector() {
  const uses = new Map();
  const results = new Map();
  return {
    uses,
    results,
    line(line) {
      // Text before a compaction is no longer sent again, so the turn starts over there.
      if (line.includes('"compact_boundary"')) {
        let c;
        try { c = JSON.parse(line); } catch { return; }
        if (c && c.type === 'system' && c.subtype === 'compact_boundary' && !c.isSidechain) { uses.clear(); results.clear(); return; }
      }
      if (!line.includes('"tool_use"') && !line.includes('"tool_result"')) return;
      let e;
      try { e = JSON.parse(line); } catch { return; }
      const content = e && !e.isSidechain && e.message && e.message.content;
      if (!Array.isArray(content)) return;
      for (const b of content) {
        if (!b) continue;
        if (b.type === 'tool_use' && b.id) uses.set(b.id, { name: b.name, input: b.input || {} });
        else if (b.type === 'tool_result' && b.tool_use_id) {
          results.set(b.tool_use_id, { text: textOf(b.content), isError: b.is_error === true });
        }
      }
    },
  };
}
// Replaced by tests to prove the collector is not made while the switches are off.
const COLLECT = { make: turnCollector };

// Is `p` the session's folder or a parent of it?
function isHereOrAbove(p, cwd) {
  if (!cwd) return false;
  const here = path.resolve(cwd);
  const there = path.resolve(here, p);
  return here === there || here.startsWith(there.endsWith(path.sep) ? there : there + path.sep);
}

const wholeRepoArg = (p, cwd) => ['.', './', '/', '~', '~/'].includes(p) || (!/[*?$`]/.test(p) && isHereOrAbove(p, cwd));

// Words and operators of a shell command; null when a quote is left open.
function shellWords(command) {
  const out = [];
  let word = null;
  let quote = '';
  const end = () => { if (word !== null) out.push({ w: word }); word = null; };
  for (let i = 0; i < command.length; i++) {
    const c = command[i];
    if (quote) {
      if (c === quote) quote = '';
      else if (c === '\\' && quote === '"' && i + 1 < command.length) word += command[++i];
      else word += c;
    } else if (c === '"' || c === "'") {
      quote = c;
      word = word || '';
    } else if (c === '\\' && i + 1 < command.length) {
      word = (word || '') + command[++i];
    } else if (c === ' ' || c === '\t') {
      end();
    } else if (c === '\n' || c === ';' || c === '|' || (c === '&' && !/>$/.test(word || '') && command[i + 1] !== '>')) {
      end();
      const two = (c === '|' || c === '&') && command[i + 1] === c;
      out.push({ op: two ? c + c : c });
      if (two) i++;
    } else {
      word = (word || '') + c;
    }
  }
  if (quote) return null;
  end();
  return out;
}

// Splits into simple commands, each with the operator before it; redirections are dropped.
function segments(command) {
  const words = shellWords(command);
  if (!words) return null;
  const out = [{ op: '', args: [] }];
  for (let i = 0; i < words.length; i++) {
    const t = words[i];
    if (t.op !== undefined) out.push({ op: t.op, args: [] });
    else {
      if (/^\d*</.test(t.w)) out[out.length - 1].stdin = true;
      if (/^(\d*|&)(>>?|<)$/.test(t.w)) i++; // the target is the next word
      else if (!/^(\d*|&)(>>?|<)/.test(t.w)) out[out.length - 1].args.push(t.w);
    }
  }
  return out;
}

// Operands of a command: `valueLetters` and `valueFlags` take the next word.
function operands(args, valueLetters, valueFlags) {
  const found = [];
  for (let i = 0; i < args.length; i++) {
    const a = args[i];
    if (a === '--') { found.push(...args.slice(i + 1)); break; }
    if (a.startsWith('--')) { if (valueFlags.includes(a)) i++; continue; }
    if (a.startsWith('-') && a.length > 1) {
      if (/^-[A-Za-z]+$/.test(a) && valueLetters.includes(a[a.length - 1])) i++;
      continue;
    }
    found.push(a);
  }
  return found;
}

const VALUE_FLAGS = ['--regexp', '--file', '--max-depth', '--maxdepth', '--max-count', '--context', '--after-context',
  '--before-context', '--sort', '--replace', '--color', '--threads', '--encoding', '--max-columns', '--type-add'];
const hasPattern = (args) => args.some((a) => /^-[A-Za-z]*[ef]$/.test(a) || /^--(regexp|file)(=|$)/.test(a));

// The paths a search command names, or null when the command is not a repo-wide kind of search.
function searchPaths(args) {
  const [cmd, ...rest] = args;
  if (rest.some((a) => a === '--version' || a === '--help' || a === '--type-list')) return null;
  if (cmd === 'rg') {
    if (rest.some((a) => /^-[A-Za-z]*[gt]/.test(a) || /^--(glob|iglob|type)(=|$)/.test(a))) return null;
    const ops = operands(rest, 'efABCmMdEjr', VALUE_FLAGS);
    return rest.includes('--files') || hasPattern(rest) ? ops : ops.slice(1);
  }
  if (cmd === 'grep' || (cmd === 'git' && rest[0] === 'grep')) {
    const tail = cmd === 'git' ? rest.slice(1) : rest;
    if (cmd === 'grep' && !tail.some((a) => /^-[A-Za-z]*[rR]/.test(a) || /^--(dereference-)?recursive$/.test(a))) return null;
    if (tail.some((a) => a.startsWith('--include'))) return null;
    const ops = operands(tail, 'efABCmdD', VALUE_FLAGS);
    return hasPattern(tail) ? ops : ops.slice(1);
  }
  if (cmd === 'find') {
    if (rest.some((a, i) => a === '-maxdepth' && rest[i + 1] === '1')) return null;
    const paths = [];
    for (const a of rest) {
      if (/^-[HLP]$/.test(a) && !paths.length) continue;
      if (/^[-(!]/.test(a)) break;
      paths.push(a);
    }
    return paths;
  }
  if (cmd === 'ls' && rest.some((a) => /^-[A-Za-z]*R/.test(a) || a === '--recursive')) return operands(rest, '', []);
  return null;
}

// A heredoc body is data, not commands.
const withoutHeredocs = (c) => c.replace(/(?<!<)<<-?[ \t]*(['"]?)([A-Za-z_]\w*)\1([^\n]*)\n[\s\S]*?(?:\n[ \t]*\2(?=\n|$)|$)/g, '<<$2$3');

// In doubt it is not counted: a part after a pipe, anything after `cd`, unbalanced quotes.
function bashSearchesRepo(command, cwd) {
  const parts = segments(withoutHeredocs(String(command || '')));
  if (!parts) return false;
  for (const part of parts) {
    // A `cd` into the session's own folder (or a parent) searches the same tree; any other `cd` is in doubt.
    if (part.args[0] === 'cd' || part.args[0] === 'pushd') {
      if (part.args[1] && wholeRepoArg(part.args[1], cwd)) continue;
      return false;
    }
    if (part.op === '|') continue;
    const paths = searchPaths(part.args);
    if (part.stdin && part.args[0] === 'rg' && paths && !paths.length) continue; // reads its input, not the tree
    if (paths && paths.every((p) => wholeRepoArg(p, cwd))) return true;
  }
  return false;
}

function isRepoWide(use, cwd) {
  const input = use.input;
  const atRoot = input.path === undefined || input.path === null || input.path === '' || isHereOrAbove(String(input.path), cwd);
  if (use.name === 'Grep') return !input.glob && !input.type && atRoot;
  if (use.name === 'Glob') return String(input.pattern || '').startsWith('**') && atRoot;
  if (use.name === 'Bash') return bashSearchesRepo(input.command, cwd);
  return false;
}

function reconNote(turn, cwd, cfg) {
  let count = 0;
  let chars = 0;
  for (const [id, use] of turn.uses) {
    if (!isRepoWide(use, cwd)) continue;
    count++;
    const r = turn.results.get(id);
    if (r && r.text) chars += r.text.length;
  }
  if (!cfg.reconSearches || count < cfg.reconSearches) return null;
  return 'The last turn ran ' + count + ' repo-wide searches, which added ~' + k(estTokens(chars))
    + ' tokens that later turns send again. If you know the folder or file, name it in the prompt; the model then does not see matches elsewhere.';
}

const given = (v) => v !== undefined && v !== null && v !== '';

function fullReadNote(turn, cfg) {
  if (!cfg.fullReadTokens) return null;
  let count = 0;
  let total = 0;
  let largest = { tokens: 0, name: '' };
  for (const [id, use] of turn.uses) {
    const { file_path: file, offset, limit, pages } = use.input;
    if (use.name !== 'Read' || given(offset) || given(limit) || given(pages)) continue;
    const r = turn.results.get(id);
    if (!r || r.isError || r.text === null) continue;
    const tokens = estTokens(r.text.length);
    if (tokens < cfg.fullReadTokens) continue;
    count++;
    total += tokens;
    if (tokens > largest.tokens) largest = { tokens, name: path.basename(String(file || 'unknown')).replace(/[\x00-\x1f\x7f]/g, '') };
  }
  if (!count) return null;
  return 'The last turn read ' + count + (count === 1 ? ' file' : ' files') + ' whole (~' + k(total) + ' tokens, largest '
    + largest.name + ' ~' + k(largest.tokens) + '), and later turns send that text again. Asking for the part you need is smaller; '
    + 'the model then does not see the rest of the file.';
}

// Once per crossing of the threshold. Only file names and times are read; no transcript is opened.
function parallelNote(s, ev, cfg) {
  if (!cfg.parallelSessions || !cfg.parallelMinutes) return null;
  const own = [ev.session_id + '.jsonl', path.basename(String(ev.transcript_path || ''))];
  const count = recentTranscripts(cfg.parallelMinutes / 1440, Infinity).files
    .filter((x) => !own.includes(path.basename(x.f))).length;
  if (count < cfg.parallelSessions) {
    s.parallelSeen = false;
    return null;
  }
  if (s.parallelSeen) return null;
  s.parallelSeen = true;
  return count + ' other Claude Code ' + (count === 1 ? 'session wrote to its' : 'sessions wrote to their') + ' transcript in the last '
    + cfg.parallelMinutes + ' min. Each sends its own context again on every turn. Closing one you no longer need stops that; its context is then gone.';
}

// A failure of any kind gives no notice and leaves the rest of the output as it was.
const quietly = (notes, make) => {
  try { const n = make(); if (n) notes.push(n); } catch { /* no notice */ }
};

// --- plan gate (spec 011 FR-014 to FR-016), off by default --------------------------

const GATE_COMMAND = /^\/(?:[\w-]+:)?speckit[-.](?:analyze|implement)(?![\w-])/m;
const GATE_MAX_FINDINGS = 25;
const GATE_MAX_CHARS = 3000;
const GATE_TIMEOUT_MS = 4000;

function upward(from, rel) {
  let dir = path.resolve(from || '.');
  for (;;) {
    if (fs.existsSync(path.join(dir, rel))) return dir;
    const up = path.dirname(dir);
    if (up === dir) return null;
    dir = up;
  }
}

// SPECIFY_FEATURE_DIRECTORY, else .specify/feature.json of the nearest project. A worktree without that file is
// never scored from the checkout above it.
function featureDir(cwd) {
  const env = String(process.env.SPECIFY_FEATURE_DIRECTORY || '').trim();
  const root = upward(cwd, '.specify');
  if (env) return path.resolve(root || cwd || '.', env);
  if (!root) return null;
  const named = (readJson(path.join(root, '.specify', 'feature.json'), {}) || {}).feature_directory;
  return typeof named === 'string' && named ? path.resolve(root, named) : null;
}

function planMin() {
  const raw = String(process.env.CHEAPER_PLAN_MIN || '').trim();
  const n = Number(raw);
  return raw && n >= 0 && n <= 1 ? n : 0.8;
}

// The CLI is started, never required: three installed copies of this script exist.
function runScorer(dir, min) {
  const { spawnSync } = require('child_process');
  const sibling = path.join(path.dirname(process.execPath), 'cheaper');
  const bin = process.env.CHEAPER_BIN || (fs.existsSync(sibling) ? sibling : null);
  const args = ['plan-score', dir, '--min', String(min), '--json'];
  const opts = { encoding: 'utf8', timeout: GATE_TIMEOUT_MS, env: { ...process.env, CHEAPER_QUIET: '1' } };
  const r = bin ? spawnSync(process.execPath, [bin, ...args], opts) : spawnSync('cheaper', args, opts);
  if (r.error || r.signal || (r.status !== 0 && r.status !== 1)) return null;
  let j;
  try { j = JSON.parse(r.stdout); } catch { return null; }
  return j && j.schema === 'cheaper.plan_score/1' && typeof j.score === 'number' && Array.isArray(j.findings) ? j : null;
}

// Built from codes and ids only: nothing from the documents reaches the model.
function gateText(name, score, min, findings) {
  const rows = findings.filter((f) => f && /^[a-z_]{1,40}$/.test(f.code))
    .map((f) => '- ' + f.code + (/^(FR|SC|US|T)-?\d+[a-z]?$/.test(f.id) ? ' ' + f.id : ''));
  let shown = rows.slice(0, GATE_MAX_FINDINGS);
  const build = () => [
    '[Cheaper plan score] ' + name + ' scored ' + score.toFixed(2) + ' (minimum ' + min.toFixed(2) + ').',
    rows.length ? 'Findings (' + rows.length + '):' : 'No findings.',
    ...shown,
    ...(rows.length > shown.length ? ['- and ' + (rows.length - shown.length) + ' more (`cheaper plan-score` lists all)'] : []),
    ...(rows.length ? ['After the analysis, fix each finding in the spec, plan or tasks, or list it there with the reason it stays.'] : []),
    'The score shows that things are written down, not that they are right.',
  ].join('\n');
  let text = build();
  while (text.length > GATE_MAX_CHARS && shown.length) { shown = shown.slice(0, -1); text = build(); }
  return { text: text.slice(0, GATE_MAX_CHARS), count: rows.length };
}

function planGate(prompt, cwd) {
  if (!GATE_COMMAND.test(String(prompt || ''))) return null;
  const byHand = (name) => ({ note: 'Could not score the plan' + (name ? ' in ' + name : '')
    + '; run `cheaper plan-score <feature-dir>` by hand.', text: '' });
  let name = '';
  try {
    const dir = featureDir(cwd);
    if (!dir) return byHand(name);
    name = path.basename(dir).replace(/[^\w.-]/g, '');
    if (!fs.statSync(dir).isDirectory()) return byHand(name);
    const min = planMin();
    const result = runScorer(dir, min);
    if (!result) return byHand(name);
    const { text, count } = gateText(name, result.score, min, result.findings);
    return { text, note: 'Plan score ' + result.score.toFixed(2) + ' for ' + name + ' (minimum ' + min.toFixed(2) + '), '
      + count + (count === 1 ? ' finding' : ' findings') + ', given to the model.' };
  } catch {
    return byHand(name);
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
  return 'This session sat idle ' + Math.round(idleMs / 60000) + ' min, past the prompt-cache lifetime, so the next turn re-bills ~'
    + k(s.context) + ' tokens of context' + rate + '. If the task does not need what this session has read, a fresh session is cheaper, '
    + 'but the model then no longer sees the file contents and tool output of this one.';
}

// --- transcript: incremental usage totals, last context size, last reply time ---
//
// Only bytes appended since the previous call are read, so the cost per prompt is
// proportional to the new turn, not the session. Only `message.usage` numbers and
// `timestamp` are taken from each line. `onLine`, passed only while a turn notice is
// on, is given every complete new line (the collector skips sidechain lines); it is
// not called when the transcript was rewritten, so no turn is reported twice.
function scanTranscript(file, st, onLine) {
  const out = { context: st.context || 0, lastAt: st.lastAt || 0, total: st.total || 0, offset: st.offset || 0, ttl: st.ttl || 0 };
  if (!file) return out;
  let fd;
  try {
    fd = fs.openSync(file, 'r');
    const size = fs.fstatSync(fd).size;
    const rewritten = size < out.offset;
    if (rewritten) Object.assign(out, { context: 0, lastAt: 0, total: 0, offset: 0, ttl: 0 });
    const MAX = 8 * 1024 * 1024; // bound one read; a huge backlog is skipped to its tail
    let from = out.offset;
    if (size - from > MAX) from = size - MAX;
    const buf = Buffer.alloc(size - from);
    fs.readSync(fd, buf, 0, buf.length, from);
    const text = buf.toString('utf8');
    const lastNl = text.lastIndexOf('\n');
    if (lastNl === -1) return out;
    for (const line of text.slice(0, lastNl).split('\n')) {
      if (onLine && !rewritten) onLine(line);
      if (!line.includes('"usage"')) continue;
      let e;
      try { e = JSON.parse(line); } catch { continue; }
      const u = e && e.message && e.message.usage;
      if (!u || e.isSidechain) continue;
      const inp = u.input_tokens || 0;
      const cr = u.cache_read_input_tokens || 0;
      const cw = u.cache_creation_input_tokens || 0;
      out.context = inp + cr + cw;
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

// The `claudeMdExcludes` of the user, shared and local settings: literal paths, `*` and `**`.
function excludeMatcher(cwd) {
  const places = [path.join(claudeHome(), 'settings.json')];
  if (cwd) {
    for (const root of new Set([path.resolve(cwd), resolveRoot(cwd)])) {
      places.push(path.join(root, '.claude', 'settings.json'), path.join(root, '.claude', 'settings.local.json'));
    }
  }
  const patterns = places.flatMap((p) => {
    const list = (readJson(p, {}) || {}).claudeMdExcludes;
    return Array.isArray(list) ? list.filter((x) => typeof x === 'string') : [];
  });
  const tests = patterns.map((p) => new RegExp('^' + p.split(/(\*\*\/|\*\*|\*)/).map((part) => (
    part === '**/' ? '(?:.*/)?' : part === '**' ? '.*' : part === '*' ? '[^/]*' : part.replace(/[.+^${}()|[\]\\?]/g, '\\$&')
  )).join('') + '$'));
  return (file) => {
    if (!tests.length) return false;
    const names = [file];
    try { names.push(fs.realpathSync(file)); } catch { /* the path as given */ }
    return tests.some((re) => names.some((n) => re.test(n.split(path.sep).join('/'))));
  };
}

// Files Claude Code loads into every request at launch (docs: memory, 2026-12).
function alwaysLoadedMemory(cwd) {
  const files = [path.join(claudeHome(), 'CLAUDE.md')];
  const walked = new Set();
  const rulesIn = (dir) => {
    try {
      const real = fs.realpathSync(dir);
      if (walked.has(real)) return;
      walked.add(real);
      for (const f of fs.readdirSync(dir)) {
        const full = path.join(dir, f);
        try {
          if (f.endsWith('.md')) files.push(full);
          else if (fs.statSync(full).isDirectory()) rulesIn(full);
        } catch { /* a link that points nowhere */ }
      }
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
  const excluded = excludeMatcher(cwd);
  for (const f of files) {
    if (seen.has(f) || excluded(f)) continue;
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
  // With the MCP diet on or in shadow, `cheaper mcp status` reports servers from the project's own history.
  const servers = mcpDietMode() === 'off' ? enabledMcpServers(cwd) : [];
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
    + '. Each one adds its tool names and instructions to new sessions; disable the ones you do not need (/mcp, /plugin). The model then cannot call their tools.';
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
  if (ev.source === 'clear') Object.assign(st, { context: 0, total: 0, offset: 0, lastAt: 0, nudgedBand: 0, ttl: 0, parallelSeen: false });
  // On resume the notice comes before anything is typed, so the reload is not yet paid for.
  let idle = null;
  if (ev.source === 'resume' && stateFile(ev.session_id)) {
    Object.assign(st, scanTranscript(ev.transcript_path, st));
    // On a copy: whether this message is displayed on resume is not verified, so the first
    // prompt must still be able to show it.
    idle = idleNote(Object.assign({}, st), cfg, now);
  }
  const notes = ev.source === 'startup' || ev.source === undefined ? audit(ev.cwd, cfg, now) : [];
  let compact = null;
  if (ev.source === 'startup') {
    try { compact = ruleCompact(now); } catch { /* never in the way of a session */ }
  }
  // A compaction inside an agent of the session (`agent_id`) says nothing about what the session was told.
  if (!ev.agent_id) st.handoverTold = switches().block_handover;
  const script = scriptStep(ev, st);
  const wrote = writeJson(stateFile(ev.session_id), st);
  if (ev.source === 'startup') { try { startDietSync(ev.cwd, now, compact); } catch { /* never in the way of a session */ } }
  const lines = [ruleLine, mcpLine].map((fn) => { try { return fn(ev.cwd); } catch { return ''; /* no line */ } });
  // The instruction is given only when its record was written (FR-008a).
  const policy = [startPolicy(Boolean(ev.agent_id)), ...lines, script.give === 'rule' && !wrote ? '' : script.text].filter(Boolean).join('\n');
  return emit('SessionStart', policy, [unenforcedLimits(cfg), idle, compact && compact.note].concat(notes));
}

function onUserPrompt(ev, cfg, now) {
  const file = stateFile(ev.session_id);
  if (!file) return ''; // nowhere to keep state: SessionStart already injected the policy
  const st = readJson(file, null);
  const fresh = !st; // no SessionStart seen (plugin enabled mid-session): inject now
  const s = st || { prompts: 0, policyAtPrompt: 0 };
  s.prompts = (s.prompts || 0) + 1;
  s.toolCalls = 0;
  const sw = switches();
  // The first prompt seen in a session only sets the starting point (FR-005).
  const turn = s.prompts > 1 && ((sw.recon_notice && cfg.reconSearches) || (sw.full_read_notice && cfg.fullReadTokens))
    ? COLLECT.make() : null;
  const t = scanTranscript(ev.transcript_path, s, turn && turn.line);
  Object.assign(s, t);

  if (cfg.sessionTokenCap && t.total >= cfg.sessionTokenCap) {
    writeJson(file, s);
    return JSON.stringify({ decision: 'block', reason: 'Cheaper session token cap reached: ~' + k(t.total)
      + ' tokens used (cap ' + k(cfg.sessionTokenCap) + ', CHEAPER_SESSION_TOKEN_CAP). Start a fresh session, or raise the cap.' });
  }

  let context = '';
  if (fresh) {
    context = startPolicy();
    s.policyAtPrompt = s.prompts;
    s.handoverTold = sw.block_handover;
  } else if (cfg.policyRefresh && s.prompts - (s.policyAtPrompt || 0) >= cfg.policyRefresh) {
    context = cfg.policyRefresh === 1 ? policyText() : REMINDER; // 1 = the old every-prompt behaviour
    s.policyAtPrompt = s.prompts;
  }

  // A session already running when the switch is turned on gets the rule once.
  if (sw.block_handover && !s.handoverTold) {
    context = [context, BLOCK_RULE].filter(Boolean).join('\n\n');
    s.handoverTold = true;
  } else if (!sw.block_handover) {
    s.handoverTold = false;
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
  if (turn && sw.recon_notice) quietly(notes, () => reconNote(turn, ev.cwd, cfg));
  if (turn && sw.full_read_notice) quietly(notes, () => fullReadNote(turn, cfg));
  if (sw.parallel_sessions_notice) quietly(notes, () => parallelNote(s, ev, cfg));
  const gate = sw.plan_gate ? planGate(ev.prompt, ev.cwd) : null;
  if (gate) {
    notes.push(gate.note);
    context = [context, gate.text].filter(Boolean).join('\n\n'); // after the policy or reminder, when one is due
  }
  const script = scriptStep(ev, s);
  const wrote = writeJson(file, s);
  // The instruction needs its record; the withdrawal is given even without one (FR-008a).
  if (script.give !== 'rule' || wrote) context = [context, script.text].filter(Boolean).join('\n\n');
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

module.exports = { COMPACT, COMPACT_FLOOR, gateText, COLLECT, SYNC, ruleDietMode, mcpDietMode, resolveRoot, ruleLine, mcpLine, switches, bashSearchesRepo, THREAD_RULE, BLOCK_RULE, advisorOn,REMINDER, handle, truncateText, scanTranscript, alwaysLoadedMemory, estTokens, COMPACT_GUIDE, CFG };

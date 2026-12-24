'use strict';
// `cheaper compaction` — one auto-compaction threshold, written into each harness's own
// setting (token-savings catalog item #91). Compacting earlier keeps each turn's resent
// context smaller; compacting too early loses context the agent then has to re-read. So
// Cheaper never picks the number for you: with no `--at` this command only REPORTS each
// harness's setting and its current value.
//
// Only settings confirmed verbatim in the tool's own docs on 2026-12-16 are written, and
// only into files that parse as strict JSON (a file with comments is reported and left
// alone — a hand edit to it is safer than a guess). Every write records the previous value
// in ~/.cheaper/compaction-state.json, and `--remove` puts it back, but only when the value
// is still the one Cheaper wrote. A value the user has since changed is theirs.
//
// Settings documented but not writable here, and why, are listed as REPORT_ONLY.

const fs = require('fs');
const os = require('os');
const path = require('path');
const { c } = require('./util');

const home = () => os.homedir();
const claudeDir = () => process.env.CLAUDE_CONFIG_DIR || path.join(home(), '.claude');
const stateFile = () => path.join(home(), '.cheaper', 'compaction-state.json');

// pct = the share of the context window used when compaction should start (1–99).
const KNOBS = [
  {
    key: 'claude-code', label: 'Claude Code',
    file: () => path.join(claudeDir(), 'settings.json'), probe: () => claudeDir(),
    path: ['env', 'CLAUDE_AUTOCOMPACT_PCT_OVERRIDE'],
    value: (pct) => String(pct),
    doc: 'code.claude.com/docs/en/env-vars: percentage (1-100) of the auto-compact window',
  },
  {
    key: 'gemini', label: 'Gemini CLI',
    file: () => path.join(home(), '.gemini', 'settings.json'), probe: () => path.join(home(), '.gemini'),
    path: ['model', 'compressionThreshold'],
    value: (pct) => pct / 100,
    doc: 'geminicli.com/docs/cli/settings: fraction of context usage that triggers compression',
  },
  {
    key: 'opencode', label: 'OpenCode CLI',
    file: () => path.join(home(), '.config', 'opencode', 'opencode.json'), probe: () => path.join(home(), '.config', 'opencode'),
    path: ['compaction', 'buffer'],
    // OpenCode's knob is the share kept FREE, so it is the complement of the trigger point.
    value: (pct) => `${100 - pct}%`,
    doc: 'opencode.ai/docs/config: share of the context window kept free before auto compaction',
  },
];

// A limit a person sets says what gets lost (spec 007 FR-023).
const LOST = 'Compacting earlier means the model sooner stops seeing file contents and tool output from earlier in the chat.';

const REPORT_ONLY = [
  { key: 'pi', label: 'PI.dev', setting: 'settings.json compaction.reserveTokens', why: 'counts free TOKENS, so a percentage needs the model\'s window size' },
  { key: 'codex', label: 'Codex CLI', setting: 'config.toml model_auto_compact_token_limit', why: 'token count, and the docs page was only partly read; TOML is not edited here' },
  { key: 'qwen-code', label: 'Qwen Code', setting: 'settings.json context.autoCompactThreshold', why: 'docs only partly read on 2026-12-16' },
  { key: 'copilot', label: 'GitHub Copilot CLI', setting: null, why: 'no threshold documented (manual /compact only)' },
  { key: 'cline', label: 'Cline', setting: null, why: 'auto-compact has no documented threshold' },
  { key: 'goose', label: 'Goose', setting: null, why: 'docs unreachable on 2026-12-16' },
  { key: 'grok', label: 'Grok CLI', setting: null, why: 'not checked' },
];

function readJsonStrict(file) {
  let raw;
  try { raw = fs.readFileSync(file, 'utf8'); } catch (e) {
    if (e.code === 'ENOENT') return { ok: true, data: {}, absent: true };
    return { ok: false, why: 'unreadable: ' + e.code };
  }
  if (!raw.trim()) return { ok: true, data: {}, absent: false };
  try {
    const data = JSON.parse(raw);
    if (!data || typeof data !== 'object' || Array.isArray(data)) return { ok: false, why: 'top level is not an object' };
    return { ok: true, data, absent: false };
  } catch { return { ok: false, why: 'not plain JSON (comments or a syntax error); edit it by hand' }; }
}

function getAt(obj, keys) {
  let cur = obj;
  for (const k of keys) { if (!cur || typeof cur !== 'object' || !(k in cur)) return { has: false }; cur = cur[k]; }
  return { has: true, value: cur };
}
function setAt(obj, keys, v) {
  let cur = obj;
  for (const k of keys.slice(0, -1)) {
    if (!cur[k] || typeof cur[k] !== 'object' || Array.isArray(cur[k])) cur[k] = {};
    cur = cur[k];
  }
  cur[keys[keys.length - 1]] = v;
}
function deleteAt(obj, keys) {
  const parents = [obj];
  for (const k of keys.slice(0, -1)) { const n = parents[parents.length - 1][k]; if (!n || typeof n !== 'object') return; parents.push(n); }
  delete parents[parents.length - 1][keys[keys.length - 1]];
  // Drop parents Cheaper's key was the only reason for.
  for (let i = keys.length - 2; i >= 0; i--) {
    const node = parents[i + 1];
    if (node && typeof node === 'object' && !Object.keys(node).length) delete parents[i][keys[i]];
    else break;
  }
}

function writeJsonAtomic(file, data) {
  fs.mkdirSync(path.dirname(file), { recursive: true });
  let mode;
  try { mode = fs.statSync(file).mode & 0o777; } catch { mode = undefined; }
  const tmp = `${file}.cheaper-${process.pid}.tmp`;
  fs.writeFileSync(tmp, JSON.stringify(data, null, 2) + '\n', mode ? { mode } : undefined);
  fs.renameSync(tmp, file);
}

function loadState() { const r = readJsonStrict(stateFile()); return r.ok ? r.data : {}; }
function saveState(s) { writeJsonAtomic(stateFile(), s); }

// Pure plan: what each harness has now, and what --at would change. Never writes.
function plan({ pct = null, only = null, all = false } = {}) {
  const rows = [];
  for (const k of KNOBS) {
    if (only && k.key !== only) continue;
    const file = k.file();
    const detected = fs.existsSync(k.probe());
    const r = readJsonStrict(file);
    const cur = r.ok ? getAt(r.data, k.path) : { has: false };
    const want = pct == null ? undefined : k.value(pct);
    let action = 'report';
    if (!r.ok) action = 'skip-unparseable';
    else if (pct != null && !detected && !only && !all) action = 'skip-not-detected';
    else if (pct != null) action = cur.has && cur.value === want ? 'unchanged' : 'set';
    rows.push({ key: k.key, label: k.label, file, setting: k.path.join('.'), detected,
      current: cur.has ? cur.value : null, want, action, why: r.ok ? null : r.why });
  }
  return rows;
}

function apply(pct, opts = {}) {
  const rows = plan({ pct, only: opts.only, all: opts.all });
  if (opts.dryRun) return rows;
  const state = loadState();
  for (const row of rows) {
    if (row.action !== 'set') continue;
    const k = KNOBS.find((x) => x.key === row.key);
    const r = readJsonStrict(row.file);
    if (!r.ok) { row.action = 'skip-unparseable'; row.why = r.why; continue; }
    const before = getAt(r.data, k.path);
    // Keep the ORIGINAL pre-Cheaper value across repeated --at runs.
    const prior = state[k.key] && state[k.key].file === row.file ? state[k.key] : { file: row.file, hadPrev: before.has, prev: before.has ? before.value : null };
    setAt(r.data, k.path, row.want);
    writeJsonAtomic(row.file, r.data);
    state[k.key] = { ...prior, set: row.want, at: new Date().toISOString() };
    row.action = 'wrote';
  }
  saveState(state);
  return rows;
}

function remove(opts = {}) {
  const state = loadState();
  const out = [];
  for (const k of KNOBS) {
    if (opts.only && k.key !== opts.only) continue;
    const s = state[k.key];
    if (!s) { out.push({ key: k.key, label: k.label, action: 'nothing-recorded' }); continue; }
    const r = readJsonStrict(s.file);
    if (!r.ok) { out.push({ key: k.key, label: k.label, action: 'skip-unparseable', why: r.why }); continue; }
    const cur = getAt(r.data, k.path);
    if (!cur.has || cur.value !== s.set) {
      out.push({ key: k.key, label: k.label, action: 'left-user-value', current: cur.has ? cur.value : null });
      delete state[k.key];
      continue;
    }
    if (opts.dryRun) { out.push({ key: k.key, label: k.label, action: 'would-restore' }); continue; }
    if (s.hadPrev) setAt(r.data, k.path, s.prev); else deleteAt(r.data, k.path);
    writeJsonAtomic(s.file, r.data);
    delete state[k.key];
    out.push({ key: k.key, label: k.label, action: s.hadPrev ? 'restored' : 'removed' });
  }
  if (!opts.dryRun) saveState(state);
  return out;
}

function parsePct(v) {
  const n = Number(v);
  if (!Number.isInteger(n) || n < 1 || n > 99) throw new Error('--at takes a whole percentage from 1 to 99');
  return n;
}

function run(argv = []) {
  const flag = (n) => { const i = argv.indexOf(n); return i === -1 ? null : (argv[i + 1] == null ? '' : argv[i + 1]); };
  const only = flag('--harness') ? flag('--harness').toLowerCase() : null;
  const json = argv.includes('--json');
  const dryRun = argv.includes('--dry-run');
  const all = argv.includes('--all');
  if (only && !KNOBS.some((k) => k.key === only)) {
    const ro = REPORT_ONLY.find((x) => x.key === only);
    console.error(c.red(`  compaction: "${only}" is not writable here`) + (ro ? c.dim(` — ${ro.why}`) : c.dim(` — known: ${KNOBS.map((k) => k.key).join(', ')}`)));
    process.exitCode = 1;
    return [];
  }
  let rows;
  let mode;
  try {
    if (argv.includes('--remove')) { mode = 'remove'; rows = remove({ only, dryRun }); }
    else if (flag('--at') != null) { mode = dryRun ? 'dry-run' : 'apply'; rows = apply(parsePct(flag('--at')), { only, all, dryRun }); }
    else { mode = 'report'; rows = plan({ only }); }
  } catch (e) {
    console.error(c.red('  compaction: ' + e.message));
    process.exitCode = 1;
    return [];
  }
  const lost = mode === 'apply' || mode === 'dry-run' ? LOST : null;
  if (json) { console.log(JSON.stringify({ mode, rows, reportOnly: REPORT_ONLY, lost }, null, 2)); return rows; }
  console.log(c.amber('\n  Auto-compaction threshold per harness') + c.dim(`  (${mode})\n`));
  for (const r of rows) {
    const cur = r.current == null ? 'not set (tool default)' : JSON.stringify(r.current);
    const tail = r.action === 'report' ? `${r.setting} = ${cur}`
      : r.action === 'wrote' || r.action === 'set' ? `${r.setting}: ${cur} -> ${JSON.stringify(r.want)}`
      : r.action === 'unchanged' ? `${r.setting} already ${JSON.stringify(r.want)}`
      : r.action === 'skip-not-detected' ? 'not detected, skipped (use --harness or --all)'
      : r.why ? `${r.action}: ${r.why}` : r.action;
    console.log('  ' + (r.action === 'wrote' || r.action === 'restored' || r.action === 'removed' ? c.green('✓') : c.dim('•'))
      + ' ' + String(r.label).padEnd(20) + c.dim(tail));
  }
  if (mode === 'report') {
    console.log(c.dim('\n  Not writable here:'));
    for (const r of REPORT_ONLY) console.log('  ' + c.dim('–') + ' ' + r.label.padEnd(20) + c.dim(r.why));
    console.log(c.dim('\n  Set one threshold for all of them with `cheaper compaction --at <pct>`; `--remove` undoes it.\n'));
  } else console.log(lost ? '\n  ' + lost + '\n' : '');
  return rows;
}

module.exports = { run, plan, apply, remove, KNOBS, REPORT_ONLY, LOST, parsePct };

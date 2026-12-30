#!/usr/bin/env node
'use strict';
// Spec 016: script runs on the cheapest model. The one copy of the instruction text and of the reader of the
// `script_runner` switch: the plugin's thrift.js requires this file, and a plain `cheaper install` copies it to
// ~/.cheaper/script_rule.js and wires it as a hook of its own. It must stay a single file with no sibling require.
//
// Contract: never throws, always exits 0, no network. Standalone it writes only ~/.cheaper/script-rule.json
// (a digest of the session id and on or off, newest 50, mode 0600). See docs/plugin/2026-12-29-script-runner.md.

const crypto = require('crypto');
const fs = require('fs');
const os = require('os');
const path = require('path');

const AGENT_NAME = 'cheaper-script-runner';
const PLUGIN_ID = 'adaptive-model-router@cheaper-local'; // as P.PLUGIN_ID in cli/src/paths.js; a test ties them
const KEEP = 50;
const TRUE = /^(1|true|yes|on)$/i;

/** The instruction. The agent's name, as this install lists it, is the only variable part. */
const rule = (agentName) => '[Cheaper script runner] When a test, build, gate or other script has to be run, or its '
  + 'output or log read, start the `' + agentName + '` agent: it runs on the cheapest tier. Give it the exact '
  + 'commands, the folder and any rule the run must follow (it does not see your instruction files), and do not also '
  + 'run or read them yourself. Keep it here when the output is under about 8 KB, the command does not end by itself, '
  + 'you are already on the cheapest tier, you cannot start an agent, or your instructions name another agent for '
  + 'this. On a failure, find and fix the cause here: the runner only reports. Never use it for what already runs '
  + 'without a model, such as hooks or scheduled jobs.';

// The kill switch or a profile can be the cause, so it does not say "by the user".
const OFF_LINE = '[Cheaper script runner] Now off. Run scripts and read their output in this session again.';

const isPlain = (v) => v !== null && typeof v === 'object' && !Array.isArray(v);

/**
 * The switch, read as features.py shows it: kill switch, stored choice, variable (a blank one is no choice),
 * Quality profile (holds it off, only with a plain `members` object), on. A damaged file is off unless the variable
 * says otherwise.
 */
function isOn(env = process.env) {
  if (TRUE.test(String(env.CHEAPER_LAYERS_DISABLE || '').trim())) return false;
  const value = String(env.CHEAPER_SCRIPT_RUNNER || '').trim();
  const fromEnv = value ? TRUE.test(value) : null;
  try {
    const file = env.CHEAPER_FEATURES_FILE || path.join(os.homedir(), '.cheaper', 'features.json');
    // Strict, as features.py: Node's own 'utf8' read puts a stand-in character for a damaged byte and goes on.
    const doc = JSON.parse(new TextDecoder('utf-8', { fatal: true, ignoreBOM: true }).decode(fs.readFileSync(file)));
    if (!isPlain(doc) || doc.version !== 1 || !isPlain(doc.overrides)) return fromEnv ?? false;
    const chosen = doc.overrides.script_runner;
    if (chosen === 'on' || chosen === 'off') return chosen === 'on';
    if (chosen !== undefined) return fromEnv ?? false;
    const quality = isPlain(doc.profile) && doc.profile.id === 'quality' && isPlain(doc.profile.members);
    return fromEnv ?? !quality;
  } catch (e) {
    return fromEnv ?? (e.code === 'ENOENT');
  }
}

/**
 * What a session event gets. `told`: true when the session holds the instruction and no withdrawal since, else false
 * or undefined. Returns {give: 'rule' | 'off' | '', told}. A withdrawal has one place only: the next prompt. So has the
 * instruction after a withdrawal when the session is resumed: at a resume Claude Code drops a start text that the
 * conversation already holds (seen in 2.1.346), so it would not arrive and the session would count as told.
 *
 * Claude Code runs the start hook again after a compaction, also inside an agent of the session (`agent_id`). The line
 * is for the session: an agent has no prompt at which it could be withdrawn, and its event must not mark the session as
 * told.
 */
function step(event, told, on) {
  if (event.agent_id) return { give: '', told };
  if (event.hook_event_name === 'SessionStart') {
    if (on && told === false && event.source === 'resume') return { give: '', told };
    if (on) return { give: 'rule', told: true };
    const emptyContext = !event.source || event.source === 'startup' || event.source === 'clear';
    return { give: '', told: emptyContext ? false : told };
  }
  if (event.hook_event_name === 'UserPromptSubmit') {
    if (on) return { give: told ? '' : 'rule', told: true };
    return told ? { give: 'off', told: false } : { give: '', told };
  }
  return { give: '', told };
}

// --- standalone hook (plain install) ------------------------------------------------

const claudeDir = (env) => env.CLAUDE_CONFIG_DIR || path.join(os.homedir(), '.claude');
const stateFile = () => path.join(os.homedir(), '.cheaper', 'script-rule.json');

function readState() {
  try {
    const doc = JSON.parse(fs.readFileSync(stateFile(), 'utf8'));
    return isPlain(doc) ? doc : {};
  } catch {
    return {}; // none, or damaged: counts as empty
  }
}

function writeState(key, told) {
  const file = stateFile();
  const temp = file + '.' + process.pid + '.tmp';
  try {
    const doc = readState();
    delete doc[key]; // every write moves the session to the newest place
    doc[key] = told ? 'on' : 'off';
    const kept = Object.entries(doc).slice(-KEEP);
    fs.mkdirSync(path.dirname(file), { recursive: true });
    fs.writeFileSync(temp, JSON.stringify(Object.fromEntries(kept)), { mode: 0o600 });
    fs.chmodSync(temp, 0o600);
    fs.renameSync(temp, file);
    return true;
  } catch {
    try { fs.rmSync(temp, { force: true }); } catch { /* nothing to remove */ }
    return false;
  }
}

// The plugin's own hook acts while it is enabled. Checked at run time: a plain install after the plugin puts the
// standalone copy back, and a plugin the user disabled must not silence it. Project settings are not read.
function pluginEnabled(env) {
  try {
    const doc = JSON.parse(fs.readFileSync(path.join(claudeDir(env), 'settings.json'), 'utf8'));
    return doc.enabledPlugins[PLUGIN_ID] === true;
  } catch {
    return false;
  }
}

/** The text for one event of a plain install, or ''. */
function standalone(event, env = process.env) {
  const sid = event.session_id;
  if (typeof sid !== 'string' || !sid || pluginEnabled(env)) return '';
  const key = crypto.createHash('sha256').update(sid).digest('hex');
  const stored = readState()[key];
  const told = stored === undefined ? undefined : stored === 'on';
  const next = step(event, told, isOn(env));
  if (next.give === 'rule' && !fs.existsSync(path.join(claudeDir(env), 'agents', AGENT_NAME + '.md'))) return '';
  // Nothing to record when an unrecorded session stays untold.
  const changed = next.give !== '' || (next.told !== told && !(told === undefined && !next.told));
  const wrote = changed ? writeState(key, next.told) : false;
  if (next.give === 'rule') return wrote ? rule(AGENT_NAME) : '';
  return next.give === 'off' ? OFF_LINE : '';
}

function main() {
  process.exitCode = 0;
  process.on('uncaughtException', () => process.exit(0));
  process.stdout.on('error', () => process.exit(0));
  try {
    const event = JSON.parse(fs.readFileSync(0, 'utf8'));
    if (!isPlain(event)) return;
    const name = event.hook_event_name || process.argv[2];
    const text = standalone({ ...event, hook_event_name: name });
    if (text) {
      process.stdout.write(JSON.stringify({ hookSpecificOutput: { hookEventName: name, additionalContext: text } }) + '\n');
    }
  } catch {
    // A hook never breaks a session: nothing is printed.
  }
}

if (require.main === module) main();

module.exports = { rule, OFF_LINE, isOn, step, standalone, AGENT_NAME, PLUGIN_ID, KEEP };

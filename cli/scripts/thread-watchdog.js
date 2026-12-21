#!/usr/bin/env node
'use strict';
/**
 * Cheaper thread watchdog: decides which Claude desktop threads working on cheaper-app,
 * cheaper-desktop and cheaper-web have STOPPED with work left, and builds the scheduled-task
 * prompt that resumes them.
 *
 * Why this exists. Owner, 2026-12-21: threads that stop for any reason (a usage limit, an API
 * error, going idle) should be picked up again, because there is always more to make cheaper.
 * Only a Claude session can message another session, so the watcher is a Claude desktop
 * scheduled task (one per repo). This file holds everything that can be decided without a
 * model, so it is tested: which sessions belong to a repo, which are working, which are waiting
 * on the owner, which hit a limit and until when, which were resumed too recently or too often,
 * and which the owner has told us never to touch. The scheduled task only fetches the session
 * list, runs this script, and sends the messages it names.
 *
 * Safety stance (every one of these is a test in cli/test/thread_watchdog.test.js):
 *   - "idle" is NOT "stopped". A thread idle under the idle threshold is left alone.
 *   - A thread waiting on the owner (needs_input state, or its last turn ends in a question or a
 *     "decision needed") is HELD, never resumed: resuming would answer for the owner.
 *   - A thread the registry marks policy "never" is skipped with the recorded reason (for
 *     example a thread the owner stopped on purpose).
 *   - A thread that hit a usage limit is held until the limit resets.
 *   - Resumes are capped per day and spaced apart; a thread whose PR merged gets one a day.
 *   - mode "report" (the default) sends nothing: the script still says what it WOULD resume.
 *   - A session whose process is gone is NOT skipped. The app restarts a dead session when a message
 *     arrives ("sendMessage on uninitialized session ... restarting via startSession" in its log, 31 times
 *     on 2026-12-20), and a failed or evicted thread is exactly the one that needs it. Until 2026-12-21 this
 *     file skipped every `live: false` session as NOT_LIVE, which left all 101 failed threads unresumed.
 *   - Resumes are paced, never a herd: at most maxResumesPerRun per run, at most what fits under the memory
 *     ceiling (asked of .claude/hooks/session_budget.py on every resume-mode run, `--no-budget` opts out; ownerHeadroomSlots stay free for the owner's own starts), failed threads first, then the
 *     longest idle. The rest become action `defer` and are picked up by a later run. Transcript reads are
 *     capped the same way (maxInspectPerRun). See docs/session-budget/.
 *
 * Usage: node cli/scripts/thread-watchdog.js <command> [options]
 *   classify --repo <cheaper-app|cheaper-desktop|cheaper-web|all> [--sessions <file>]
 *            [--tails <dir>] [--now <iso>] [--log]  decide; sessions are TSV or JSON on stdin or in a file;
 *                                                 --log appends one line per resume/hold to the log
 *   record   --session <id> [--now <iso>]        note that a resume was sent (cap and spacing)
 *   prompt   --repo <repo>                       print the scheduled-task prompt
 *   install  --repo <repo|all> [--home <dir>]    write the task SKILL.md files
 *   check    --repo <repo|all> [--home <dir>]    exit 1 when an installed SKILL.md is stale
 *   status                                       registry, mode, installed tasks, state counts
 */
const fs = require('fs');
const os = require('os');
const path = require('path');
const { spawnSync } = require('child_process');

const REGISTRY_PATH = path.join(__dirname, '..', '..', 'docs', 'alignment', 'watchdog.json');
const BUDGET_SCRIPT = path.join(__dirname, '..', '..', '.claude', 'hooks', 'session_budget.py');
/** Built-in defaults; `defaults` in docs/alignment/watchdog.json overrides any of them. */
const DEFAULTS = {
  idleMinutes: 30, maxResumesPerDay: 3, mergedMaxResumesPerDay: 1, minGapMinutes: 60, archiveWatcherAfterMinutes: 10,
  maxResumesPerRun: 10, // a restart is a CLI plus its helper servers, about 0.5 GB and a minute of start-up each
  maxInspectPerRun: 24, // transcripts read per run; the rest rotate in on later runs
  maxResumesUnmeasured: 2, // the cap when the memory budget cannot be read
  ownerHeadroomSlots: 4, // sessions' worth of room (about 2 GB) always left for the owner's own starts
};
const REPOS = ['cheaper-app', 'cheaper-desktop', 'cheaper-web'];
const DAY_MS = 24 * 60 * 60 * 1000;
const MIN_MS = 60 * 1000;
const LIMIT_WINDOW_MS = 5 * 60 * MIN_MS; // the 5-hour usage window

const MONTHS = ['jan', 'feb', 'mar', 'apr', 'may', 'jun', 'jul', 'aug', 'sep', 'oct', 'nov', 'dec'];

// ----------------------------------------------------------------------------------------
// Pure helpers
// ----------------------------------------------------------------------------------------

/** 'cheaper-app' | 'cheaper-desktop' | 'cheaper-web' | null, from a session's folder. */
function repoOf(cwd) {
  const m = /\/(cheaper-app|cheaper-desktop|cheaper-web)(\/|$)/.exec(String(cwd || ''));
  return m ? m[1] : null;
}

/** The watcher's own runs are sessions too; never watch them. */
function isWatcher(title) {
  return /thread watchdog/i.test(String(title || ''));
}

/**
 * What the last turn's text says about WHY the thread stopped. Biased to HOLD: a thread that
 * looks like it is asking the owner something is never resumed.
 */
function signalsFromTail(tail, now = new Date()) {
  const text = String(tail || '').trim();
  const out = { limit: false, resetsAt: null, awaitingOwner: false, settled: false };
  if (!text) return out;
  if (/(usage limit|rate limit|5-hour limit|five-hour limit|limit reached|out of (tokens|credits)|billing)/i.test(text)) {
    out.limit = true;
    out.resetsAt = parseReset(text, now);
  }
  const lastLine = text.split('\n').map((l) => l.trim()).filter(Boolean).pop() || '';
  if (/\?\s*$/.test(lastLine)) out.awaitingOwner = true;
  if (/(decision needed|needs your (ok|decision|approval)|waiting (on|for) (you|the owner)|owner decision)/i.test(text.slice(-800))) {
    out.awaitingOwner = true;
  }
  // A thread that says it has nothing to do is not broken, only quiet. It is still woken (there is always
  // more to make cheaper) but at the merged-PR rate, not the idle rate.
  if (/(no action (is )?(needed|required)|nothing (left|more|further) to do|scope is (complete|finished)|all work is (done|complete))/i.test(text.slice(-800))) {
    out.settled = true;
  }
  return out;
}

/** An ISO time, or "resets Dec 22 at 10am" / "resets at 3:30pm", as a Date; null if unreadable. */
function parseReset(text, now = new Date()) {
  const iso = /resets?(?:\s+at)?\s+(\d{4}-\d{2}-\d{2}T[\d:.]+Z?)/i.exec(text);
  if (iso && !Number.isNaN(Date.parse(iso[1]))) return new Date(iso[1]);
  const md = /resets?\s+(?:on\s+)?([A-Za-z]{3})[a-z]*\.?\s+(\d{1,2})(?:\s+at\s+|\s*,?\s*)(\d{1,2})(?::(\d{2}))?\s*(am|pm)/i.exec(text);
  if (md) {
    const mon = MONTHS.indexOf(md[1].toLowerCase());
    if (mon >= 0) {
      let h = Number(md[3]) % 12;
      if (md[5].toLowerCase() === 'pm') h += 12;
      return new Date(now.getFullYear(), mon, Number(md[2]), h, Number(md[4] || 0), 0, 0);
    }
  }
  const t = /resets?\s+(?:at\s+)?(\d{1,2})(?::(\d{2}))?\s*(am|pm)/i.exec(text);
  if (t) {
    let h = Number(t[1]) % 12;
    if (t[3].toLowerCase() === 'pm') h += 12;
    const d = new Date(now);
    d.setHours(h, Number(t[2] || 0), 0, 0);
    if (d <= now) d.setDate(d.getDate() + 1);
    return d;
  }
  return null;
}

/** TSV (sessionId, state, isRunning, live, archived, lastActivityAt, prState, cwd, title) or JSON. */
function parseSessions(raw) {
  const text = String(raw || '').trim();
  if (!text) return [];
  if (text.startsWith('[')) return JSON.parse(text);
  return text.split('\n').filter((l) => l.trim() && !l.startsWith('#')).map((line) => {
    const c = line.split('\t');
    if (c.length < 9) throw new Error(`session line needs 9 tab-separated columns, got ${c.length}: ${line.slice(0, 60)}`);
    return {
      sessionId: c[0], state: c[1], isRunning: c[2] === 'true', live: c[3] === 'true',
      isArchived: c[4] === 'true', lastActivityAt: c[5], prState: c[6] === '-' ? undefined : c[6],
      cwd: c[7], title: c.slice(8).join('\t'),
    };
  });
}

/**
 * Which transcripts to read first: the ones read longest ago (never read first), then by priority. A thread that is
 * held (limit, owner question, cap) never changes, so without this rotation the same dozen would hold every read
 * slot on every run and the threads below them would never be looked at.
 */
function byRotation(a, b) {
  const ta = a.inspectedAt || 0;
  const tb = b.inspectedAt || 0;
  if (ta !== tb) return ta - tb;
  return byPriority(a, b);
}

/** Who goes first when there is not room for everyone: threads that FAILED (they lost work), then the longest idle, then id. */
function byPriority(a, b) {
  if (Boolean(a.failed) !== Boolean(b.failed)) return a.failed ? -1 : 1;
  const ia = Number.isFinite(a.idleMin) ? a.idleMin : 0;
  const ib = Number.isFinite(b.idleMin) ? b.idleMin : 0;
  if (ia !== ib) return ib - ia;
  return a.sessionId < b.sessionId ? -1 : a.sessionId > b.sessionId ? 1 : 0;
}

/**
 * Turn "everyone who wants a resume" into "everyone who fits". Rows past the limit become action `defer`
 * (code BUDGET when the memory ceiling is what holds them back, RUN_CAP when the per-run cap is), and a
 * later run picks them up. With no room at all nothing is even inspected: reading a transcript is wasted
 * when its thread cannot be restarted. `capacity` is `session_budget.py check --json`; null or ok:false
 * (unmeasured) leaves only the per-run caps, the same fail-open stance as the start gate.
 */
function pace(rows, { capacity = null, maxResumes = 6, maxInspect = 12, maxUnmeasured = 2, headroom = 0 } = {}) {
  const asked = capacity !== null && capacity !== undefined; // null: nobody asked (report mode, or --no-budget)
  const measured = asked && capacity.ok !== false && Number.isFinite(capacity.slots);
  const slots = measured ? Math.max(0, capacity.slots - headroom) : Infinity;
  const room = measured
    ? `the Claude app uses ${capacity.footprint_gb} of ${capacity.ceiling_gb} GB (${capacity.reserved_gb} GB reserved for starts in flight), room for ${capacity.slots} more session(s)${headroom ? `, ${headroom} of them kept free for the owner's own starts` : ''}${capacity.swapping ? '; the Mac is swapping' : ''}`
    : '';
  const trim = (action, limit, code, why, cmp = byPriority) => {
    const picked = rows.map((r, i) => [r, i]).filter(([r]) => r.action === action).sort(([a], [b]) => cmp(a, b));
    for (const [r, i] of picked.slice(limit)) rows[i] = { ...r, action: 'defer', code, reason: why, deferredFrom: action };
  };
  const cap = measured || !asked ? maxResumes : Math.min(maxResumes, maxUnmeasured);
  const byRoom = slots < cap;
  trim('resume', Math.min(cap, slots), byRoom ? 'BUDGET' : 'RUN_CAP',
    byRoom ? `memory ceiling: ${room}; a later run picks it up`
      : `${cap} resumes already this run${asked && !measured ? ' (the memory budget could not be measured, so the cap is lower)' : ''}; a later run picks it up`);
  trim('inspect', slots === 0 ? 0 : maxInspect, slots === 0 ? 'BUDGET' : 'INSPECT_CAP',
    slots === 0 ? `memory ceiling: ${room}; not read until there is room to restart it` : `${maxInspect} transcripts already read this run; a later run picks it up`,
    byRotation);
  return rows;
}

function recentResumes(state, id, nowMs, windowMs) {
  const list = (state && state[id] && state[id].resumes) || [];
  return list.map((t) => Date.parse(t)).filter((t) => Number.isFinite(t) && nowMs - t < windowMs);
}

// ----------------------------------------------------------------------------------------
// The decision
// ----------------------------------------------------------------------------------------

/**
 * @param {object} input { sessions, registry, state, tails: {id: text}, repo, now, capacity }
 * @returns {Array<{sessionId,title,repo,action,code,reason}>} action is one of
 *   resume | inspect | hold | defer | leave | skip | archive. `inspect` means: fetch this thread's last
 *   turn and run again with its tail. `defer` means: wanted, but the memory ceiling or the per-run cap holds
 *   it back this run. Resume and inspect rows also carry `failed`, `idleMin` and `restart` (no process).
 */
function classify({ sessions, registry, state = {}, tails = {}, repo = 'all', now = new Date(), capacity = null }) {
  const d = Object.assign({}, DEFAULTS, (registry && registry.defaults) || {});
  const reg = (registry && registry.sessions) || {};
  const nowMs = now.getTime();
  const out = [];
  for (const s of sessions) {
    const sRepo = repoOf(s.cwd);
    if (!sRepo) continue; // not one of the three repos
    if (repo !== 'all' && sRepo !== repo) continue;
    const base = { sessionId: s.sessionId, title: s.title, repo: sRepo };
    const decide = (action, code, reason, extra) => out.push({ ...base, action, code, reason, ...(extra || {}) });
    const entry = reg[s.sessionId] || {};

    if (isWatcher(s.title)) {
      // The watchers' own runs pile up as sessions (3 every 30 minutes). A FINISHED one is
      // archived by the next run so they never accumulate; one that is running, or only just
      // finished, is left alone. Only a session titled as a watchdog run can ever reach this.
      const wl = Date.parse(s.lastActivityAt);
      const wIdle = Number.isFinite(wl) ? Math.floor((nowMs - wl) / MIN_MS) : null;
      // Archiving is stricter than skipping: the title must be EXACTLY a scheduled run's title, so a
      // human thread that merely mentions a watchdog in its name can never be archived by this.
      const runTitle = /^Cheaper (app|desktop|web) thread watchdog$/i.test(String(s.title || '').trim());
      if (runTitle && !s.isRunning && s.state !== 'working' && s.state !== 'needs_input'
          && wIdle !== null && wIdle >= d.archiveWatcherAfterMinutes) {
        decide('archive', 'WATCHER_DONE', `a finished watchdog run, idle ${wIdle} min`);
      } else {
        decide('skip', 'WATCHER', 'a watchdog run, never watched');
      }
      continue;
    }
    if (s.isArchived) { decide('skip', 'ARCHIVED', 'archived'); continue; }
    // No `live === false` skip: the app restarts a session whose process is gone when a message arrives (see the
    // header). A thread with no process is the common case after a failure or an eviction, not a reason to leave it.
    if (entry.policy === 'never') { decide('skip', 'POLICY_NEVER', entry.reason || 'registry says never resume'); continue; }
    if (entry.policy === 'done') { decide('skip', 'POLICY_DONE', entry.reason || 'registry says finished'); continue; }
    if (s.isRunning || s.state === 'working') { decide('leave', 'WORKING', 'mid-turn'); continue; }
    if (s.state === 'needs_input') { decide('hold', 'NEEDS_INPUT', 'waiting on the owner (an approval or a question); not answered for them'); continue; }

    const last = Date.parse(s.lastActivityAt);
    const idleMin = Number.isFinite(last) ? Math.floor((nowMs - last) / MIN_MS) : null;
    const failed = s.state === 'failed';
    const extra = { failed, idleMin, restart: s.live === false, inspectedAt: Date.parse((state[s.sessionId] || {}).inspectedAt) || 0 };
    if (!failed && (idleMin === null || idleMin < d.idleMinutes)) {
      decide('leave', 'RECENT', idleMin === null ? 'no activity time' : `idle ${idleMin} min, under ${d.idleMinutes}`);
      continue;
    }

    // Need the last turn to tell "stopped" from "asking the owner" from "limit hit".
    const hasTail = Object.prototype.hasOwnProperty.call(tails, s.sessionId);
    if (!hasTail) { decide('inspect', 'NEEDS_TAIL', `idle ${idleMin} min; read its last turn before deciding`, extra); continue; }
    const sig = signalsFromTail(tails[s.sessionId], now);
    if (sig.limit) {
      const until = sig.resetsAt ? sig.resetsAt.getTime() : (Number.isFinite(last) ? last + LIMIT_WINDOW_MS : null);
      if (until !== null && until > nowMs) {
        decide('hold', 'LIMITED', `usage limit; held until ${new Date(until).toISOString()}${sig.resetsAt ? '' : ' (5 h after its last turn; reset time unreadable)'}`);
        continue;
      }
    }
    if (sig.awaitingOwner && !failed) {
      decide('hold', 'AWAITING_OWNER', 'its last turn asks the owner something or names a decision; not resumed');
      continue;
    }
    if (entry.policy === 'ask') { decide('hold', 'POLICY_ASK', entry.reason || 'registry says ask the owner before resuming'); continue; }

    const merged = s.prState === 'MERGED';
    const quiet = merged || sig.settled;
    const cap = quiet ? d.mergedMaxResumesPerDay : d.maxResumesPerDay;
    const lastDay = recentResumes(state, s.sessionId, nowMs, DAY_MS);
    if (lastDay.length >= cap) { decide('hold', 'CAP', `${lastDay.length} resume(s) in 24 h, cap ${cap}${quiet ? (merged ? ' (its PR merged)' : ' (its last turn said nothing was left to do)') : ''}`); continue; }
    const gap = recentResumes(state, s.sessionId, nowMs, d.minGapMinutes * MIN_MS);
    if (gap.length) { decide('leave', 'GAP', `resumed ${Math.floor((nowMs - Math.max(...gap)) / MIN_MS)} min ago, spacing ${d.minGapMinutes}`); continue; }

    decide('resume', failed ? 'FAILED' : sig.limit ? 'LIMIT_RESET' : 'IDLE',
      (failed ? 'last turn failed' : sig.limit ? 'usage limit has reset' : `idle ${idleMin} min with its last turn not asking the owner`)
        + (extra.restart ? '; its process is gone, the message restarts it' : ''), extra);
  }
  return pace(out, { capacity, maxResumes: d.maxResumesPerRun, maxInspect: d.maxInspectPerRun, maxUnmeasured: d.maxResumesUnmeasured, headroom: d.ownerHeadroomSlots });
}

// ----------------------------------------------------------------------------------------
// The log
// ----------------------------------------------------------------------------------------

/** "2026-12-20 19:05 PT": minute precision, Pacific, the same shape in every run. */
function ptStamp(now) {
  const parts = Object.fromEntries(new Intl.DateTimeFormat('en-CA', {
    timeZone: 'America/Los_Angeles', year: 'numeric', month: '2-digit', day: '2-digit',
    hour: '2-digit', minute: '2-digit', hourCycle: 'h23',
  }).formatToParts(now).map((p) => [p.type, p.value]));
  return `${parts.year}-${parts.month}-${parts.day} ${parts.hour}:${parts.minute} PT`;
}

/**
 * One line per session the owner may care about: a resume (or, in report mode, a would-resume) and a
 * hold. Leave, skip and inspect rows are never logged: they are the noise (every run skips every other
 * watcher's session). The model does not format these; this does, so every run logs the same way.
 */
function formatLogLines(rows, mode, now = new Date()) {
  const stamp = ptStamp(now);
  return rows
    // A deferred transcript read says nothing about the thread (it was not read): only a wanted resume that waits is logged.
    .filter((r) => r.action === 'resume' || r.action === 'hold' || (r.action === 'defer' && r.deferredFrom === 'resume'))
    .map((r) => {
      const verb = r.action === 'resume' ? (mode === 'resume' ? 'resume' : 'would-resume') : r.action;
      return `${stamp} | ${r.repo} | ${r.sessionId} | ${String(r.title).replace(/[|\r\n]+/g, ' ').replace(/\s+/g, ' ').trim()} | ${verb} | ${r.code} | ${r.reason}`;
    });
}

function appendLog(logPath, lines) {
  if (!lines.length) return;
  fs.mkdirSync(path.dirname(logPath), { recursive: true });
  fs.appendFileSync(logPath, lines.join('\n') + '\n');
}

// ----------------------------------------------------------------------------------------
// The scheduled-task prompt
// ----------------------------------------------------------------------------------------

const RESUME_MESSAGE =
  "Watchdog (owner's standing rule, 2026-12-21): your thread went idle with scope that may be open. " +
  '1) Read docs/alignment/2026-12-20-thread-alignment-board.md and your own row, and obey its hard rules ' +
  '(the decide path has one owner; commit each finished file and push it to origin/dev). ' +
  '2) Carry on with your next step. If you are blocked on the owner or another thread, write that to your row as ' +
  'a "decision needed" and stop. ' +
  '3) If your scope is finished and verified, set your row to landed or closed, say "done" and stop. ' +
  '4) Then look for the next improvement inside your scope that makes things cheaper (lower cost per request, ' +
  'fewer tokens, less spend) and record it as a proposed follow-up on your row instead of starting unrelated work. ' +
  'Do not message other threads.';

function taskId(repo) { return `${repo}-thread-watchdog`; }

function buildPrompt(cfg, repo) {
  const script = path.resolve(__dirname, 'thread-watchdog.js');
  const dir = `${cfg.workDir}/${repo}`;
  const mode = cfg.mode === 'resume' ? 'resume' : 'report';
  return [
    `You are the Cheaper thread watchdog for ${repo}. The owner wants the Claude threads that work on`,
    'cheaper-app, cheaper-desktop and cheaper-web to keep going: if one stops for any reason (usage limit, API',
    'error, going idle), it is picked up again, because there is always more to make cheaper. Each run is',
    'independent. This prompt is generated by `node cli/scripts/thread-watchdog.js install`; edit',
    'docs/alignment/watchdog.json and the script, not this file.',
    '',
    `MODE: ${mode}. ` + (mode === 'report'
      ? 'Report only: send NO messages. Say what you WOULD resume.'
      : 'Resume mode: send the resume message to each session the script says to resume.'),
    '',
    'Load the session tools first, in one ToolSearch call:',
    '`select:mcp__ccd_session_mgmt__list_sessions,mcp__ccd_session_mgmt__list_events,mcp__ccd_session_mgmt__send_message,mcp__ccd_session_mgmt__archive_session`.',
    '',
    'Steps:',
    `1. Run with Bash: mkdir -p ${dir}/tails && rm -f ${dir}/tails/*.txt (stale tails from an earlier run must never be read).`,
    '2. Call list_sessions with limit 200 (a limit of 100 hid the older sessions). Write one tab-separated line per session to',
    `   ${dir}/sessions.tsv with these 9 columns: sessionId, state, isRunning, live, isArchived, lastActivityAt,`,
    '   prNumber state or "-", cwd, title. (A heredoc is fine. Do not retype the JSON; project it.)',
    `3. Run: node ${script} classify --repo ${repo} --sessions ${dir}/sessions.tsv --budget`,
    '   It prints one JSON line per session: action is resume, inspect, hold, defer, leave or skip. This first run only',
    '   finds the sessions to inspect. "defer" means the memory ceiling or the per-run cap holds it back this run.',
    '4. For every session whose action is "inspect": call list_events with limit 8, and write the text of its last',
    `   assistant message (skip "[result]" lines; at most 800 characters; empty if none) to ${dir}/tails/<sessionId>.txt.`,
    `   (If none is "inspect", write nothing.) Then run the FINAL classify, which also writes the log:`,
    `   node ${script} classify --repo ${repo} --sessions ${dir}/sessions.tsv --tails ${dir}/tails --log --budget`,
    '   Use only that final output for every decision below.',
    ...(mode === 'resume' ? [
      '5. For each session whose action is "resume": send it the message below with send_message (at most one message',
      `   per session per run), then run: node ${script} record --session <sessionId>`,
      '   A row with "restart": true has no running process: the message makes the app start it again. The script has',
      '   already limited the resumes to what fits under the memory ceiling and the per-run cap; do not add any.',
      `   Message: "${RESUME_MESSAGE}"`,
    ] : [
      '5. Do not send anything. List the sessions whose action is "resume" as "would resume".',
    ]),
    `6. The final classify already appended the log lines to ${cfg.logPath}. Do not write the log yourself.`,
    '7. For each session whose action is "archive" (a FINISHED watchdog run, never anything else), call',
    '   archive_session with its sessionId and the reason "finished watchdog run". This keeps the session list',
    '   from filling with these runs. Do nothing for any other action.',
    '',
    'Rules:',
    '- Never message a session mid-turn, and never a session whose action is not "resume".',
    '- A session whose action is "defer" is neither messaged nor read: a later run picks it up. Count the deferred in the summary.',
    '- Archive only a session whose action is "archive". Never archive a thread, a held session or your own run.',
    '- Never answer for the owner: hold and surface AWAITING_OWNER and NEEDS_INPUT sessions, do not resume them.',
    '- Never edit repository files, merge or push. Never create a session: the resume message is the only thing that restarts a session whose process is gone.',
    '- Never print credentials or environment variables.',
    '- End with a short summary: counts of resumed (or would-resume), held, deferred, left, skipped, and for every held',
    '  session its title and code, so the owner can see what is waiting on them.',
    '',
  ].join('\n');
}

function buildSkill(cfg, repo) {
  return [
    '---',
    `name: ${taskId(repo)}`,
    `description: Every ${cfg.cronLabel}: find stopped ${repo} Claude threads and ${cfg.mode === 'resume' ? 'resume them' : 'report which would be resumed'}.`,
    '---',
    '',
    buildPrompt(cfg, repo),
  ].join('\n');
}

function skillPath(repo, home) { return path.join(home, '.claude', 'scheduled-tasks', taskId(repo), 'SKILL.md'); }

// ----------------------------------------------------------------------------------------
// CLI
// ----------------------------------------------------------------------------------------

function loadRegistry(p = REGISTRY_PATH) {
  const cfg = JSON.parse(fs.readFileSync(p, 'utf8'));
  if (!['report', 'resume'].includes(cfg.mode)) throw new Error('watchdog.json: mode must be "report" or "resume"');
  for (const [id, e] of Object.entries(cfg.sessions || {})) {
    if (!/^local_[0-9a-f-]{36}$/.test(id)) throw new Error(`bad session id in registry: ${id}`);
    if (!['auto', 'ask', 'never', 'done'].includes(e.policy)) throw new Error(`bad policy for ${id}: ${e.policy}`);
    if (e.policy !== 'auto' && !e.reason) throw new Error(`policy ${e.policy} for ${id} needs a reason`);
  }
  return cfg;
}

function readState(p) { try { return JSON.parse(fs.readFileSync(p, 'utf8')); } catch { return {}; } }

function parseArgs(argv) {
  const o = { cmd: argv[0] || 'help', repo: 'all', home: os.homedir() };
  for (let i = 1; i < argv.length; i++) {
    const k = argv[i];
    if (k === '--repo') o.repo = argv[++i];
    else if (k === '--sessions') o.sessions = argv[++i];
    else if (k === '--tails') o.tails = argv[++i];
    else if (k === '--now') o.now = argv[++i];
    else if (k === '--log') o.log = true;
    else if (k === '--session') o.session = argv[++i];
    else if (k === '--home') o.home = argv[++i];
    else if (k === '--registry') o.registry = argv[++i];
    else if (k === '--budget') o.budget = true;
    else if (k === '--no-budget') o.noBudget = true;
    else if (k === '--capacity') o.capacity = argv[++i];
  }
  if (o.repo !== 'all' && !REPOS.includes(o.repo)) throw new Error(`--repo must be one of ${REPOS.join(', ')}, all`);
  return o;
}

function readTails(dir) {
  const out = {};
  if (!dir) return out;
  for (const f of fs.readdirSync(dir)) {
    if (f.endsWith('.txt')) out[f.slice(0, -4)] = fs.readFileSync(path.join(dir, f), 'utf8');
  }
  return out;
}

/** Remember which transcripts were read this run, so the next run reads others first (see byRotation). */
function markInspected(statePath, state, ids, now) {
  if (!ids.length) return;
  const st = { ...state };
  for (const id of ids) st[id] = { resumes: [], ...(st[id] || {}), inspectedAt: now.toISOString() };
  fs.mkdirSync(path.dirname(statePath), { recursive: true });
  fs.writeFileSync(statePath, JSON.stringify(st, null, 2));
}

/**
 * Run `session_budget.py <args>` through the interpreter src/gateway.js resolves ({cmd, args}, e.g. `py -3` on a
 * default Windows Python), never a literal `python3`: cli/test/parity_gate_launcher.test.js fails any script that
 * spawns one. `pyExeFn` is injectable so the no-Python and `py -3` shapes are testable on any machine.
 */
function runBudget(args, pyExeFn) {
  const py = (pyExeFn || require('../src/gateway.js').pyExe)();
  if (!py) return { status: 1, stdout: '', stderr: 'no usable Python 3 to run session_budget.py' };
  return spawnSync(py.cmd, [...py.args, BUDGET_SCRIPT, ...args], { encoding: 'utf8', timeout: 30000 });
}

/** Room under the memory ceiling: `--capacity <file>` (a saved `session_budget.py check --json`) or the live check. */
function readCapacity(a, useBudget) {
  if (a.capacity) return JSON.parse(fs.readFileSync(a.capacity, 'utf8'));
  if (!useBudget) return null;
  const r = runBudget(['check', '--json']);
  try { return JSON.parse(r.stdout); } catch { return { ok: false, error: String(r.stderr || r.error || 'no output').slice(0, 200), slots: null }; }
}

/** After deciding to resume N, take N reservations so the next run and any session start see them. All or nothing. */
function reserveResumes(rows) {
  const n = rows.filter((r) => r.action === 'resume').length;
  if (!n) return rows;
  const r = runBudget(['reserve', '--count', String(n), '--who', 'watchdog']);
  if (r.status === 0) return rows;
  return rows.map((x) => (x.action === 'resume'
    ? { ...x, action: 'defer', code: 'BUDGET', deferredFrom: 'resume', reason: 'the watchdog could not reserve room for its resumes (the budget was taken, or could not be read); a later run picks it up' }
    : x));
}

function main(argv, io = { log: console.log, err: console.error, stdin: () => fs.readFileSync(0, 'utf8') }) {
  const a = parseArgs(argv);
  const cfg = loadRegistry(a.registry);
  const repos = a.repo === 'all' ? REPOS : [a.repo];
  switch (a.cmd) {
    case 'classify': {
      const raw = a.sessions ? fs.readFileSync(a.sessions, 'utf8') : io.stdin();
      const now = a.now ? new Date(a.now) : new Date();
      // In resume mode the budget is always asked, so an installed prompt that predates --budget cannot resume blind.
      const useBudget = !a.noBudget && (a.budget || cfg.mode === 'resume');
      const capacity = readCapacity(a, useBudget);
      if (capacity && capacity.ok === false) io.err(`memory budget unmeasured (${capacity.error}); resumes are capped at the unmeasured limit`);
      const state = readState(cfg.statePath);
      const tails = readTails(a.tails);
      let rows = classify({ sessions: parseSessions(raw), registry: cfg, state, tails, repo: a.repo, now, capacity });
      if (useBudget && !a.capacity && a.log && cfg.mode === 'resume' && capacity && capacity.ok !== false) rows = reserveResumes(rows);
      if (a.log) markInspected(cfg.statePath, state, Object.keys(tails), now);
      for (const r of rows) io.log(JSON.stringify({ ...r, mode: cfg.mode }));
      if (a.log) appendLog(cfg.logPath, formatLogLines(rows, cfg.mode, now));
      return 0;
    }
    case 'record': {
      if (!a.session) throw new Error('--session is required');
      const st = readState(cfg.statePath);
      st[a.session] = st[a.session] || { resumes: [] };
      st[a.session].resumes.push((a.now ? new Date(a.now) : new Date()).toISOString());
      st[a.session].resumes = st[a.session].resumes.slice(-20);
      fs.mkdirSync(path.dirname(cfg.statePath), { recursive: true });
      fs.writeFileSync(cfg.statePath, JSON.stringify(st, null, 2));
      io.log(`recorded resume of ${a.session}`);
      return 0;
    }
    case 'prompt':
      for (const r of repos) io.log(buildPrompt(cfg, r));
      return 0;
    case 'install':
      for (const r of repos) {
        const f = skillPath(r, a.home);
        fs.mkdirSync(path.dirname(f), { recursive: true });
        fs.writeFileSync(f, buildSkill(cfg, r));
        io.log(`wrote ${f}`);
      }
      io.log(`A new task file has no schedule until a desktop session creates it: cron "${cfg.cron}", one task per repo.`);
      return 0;
    case 'check': {
      let bad = 0;
      for (const r of repos) {
        const f = skillPath(r, a.home);
        const ok = fs.existsSync(f) && fs.readFileSync(f, 'utf8') === buildSkill(cfg, r);
        io.log(`${ok ? 'ok   ' : 'STALE'} ${f}`);
        if (!ok) bad = 1;
      }
      return bad;
    }
    case 'status': {
      const st = readState(cfg.statePath);
      io.log(`mode: ${cfg.mode}   cron: ${cfg.cron}   registry entries: ${Object.keys(cfg.sessions || {}).length}   sessions with resume history: ${Object.keys(st).length}`);
      for (const [id, e] of Object.entries(cfg.sessions || {})) io.log(`  ${e.policy.padEnd(5)} ${id}  ${e.name || ''}  ${e.reason || ''}`);
      return 0;
    }
    default:
      io.log(fs.readFileSync(__filename, 'utf8').split('\n').slice(2, 36).join('\n'));
      return a.cmd === 'help' ? 0 : 1;
  }
}

if (require.main === module) {
  try { process.exit(main(process.argv.slice(2))); } catch (e) { console.error(e.message); process.exit(2); }
}

module.exports = { ptStamp, formatLogLines, appendLog, repoOf, isWatcher, signalsFromTail, parseReset, parseSessions, classify, pace, byPriority, byRotation, DEFAULTS, buildPrompt, buildSkill, loadRegistry, main, REPOS, RESUME_MESSAGE, runBudget };

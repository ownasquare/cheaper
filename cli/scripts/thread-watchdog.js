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
 *   - Land and archive (2026-12-21). A stopped thread is resumed with the land protocol (RESUME_MESSAGE) and answers with one line,
 *     LANDED <sha> or BLOCKED <reason>. A thread is ARCHIVED (action archive, code LANDED) only on git evidence: it is idle or
 *     unread (never working, waiting, failed or held by the registry), idle past idleMinutes, and its OWN worktree under
 *     <repo>/.claude/worktrees exists as a linked worktree, is clean, has every commit in origin/dev (by ancestry or patch),
 *     has a commit of its own since the app set the worktree up (or a LANDED <sha> line whose sha is in origin/dev), and none of
 *     its own commits is stranded on another branch. A worktree that is already gone is archived only on a verified LANDED line.
 *     Any git error, timeout, failed fetch or odd path keeps the thread. The shared checkout is never archived. See inspectWorktree.
 *   - Pull requests (2026-12-21, from the orchestrator). Lane threads must not merge their own PR, so a resume row whose
 *     session has an OPEN PR (prState) carries `prOpen` and gets PR_RESUME_MESSAGE: refresh the PR branch (merge origin/dev so CI
 *     runs again), do not push to dev, reply READY <PR number> <sha> or BLOCKED <reason>. READY is held, never resumed; a thread
 *     with an OPEN PR is never archived, whatever git says; after the PR is merged (merge commits, so git sees it landed) it is.
 *
 * Usage: node cli/scripts/thread-watchdog.js <command> [options]
 *   classify --repo <cheaper-app|cheaper-desktop|cheaper-web|all> [--sessions <file>]
 *            [--tails <dir>] [--now <iso>] [--log] [--no-git]  decide; sessions are TSV or JSON on stdin or in a file;
 *                                                 --no-git skips the git evidence (nothing is archived as LANDED);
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

/** The last non-empty line of a message. */
function lastLineOf(text) {
  return String(text || '').split('\n').map((l) => l.trim()).filter(Boolean).pop() || '';
}

/** The sha in a FINAL line `LANDED <sha>` (markdown emphasis tolerated), lower-cased, or null. */
function landedClaim(tail) {
  const m = /^[*`_\s]*LANDED\s+([0-9a-f]{7,40})[*`_\s.]*$/i.exec(lastLineOf(tail));
  return m ? m[1].toLowerCase() : null;
}

/**
 * `READY <PR number> <sha>` as a FINAL line, or null. A thread whose work is an open pull request replies with it instead of
 * LANDED: it must not merge its own PR, so it refreshes the branch and hands the PR to whoever merges.
 */
function readyClaim(tail) {
  const m = /^[*`_\s]*READY\s+#?(\d+)\s+([0-9a-f]{7,40})[*`_\s.]*$/i.exec(lastLineOf(tail));
  return m ? { pr: Number(m[1]), sha: m[2].toLowerCase() } : null;
}

/**
 * What the last turn's text says about WHY the thread stopped. Biased to HOLD: a thread that
 * looks like it is asking the owner something is never resumed.
 */
function signalsFromTail(tail, now = new Date()) {
  const text = String(tail || '').trim();
  const out = { limit: false, resetsAt: null, awaitingOwner: false, settled: false, blocked: false, landed: null, ready: null };
  if (!text) return out;
  if (/(usage limit|rate limit|5-hour limit|five-hour limit|limit reached|out of (tokens|credits)|billing)/i.test(text)) {
    out.limit = true;
    out.resetsAt = parseReset(text, now);
  }
  const lastLine = lastLineOf(text);
  if (/\?\s*$/.test(lastLine)) out.awaitingOwner = true;
  // The resume message asks for exactly one reply line, LANDED <sha> or BLOCKED <reason>. Either one ends the thread's turn
  // on purpose: it is never resumed on it (a blocked thread is held for the owner, a landed one is archived once git agrees).
  out.blocked = /^[*`_\s]*BLOCKED\b/.test(lastLine);
  out.landed = landedClaim(text);
  out.ready = readyClaim(text);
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
  const trim = (action, limit, code, why, cmp = byPriority, candidates = false) => {
    const picked = rows.map((r, i) => [r, i]).filter(([r]) => r.action === action && Boolean(r.markerCandidate) === candidates).sort(([a], [b]) => cmp(a, b));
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
  // A thread that may be archived on its LANDED line needs its last message read even when nothing fits in memory: archiving
  // frees memory and reading uses none. It has its own read cap, so a burst of them cannot flood a run.
  trim('inspect', maxInspect, 'INSPECT_CAP', `${maxInspect} archive-candidate transcripts already read this run; a later run picks it up`, byRotation, true);
  return rows;
}

function recentResumes(state, id, nowMs, windowMs) {
  const list = (state && state[id] && state[id].resumes) || [];
  return list.map((t) => Date.parse(t)).filter((t) => Number.isFinite(t) && nowMs - t < windowMs);
}

// ----------------------------------------------------------------------------------------
// Git evidence: has a thread's work LANDED? (the archive rule)
// ----------------------------------------------------------------------------------------

/** `<repo>/.claude/worktrees/<name>`: the only place a session has a worktree of its own. The shared checkout is never one. */
const OWN_WORKTREE = /^(.*?)\/\.claude\/worktrees\/[^/]+(?:\/|$)/;
/** A reflog subject for a commit made by hand: `commit:`, `commit (amend):`, `commit (merge):`, `commit (initial):`. */
const COMMIT_ENTRY = /^commit(?: \((?:initial|amend|merge)\))?:/;
/**
 * How the Claude app resets a worktree it hands to a NEW session (`git checkout --detach <sha>^{commit}`). Measured on
 * 2026-12-21: 1 of 94 worktrees has it, the one reused for the task that wrote this, and the 3 `commit` lines before it
 * belong to the previous occupant. Counting them would call a thread that never ran "a thread with commits".
 */
const SESSION_START = /^checkout: moving from \S+ to [0-9a-f]{40}\^\{commit\}$/;
const MAX_OWN_COMMITS = 300;
const MAX_STRAY_COMMITS = 60;

/** The repository folder of a session whose cwd is its own worktree, else null (the shared checkout, anything else). */
function worktreeRoot(cwd) {
  const m = OWN_WORKTREE.exec(String(cwd || ''));
  return m ? m[1] : null;
}

/** `git -C <cwd> <args>`: never prompts, never takes the index lock; a timeout is a failure. */
function runGit(cwd, args, timeoutMs = 30000) {
  const r = spawnSync('git', ['-C', cwd, ...args], {
    encoding: 'utf8', timeout: timeoutMs, maxBuffer: 16 * 1024 * 1024,
    env: { ...process.env, GIT_TERMINAL_PROMPT: '0', GIT_OPTIONAL_LOCKS: '0', LC_ALL: 'C' },
  });
  const failed = Boolean(r.error);
  return {
    ok: !failed && r.status === 0, status: failed ? null : r.status, out: String(r.stdout || ''),
    err: failed ? String(r.error.code || r.error.message) : String(r.stderr || '').trim().slice(0, 200),
  };
}

class GitFail extends Error {}

/** The output of a git call that had to succeed: any error, timeout or odd exit means "could not prove it", never "fine". */
function must(r, what) {
  if (!r.ok) throw new GitFail(`${what}: ${r.err || 'git failed'}`);
  return r.out;
}

/** true, false, or null when git could not say (an unknown sha, no origin/dev, a timeout). */
function isAncestor(git, cwd, sha) {
  const r = git(cwd, ['merge-base', '--is-ancestor', sha, 'origin/dev']);
  if (r.ok) return true;
  return r.status === 1 ? false : null;
}

/** Shas of the commits THIS session made, from the HEAD reflog (`%H<TAB>%gs`, newest first), since the app last set the worktree up. */
function ownCommitShas(reflog) {
  const entries = String(reflog).split('\n').filter(Boolean).map((l) => {
    const i = l.indexOf('\t');
    return { sha: i < 0 ? l : l.slice(0, i), subject: i < 0 ? '' : l.slice(i + 1) };
  });
  const start = entries.findIndex((e) => SESSION_START.test(e.subject)); // newest first: the NEWEST session start
  const mine = start === -1 ? entries : entries.slice(0, start);
  return [...new Set(mine.filter((e) => COMMIT_ENTRY.test(e.subject)).map((e) => e.sha))];
}

/**
 * Is this session's own worktree finished business? Returns { archive, line, markerCandidate, neverStarted }: `line` is the
 * evidence (archive) or why it was kept. Anything git cannot say is a keep. `tail` is the thread's last message: its final line
 * `LANDED <sha>` can stand in for "has a commit of its own" and is the only thing that can archive a thread whose worktree is
 * already gone, but its sha must be in origin/dev.
 */
function inspectWorktree({ cwd, root, tail, git }) {
  const marker = landedClaim(tail);
  const keep = (line, extra = {}) => ({ archive: false, markerCandidate: false, neverStarted: false, ...extra, line });
  const archive = (line) => ({ archive: true, markerCandidate: false, neverStarted: false, line });
  try {
    if (!fs.existsSync(cwd)) {
      // The resume message tells a thread to remove its worktree before it replies, so a thread that obeyed has none left.
      if (!marker) return keep('its worktree is already removed; waiting for the LANDED line the resume message asks for', { markerCandidate: true });
      const gone = isAncestor(git, root, marker);
      if (gone !== true) return keep(gone === false ? `its worktree is removed and its LANDED ${marker} is not in origin/dev` : `its worktree is removed and git could not check its LANDED ${marker}`);
      return archive(`worktree already removed; its reported LANDED ${marker} is in origin/dev`);
    }
    const top = must(git(cwd, ['rev-parse', '--show-toplevel', '--git-dir', '--git-common-dir']), 'rev-parse').split('\n');
    const real = (p) => fs.realpathSync(path.resolve(cwd, p)); // --git-dir and --git-common-dir may be relative to cwd
    if (real(top[0]) !== real(cwd)) return keep(`its cwd is not the root of a worktree (git resolves it to ${top[0]})`);
    if (real(top[1]) === real(top[2])) return keep('its cwd is a full clone or the shared checkout, not a linked worktree');
    if (must(git(cwd, ['status', '--porcelain']), 'status').trim() !== '') return keep('uncommitted or untracked files in its worktree');
    const ahead = Number(must(git(cwd, ['rev-list', '--count', 'origin/dev..HEAD']), 'rev-list').trim());
    if (!Number.isInteger(ahead)) throw new GitFail('rev-list gave no commit count');
    // A single-commit squash or a rebase merge leaves the commit out of origin/dev by ancestry but in it by patch: `git cherry` marks it `-`.
    const unmatched = ahead === 0 ? 0 : must(git(cwd, ['cherry', 'origin/dev', 'HEAD']), 'cherry').split('\n').filter((l) => l.startsWith('+')).length;
    const shas = ownCommitShas(must(git(cwd, ['reflog', 'show', 'HEAD', '--format=%H%x09%gs']), 'reflog'));
    const neverStarted = shas.length === 0 && !marker;
    if (unmatched > 0) return keep(`${unmatched} of ${ahead} commit(s) ahead of origin/dev are not in it, by ancestry or by patch`, { neverStarted });
    const tip = must(git(cwd, ['rev-parse', '--short', 'HEAD']), 'rev-parse HEAD').trim();
    const dev = must(git(cwd, ['rev-parse', '--short', 'origin/dev']), 'rev-parse origin/dev').trim();
    const where = `worktree clean; ${ahead} commit(s) ahead of origin/dev${ahead ? ' (all patch-equivalent)' : ''}; HEAD ${tip}, origin/dev ${dev}`;
    if (shas.length === 0) {
      if (!marker) return keep('no commit of its own since its worktree was set up, and no LANDED line yet', { neverStarted, markerCandidate: true });
      if (isAncestor(git, cwd, marker) !== true) return keep(`no commit of its own, and its LANDED ${marker} is not in origin/dev`);
      return archive(`${where}; no commit of its own, but its reported LANDED ${marker} is in origin/dev`);
    }
    if (shas.length > MAX_OWN_COMMITS) return keep(`${shas.length} commits of its own: too many to verify one by one`);
    // HEAD can sit on origin/dev (a lane that ran `checkout -B tmp origin/dev` for a board row) while its own commits are on another branch.
    const stray = must(git(cwd, ['rev-list', '--no-merges', ...shas, '--not', 'origin/dev', 'HEAD']), 'rev-list own').split('\n').filter(Boolean);
    if (stray.length > MAX_STRAY_COMMITS) return keep(`${stray.length} of its own commits are on another branch and not in origin/dev`);
    let lost = 0;
    for (const c of stray) {
      const lines = must(git(cwd, ['cherry', 'origin/dev', c]), 'cherry own').trim().split('\n');
      if (lines[lines.length - 1] !== `- ${c}`) lost += 1;
    }
    if (lost > 0) return keep(`${lost} of its own commit(s) are on another branch and not in origin/dev`);
    return archive(`${where}; ${shas.length} own commit(s), each in origin/dev or on this branch`);
  } catch (e) {
    return keep(`git could not prove it landed (${String(e.message).slice(0, 160)}); kept`);
  }
}

/**
 * Evidence for every session the archive rule or the never-started note could apply to: in one of the three repos, in its
 * own worktree, not working or waiting on the owner, and stopped (failed, or idle at least idleMinutes). ONE `git fetch
 * origin dev` per repository folder first; if it fails nothing under that folder is archived this run. Data in, data out:
 * `classify` never runs git, so its decision is testable without a repository.
 */
function collectEvidence({ sessions, registry, repo = 'all', tails = {}, now = new Date(), git = runGit, fetch = true }) {
  const d = Object.assign({}, DEFAULTS, (registry && registry.defaults) || {});
  const reg = (registry && registry.sessions) || {};
  const byRoot = new Map();
  for (const s of sessions) {
    const sRepo = repoOf(s.cwd);
    if (!sRepo || (repo !== 'all' && sRepo !== repo)) continue;
    const policy = (reg[s.sessionId] || {}).policy;
    if (isWatcher(s.title) || s.isArchived || policy === 'never' || policy === 'done') continue;
    if (s.isRunning || s.state === 'working' || s.state === 'needs_input') continue;
    const root = worktreeRoot(s.cwd);
    if (!root) continue;
    const last = Date.parse(s.lastActivityAt);
    const idle = Number.isFinite(last) ? Math.floor((now.getTime() - last) / MIN_MS) : -1;
    if (s.state !== 'failed' && idle < d.idleMinutes) continue;
    if (!byRoot.has(root)) byRoot.set(root, []);
    byRoot.get(root).push(s);
  }
  const out = {};
  for (const [root, list] of byRoot) {
    let fetched = { ok: true };
    // Plain `git fetch origin dev`, with no git config flags: cli/test/parity_gate_launcher.test.js takes any script that holds
    // a quoted dash-c token for a Python-driving gate (that is how it spots an interpreter payload) and then demands an unknown-flag exit 2.
    if (fetch) fetched = fs.existsSync(root) ? git(root, ['fetch', 'origin', 'dev']) : { ok: false, err: 'repository folder missing' };
    for (const s of list) {
      out[s.sessionId] = fetched.ok
        ? inspectWorktree({ cwd: s.cwd, root, tail: tails[s.sessionId], git })
        : { archive: false, markerCandidate: false, neverStarted: false, line: `git fetch origin dev failed (${fetched.err || 'no reason'}); nothing is archived under ${root} this run` };
    }
  }
  return out;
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
function classify({ sessions, registry, state = {}, tails = {}, repo = 'all', now = new Date(), capacity = null, evidence = {} }) {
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

    // Landed work is archived. After RECENT on purpose: a thread that finished minutes ago may still be read by whoever
    // started it. `evidence` is what git said (collectEvidence); this rule only decides what the thread's own state allows.
    const ev = evidence[s.sessionId];
    // A thread whose pull request is still open is never archived, whatever git says: the PR is its work and it is not merged.
    // As a word, not an exact match: a model that writes "43 OPEN" in that column must not make an open PR look archivable.
    const prOpen = /\b(open|draft)\b/i.test(String(s.prState || ''));
    const mayArchive = !failed && (s.state === 'idle' || s.state === 'unread') && !s.isRunning && !prOpen && (!entry.policy || entry.policy === 'auto');
    if (ev && mayArchive && ev.archive) { decide('archive', 'LANDED', ev.line); continue; }
    if (ev && ev.neverStarted) extra.neverStarted = true;
    if (prOpen) extra.prOpen = true; // its work is an open pull request: the resume message is the PR one, not the land one
    if (ev && ev.markerCandidate && mayArchive) extra.markerCandidate = true;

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
    // The two reply lines the resume message asks for. Neither is ever answered with another resume: BLOCKED goes to the owner
    // with its reason and failing test ids; LANDED that git did not confirm (a dirty worktree, a sha not in origin/dev) is held too.
    if (sig.ready && !failed) { decide('hold', 'READY', `its last line is READY ${sig.ready.pr} ${sig.ready.sha}: its pull request waits for whoever merges it; not resumed`); continue; }
    if (sig.blocked && !failed) { decide('hold', 'BLOCKED', `its last message is BLOCKED, so it is waiting on the owner or another thread: ${lastLineOf(tails[s.sessionId]).slice(0, 300)}`); continue; }
    if (sig.landed && !failed) { decide('hold', 'LANDED_UNVERIFIED', `it reports LANDED ${sig.landed}, but git does not confirm it: ${prOpen ? 'its pull request is still open, and a thread with an open PR is never archived' : ev ? ev.line : 'no worktree evidence'}`); continue; }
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
  const paced = pace(out, { capacity, maxResumes: d.maxResumesPerRun, maxInspect: d.maxInspectPerRun, maxUnmeasured: d.maxResumesUnmeasured, headroom: d.ownerHeadroomSlots });
  // Archives come first (they free memory), then the resumes in priority order, then everything else as it arrived.
  const rank = (r) => (r.action === 'archive' ? 0 : r.action === 'resume' ? 1 : 2);
  return paced.map((r, i) => [r, i])
    .sort(([a, i], [b, j]) => rank(a) - rank(b) || (rank(a) === 1 ? byPriority(a, b) : 0) || i - j)
    .map(([r]) => r);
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
    // An archive of landed work is logged with its git evidence; the archive of a finished watchdog run is not (it is noise).
    .filter((r) => r.action === 'resume' || r.action === 'hold' || (r.action === 'archive' && r.code === 'LANDED') || (r.action === 'defer' && r.deferredFrom === 'resume'))
    .map((r) => {
      const verb = r.action === 'resume' ? (mode === 'resume' ? 'resume' : 'would-resume') : r.action === 'archive' ? (mode === 'resume' ? 'archive' : 'would-archive') : r.action;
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

// Added 2026-12-24, after cheaper-app dev was rewritten: merging or pushing a branch cut from the old dev would bring the removed
// history back. dev was rewritten a second time the same day, so the first check names 8b01d7a8, the new id of the first tip of
// the first rewrite. The second check finds a branch that merged old history into new: it names a commit subject, not an id, so this
// public file does not point at the removed commits. No double quotes, as above.
const REWRITE_STEP =
  'History rewrite check, before any merge or push: run git merge-base --is-ancestor 8b01d7a8 HEAD. ' +
  'Then run git log origin/dev..HEAD --format=%h -F --grep=\'the lane document, the adoption note, and a dedupe test\'. ' +
  'If the first exits 0 and the second prints nothing: carry on. ' +
  'Anything else (in cheaper-app): your branch holds the old dev, so never merge or push it as it is. If you are on dev in the shared checkout, ' +
  'change nothing and reply BLOCKED old history. Otherwise commit your work, note the ids of the commits you made yourself for this task, ' +
  'run git checkout -B <your-branch> origin/dev, then cherry-pick only those ids. Never force-push: if a push needs force, reply BLOCKED. ';

// The land protocol. No double quotes anywhere in it: the scheduled-task prompt wraps it in double quotes.
const RESUME_MESSAGE =
  "Watchdog (owner's standing rule, 2026-12-21): your thread stopped, so finish it and land it. Run each git command as its own Bash call. " +
  '1) Read docs/alignment/2026-12-20-thread-alignment-board.md and your own row, and obey its hard rules. ' +
  '2) git fetch origin dev. ' + REWRITE_STEP +
  'Then merge origin/dev into your branch (merge, never rebase once you have pushed). ' +
  '3) Run the tests your change can reach through heavy-run, chosen by blast radius: never the full suite, never Cypress. ' +
  'A failure that is identical by test id at origin/dev is not yours: show that baseline. Any other failure is yours to fix. ' +
  '4) Push with git push origin <your-branch>:dev as its own call. If a release hook refuses it, open a pull request instead (never merge it yourself) and make your one reply line READY <PR number> <sha>. ' +
  '5) Read back that your commit is contained in origin/dev. ' +
  '6) Update your row on the alignment board and land that row too. ' +
  '7) Remove your worktree without force. ' +
  '8) Reply with exactly one line: LANDED <sha> or BLOCKED <reason and the failing test ids>. ' +
  'Do not start new work, do not archive yourself, do not message other threads.';

// Added to the message for a thread whose worktree has no commit of its own: it stopped before it began.
const NEVER_STARTED_NOTE =
  'NOTE: your task was never started: do it first, then land (your worktree has no commits of its own since it was set up; ' +
  'if that is wrong because you already did the work, just land it).';

// For a thread whose work is an OPEN pull request (row `prOpen`). Lane threads must not merge their own PR; the owner lets the
// orchestrator merge a PR that merges cleanly, is not a draft and fails only the dev baseline ids. So this thread refreshes its
// branch (a merge of origin/dev, so CI runs again on a fresh merge ref) and hands the PR over. No double quotes, as above.
const PR_RESUME_MESSAGE =
  "Watchdog (owner's standing rule, 2026-12-21): your thread stopped and your work is an open pull request. Do not merge it yourself. " +
  'Run each git command as its own Bash call. ' +
  '1) Read docs/alignment/2026-12-20-thread-alignment-board.md and your own row, and obey its hard rules. ' +
  '2) Finish your own task if it is unfinished. ' +
  '3) git fetch origin dev. ' + REWRITE_STEP +
  'Then merge origin/dev into your PR branch (merge, never rebase once you have pushed) so CI runs again on a fresh merge ref. ' +
  '4) Run the tests your change can reach through heavy-run, chosen by blast radius: never the full suite, never Cypress. ' +
  'A failure that is identical by test id at origin/dev is not yours: show that baseline. Any other failure is yours to fix. ' +
  '5) Push your PR branch under its own name as its own call (git push origin <your-branch>). Do not push your work to dev. ' +
  '6) Update your row on the alignment board with the PR number and its state. ' +
  '7) Reply with exactly one line: READY <PR number> <sha> or BLOCKED <reason and the failing test ids>. ' +
  'Do not start new work, do not archive yourself, do not message other threads.';

/**
 * The message to send for a `resume` row: the PR message when its pull request is open, else the land protocol, plus the
 * never-started note when the evidence says so.
 */
function resumeMessageFor(row) {
  const base = row && row.prOpen ? PR_RESUME_MESSAGE : RESUME_MESSAGE;
  return row && row.neverStarted ? `${base} ${NEVER_STARTED_NOTE}` : base;
}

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
    '   the pull request STATE word (OPEN, DRAFT, MERGED or CLOSED) or "-", cwd, title. (A heredoc is fine. Do not retype the JSON; project it.)',
    `3. Run: node ${script} classify --repo ${repo} --sessions ${dir}/sessions.tsv --budget`,
    '   It prints one JSON line per session: action is archive, resume, inspect, hold, defer, leave or skip. This first run only',
    '   finds the sessions to inspect. "defer" means the memory ceiling or the per-run cap holds it back this run.',
    '4. For every session whose action is "inspect": call list_events with limit 8, and write the text of its last',
    `   assistant message (skip "[result]" lines; at most 800 characters; empty if none) to ${dir}/tails/<sessionId>.txt.`,
    `   (If none is "inspect", write nothing.) Then run the FINAL classify, which also writes the log:`,
    `   node ${script} classify --repo ${repo} --sessions ${dir}/sessions.tsv --tails ${dir}/tails --log --budget`,
    '   Use only that final output for every decision below.',
    ...(mode === 'resume' ? [
      '5. ARCHIVE FIRST, before any message (archives free memory). For each session whose action is "archive", call archive_session with',
      '   its sessionId and the reason "<code>: <the row\'s reason>" (200 characters at most). Code WATCHER_DONE is a finished watchdog run.',
      '   Code LANDED is a thread whose own worktree is clean and whose work is in origin/dev: the script proved it with git, so do not',
      '   re-judge it. The owner explicitly authorized archiving a thread once its tests pass and its work is merged into origin/dev;',
      '   it is reversible with unarchive_session.',
    ] : [
      '5. Archive only the rows with code WATCHER_DONE (finished watchdog runs), with archive_session. For rows with code LANDED archive',
      '   nothing: list them as "would archive" with their reason.',
    ]),
    ...(mode === 'resume' ? [
      '6. For each session whose action is "resume" (the script has already put them in priority order): send it the message below with send_message (at most one message',
      `   per session per run), then run: node ${script} record --session <sessionId>`,
      '   A row with "restart": true has no running process: the message makes the app start it again. The script has',
      '   already limited the resumes to what fits under the memory ceiling and the per-run cap; do not add any.',
      `   Message: "${RESUME_MESSAGE}"`,
      `   When the row has "prOpen": true (its work is an open pull request), send this message instead and nothing else: "${PR_RESUME_MESSAGE}"`,
      `   When the row has "neverStarted": true (its worktree has no commit of its own), send the same message with this sentence added at the end: "${NEVER_STARTED_NOTE}"`,
    ] : [
      '6. Do not send anything. List the sessions whose action is "resume" as "would resume".',
    ]),
    `7. The final classify already appended the log lines to ${cfg.logPath}. Do not write the log yourself.`,
    '',
    'Rules:',
    '- Never message a session mid-turn, and never a session whose action is not "resume".',
    '- A session whose action is "defer" is neither messaged nor read: a later run picks it up. Count the deferred in the summary.',
    '- Archive only a session whose action is "archive": the script proved it. Never archive on your own judgement, and never a failed, held, working or waiting session, or your own run.',
    '- A session whose action is "hold" with code BLOCKED, LANDED_UNVERIFIED or READY is surfaced to the owner with its reason in the summary; it is not resumed. READY means its open pull request waits to be merged: list its PR number.',
    '- Never answer for the owner: hold and surface AWAITING_OWNER and NEEDS_INPUT sessions, do not resume them.',
    '- Never edit repository files, merge or push. Never create a session: the resume message is the only thing that restarts a session whose process is gone, so never archive a session to clear it.',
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
    else if (k === '--no-git') o.noGit = true;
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
      const sessions = parseSessions(raw);
      // What git says about each stopped thread's own worktree: one fetch per repository, then read-only calls. `--no-git` skips it
      // (nothing is then archived as LANDED and no thread is called never-started).
      const evidence = a.noGit ? {} : collectEvidence({ sessions, registry: cfg, repo: a.repo, tails, now });
      let rows = classify({ sessions, registry: cfg, state, tails, repo: a.repo, now, capacity, evidence });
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

module.exports = { ptStamp, formatLogLines, appendLog, repoOf, isWatcher, signalsFromTail, parseReset, parseSessions, classify, pace, byPriority, byRotation, DEFAULTS, buildPrompt, buildSkill, loadRegistry, main, REPOS, RESUME_MESSAGE, runBudget,
  NEVER_STARTED_NOTE, PR_RESUME_MESSAGE, readyClaim, resumeMessageFor, collectEvidence, inspectWorktree, ownCommitShas, worktreeRoot, runGit, landedClaim, lastLineOf };

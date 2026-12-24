'use strict';
// Tests for cli/scripts/thread-watchdog.js. Every safety property in its header is pinned here.
const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const os = require('node:os');
const path = require('node:path');
const { spawnSync } = require('node:child_process');
const W = require('../scripts/thread-watchdog.js');
const BUDGET = path.join(__dirname, '..', '..', '.claude', 'hooks', 'session_budget.py');

const NOW = new Date('2026-12-21T12:00:00.000Z');
const minsAgo = (m) => new Date(NOW.getTime() - m * 60000).toISOString();
const APP = '/Users/x/Documents/Github/ownasquare.com/cheaper-app';
const WEB = '/Users/x/Documents/Github/ownasquare.com/cheaper-web';
const DESK = '/Users/x/Documents/Github/ownasquare.com/cheaper-desktop';
const REG = { defaults: { idleMinutes: 30, maxResumesPerDay: 3, mergedMaxResumesPerDay: 1, minGapMinutes: 60,
  maxResumesPerRun: 6, maxInspectPerRun: 12, ownerHeadroomSlots: 0 }, sessions: {} };

let n = 0;
function sess(over = {}) {
  n += 1;
  return { sessionId: `local_${String(n).padStart(8, '0')}-0000-0000-0000-000000000000`, title: `thread ${n}`, cwd: APP,
    state: 'idle', isRunning: false, live: true, isArchived: false, lastActivityAt: minsAgo(120), ...over };
}
function one(s, extra = {}) {
  const rows = W.classify({ sessions: [s], registry: REG, now: NOW, ...extra });
  assert.equal(rows.length, 1, 'exactly one decision for one in-scope session');
  return rows[0];
}
const tailed = (s, tail, extra = {}) => one(s, { tails: { [s.sessionId]: tail }, ...extra });

test('repoOf maps the three repos, worktrees included, and nothing else', () => {
  assert.equal(W.repoOf(APP), 'cheaper-app');
  assert.equal(W.repoOf(`${APP}/.claude/worktrees/kimi-upstream-6fbba2`), 'cheaper-app');
  assert.equal(W.repoOf('/Volumes/General-Cache/worktrees/ownasquare/cheaper-app/gemini-router'), 'cheaper-app');
  assert.equal(W.repoOf(WEB), 'cheaper-web');
  assert.equal(W.repoOf(DESK + '/'), 'cheaper-desktop');
  assert.equal(W.repoOf('/Users/x/Documents/Github/ownasquare.com/number-prediction-engine'), null);
  assert.equal(W.repoOf('/Users/x/Documents/Github/ownasquare.com/cheaper-app-old'), null);
  assert.equal(W.repoOf(undefined), null);
});

test('a session in another repo is not even decided about', () => {
  const rows = W.classify({ sessions: [sess({ cwd: '/Users/x/number-prediction-engine' })], registry: REG, now: NOW });
  assert.deepEqual(rows, []);
});

test('--repo filters to that repo only', () => {
  const sessions = [sess({ cwd: APP }), sess({ cwd: WEB }), sess({ cwd: DESK })];
  assert.deepEqual(W.classify({ sessions, registry: REG, now: NOW, repo: 'cheaper-web' }).map((r) => r.repo), ['cheaper-web']);
  assert.equal(W.classify({ sessions, registry: REG, now: NOW, repo: 'all' }).length, 3);
});

test('a working or running thread is left alone', () => {
  assert.equal(one(sess({ state: 'working', isRunning: true })).code, 'WORKING');
  assert.equal(one(sess({ isRunning: true })).action, 'leave');
});

test('a thread waiting on the owner is held, never resumed', () => {
  const r = one(sess({ state: 'needs_input' }));
  assert.deepEqual([r.action, r.code], ['hold', 'NEEDS_INPUT']);
});

test('idle under the threshold is not stopped', () => {
  const r = one(sess({ lastActivityAt: minsAgo(10) }));
  assert.deepEqual([r.action, r.code], ['leave', 'RECENT']);
});

test('an archived session is skipped, and a RECENT watcher run is left alone', () => {
  // The first assertion here used to pin `live: false` as NOT_LIVE. It was added in the same commit as the rule
  // (94200fb), so it never had evidence behind it, and the app log shows a message restarts a dead session.
  // See the restart tests at the end of this file.
  assert.equal(one(sess({ isArchived: true })).code, 'ARCHIVED');
  const r = one(sess({ title: 'Cheaper app thread watchdog', lastActivityAt: minsAgo(3) }));
  assert.deepEqual([r.action, r.code], ['skip', 'WATCHER']);
});

test('a FINISHED watchdog run is archived; a running, waiting or just-finished one never is', () => {
  const title = 'Cheaper web thread watchdog';
  const done = one(sess({ title, lastActivityAt: minsAgo(15), state: 'unread', live: false }));
  assert.deepEqual([done.action, done.code], ['archive', 'WATCHER_DONE']);
  for (const over of [{ isRunning: true, state: 'working' }, { state: 'working' }, { state: 'needs_input' },
                      { lastActivityAt: minsAgo(9) }, { lastActivityAt: 'garbage' }]) {
    const r = one(sess({ title, lastActivityAt: minsAgo(15), ...over }));
    assert.equal(r.action, 'skip', JSON.stringify(over));
  }
});

test('only a session TITLED as a watchdog run can be archived: a long-idle ordinary thread is held or resumed, never archived', () => {
  for (const title of ['Cheaper router thread', 'Thread watcher notes', 'Watchdog design',
                       'Cheaper thread watchdog design', 'Cheaper app thread watchdog: review the log']) {
    const rows = W.classify({ sessions: [sess({ title, lastActivityAt: minsAgo(500) })], registry: REG, now: NOW });
    assert.ok(rows.every((r) => r.action !== 'archive'), title);
  }
});

test('the archive of a finished watchdog run is never logged, and the prompt tells the watcher to archive only rows the script marked', () => {
  const rows = [{ action: 'archive', repo: 'cheaper-app', sessionId: 'local_a', title: 'T', code: 'WATCHER_DONE', reason: 'x' }];
  assert.deepEqual(W.formatLogLines(rows, 'resume', NOW), []);
  for (const mode of ['report', 'resume']) {
    const p = W.buildPrompt({ ...W.loadRegistry(), mode }, 'cheaper-web');
    assert.match(p, /archive_session/);
    assert.match(p, /Archive only a session whose action is "archive": the script proved it/);
    assert.match(p, /mcp__ccd_session_mgmt__archive_session`/);
  }
  const resume = W.buildPrompt({ ...W.loadRegistry(), mode: 'resume' }, 'cheaper-web');
  assert.match(resume, /5\. ARCHIVE FIRST, before any message[^\n]*call archive_session with/);
  assert.match(resume, /Code WATCHER_DONE is a finished watchdog run/);
  assert.match(W.buildPrompt({ ...W.loadRegistry(), mode: 'report' }, 'cheaper-web'), /5\. Archive only the rows with code WATCHER_DONE/);
});

test('registry never and done skip with the recorded reason, even when the thread is working', () => {
  const s = sess({ state: 'working', isRunning: true });
  const reg = { ...REG, sessions: { [s.sessionId]: { policy: 'never', reason: 'owner stopped it' } } };
  const r = W.classify({ sessions: [s], registry: reg, now: NOW })[0];
  assert.deepEqual([r.action, r.code, r.reason], ['skip', 'POLICY_NEVER', 'owner stopped it']);
  const d = sess();
  const reg2 = { ...REG, sessions: { [d.sessionId]: { policy: 'done', reason: 'row is landed' } } };
  assert.equal(W.classify({ sessions: [d], registry: reg2, now: NOW })[0].code, 'POLICY_DONE');
});

test('registry ask holds a stopped thread for the owner', () => {
  const s = sess();
  const reg = { ...REG, sessions: { [s.sessionId]: { policy: 'ask', reason: 'billing work' } } };
  const r = W.classify({ sessions: [s], registry: reg, tails: { [s.sessionId]: 'Finished the parser.' }, now: NOW })[0];
  assert.deepEqual([r.action, r.code], ['hold', 'POLICY_ASK']);
});

test('an idle thread is first INSPECTED, and resumed only after its last turn is read', () => {
  const s = sess();
  assert.equal(one(s).action, 'inspect');
  const r = tailed(s, 'Pushed 4599cdb. Next I will wire the route.');
  assert.deepEqual([r.action, r.code], ['resume', 'IDLE']);
});

test('a last turn that asks the owner a question is held, not resumed', () => {
  const r = tailed(sess(), 'Both options work.\n\nShould hard work default to Neon xhigh?');
  assert.deepEqual([r.action, r.code], ['hold', 'AWAITING_OWNER']);
});

test('"decision needed" anywhere near the end is held', () => {
  const r = tailed(sess(), 'Landed.\nDecision needed: which seam to apply.\nDone for now.');
  assert.equal(r.code, 'AWAITING_OWNER');
});

test('a failed thread is resumed even when its text ends in a question', () => {
  const s = sess({ state: 'failed', lastActivityAt: minsAgo(5) });
  const r = tailed(s, 'API error. Should I retry?');
  assert.deepEqual([r.action, r.code], ['resume', 'FAILED']);
});

test('a usage limit with a future reset is held, and resumed once it passes', () => {
  const s = sess();
  const future = 'You have hit your usage limit. resets 2026-12-21T17:00:00Z';
  const past = 'You have hit your usage limit. resets 2026-12-21T09:00:00Z';
  const held = tailed(s, future);
  assert.deepEqual([held.action, held.code], ['hold', 'LIMITED']);
  assert.match(held.reason, /2026-12-21T17:00:00/);
  const back = tailed(s, past);
  assert.deepEqual([back.action, back.code], ['resume', 'LIMIT_RESET']);
});

test('an unreadable limit reset holds until 5 h after the last turn', () => {
  const recent = sess({ lastActivityAt: minsAgo(60) });
  const r = tailed(recent, 'Rate limit reached.');
  assert.equal(r.code, 'LIMITED');
  assert.match(r.reason, /5 h after/);
  const old = sess({ lastActivityAt: minsAgo(400) });
  assert.equal(tailed(old, 'Rate limit reached.').action, 'resume');
});

test('resume cap per day, merged-PR cap, and spacing', () => {
  const s = sess();
  const stamp = (m) => new Date(NOW.getTime() - m * 60000).toISOString();
  const three = { [s.sessionId]: { resumes: [stamp(600), stamp(400), stamp(200)] } };
  assert.equal(tailed(s, 'Done a step.', { state: three }).code, 'CAP');
  const merged = sess({ prState: 'MERGED' });
  const one1 = { [merged.sessionId]: { resumes: [stamp(600)] } };
  const m = tailed(merged, 'Done a step.', { state: one1 });
  assert.deepEqual([m.code], ['CAP']);
  assert.match(m.reason, /merged/);
  const recent = sess();
  const gapState = { [recent.sessionId]: { resumes: [stamp(20)] } };
  assert.equal(tailed(recent, 'Done a step.', { state: gapState }).code, 'GAP');
  const old = sess();
  assert.equal(tailed(old, 'Done a step.', { state: { [old.sessionId]: { resumes: [stamp(1500)] } } }).action, 'resume');
});

test('signalsFromTail: empty is quiet, a trailing question and a limit are read', () => {
  assert.deepEqual(W.signalsFromTail(''), { limit: false, resetsAt: null, awaitingOwner: false, settled: false, blocked: false, landed: null, ready: null });
  assert.equal(W.signalsFromTail('All pushed.').awaitingOwner, false);
  assert.equal(W.signalsFromTail('Want me to continue?').awaitingOwner, true);
  assert.equal(W.signalsFromTail('Usage limit reached').limit, true);
});

test('a thread that says nothing is left to do is resumed at the merged rate: once a day', () => {
  const s = sess();
  const settled = 'No action needed on that message. K1 itself has not changed.';
  assert.equal(W.signalsFromTail(settled).settled, true);
  assert.deepEqual([tailed(s, settled).action, tailed(s, settled).code], ['resume', 'IDLE']);
  const used = { [s.sessionId]: { resumes: [new Date(NOW.getTime() - 600 * 60000).toISOString()] } };
  const r = tailed(s, settled, { state: used });
  assert.deepEqual([r.action, r.code], ['hold', 'CAP']);
  assert.match(r.reason, /nothing was left/);
  const busy = sess();
  assert.equal(tailed(busy, 'Pushed a step.', { state: { [busy.sessionId]: { resumes: [new Date(NOW.getTime() - 600 * 60000).toISOString()] } } }).action, 'resume');
});

test('the prompt clears old tails first, so a stale tail is never read as current', () => {
  const p = W.buildPrompt(W.loadRegistry(), 'cheaper-web');
  assert.match(p, /mkdir -p \S+\/cheaper-web\/tails && rm -f \S+\/cheaper-web\/tails\/\*\.txt/);
});

test('the prompt reads enough events to get past the trailing result line', () => {
  assert.match(W.buildPrompt(W.loadRegistry(), 'cheaper-app'), /list_events with limit 8/);
});

test('ptStamp is Pacific, minute precision, one shape', () => {
  assert.equal(W.ptStamp(new Date('2026-12-21T03:05:00Z')), '2026-12-20 19:05 PT');
  assert.equal(W.ptStamp(new Date('2026-07-01T07:00:00Z')), '2026-07-01 00:00 PT');
});

test('formatLogLines logs holds and resumes only, labels report mode would-resume, and cannot be split by a pipe in a title', () => {
  const at = new Date('2026-12-21T03:05:00Z');
  const rows = [
    { action: 'resume', repo: 'cheaper-app', sessionId: 'local_a', title: 'A | B\nC', code: 'IDLE', reason: 'idle 40 min' },
    { action: 'hold', repo: 'cheaper-web', sessionId: 'local_b', title: 'T', code: 'NEEDS_INPUT', reason: 'waiting' },
    { action: 'skip', repo: 'cheaper-app', sessionId: 'local_c', title: 'W', code: 'WATCHER', reason: 'x' },
    { action: 'leave', repo: 'cheaper-app', sessionId: 'local_d', title: 'W', code: 'WORKING', reason: 'x' },
    { action: 'inspect', repo: 'cheaper-app', sessionId: 'local_e', title: 'W', code: 'NEEDS_TAIL', reason: 'x' },
  ];
  const report = W.formatLogLines(rows, 'report', at);
  assert.equal(report.length, 2);
  assert.equal(report[0], '2026-12-20 19:05 PT | cheaper-app | local_a | A B C | would-resume | IDLE | idle 40 min');
  assert.match(report[1], /\| hold \| NEEDS_INPUT \|/);
  assert.match(W.formatLogLines(rows, 'resume', at)[0], /\| resume \| IDLE \|/);
  for (const l of report) assert.equal(l.split(' | ').length, 7, 'seven fields, every line');
  assert.deepEqual(W.formatLogLines([], 'resume', at), []);
});

test('classify --log appends the lines itself; without --log it writes nothing; leave and skip never reach the log', () => {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'wd-log-'));
  const reg = path.join(dir, 'r.json');
  const logPath = path.join(dir, 'sub', 'log.md');
  fs.writeFileSync(reg, JSON.stringify({ mode: 'report', statePath: path.join(dir, 'state.json'), logPath, sessions: {} }));
  const f = path.join(dir, 's.tsv');
  const row = (id, state, run, mins, title) => [id, state, run, 'true', 'false', minsAgo(mins), '-', WEB, title].join('\t');
  fs.writeFileSync(f, [row('local_a', 'idle', 'false', 120, 'Stopped'), row('local_b', 'needs_input', 'false', 120, 'Waiting'),
    row('local_c', 'working', 'true', 1, 'Busy'), row('local_d', 'idle', 'false', 120, 'Cheaper web thread watchdog')].join('\n') + '\n');
  const tails = path.join(dir, 'tails'); fs.mkdirSync(tails);
  fs.writeFileSync(path.join(tails, 'local_a.txt'), 'Pushed a step.');
  const io = { log: () => {}, err: () => {}, stdin: () => '' };
  const base = ['classify', '--repo', 'cheaper-web', '--sessions', f, '--tails', tails, '--registry', reg, '--now', NOW.toISOString()];
  W.main(base, io);
  assert.equal(fs.existsSync(logPath), false, 'no --log, no log');
  W.main([...base, '--log'], io);
  const lines = fs.readFileSync(logPath, 'utf8').trim().split('\n');
  assert.equal(lines.length, 2);
  assert.match(lines[0], /\| local_a \| Stopped \| would-resume \| IDLE \|/);
  assert.match(lines[1], /\| local_b \| Waiting \| hold \| NEEDS_INPUT \|/);
  W.main([...base, '--log'], io);
  assert.equal(fs.readFileSync(logPath, 'utf8').trim().split('\n').length, 4, 'appends, never overwrites');
  fs.rmSync(dir, { recursive: true });
});

test('the prompt ends with one FINAL classify that writes the log, and never asks the model to format it', () => {
  for (const mode of ['report', 'resume']) {
    const p = W.buildPrompt({ ...W.loadRegistry(), mode }, 'cheaper-web');
    assert.match(p, /classify --repo cheaper-web --sessions \S+ --tails \S+ --log/);
    assert.match(p, /Do not write the log yourself/);
    assert.doesNotMatch(p, /Append one line per session/);
  }
});

test('parseReset reads ISO, "Dec 22 at 10am", and "at 3:30pm"', () => {
  const at = new Date('2026-12-21T12:00:00');
  assert.equal(W.parseReset('resets 2026-12-22T10:00:00Z', at).toISOString(), '2026-12-22T10:00:00.000Z');
  const md = W.parseReset('limit hit, resets Dec 22 at 10am', at);
  assert.deepEqual([md.getMonth(), md.getDate(), md.getHours()], [11, 22, 10]);
  const t = W.parseReset('resets at 3:30pm', at);
  assert.deepEqual([t.getHours(), t.getMinutes()], [15, 30]);
  assert.equal(W.parseReset('nothing here', at), null);
});

test('parseSessions reads TSV, JSON and rejects short lines', () => {
  const line = ['local_a', 'idle', 'false', 'true', 'false', minsAgo(90), 'MERGED', APP, 'A title'].join('\t');
  const [s] = W.parseSessions(`# header\n${line}\n`);
  assert.deepEqual([s.sessionId, s.isRunning, s.live, s.prState, s.title], ['local_a', false, true, 'MERGED', 'A title']);
  assert.equal(W.parseSessions('[{"sessionId":"x"}]')[0].sessionId, 'x');
  assert.equal(W.parseSessions(['l', 'idle', 'false', 'true', 'false', 'x', '-', APP, 't'].join('\t'))[0].prState, undefined);
  assert.throws(() => W.parseSessions('a\tb\tc'), /9 tab-separated/);
});

test('the shipped registry loads, is in a valid mode, never-lists the stopped paid-tier thread and holds the coordinator thread', () => {
  const cfg = W.loadRegistry();
  assert.ok(['report', 'resume'].includes(cfg.mode));
  assert.equal(cfg.sessions['local_0d587ff2-ff37-4dde-830d-8263fb3389f0'].policy, 'never');
  assert.equal(cfg.sessions['local_f3f1046a-cf15-49da-a222-6787ba1f9849'].policy, 'ask');
  assert.ok(Object.keys(cfg.sessions).length >= 2);
});

test('the shipped registry in resume mode generates a prompt that sends and records, and in report mode one that does not', () => {
  const cfg = W.loadRegistry();
  const resume = W.buildPrompt({ ...cfg, mode: 'resume' }, 'cheaper-app');
  const report = W.buildPrompt({ ...cfg, mode: 'report' }, 'cheaper-app');
  assert.match(resume, /record --session/);
  assert.doesNotMatch(report, /record --session/);
  assert.match(W.buildPrompt(cfg, 'cheaper-app'), new RegExp('MODE: ' + cfg.mode));
});

test('the coordinator thread is held even when stopped and not asking a question', () => {
  const id = 'local_f3f1046a-cf15-49da-a222-6787ba1f9849';
  const s = sess({ sessionId: id });
  const r = W.classify({ sessions: [s], registry: W.loadRegistry(), tails: { [id]: 'Dev is in sync.' }, now: NOW })[0];
  assert.deepEqual([r.action, r.code], ['hold', 'POLICY_ASK']);
});

test('the registry loader rejects a bad mode, id, policy, and a policy with no reason', () => {
  const tmp = fs.mkdtempSync(path.join(os.tmpdir(), 'wd-'));
  const write = (o) => { const p = path.join(tmp, 'r.json'); fs.writeFileSync(p, JSON.stringify(o)); return p; };
  const good = 'local_0d587ff2-ff37-4dde-830d-8263fb3389f0';
  assert.throws(() => W.loadRegistry(write({ mode: 'x', sessions: {} })), /mode/);
  assert.throws(() => W.loadRegistry(write({ mode: 'report', sessions: { nope: { policy: 'auto' } } })), /bad session id/);
  assert.throws(() => W.loadRegistry(write({ mode: 'report', sessions: { [good]: { policy: 'bogus' } } })), /bad policy/);
  assert.throws(() => W.loadRegistry(write({ mode: 'report', sessions: { [good]: { policy: 'never' } } })), /needs a reason/);
  fs.rmSync(tmp, { recursive: true });
});

test('the prompt names the mode, the script, the owner-protection rules, and sends nothing in report mode', () => {
  const cfg = { ...W.loadRegistry(), mode: 'report' };
  const p = W.buildPrompt(cfg, 'cheaper-web');
  assert.match(p, /MODE: report/);
  assert.match(p, /send NO messages/);
  assert.ok(!p.includes('send_message (at most one message'), 'report mode has no send step');
  assert.match(p, /classify --repo cheaper-web/);
  assert.match(p, /Never answer for the owner/);
  assert.match(p, /Never create a session/);
  const r = W.buildPrompt({ ...cfg, mode: 'resume' }, 'cheaper-web');
  assert.match(r, /MODE: resume/);
  assert.ok(r.includes(W.RESUME_MESSAGE));
  assert.match(r, /record --session/);
});

test('install writes one SKILL.md per repo; check passes, then fails on a stale file', () => {
  const home = fs.mkdtempSync(path.join(os.tmpdir(), 'wd-home-'));
  const out = [];
  const io = { log: (m) => out.push(m), err: () => {}, stdin: () => '' };
  assert.equal(W.main(['install', '--repo', 'all', '--home', home], io), 0);
  for (const r of W.REPOS) assert.ok(fs.existsSync(path.join(home, '.claude/scheduled-tasks', `${r}-thread-watchdog`, 'SKILL.md')));
  assert.equal(W.main(['check', '--repo', 'all', '--home', home], io), 0);
  fs.appendFileSync(path.join(home, '.claude/scheduled-tasks/cheaper-web-thread-watchdog/SKILL.md'), 'drift');
  assert.equal(W.main(['check', '--repo', 'all', '--home', home], io), 1);
  fs.rmSync(home, { recursive: true });
});

test('classify end to end through main: sessions file in, one JSON line per session out', () => {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'wd-e2e-'));
  const reg = path.join(dir, 'r.json');
  fs.writeFileSync(reg, JSON.stringify({ mode: 'report', statePath: path.join(dir, 'state.json'), sessions: {} }));
  const f = path.join(dir, 's.tsv');
  fs.writeFileSync(f, ['local_a', 'idle', 'false', 'true', 'false', minsAgo(120), '-', WEB, 'A thread'].join('\t') + '\n');
  const out = [];
  const code = W.main(['classify', '--repo', 'cheaper-web', '--sessions', f, '--registry', reg, '--now', NOW.toISOString()],
    { log: (m) => out.push(JSON.parse(m)), err: () => {}, stdin: () => '' });
  assert.equal(code, 0);
  assert.deepEqual(out.map((r) => [r.action, r.code, r.mode]), [['inspect', 'NEEDS_TAIL', 'report']]);
  const tails = path.join(dir, 'tails'); fs.mkdirSync(tails);
  fs.writeFileSync(path.join(tails, 'local_a.txt'), 'Pushed. Next: the route.');
  const out2 = [];
  W.main(['classify', '--repo', 'cheaper-web', '--sessions', f, '--tails', tails, '--registry', reg, '--now', NOW.toISOString()],
    { log: (m) => out2.push(JSON.parse(m)), err: () => {}, stdin: () => '' });
  assert.deepEqual(out2.map((r) => r.action), ['resume']);
  W.main(['record', '--session', 'local_a', '--registry', reg, '--now', minsAgo(10)], { log: () => {}, err: () => {}, stdin: () => '' });
  const out3 = [];
  W.main(['classify', '--repo', 'cheaper-web', '--sessions', f, '--tails', tails, '--registry', reg, '--now', NOW.toISOString()],
    { log: (m) => out3.push(JSON.parse(m)), err: () => {}, stdin: () => '' });
  assert.deepEqual(out3.map((r) => r.code), ['GAP'], 'a recorded resume spaces the next one out');
  fs.rmSync(dir, { recursive: true });
});

// ---- Memory ceiling and pacing (2026-12-21): restart dead threads, but never as a herd ----

const ROOM = (slots, over = {}) => ({ ok: true, slots, footprint_gb: 30.5, ceiling_gb: 32, reserved_gb: 0, free_gb: 1.5, cost_gb: 0.5, ...over });
const PUSHED = 'Pushed a step.';

/** n failed threads (idle 5, 10, ...) and n idle threads (idle 120, 150, ...), none with a process. */
function stopped(n) {
  const sessions = [];
  for (let i = 0; i < n; i += 1) sessions.push(sess({ state: 'failed', live: false, lastActivityAt: minsAgo(5 * (i + 1)) }));
  for (let i = 0; i < n; i += 1) sessions.push(sess({ live: false, lastActivityAt: minsAgo(120 + 30 * i) }));
  const tails = Object.fromEntries(sessions.map((s) => [s.sessionId, PUSHED]));
  return { sessions, tails };
}
const run = (input, extra = {}) => W.classify({ registry: REG, now: NOW, ...input, ...extra });
const by = (rows, action) => rows.filter((r) => r.action === action);

test('a session whose process is gone is restarted by a message, not skipped (all 101 failed threads were in this state)', () => {
  const dead = sess({ state: 'failed', live: false, lastActivityAt: minsAgo(5) });
  const r = tailed(dead, PUSHED);
  assert.deepEqual([r.action, r.code, r.restart, r.failed], ['resume', 'FAILED', true, true]);
  assert.match(r.reason, /restarts it/);
  const idleDead = sess({ live: false });
  assert.equal(one(idleDead).action, 'inspect');
  assert.equal(tailed(idleDead, PUSHED).restart, true);
  assert.equal(tailed(sess(), PUSHED).restart, false, 'a thread with a process is not a restart');
});

test('a dead thread is still held when it hit a usage limit or asks the owner: restarting is not a licence to answer for them', () => {
  const limit = tailed(sess({ live: false }), 'Rate limit reached. resets 2026-12-21T17:00:00Z');
  assert.deepEqual([limit.action, limit.code], ['hold', 'LIMITED']);
  const asks = tailed(sess({ live: false }), 'Which seam should I apply?');
  assert.deepEqual([asks.action, asks.code], ['hold', 'AWAITING_OWNER']);
});

test('with room for 3, exactly 3 resume, failed threads first and the longest stopped first; the rest are deferred as BUDGET', () => {
  const { sessions, tails } = stopped(4);
  const rows = run({ sessions, tails, capacity: ROOM(3) });
  const resumed = by(rows, 'resume');
  assert.equal(resumed.length, 3);
  assert.ok(resumed.every((r) => r.failed), 'failed threads outrank idle ones');
  assert.deepEqual(resumed.map((r) => r.idleMin).sort((a, b) => b - a), [20, 15, 10], 'the longest-stopped failures go first');
  const deferred = by(rows, 'defer');
  assert.equal(deferred.length, 5);
  assert.ok(deferred.every((r) => r.code === 'BUDGET'));
  assert.match(deferred[0].reason, /30\.5 of 32 GB/);
  assert.match(deferred[0].reason, /room for 3 more session/);
});

test('with no room, nothing is resumed and no transcript is even read', () => {
  const { sessions, tails } = stopped(3);
  const noTails = run({ sessions, capacity: ROOM(0) });
  assert.equal(by(noTails, 'inspect').length, 0);
  assert.equal(by(noTails, 'defer').length, 6);
  assert.ok(by(noTails, 'defer').every((r) => r.code === 'BUDGET' && /not read until there is room/.test(r.reason)));
  const withTails = run({ sessions, tails, capacity: ROOM(0) });
  assert.equal(by(withTails, 'resume').length, 0);
  assert.equal(by(withTails, 'defer').length, 6);
});

test('a burst of stopped threads is capped per run even when memory is plentiful (RUN_CAP), and the cap is configurable', () => {
  const { sessions, tails } = stopped(6);
  const rows = run({ sessions, tails, capacity: ROOM(40) });
  assert.equal(by(rows, 'resume').length, 6, 'default maxResumesPerRun');
  assert.equal(by(rows, 'defer').length, 6);
  assert.ok(by(rows, 'defer').every((r) => r.code === 'RUN_CAP'));
  const two = run({ sessions, tails, capacity: ROOM(40), registry: { ...REG, defaults: { ...REG.defaults, maxResumesPerRun: 2 } } });
  assert.equal(by(two, 'resume').length, 2);
});

test('transcript reads are capped per run too, so 30 failed threads cost 12 reads, not 30', () => {
  const sessions = Array.from({ length: 30 }, (_, i) => sess({ state: 'failed', live: false, lastActivityAt: minsAgo(5 + i) }));
  const rows = run({ sessions, capacity: ROOM(40) });
  assert.equal(by(rows, 'inspect').length, 12);
  assert.equal(by(rows, 'defer').length, 18);
  assert.ok(by(rows, 'defer').every((r) => r.code === 'INSPECT_CAP'));
});

test('an unmeasured machine (ok:false) gets a lower per-run cap, never zero and never the full cap; null means nobody asked and gets the plain cap', () => {
  const { sessions, tails } = stopped(4);
  const rows = run({ sessions, tails, capacity: { ok: false, error: 'no app', slots: null } });
  assert.equal(by(rows, 'resume').length, 2);
  assert.equal(by(rows, 'defer').length, 6);
  assert.ok(by(rows, 'defer').every((r) => /could not be measured/.test(r.reason)));
  const unasked = run({ sessions, tails, capacity: null });
  assert.equal(by(unasked, 'resume').length, 6, 'report mode or --no-budget: only the plain per-run cap');
  assert.ok(by(unasked, 'defer').every((r) => r.code === 'RUN_CAP' && !/could not be measured/.test(r.reason)));
});

test('who resumes does not depend on the order the sessions arrive in', () => {
  const { sessions, tails } = stopped(5);
  const ids = (list) => by(run({ sessions: list, tails, capacity: ROOM(4) }), 'resume').map((r) => r.sessionId).sort();
  assert.equal(ids(sessions).length, 4);
  assert.deepEqual(ids(sessions), ids([...sessions].reverse()));
});

test('defer rows are logged, so the owner can see what is waiting for room', () => {
  const rows = [{ action: 'defer', deferredFrom: 'resume', repo: 'cheaper-app', sessionId: 'local_a', title: 'T', code: 'BUDGET', reason: 'memory ceiling: x' }];
  const lines = W.formatLogLines(rows, 'resume', NOW);
  assert.equal(lines.length, 1);
  assert.match(lines[0], /\| defer \| BUDGET \| memory ceiling: x$/);
});

test('a deferred transcript read is not logged: 30 unread failed threads add no lines, a wanted resume that waits adds one', () => {
  const sessions = Array.from({ length: 30 }, (_, i) => sess({ state: 'failed', live: false, lastActivityAt: minsAgo(5 + i) }));
  const unread = run({ sessions, capacity: ROOM(40) });
  assert.ok(by(unread, 'defer').length >= 18, 'control: there are deferred reads that must not be logged');
  assert.deepEqual(W.formatLogLines(unread, 'resume', NOW), []);
  const { sessions: wanted, tails } = stopped(4);
  const lines = W.formatLogLines(run({ sessions: wanted, tails, capacity: ROOM(2) }), 'resume', NOW);
  assert.equal(lines.filter((l) => /\| resume \|/.test(l)).length, 2);
  assert.equal(lines.filter((l) => /\| defer \| BUDGET \|/.test(l)).length, 6);
});

test('both classify passes ask for the budget, and the prompt says what defer and restart mean', () => {
  for (const mode of ['report', 'resume']) {
    const p = W.buildPrompt({ ...W.loadRegistry(), mode }, 'cheaper-app');
    assert.match(p, /classify --repo cheaper-app --sessions \S+ --budget\b/);
    assert.match(p, /classify --repo cheaper-app --sessions \S+ --tails \S+ --log --budget/);
    assert.match(p, /list_sessions with limit 200/);
    assert.match(p, /"defer" is neither messaged nor read/);
  }
  assert.match(W.buildPrompt({ ...W.loadRegistry(), mode: 'resume' }, 'cheaper-app'), /"restart": true has no running process/);
});

test('classify --capacity through main defers what does not fit, and the log says so', () => {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'wd-cap-'));
  const reg = path.join(dir, 'r.json');
  const logPath = path.join(dir, 'log.md');
  fs.writeFileSync(reg, JSON.stringify({ mode: 'resume', statePath: path.join(dir, 'state.json'), logPath, defaults: { ownerHeadroomSlots: 0 }, sessions: {} }));
  const f = path.join(dir, 's.tsv');
  const ids = ['local_a', 'local_b', 'local_c'];
  fs.writeFileSync(f, ids.map((id) => [id, 'failed', 'false', 'false', 'false', minsAgo(5), '-', APP, `T ${id}`].join('\t')).join('\n') + '\n');
  const tails = path.join(dir, 'tails'); fs.mkdirSync(tails);
  for (const id of ids) fs.writeFileSync(path.join(tails, `${id}.txt`), PUSHED);
  fs.writeFileSync(path.join(dir, 'cap.json'), JSON.stringify(ROOM(1)));
  const out = [];
  const code = W.main(['classify', '--repo', 'cheaper-app', '--sessions', f, '--tails', tails, '--registry', reg, '--now', NOW.toISOString(),
    '--capacity', path.join(dir, 'cap.json'), '--log'], { log: (m) => out.push(JSON.parse(m)), err: () => {}, stdin: () => '' });
  assert.equal(code, 0);
  assert.deepEqual(out.map((r) => r.action).sort(), ['defer', 'defer', 'resume']);
  const lines = fs.readFileSync(logPath, 'utf8').trim().split('\n');
  assert.equal(lines.filter((l) => /\| resume \| FAILED \|/.test(l)).length, 1);
  assert.equal(lines.filter((l) => /\| defer \| BUDGET \|/.test(l)).length, 2);
  fs.rmSync(dir, { recursive: true });
});

test('contract with the real budget script: the watchdog reads its check output and reserves exactly what it resumes', (t) => {
  const py = spawnSync('python3', ['--version'], { encoding: 'utf8' });
  if (py.status !== 0 || process.platform === 'win32') return t.skip('needs python3 and POSIX file locks');
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'wd-contract-'));
  const env = { SESSION_BUDGET_STATE: path.join(dir, 'budget'), SESSION_BUDGET_FAKE_FOOTPRINT_GB: '31', SESSION_BUDGET_GB: '32', SESSION_BUDGET_COST_GB: '0.5' };
  const saved = Object.fromEntries(Object.keys(env).map((k) => [k, process.env[k]]));
  Object.assign(process.env, env);
  try {
    const reg = path.join(dir, 'r.json');
    fs.writeFileSync(reg, JSON.stringify({ mode: 'resume', statePath: path.join(dir, 'state.json'), logPath: path.join(dir, 'log.md'), defaults: { ownerHeadroomSlots: 0 }, sessions: {} }));
    const f = path.join(dir, 's.tsv');
    const ids = ['local_a', 'local_b', 'local_c', 'local_d', 'local_e'];
    fs.writeFileSync(f, ids.map((id) => [id, 'failed', 'false', 'false', 'false', minsAgo(5), '-', APP, `T ${id}`].join('\t')).join('\n') + '\n');
    const tails = path.join(dir, 'tails'); fs.mkdirSync(tails);
    for (const id of ids) fs.writeFileSync(path.join(tails, `${id}.txt`), PUSHED);
    // No --budget flag anywhere: resume mode must ask the budget by itself, because the installed prompts predate the flag.
    const base = ['classify', '--repo', 'cheaper-app', '--sessions', f, '--tails', tails, '--registry', reg, '--now', NOW.toISOString()];
    const pass = (extra = []) => { const o = []; W.main([...base, ...extra], { log: (m) => o.push(JSON.parse(m)), err: () => {}, stdin: () => '' }); return o; };
    const peek = () => JSON.parse(spawnSync('python3', [BUDGET, 'check', '--json'], { encoding: 'utf8' }).stdout);
    const first = pass();
    assert.equal(by(first, 'resume').length, 2, '31 of 32 GB used, 0.5 GB per start: room for 2');
    assert.equal(by(first, 'defer').length, 3);
    assert.equal(peek().reserved_gb, 0, 'a pass without --log only reads');
    assert.equal(by(pass(['--log']), 'resume').length, 2);
    assert.equal(peek().reserved_gb, 1, 'the final pass reserved 2 x 0.5 GB');
    assert.equal(by(pass(['--log']), 'resume').length, 0, 'a second run sees the reservation and resumes nothing more');
    assert.equal(by(pass(['--no-budget']), 'resume').length, 5, '--no-budget opts out of the memory check');
    const regReport = path.join(dir, 'rr.json');
    fs.writeFileSync(regReport, JSON.stringify({ mode: 'report', statePath: path.join(dir, 'state.json'), logPath: path.join(dir, 'log.md'), defaults: { ownerHeadroomSlots: 0 }, sessions: {} }));
    const o = [];
    W.main(['classify', '--repo', 'cheaper-app', '--sessions', f, '--tails', tails, '--registry', regReport, '--now', NOW.toISOString()],
      { log: (m) => o.push(JSON.parse(m)), err: () => {}, stdin: () => '' });
    assert.equal(by(o, 'resume').length, 5, 'report mode sends nothing, so it does not ask for room unless told to');
  } finally {
    for (const [k, v] of Object.entries(saved)) { if (v === undefined) delete process.env[k]; else process.env[k] = v; }
    fs.rmSync(dir, { recursive: true });
  }
});

test('the owner always keeps headroom: with the built-in 4 slots held back, room for 6 resumes 2 and room for 4 resumes none', () => {
  const { sessions, tails } = stopped(3);
  const noPacing = { defaults: { idleMinutes: 30, maxResumesPerDay: 3, mergedMaxResumesPerDay: 1, minGapMinutes: 60 }, sessions: {} };
  assert.equal(by(run({ sessions, tails, capacity: ROOM(6), registry: noPacing }), 'resume').length, 2);
  const none = run({ sessions, tails, capacity: ROOM(4), registry: noPacing });
  assert.equal(by(none, 'resume').length, 0);
  assert.match(by(none, 'defer')[0].reason, /4 of them kept free for the owner/);
});

test('a swapping Mac reads as no room, and the reason says so', () => {
  const { sessions, tails } = stopped(2);
  const rows = run({ sessions, tails, capacity: ROOM(0, { swapping: true }) });
  assert.equal(by(rows, 'defer').length, 4);
  assert.ok(by(rows, 'defer').every((r) => /the Mac is swapping/.test(r.reason)));
});

test('transcript reads rotate: threads read recently go to the back, so held threads cannot starve the rest', () => {
  const sessions = Array.from({ length: 30 }, (_, i) => sess({ state: 'failed', live: false, lastActivityAt: minsAgo(5 + i) }));
  const top12 = sessions.slice(-12); // longest stopped = highest priority
  const picked = (state) => new Set(by(run({ sessions, capacity: ROOM(40), state }), 'inspect').map((r) => r.sessionId));
  const first = picked({});
  assert.ok(top12.every((s) => first.has(s.sessionId)), 'control: with no history the top 12 by priority are the ones read');
  const history = Object.fromEntries(top12.map((s) => [s.sessionId, { inspectedAt: minsAgo(10) }]));
  const second = picked(history);
  assert.equal(second.size, 12);
  assert.ok(top12.every((s) => !second.has(s.sessionId)), 'the ones read last run wait their turn');
});

test('the final pass records which transcripts it read, and only those', () => {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'wd-rot-'));
  const statePath = path.join(dir, 'state.json');
  const reg = path.join(dir, 'r.json');
  fs.writeFileSync(reg, JSON.stringify({ mode: 'report', statePath, logPath: path.join(dir, 'log.md'), sessions: {} }));
  const f = path.join(dir, 's.tsv');
  fs.writeFileSync(f, ['local_a', 'local_b'].map((id) => [id, 'failed', 'false', 'false', 'false', minsAgo(5), '-', APP, `T ${id}`].join('\t')).join('\n') + '\n');
  const tails = path.join(dir, 'tails'); fs.mkdirSync(tails);
  fs.writeFileSync(path.join(tails, 'local_a.txt'), PUSHED);
  const args = ['classify', '--repo', 'cheaper-app', '--sessions', f, '--tails', tails, '--registry', reg, '--now', NOW.toISOString()];
  const io = { log: () => {}, err: () => {}, stdin: () => '' };
  W.main(args, io);
  assert.equal(fs.existsSync(statePath), false, 'a pass without --log writes nothing');
  W.main([...args, '--log'], io);
  const st = JSON.parse(fs.readFileSync(statePath, 'utf8'));
  assert.equal(st.local_a.inspectedAt, NOW.toISOString());
  assert.equal(st.local_b, undefined);
  fs.rmSync(dir, { recursive: true });
});

test('the shipped registry states the pacing defaults the doc quotes', () => {
  const cfg = W.loadRegistry();
  for (const k of ['maxResumesPerRun', 'maxInspectPerRun', 'maxResumesUnmeasured', 'ownerHeadroomSlots']) assert.equal(cfg.defaults[k], W.DEFAULTS[k], k);
});

// ---- Land and archive (2026-12-21): git evidence on real temporary repositories ----

const GIT_ENV = { ...process.env, GIT_CONFIG_GLOBAL: '/dev/null', GIT_CONFIG_NOSYSTEM: '1', GIT_TERMINAL_PROMPT: '0',
  GIT_AUTHOR_NAME: 't', GIT_AUTHOR_EMAIL: 't@t', GIT_COMMITTER_NAME: 't', GIT_COMMITTER_EMAIL: 't@t' };
function git(cwd, ...args) {
  const r = spawnSync('git', ['-C', cwd, '-c', 'commit.gpgsign=false', '-c', 'core.hooksPath=/dev/null', ...args], { encoding: 'utf8', env: GIT_ENV });
  assert.equal(r.status, 0, `git ${args.join(' ')} in ${cwd}: ${r.stderr}`);
  return r.stdout.trim();
}
/** A bare origin on `dev`, the shared checkout <tmp>/ownasquare.com/cheaper-app, and linked worktrees under its .claude/worktrees. */
function repoFixture() {
  const base = fs.realpathSync(fs.mkdtempSync(path.join(os.tmpdir(), 'wd-git-')));
  const origin = path.join(base, 'origin.git');
  const main = path.join(base, 'ownasquare.com', 'cheaper-app');
  fs.mkdirSync(main, { recursive: true });
  git(base, 'init', '--bare', origin);
  git(origin, 'symbolic-ref', 'HEAD', 'refs/heads/dev');
  git(main, 'init');
  git(main, 'symbolic-ref', 'HEAD', 'refs/heads/dev');
  git(main, 'remote', 'add', 'origin', origin);
  fs.writeFileSync(path.join(main, '.git', 'info', 'exclude'), '.claude/\n');
  fs.writeFileSync(path.join(main, 'a.txt'), 'one\n');
  git(main, 'add', 'a.txt');
  git(main, 'commit', '-m', 'base');
  git(main, 'push', 'origin', 'dev');
  return {
    base, origin, main,
    wt(name) { const p = path.join(main, '.claude', 'worktrees', name); git(main, 'worktree', 'add', '-b', `claude/${name}`, p, 'origin/dev'); return p; },
    commit(cwd, file, text) { fs.writeFileSync(path.join(cwd, file), text); git(cwd, 'add', file); git(cwd, 'commit', '-m', `edit ${file}`); return git(cwd, 'rev-parse', 'HEAD'); },
    push(cwd) { git(cwd, 'push', 'origin', 'HEAD:dev'); },
    devTip() { return git(main, 'rev-parse', 'origin/dev'); },
    clean() { fs.rmSync(base, { recursive: true, force: true }); },
  };
}
const fixtures = [];
function fxNew() { const f = repoFixture(); fixtures.push(f); return f; }
test.after(() => fixtures.forEach((f) => f.clean()));
const stoppedIn = (cwd, over = {}) => sess({ cwd, ...over }); // idle 120 minutes, state idle
const evidenceOf = (sessions, extra = {}) => W.collectEvidence({ sessions, registry: REG, now: NOW, ...extra });

test('archive evidence: a clean worktree whose own commits are all in origin/dev is archived, and the line says why', () => {
  const fx = fxNew();
  const w = fx.wt('landed');
  fx.commit(w, 'f1.txt', 'x');
  fx.push(w);
  const s = stoppedIn(w);
  const ev = evidenceOf([s])[s.sessionId];
  assert.equal(ev.archive, true, ev.line);
  assert.match(ev.line, /worktree clean; 0 commit\(s\) ahead of origin\/dev; HEAD [0-9a-f]+, origin\/dev [0-9a-f]+; 1 own commit\(s\)/);
  const row = one(s, { evidence: { [s.sessionId]: ev } });
  assert.deepEqual([row.action, row.code, row.reason], ['archive', 'LANDED', ev.line]);
});

test('archive evidence: commits that are not in origin/dev keep the thread', () => {
  const fx = fxNew();
  const w = fx.wt('unlanded');
  fx.commit(w, 'f2.txt', 'x');
  const s = stoppedIn(w);
  const ev = evidenceOf([s])[s.sessionId];
  assert.equal(ev.archive, false);
  assert.match(ev.line, /1 of 1 commit\(s\) ahead of origin\/dev are not in it/);
  assert.equal(one(s, { evidence: { [s.sessionId]: ev } }).action, 'inspect');
});

test('archive evidence: a dirty worktree is kept, untracked files included', () => {
  const fx = fxNew();
  const w = fx.wt('dirty');
  fx.commit(w, 'f3.txt', 'x');
  fx.push(w);
  fs.writeFileSync(path.join(w, 'scratch.txt'), 'untracked');
  const s = stoppedIn(w);
  assert.match(evidenceOf([s])[s.sessionId].line, /uncommitted or untracked/);
  fs.rmSync(path.join(w, 'scratch.txt'));
  assert.equal(evidenceOf([s])[s.sessionId].archive, true, 'control: clean again, so it is archived');
  fs.appendFileSync(path.join(w, 'f3.txt'), 'y');
  assert.match(evidenceOf([s])[s.sessionId].line, /uncommitted or untracked/);
});

test('archive evidence: a worktree with no commit of its own is kept, flagged never-started, and its resume row carries the flag', () => {
  const fx = fxNew();
  const w = fx.wt('never');
  const s = stoppedIn(w, { state: 'failed', lastActivityAt: minsAgo(5) });
  const ev = evidenceOf([s])[s.sessionId];
  assert.deepEqual([ev.archive, ev.neverStarted, ev.markerCandidate], [false, true, true]);
  const row = tailed(s, PUSHED, { evidence: { [s.sessionId]: ev } });
  assert.deepEqual([row.action, row.neverStarted], ['resume', true]);
  assert.ok(W.resumeMessageFor(row).includes(W.NEVER_STARTED_NOTE));
  assert.equal(W.resumeMessageFor({ neverStarted: false }), W.RESUME_MESSAGE);
  assert.match(W.NEVER_STARTED_NOTE, /your task was never started: do it first, then land/);
});

test('archive evidence: a single-commit squash or rebase merge counts as landed (git cherry), a multi-commit squash does not', () => {
  const fx = fxNew();
  const one1 = fx.wt('squash');
  fx.commit(one1, 'sq.txt', 'squashed');
  git(fx.main, 'merge', '--ff-only', 'origin/dev');
  git(fx.main, 'merge', '--squash', 'claude/squash');
  git(fx.main, 'commit', '-m', 'squash of claude/squash');
  git(fx.main, 'push', 'origin', 'dev');
  assert.equal(git(one1, 'rev-list', '--count', 'origin/dev..HEAD'), '1', 'control: by ancestry the commit is NOT in origin/dev');
  const s = stoppedIn(one1);
  const ev = evidenceOf([s])[s.sessionId];
  assert.equal(ev.archive, true, ev.line);
  assert.match(ev.line, /1 commit\(s\) ahead of origin\/dev \(all patch-equivalent\)/);
  const two = fx.wt('multi');
  fx.commit(two, 'm1.txt', 'one');
  fx.commit(two, 'm2.txt', 'two');
  git(fx.main, 'merge', '--ff-only', 'origin/dev');
  git(fx.main, 'merge', '--squash', 'claude/multi');
  git(fx.main, 'commit', '-m', 'squash of claude/multi');
  git(fx.main, 'push', 'origin', 'dev');
  const m = stoppedIn(two);
  const mev = evidenceOf([m])[m.sessionId];
  assert.equal(mev.archive, false);
  assert.match(mev.line, /2 of 2 commit\(s\) ahead of origin\/dev are not in it/);
});

test('archive evidence: a git error keeps the thread, and a failed fetch keeps every thread under that repository', () => {
  const fx = fxNew();
  const w = fx.wt('errors');
  fx.commit(w, 'e1.txt', 'x');
  fx.push(w);
  const s = stoppedIn(w);
  assert.equal(evidenceOf([s])[s.sessionId].archive, true, 'control: the same worktree archives with a working git');
  const broken = (cwd, args) => (args[0] === 'rev-list' && args[1] === '--count' ? { ok: false, status: 128, out: '', err: 'boom' } : W.runGit(cwd, args));
  const ev = evidenceOf([s], { git: broken })[s.sessionId];
  assert.equal(ev.archive, false);
  assert.match(ev.line, /git could not prove it landed \(rev-list: boom\)/);
  const timedOut = (cwd, args) => (args[0] === 'status' ? { ok: false, status: null, out: '', err: 'ETIMEDOUT' } : W.runGit(cwd, args));
  assert.match(evidenceOf([s], { git: timedOut })[s.sessionId].line, /ETIMEDOUT/);
  const noFetch = (cwd, args) => (args.includes('fetch') ? { ok: false, status: 128, out: '', err: 'could not read from remote' } : W.runGit(cwd, args));
  const s2 = stoppedIn(fx.wt('errors2'));
  for (const [id, e] of Object.entries(evidenceOf([s, s2], { git: noFetch }))) {
    assert.equal(e.archive, false, id);
    assert.match(e.line, /git fetch origin dev failed \(could not read from remote\)/);
  }
});

test('archive evidence: one fetch per repository, however many threads it holds', () => {
  const a = fxNew();
  const b = fxNew();
  const sessions = [stoppedIn(a.wt('x1')), stoppedIn(a.wt('x2')), stoppedIn(a.wt('x3')), stoppedIn(b.wt('y1'))];
  const fetched = [];
  const spy = (cwd, args) => { if (args.includes('fetch')) fetched.push(cwd); return W.runGit(cwd, args); };
  evidenceOf(sessions, { git: spy });
  assert.deepEqual(fetched.sort(), [a.main, b.main].sort());
});

test('archive evidence: the shared checkout, and a worktree outside .claude/worktrees, are never judged', () => {
  const fx = fxNew();
  fx.commit(fx.main, 'm.txt', 'x');
  fx.push(fx.main);
  const outside = path.join(fx.main, 'elsewhere', 'wt');
  git(fx.main, 'worktree', 'add', '-b', 'claude/outside', outside, 'origin/dev');
  fx.commit(outside, 'o.txt', 'x');
  fx.push(outside);
  const sMain = stoppedIn(fx.main);
  const sOut = stoppedIn(outside);
  const ev = evidenceOf([sMain, sOut]);
  assert.deepEqual(Object.keys(ev), [], 'no evidence at all, so nothing can be archived');
  for (const s of [sMain, sOut]) assert.equal(one(s, { evidence: ev }).action, 'inspect');
});

test('archive evidence: a full clone under .claude/worktrees is not a worktree', () => {
  const fx = fxNew();
  const clone = path.join(fx.main, '.claude', 'worktrees', 'fullclone');
  fs.mkdirSync(path.dirname(clone), { recursive: true });
  git(fx.base, 'clone', fx.origin, clone);
  fx.commit(clone, 'c.txt', 'x');
  fx.push(clone);
  const s = stoppedIn(clone);
  const ev = evidenceOf([s])[s.sessionId];
  assert.equal(ev.archive, false);
  assert.match(ev.line, /full clone or the shared checkout, not a linked worktree/);
});

test('archive evidence: a cwd below the worktree root is kept (git would answer for the root, not for it)', () => {
  const fx = fxNew();
  const w = fx.wt('sub');
  fx.commit(w, 'f.txt', 'x');
  fx.push(w);
  fs.mkdirSync(path.join(w, 'inner'));
  const atRoot = stoppedIn(w);
  assert.equal(evidenceOf([atRoot])[atRoot.sessionId].archive, true, 'control: the worktree root itself archives');
  const deeper = stoppedIn(path.join(w, 'inner'));
  const ev = evidenceOf([deeper])[deeper.sessionId];
  assert.equal(ev.archive, false);
  assert.match(ev.line, /not the root of a worktree/);
});

test("archive evidence: a reused worktree does not count the previous owner's commits", () => {
  const fx = fxNew();
  const w = fx.wt('reuse');
  fx.commit(w, 'old.txt', 'previous owner');
  fx.push(w);
  const s = stoppedIn(w);
  assert.equal(evidenceOf([s])[s.sessionId].archive, true, "control: before the app resets it, that commit is the thread's own");
  git(w, 'checkout', '--detach', `${fx.devTip()}^{commit}`); // what the app does when it hands the worktree to a new session
  git(w, 'checkout', '-b', 'claude/new-session');
  const ev = evidenceOf([s])[s.sessionId];
  assert.deepEqual([ev.archive, ev.neverStarted], [false, true]);
  assert.match(ev.line, /no commit of its own since its worktree was set up/);
  fx.commit(w, 'mine.txt', 'new owner');
  fx.push(w);
  assert.match(evidenceOf([s])[s.sessionId].line, /; 1 own commit\(s\)/);
});

test('archive evidence: own commits stranded on another branch keep a thread whose HEAD sits on origin/dev', () => {
  const fx = fxNew();
  const w = fx.wt('stray');
  fx.commit(w, 's1.txt', 'x'); // never pushed: lives on claude/stray only
  git(w, 'checkout', '-B', 'tmp-board', 'origin/dev'); // the lane habit for a board row
  const s = stoppedIn(w);
  const ev = evidenceOf([s])[s.sessionId];
  assert.equal(ev.archive, false);
  assert.match(ev.line, /1 of its own commit\(s\) are on another branch and not in origin\/dev/);
  git(w, 'push', 'origin', 'claude/stray:dev');
  assert.equal(evidenceOf([s])[s.sessionId].archive, true, 'control: once that branch is in origin/dev the thread archives');
});

test('archive evidence: a LANDED line stands in for a commit of its own only when its sha is in origin/dev', () => {
  const fx = fxNew();
  const s = stoppedIn(fx.wt('marker'));
  const tip = fx.devTip();
  const stray = fx.commit(fx.wt('marker2'), 'z.txt', 'z'); // exists, but only on another branch
  const at = (tail) => evidenceOf([s], tail === undefined ? {} : { tails: { [s.sessionId]: tail } })[s.sessionId];
  assert.deepEqual([at(undefined).archive, at(undefined).neverStarted], [false, true]);
  const ok = at(`Done.\nLANDED ${tip.slice(0, 10)}`);
  assert.equal(ok.archive, true, ok.line);
  assert.match(ok.line, /no commit of its own, but its reported LANDED [0-9a-f]+ is in origin\/dev/);
  for (const bad of [`LANDED ${stray.slice(0, 12)}`, 'LANDED 0123456789abcdef0123456789abcdef01234567']) {
    const e = at(bad);
    assert.deepEqual([e.archive, e.neverStarted], [false, false], bad);
    assert.match(e.line, /its LANDED [0-9a-f]+ is not in origin\/dev/);
  }
  assert.equal(at(`LANDED ${tip}\nthanks for waiting`).archive, false, 'only a FINAL line counts');
});

test('archive evidence: a removed worktree is archived only on a verified LANDED line', () => {
  const fx = fxNew();
  const w = fx.wt('gone');
  fx.commit(w, 'g.txt', 'x');
  fx.push(w);
  const sha = git(w, 'rev-parse', 'HEAD');
  git(fx.main, 'worktree', 'remove', w);
  assert.equal(fs.existsSync(w), false);
  const s = stoppedIn(w);
  const at = (tail) => evidenceOf([s], tail === undefined ? {} : { tails: { [s.sessionId]: tail } })[s.sessionId];
  const none = at(undefined);
  assert.deepEqual([none.archive, none.markerCandidate], [false, true]);
  const ok = at(`LANDED ${sha}`);
  assert.equal(ok.archive, true, ok.line);
  assert.match(ok.line, /worktree already removed; its reported LANDED [0-9a-f]+ is in origin\/dev/);
  assert.equal(at('LANDED 0123456789abcdef0123456789abcdef01234567').archive, false);
  const stray = fx.commit(fx.wt('gone2'), 'z.txt', 'z');
  assert.equal(at(`LANDED ${stray}`).archive, false, 'a sha that exists but is not in origin/dev');
});

test('worktreeRoot names the repository only for a session in its own .claude/worktrees folder', () => {
  assert.equal(W.worktreeRoot(`${APP}/.claude/worktrees/layer-x-1a2b3c`), APP);
  assert.equal(W.worktreeRoot(`${APP}/.claude/worktrees/layer-x-1a2b3c/cli`), APP);
  const no = [APP, `${APP}/cli`, '/Volumes/General-Cache/worktrees/ownasquare/cheaper-app/gemini-router', `${APP}/.claude/worktrees`, `${APP}/.claude/worktrees/`, undefined];
  for (const cwd of no) assert.equal(W.worktreeRoot(cwd), null, String(cwd));
});

test('landedClaim reads only a FINAL line of the form LANDED <sha>', () => {
  assert.equal(W.landedClaim('LANDED abc1234'), 'abc1234');
  assert.equal(W.landedClaim('All done.\n**LANDED ABC1234DEF**'), 'abc1234def');
  assert.equal(W.landedClaim('`LANDED 0123456789abcdef0123456789abcdef01234567`.'), '0123456789abcdef0123456789abcdef01234567');
  const no = ['LANDED <sha>', 'LANDED abc123', 'LANDED abc1234\nthen more', 'I will reply LANDED abc1234 soon', 'NOT LANDED abc1234', 'BLOCKED abc1234', '', undefined];
  for (const tail of no) assert.equal(W.landedClaim(tail), null, String(tail));
  assert.equal(W.signalsFromTail('Tests fail.\nBLOCKED test_a, test_b').blocked, true);
  assert.equal(W.signalsFromTail('**BLOCKED** the board gate').blocked, true);
  assert.equal(W.signalsFromTail('I was BLOCKED earlier but pushed it.').blocked, false);
});

test('ownCommitShas counts hand-made commits since the newest session start, once each', () => {
  const l = (sha, subject) => `${sha}\t${subject}`;
  const start = (c) => `checkout: moving from x to ${c.repeat(40)}^{commit}`;
  const reflog = [l('c5', 'commit: five'), l('c4', 'commit (amend): four'), l('m1', 'merge origin/dev: Fast-forward'), l('c4', 'commit (merge): Merge x'),
    l('p1', 'cherry-pick: x'), l('r1', 'rebase (pick): y'), l('x1', 'reset: moving to HEAD~1 after a bad commit'), l('s2', start('b')), l('c3', 'commit: three'), l('c2', 'commit (initial): two'), l('s1', start('a')), l('c1', 'commit: one')].join('\n');
  assert.deepEqual(W.ownCommitShas(reflog), ['c5', 'c4']);
  assert.deepEqual(W.ownCommitShas([l('c9', 'commit: nine'), l('k', 'checkout: moving from a to claude/b'), l('c8', 'commit: eight')].join('\n')), ['c9', 'c8'], 'a branch switch is not a session start');
  assert.deepEqual(W.ownCommitShas(''), []);
});

const LANDED_EV = (s, line = 'worktree clean; 0 commit(s) ahead of origin/dev; HEAD abc, origin/dev def; 2 own commit(s)') =>
  ({ [s.sessionId]: { archive: true, markerCandidate: false, neverStarted: false, line } });

test('a thread git says landed is archived when it is idle or unread, and the row carries the evidence', () => {
  for (const state of ['idle', 'unread']) {
    const s = sess({ state });
    const r = one(s, { evidence: LANDED_EV(s) });
    assert.deepEqual([r.action, r.code], ['archive', 'LANDED'], state);
    assert.match(r.reason, /2 own commit\(s\)/);
  }
});

test('a landed thread is never archived while it is working, waiting on the owner, failed, archived or running', () => {
  const cases = [[{ state: 'working', isRunning: true }, 'leave', 'WORKING'], [{ state: 'idle', isRunning: true }, 'leave', 'WORKING'],
    [{ state: 'needs_input' }, 'hold', 'NEEDS_INPUT'], [{ state: 'failed' }, 'inspect', 'NEEDS_TAIL'], [{ isArchived: true }, 'skip', 'ARCHIVED']];
  for (const [over, action, code] of cases) {
    const s = sess(over);
    const r = one(s, { evidence: LANDED_EV(s) });
    assert.deepEqual([r.action, r.code], [action, code], JSON.stringify(over));
  }
});

test('a thread that finished minutes ago is not archived under whoever started it', () => {
  const fresh = sess({ lastActivityAt: minsAgo(5) });
  assert.deepEqual([one(fresh, { evidence: LANDED_EV(fresh) }).action, one(fresh, { evidence: LANDED_EV(fresh) }).code], ['leave', 'RECENT']);
  const edge = sess({ lastActivityAt: minsAgo(30) });
  assert.equal(one(edge, { evidence: LANDED_EV(edge) }).action, 'archive', 'idle at the threshold is enough');
});

test('the registry holds a landed thread: ask, never and done are not archived, auto is', () => {
  for (const policy of ['ask', 'never', 'done']) {
    const s = sess();
    const reg = { ...REG, sessions: { [s.sessionId]: { policy, reason: 'owner said so' } } };
    const r = W.classify({ sessions: [s], registry: reg, now: NOW, evidence: LANDED_EV(s), tails: { [s.sessionId]: 'Pushed.' } })[0];
    assert.notEqual(r.action, 'archive', policy);
  }
  const a = sess();
  const reg = { ...REG, sessions: { [a.sessionId]: { policy: 'auto' } } };
  assert.equal(W.classify({ sessions: [a], registry: reg, now: NOW, evidence: LANDED_EV(a) })[0].action, 'archive');
});

test('a thread that may be archived on its LANDED line keeps its transcript read even with no room in memory, under its own cap', () => {
  const cand = sess({ lastActivityAt: minsAgo(200) });
  const plain = sess({ lastActivityAt: minsAgo(300) });
  const ev = { [cand.sessionId]: { archive: false, markerCandidate: true, neverStarted: true, line: 'x' } };
  const rows = run({ sessions: [cand, plain], capacity: ROOM(0), evidence: ev });
  const byId = Object.fromEntries(rows.map((r) => [r.sessionId, r]));
  assert.deepEqual([byId[cand.sessionId].action, byId[cand.sessionId].markerCandidate], ['inspect', true]);
  assert.deepEqual([byId[plain.sessionId].action, byId[plain.sessionId].code], ['defer', 'BUDGET']);
  const many = Array.from({ length: 30 }, (_, i) => sess({ lastActivityAt: minsAgo(100 + i) }));
  const evMany = Object.fromEntries(many.map((s) => [s.sessionId, { archive: false, markerCandidate: true, neverStarted: false, line: 'x' }]));
  const capped = run({ sessions: many, capacity: ROOM(0), evidence: evMany });
  assert.equal(by(capped, 'inspect').length, 12, 'the per-run read cap');
  assert.ok(by(capped, 'defer').every((r) => r.code === 'INSPECT_CAP'));
});

test('archives come first, then resumes in priority order (failed first), then everything else as it arrived', () => {
  const idle = sess({ lastActivityAt: minsAgo(400) });
  const failed = sess({ state: 'failed', lastActivityAt: minsAgo(5) });
  const landed = sess({ lastActivityAt: minsAgo(200) });
  const busy = sess({ state: 'working', isRunning: true });
  const tails = { [idle.sessionId]: PUSHED, [failed.sessionId]: PUSHED };
  const rows = run({ sessions: [busy, idle, failed, landed], tails, capacity: ROOM(40), evidence: LANDED_EV(landed) });
  assert.deepEqual(rows.map((r) => r.sessionId), [landed.sessionId, failed.sessionId, idle.sessionId, busy.sessionId]);
});

test('a thread that replied BLOCKED is held with its reason, and one that replied LANDED without proof is held too: neither is resumed again', () => {
  const b = tailed(sess(), 'Tests fail.\nBLOCKED tests/test_x.py::test_a, tests/test_x.py::test_b fail only on my branch');
  assert.deepEqual([b.action, b.code], ['hold', 'BLOCKED']);
  assert.match(b.reason, /test_a, tests\/test_x\.py::test_b/);
  const l = tailed(sess(), 'LANDED abc1234');
  assert.deepEqual([l.action, l.code], ['hold', 'LANDED_UNVERIFIED']);
  const s = sess();
  const why = 'uncommitted or untracked files in its worktree';
  const l2 = tailed(s, 'LANDED abc1234', { evidence: { [s.sessionId]: { archive: false, markerCandidate: false, neverStarted: false, line: why } } });
  assert.match(l2.reason, /abc1234.*uncommitted or untracked files/);
  for (const tail of ['BLOCKED x', 'LANDED abc1234']) assert.equal(tailed(sess({ state: 'failed', lastActivityAt: minsAgo(5) }), tail).action, 'resume', `a failed thread is resumed: ${tail}`);
});

test('a LANDED archive is logged with its git evidence (would-archive in report mode); a finished watchdog run is not', () => {
  const row = { action: 'archive', repo: 'cheaper-app', sessionId: 'local_a', title: 'T | x', code: 'LANDED', reason: 'worktree clean; 0 commit(s) ahead of origin/dev; HEAD a, origin/dev b; 2 own commit(s)' };
  const [line] = W.formatLogLines([row], 'resume', NOW);
  assert.match(line, / \| archive \| LANDED \| worktree clean; 0 commit\(s\) ahead of origin\/dev/);
  assert.equal(line.split(' | ').length, 7);
  assert.match(W.formatLogLines([row], 'report', NOW)[0], / \| would-archive \| LANDED \|/);
  assert.deepEqual(W.formatLogLines([{ ...row, code: 'WATCHER_DONE' }], 'resume', NOW), []);
});

test('the resume message carries the land protocol, one reply line, and no double quote', () => {
  const m = W.RESUME_MESSAGE;
  const parts = ['Run each git command as its own Bash call', 'git fetch origin dev', 'merge origin/dev', 'heavy-run', 'never the full suite, never Cypress',
    'identical by test id at origin/dev is not yours', 'git push origin <your-branch>:dev as its own call', 'open a pull request instead (never merge it yourself) and make your one reply line READY <PR number> <sha>', 'contained in origin/dev',
    'alignment board', 'Remove your worktree without force', 'exactly one line: LANDED <sha> or BLOCKED <reason and the failing test ids>',
    'Do not start new work', 'do not archive yourself', 'do not message other threads'];
  for (const part of parts) assert.ok(m.includes(part), part);
  assert.ok(!m.includes('"') && !W.NEVER_STARTED_NOTE.includes('"') && !m.includes('\n'), 'the prompt wraps it in double quotes');
});

test('both resume messages check for pre-rewrite history before they merge origin/dev, and never force-push', () => {
  for (const m of [W.RESUME_MESSAGE, W.PR_RESUME_MESSAGE]) {
    const check = m.indexOf('git merge-base --is-ancestor 8b01d7a8 HEAD');
    const second = m.indexOf('git log origin/dev..HEAD');
    assert.ok(check > 0 && second > check && second < m.indexOf('merge origin/dev into your'), 'both checks come before the merge');
    assert.ok(!m.includes('1efa17b4'), 'the first rewrite id is no longer on dev, so it would flag every branch');
    for (const part of ['never merge or push it as it is', 'git checkout -B <your-branch> origin/dev', 'cherry-pick only those ids', 'Never force-push']) assert.ok(m.includes(part), part);
  }
});

test('the second history check prints a commit only for a branch that holds the removed one', () => {
  const [, pattern] = W.RESUME_MESSAGE.match(/git log origin\/dev\.\.HEAD --format=%h -F --grep='([^']+)'/);
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'wd-rewrite-'));
  const git = (...args) => {
    const r = spawnSync('git', ['-c', 'user.name=t', '-c', 'user.email=t@example.com', '-c', 'commit.gpgsign=false', '-c', 'core.hooksPath=/dev/null', ...args], { cwd: dir, encoding: 'utf8' });
    assert.equal(r.status, 0, r.stderr);
    return r.stdout.trim();
  };
  const commit = (message) => git('commit', '-q', '--allow-empty', '-m', message);
  const found = () => git('log', 'origin/dev..HEAD', '--format=%h', '-F', `--grep=${pattern}`);
  try {
    git('init', '-q');
    commit('base');
    git('update-ref', 'refs/remotes/origin/dev', 'HEAD');
    commit('my own work');
    assert.equal(found(), '', 'a clean branch carries on');
    commit(`docs(external_memory): ${pattern}`);
    assert.notEqual(found(), '', 'the old commit is found');
  } finally {
    fs.rmSync(dir, { recursive: true, force: true });
  }
});

test('the prompt archives first, then resumes, names the LANDED archive and the owner\'s authorization, and sends the never-started note', () => {
  const p = W.buildPrompt({ ...W.loadRegistry(), mode: 'resume' }, 'cheaper-app');
  assert.ok(p.indexOf('5. ARCHIVE FIRST') > 0 && p.indexOf('5. ARCHIVE FIRST') < p.indexOf('6. For each session whose action is "resume"'));
  assert.match(p, /Code LANDED is a thread whose own worktree is clean and whose work is in origin\/dev/);
  assert.match(p, /owner explicitly authorized archiving a thread once its tests pass and its work is merged into origin\/dev/);
  assert.match(p, /reversible with unarchive_session/);
  assert.match(p, /When the row has "neverStarted": true[^\n]*sentence added at the end: "NOTE: your task was never started: do it first, then land/);
  assert.match(p, /the resume message is the only thing that restarts a session whose process is gone, so never archive a session to clear it/);
  const r = W.buildPrompt({ ...W.loadRegistry(), mode: 'report' }, 'cheaper-app');
  assert.doesNotMatch(r, /ARCHIVE FIRST/);
  assert.match(r, /For rows with code LANDED archive\n\s+nothing: list them as "would archive"/);
  assert.doesNotMatch(r, /NOTE: your task was never started/);
});

test('collectEvidence runs git only for stopped threads in their own worktree, never for working, waiting, recent, held, archived or shared-checkout sessions', () => {
  const base = fs.mkdtempSync(path.join(os.tmpdir(), 'wd-filter-'));
  const root = path.join(base, 'ownasquare.com', 'cheaper-app');
  fs.mkdirSync(root, { recursive: true });
  const wtp = (n) => `${root}/.claude/worktrees/${n}`; // never created: a removed worktree runs no git without a LANDED line
  const stopped = sess({ cwd: wtp('a') });
  const never = sess({ cwd: wtp('g') });
  const skipped = [sess({ cwd: wtp('b'), state: 'working', isRunning: true }), sess({ cwd: wtp('c'), state: 'needs_input' }),
    sess({ cwd: wtp('d'), lastActivityAt: minsAgo(5) }), sess({ cwd: wtp('e'), isArchived: true }), sess({ cwd: root }),
    sess({ cwd: wtp('f'), title: 'Cheaper app thread watchdog' }), sess({ cwd: '/Users/x/number-prediction-engine/.claude/worktrees/z' })];
  const reg = { ...REG, sessions: { [never.sessionId]: { policy: 'never', reason: 'x' } } };
  const calls = [];
  const spy = (cwd, args) => { calls.push(args.join(' ')); return { ok: true, status: 0, out: '', err: '' }; };
  const ev = W.collectEvidence({ sessions: [stopped, never, ...skipped], registry: reg, now: NOW, git: spy });
  assert.deepEqual(Object.keys(ev), [stopped.sessionId]);
  assert.equal(calls.length, 1, `only the fetch: ${calls.join(' | ')}`);
  const failedRecent = sess({ cwd: wtp('h'), state: 'failed', lastActivityAt: minsAgo(1) });
  assert.ok(W.collectEvidence({ sessions: [failedRecent], registry: REG, now: NOW, git: spy })[failedRecent.sessionId], 'a failed thread is looked at at once');
  fs.rmSync(base, { recursive: true });
});

test('classify through main with real git: the landed thread is archived first and logged with its evidence, the never-ran thread is resumed with the flag, --no-git archives nothing', () => {
  const fx = fxNew();
  const landed = fx.wt('e2e-landed');
  fx.commit(landed, 'e.txt', 'x');
  fx.push(landed);
  const never = fx.wt('e2e-never');
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'wd-e2e-git-'));
  const reg = path.join(dir, 'r.json');
  const logPath = path.join(dir, 'log.md');
  fs.writeFileSync(reg, JSON.stringify({ mode: 'resume', statePath: path.join(dir, 'state.json'), logPath, defaults: { ownerHeadroomSlots: 0 }, sessions: {} }));
  const f = path.join(dir, 's.tsv');
  const tsv = (id, state, mins, cwd, title) => [id, state, 'false', 'true', 'false', minsAgo(mins), '-', cwd, title].join('\t');
  fs.writeFileSync(f, [tsv('local_a', 'failed', 5, never, 'Never ran'), tsv('local_b', 'idle', 120, landed, 'Landed thread')].join('\n') + '\n');
  const tails = path.join(dir, 'tails');
  fs.mkdirSync(tails);
  fs.writeFileSync(path.join(tails, 'local_a.txt'), PUSHED);
  const args = ['classify', '--repo', 'cheaper-app', '--sessions', f, '--tails', tails, '--registry', reg, '--now', NOW.toISOString(), '--no-budget'];
  const go = (extra) => { const out = []; assert.equal(W.main([...args, ...extra], { log: (m) => out.push(JSON.parse(m)), err: () => {}, stdin: () => '' }), 0); return out; };
  const rows = go(['--log']);
  assert.deepEqual(rows.map((r) => [r.sessionId, r.action, r.code]), [['local_b', 'archive', 'LANDED'], ['local_a', 'resume', 'FAILED']]);
  assert.equal(rows[1].neverStarted, true);
  const lines = fs.readFileSync(logPath, 'utf8').trim().split('\n');
  assert.equal(lines.length, 2);
  assert.match(lines[0], /\| local_b \| Landed thread \| archive \| LANDED \| worktree clean; 0 commit\(s\) ahead of origin\/dev/);
  assert.deepEqual(go(['--no-git']).map((r) => [r.sessionId, r.action, r.neverStarted]), [['local_a', 'resume', undefined], ['local_b', 'inspect', undefined]]);
  fs.rmSync(dir, { recursive: true });
});

test('the script holds no quoted dash-c token: the parity guard would take it for a Python-driving gate and demand an unknown-flag exit 2', () => {
  const src = fs.readFileSync(path.join(__dirname, '..', 'scripts', 'thread-watchdog.js'), 'utf8');
  assert.ok(src.length > 10000, 'control: the file was read');
  assert.doesNotMatch(src, /(['"`])-c\1/);
});

// ---- Pull requests (2026-12-21, from the orchestrator): READY, the PR message, and an open PR is never archived ----

test('readyClaim reads only a FINAL line READY <PR number> <sha>', () => {
  assert.deepEqual(W.readyClaim('READY 43 abc1234'), { pr: 43, sha: 'abc1234' });
  assert.deepEqual(W.readyClaim('Refreshed.\n**READY #43 ABC1234DEF**'), { pr: 43, sha: 'abc1234def' });
  const no = ['READY abc1234', 'READY 43', 'READY 43 abc123', 'READY 43 abc1234\nthen more', 'I am READY 43 abc1234', 'LANDED abc1234', '', undefined];
  for (const tail of no) assert.equal(W.readyClaim(tail), null, String(tail));
  assert.deepEqual(W.signalsFromTail('READY 7 deadbeef').ready, { pr: 7, sha: 'deadbeef' });
});

test('a thread that replied READY is held with its PR number and never resumed again, unless it failed', () => {
  const r = tailed(sess({ prState: 'OPEN' }), 'Merged origin/dev, CI green.\nREADY 43 abc1234def');
  assert.deepEqual([r.action, r.code], ['hold', 'READY']);
  assert.match(r.reason, /READY 43 abc1234def/);
  assert.equal(tailed(sess({ prState: 'OPEN', state: 'failed', lastActivityAt: minsAgo(5) }), 'READY 43 abc1234def').action, 'resume');
});

test('an open pull request is never archived, whatever git says; a merged, closed or absent one is', () => {
  for (const prState of ['OPEN', 'DRAFT', 'open']) {
    const s = sess({ prState });
    const r = one(s, { evidence: LANDED_EV(s) });
    assert.deepEqual([r.action, r.prOpen], ['inspect', true], prState);
  }
  for (const prState of ['MERGED', 'CLOSED', undefined]) {
    const s = sess({ prState });
    assert.equal(one(s, { evidence: LANDED_EV(s) }).action, 'archive', String(prState));
  }
});

test('a PR state word is read as a word, not by exact match: "43 OPEN" is still an open pull request', () => {
  for (const prState of ['43 OPEN', 'OPEN (draft)']) {
    const s = sess({ prState });
    assert.equal(one(s, { evidence: LANDED_EV(s) }).action, 'inspect', prState);
  }
});

test('a thread with an open PR that reports LANDED is held, and the reason is the open PR', () => {
  const s = sess({ prState: 'OPEN' });
  const r = tailed(s, 'LANDED abc1234', { evidence: LANDED_EV(s) });
  assert.deepEqual([r.action, r.code], ['hold', 'LANDED_UNVERIFIED']);
  assert.match(r.reason, /pull request is still open/);
});

test('a resume row for an open pull request carries prOpen, and the PR resume message replaces the land message', () => {
  const open = tailed(sess({ prState: 'OPEN', state: 'failed', lastActivityAt: minsAgo(5) }), PUSHED);
  assert.deepEqual([open.action, open.prOpen], ['resume', true]);
  assert.equal(W.resumeMessageFor(open), W.PR_RESUME_MESSAGE);
  const plain = tailed(sess({ prState: 'MERGED', state: 'failed', lastActivityAt: minsAgo(5) }), PUSHED);
  assert.equal(plain.prOpen, undefined);
  assert.equal(W.resumeMessageFor(plain), W.RESUME_MESSAGE);
  assert.equal(W.resumeMessageFor({ prOpen: true, neverStarted: true }), `${W.PR_RESUME_MESSAGE} ${W.NEVER_STARTED_NOTE}`);
});

test('the PR resume message: refresh the PR branch, never merge it or push to dev, reply READY or BLOCKED, no double quote', () => {
  const m = W.PR_RESUME_MESSAGE;
  const parts = ['your work is an open pull request. Do not merge it yourself', 'Run each git command as its own Bash call', 'merge origin/dev into your PR branch',
    'runs again on a fresh merge ref', 'heavy-run', 'never the full suite, never Cypress', 'identical by test id at origin/dev is not yours',
    'git push origin <your-branch>', 'Do not push your work to dev', 'READY <PR number> <sha> or BLOCKED <reason and the failing test ids>', 'do not archive yourself'];
  for (const part of parts) assert.ok(m.includes(part), part);
  assert.ok(!m.includes('"') && !m.includes('\n') && !m.includes(':dev'), 'no double quote, one line, never a push to dev');
});

test('the prompt sends the PR message for a prOpen row, says which column holds the PR state, and report mode sends nothing', () => {
  const p = W.buildPrompt({ ...W.loadRegistry(), mode: 'resume' }, 'cheaper-app');
  assert.match(p, /When the row has "prOpen": true \(its work is an open pull request\), send this message instead and nothing else: "Watchdog/);
  assert.ok(p.includes(W.PR_RESUME_MESSAGE));
  assert.match(p, /the pull request STATE word \(OPEN, DRAFT, MERGED or CLOSED\) or "-"/);
  assert.match(p, /BLOCKED, LANDED_UNVERIFIED or READY is surfaced to the owner/);
  assert.doesNotMatch(W.buildPrompt({ ...W.loadRegistry(), mode: 'report' }, 'cheaper-app'), /prOpen/);
});


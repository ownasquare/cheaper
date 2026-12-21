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

test('the archive action is never logged, and the prompt tells the watcher to archive only those rows', () => {
  const rows = [{ action: 'archive', repo: 'cheaper-app', sessionId: 'local_a', title: 'T', code: 'WATCHER_DONE', reason: 'x' }];
  assert.deepEqual(W.formatLogLines(rows, 'resume', NOW), []);
  for (const mode of ['report', 'resume']) {
    const p = W.buildPrompt({ ...W.loadRegistry(), mode }, 'cheaper-web');
    assert.match(p, /archive_session/);
    assert.match(p, /Archive only a session whose action is "archive"/);
    assert.match(p, /mcp__ccd_session_mgmt__archive_session`/);
    assert.match(p, /7\. For each session whose action is "archive" \(a FINISHED watchdog run, never anything else\), call\s+archive_session with its sessionId and the reason "finished watchdog run"/);
  }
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
  assert.deepEqual(W.signalsFromTail(''), { limit: false, resetsAt: null, awaitingOwner: false, settled: false });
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

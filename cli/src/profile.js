'use strict';
// `cheaper profile` -- see and choose the savings profile (Speed, Balanced or Quality).
//
//   cheaper profile [show] [--json]        the chosen profile, what each one switches on, what waits
//   cheaper profile speed|balanced|quality apply one (PUT /api/v1/features/profile)
//   cheaper profile on|off                 bring the last choice back, or stop using a profile and keep the choice
//   cheaper profile clear                  forget the choice: back to the default, nothing applied
//
// Why it exists: `cheaper features` reads /api/v1/attribution/features, the evidence ledger, which is a
// different route and carries no profile, so a profile chosen in the dashboard was invisible from the
// terminal. This reads the admin route GET /api/v1/features and its top-level `profile` object.
//
// NAMING: `cheaper features --profile` is NOT this command. attribution_args.js answers that flag with the
// --rank-by message and it is unchanged; --rank-by speed only re-sorts a list and never changes a feature.
//
// Rules this file keeps, each pinned by cli/test/profile_cmd.test.js:
//   * every sentence about the profile is the SERVER's (`profile.status.text`, `options[i].caption`,
//     `profile.note`); this file prints them and computes nothing. A number is printed only when the server
//     sent it, and a key the server did not send is skipped, never filled in. Unknown keys are ignored.
//     The few sentences around `switched_on`, `by_hand` and `not_fitting` are the screens' own
//     (specs/002-feature-evaluation/contracts/profile-and-build.md), so every surface says the same.
//   * the token travels in the x-cheaper-token HEADER (token.js), never in the URL, and a change also sends
//     `x-cheaper-admin: 1`, the header the gateway requires for any state change.
//   * a gateway older than savings profiles has no `profile` key; the capability probe is that key, and
//     the answer is one plain sentence and a non-zero exit, never a guess.
//   * exit codes: 0 done, 1 the gateway could not do it, 2 the arguments were wrong (nothing was sent).

const http = require('http');
const api = require('./api');
const F = require('./attribution_fmt');
const { tokenHeaders } = require('./token');

const GET_PATH = '/api/v1/features';
const PUT_PATH = '/api/v1/features/profile';
const NAMES = ['speed', 'balanced', 'quality'];       // the three the PUT accepts; checked here BEFORE any request
const TIMEOUT_MS = 5000;
const MAX_BYTES = 8 * 1024 * 1024;

const USAGE = [
  'usage: cheaper profile [show] [--json]        show the savings profile',
  '       cheaper profile speed|balanced|quality  apply one',
  '       cheaper profile on|off                  use the last choice, or stop using a profile',
  '       cheaper profile clear                   forget the choice (back to the default)',
];

const TOO_OLD = 'This gateway is too old for savings profiles; update Cheaper, then run: cheaper gateway restart';
const NO_SWITCH = 'This gateway cannot turn the savings profile on or off yet; update Cheaper, then run: cheaper gateway restart';
// Named because the screens must name it (contract "Screens"). The command is registered, not built.
const STOP_ALL = 'To stop every feature at once: cheaper resources --level 3 (not in this build yet). '
  + 'Each edited conversation may then have one request refused and repeated.';

const cap = (s) => (s ? s.charAt(0).toUpperCase() + s.slice(1) : s);
const isObject = (v) => v !== null && typeof v === 'object' && !Array.isArray(v);
const num = (v) => (typeof v === 'number' && Number.isFinite(v) ? v : null);
const text = (v) => (typeof v === 'string' && F.clean(v) ? F.clean(v) : null);

// argv after `profile` -> { cmd: 'show', json } | { cmd: 'apply', id } | { cmd: 'switch', enabled } | { cmd: 'clear' } | { error }
function parseArgs(argv) {
  let json = false;
  const pos = [];
  for (const a of argv || []) {
    if (a === '--json') json = true;
    else if (String(a).startsWith('-')) return { error: 'Unknown option ' + F.clean(String(a).slice(0, 40)) + '.' };
    else pos.push(String(a));
  }
  if (pos.length > 1) return { error: 'Unexpected argument ' + F.clean(pos[1].slice(0, 40)) + '.' };
  const word = pos.length ? pos[0].toLowerCase() : 'show';
  if (word === 'show') return { cmd: 'show', json };
  if (json) return { error: '--json goes with show: cheaper profile show --json' };
  if (word === 'clear') return { cmd: 'clear' };
  if (word === 'on' || word === 'off') return { cmd: 'switch', enabled: word === 'on' };
  if (NAMES.includes(word)) return { cmd: 'apply', id: word };
  return { error: 'No savings profile is called "' + F.clean(pos[0].slice(0, 40)) + '". The names are: ' + NAMES.join(', ') + '.' };
}

// PUT a JSON body. Same result shape as api.getJson ({ ok, status, body, error }), never rejects, and the
// body of a non-200 answer is kept because the gateway's error name is what picks the sentence.
function putJson(path, payload) {
  return new Promise((resolve) => {
    let done = false;
    const finish = (v) => { if (!done) { done = true; resolve(v); } };
    const data = JSON.stringify(payload);
    let req;
    try {
      req = http.request({
        host: '127.0.0.1', port: api.port(), path, method: 'PUT',
        headers: tokenHeaders({ accept: 'application/json', 'content-type': 'application/json',
          'content-length': Buffer.byteLength(data), 'x-cheaper-admin': '1' }),
        timeout: TIMEOUT_MS,
      }, (res) => {
        let raw = '';
        res.setEncoding('utf8');
        res.on('data', (d) => {
          raw += d;
          if (raw.length > MAX_BYTES) { req.destroy(); finish({ ok: false, status: res.statusCode, error: 'response too large' }); }
        });
        res.on('end', () => {
          let body;
          try { body = JSON.parse(raw); } catch { body = undefined; }
          if (res.statusCode === 200) {
            return finish(body === undefined ? { ok: false, status: 200, error: 'invalid JSON' } : { ok: true, status: 200, body });
          }
          finish({ ok: false, status: res.statusCode, error: 'HTTP ' + res.statusCode, body });
        });
      });
    } catch (e) { return finish({ ok: false, status: 0, error: String((e && e.message) || e) }); }
    req.on('error', (e) => finish({ ok: false, status: 0, error: String((e && e.code) || e.message || e) }));
    req.on('timeout', () => { req.destroy(); finish({ ok: false, status: 0, error: 'timeout' }); });
    req.end(data);
  });
}

// One failed gateway answer -> one plain sentence. `change` is true for the PUT, where a 400 `bad_json` is
// what a gateway older than this feature answers (it writes nothing): `missing` says which feature that is.
function failure(res, change, missing = TOO_OLD) {
  const name = isObject(res.body) && typeof res.body.error === 'string' ? res.body.error : '';
  if (res.status === 0) {
    return res.error === 'timeout' ? 'The gateway did not answer in time. Try again in a moment.' : cap(api.explain(res));
  }
  if (res.status === 401) return cap(api.explain(res));
  if (res.status === 403) {
    return 'The gateway refused this request (HTTP 403' + (name ? ', ' + F.clean(name) : '')
      + '). Run: cheaper gateway restart, then try again.';
  }
  if (res.status === 404 || res.status === 405) return TOO_OLD;
  if (change && res.status === 400 && name === 'bad_json') return missing;
  if (res.status === 400 && name === 'bad_profile') {
    return 'The gateway did not accept that profile name. The names are: ' + NAMES.join(', ') + '.';
  }
  if (res.status === 500 && name === 'store_unwritable') {
    return 'The gateway could not save the choice: its settings file (~/.cheaper/features.json) is not writable, '
      + 'so nothing was changed. Check the permissions of ~/.cheaper, then try again.';
  }
  return 'The gateway answered ' + F.clean(res.error || 'HTTP ' + res.status) + '.';
}

const optionLabel = (profile, id) => {
  const o = (Array.isArray(profile.options) ? profile.options : []).find((x) => isObject(x) && x.id === id);
  return (o && text(o.label)) || text(id);
};

const names = (v) => (Array.isArray(v) ? v.map(text).filter(Boolean) : []);

// While the profile is off: that it is, what `on` would bring back, and how.
function offLines(profile) {
  if (profile.enabled !== false) return [];
  const last = text(profile.last) ? optionLabel(profile, profile.last) : null;
  return ['  Off' + (last ? ' (your last choice: ' + last + ')' : '') + '. Turn it on: cheaper profile on'];
}

// How many features it switches on now (or why none), what stays on by hand, and what did not fit. A gateway
// without the pause switch sends none of these keys, and then there are no lines.
function switchLines(profile) {
  const lines = [];
  const say = (s) => lines.push(...F.wrap(s, 78, 2));
  const n = num(profile.switched_on);
  const why = text(profile.why_none);
  const status = isObject(profile.status) ? text(profile.status.text) : null;
  if (n > 0) say('Switches on ' + n + (n === 1 ? ' feature' : ' features') + '. Changes apply to new conversations.');
  else if (why && why !== status) say(why + ' Changes apply to new conversations.');
  const byHand = names(profile.by_hand);
  if (byHand.length) {
    say('Still on, because you switched them on yourself: ' + byHand.join(', ') + '.');
    say(STOP_ALL);
  }
  const over = names(profile.not_fitting);
  if (over.length) say('Kept, but over the limit of 12: ' + over.join(', ') + '.');
  return lines;
}

// The lines `show` prints. Pure: the profile object in, the lines out.
function renderShow(profile) {
  const lines = [];
  const sel = isObject(profile.selected) ? profile.selected : {};
  // While it is off, the profile to show and mark is the last choice, not the default.
  const marked = profile.enabled === false && text(profile.last) ? profile.last : sel.id;
  const head = optionLabel(profile, marked);
  if (head) lines.push('  Savings profile: ' + head);
  lines.push(...offLines(profile));
  const status = isObject(profile.status) ? profile.status : {};
  if (text(status.text)) lines.push('  ' + text(status.text));

  const opts = (Array.isArray(profile.options) ? profile.options : []).filter((o) => isObject(o) && text(o.label));
  if (opts.length) {
    lines.push('');
    const w = Math.max(...opts.map((o) => text(o.label).length));
    for (const o of opts) {
      const parts = [];
      if (num(o.on_total) !== null) parts.push(num(o.on_total) + ' on');
      if (num(o.shadow_total) !== null && num(o.shadow_total) > 0) parts.push(num(o.shadow_total) + ' in shadow');
      if (num(o.waiting_total) !== null) parts.push(num(o.waiting_total) + ' waiting for evidence');
      const caption = text(o.caption) || '';
      const counts = parts.length ? ' (' + parts.join(', ') + ')' : '';
      lines.push('  ' + (o.id === marked ? '*' : ' ') + ' ' + text(o.label).padEnd(w) + '  ' + (caption + counts).trim());
    }
  }

  const act = isObject(status.action) ? status.action : null;
  // The action names its profile; if a future payload leaves that out, it is the selected one that waits to be applied.
  const actId = act && (typeof act.profile === 'string' ? act.profile : (typeof sel.id === 'string' ? sel.id : null));
  const extra = [];
  if (act && actId && NAMES.includes(actId)) extra.push('  ' + (text(act.label) || 'Apply') + ': cheaper profile ' + actId);
  const held = num(profile.held_total) || 0;
  const outside = num(profile.outside_total) || 0;
  if (held + outside > 0) {
    extra.push('  ' + (held + outside) + ' of your settings ' + (held + outside === 1 ? 'differs' : 'differ') + ' from this profile');
  }
  if (extra.length) lines.push('', ...extra);
  const now = switchLines(profile);
  if (now.length) lines.push('', ...now);

  if (text(profile.note)) lines.push('', ...F.wrap(profile.note, 78, 2));
  if (text(profile.error)) lines.push('', '  Gateway notice: ' + text(profile.error));
  return lines;
}

// What an apply or clear answered: the server's new status text, then what changed, as the server counted it.
function renderChange(body, fallback) {
  const lines = [];
  const status = isObject(body) && isObject(body.profile) && isObject(body.profile.status) ? body.profile.status : {};
  lines.push('  ' + (text(status.text) || fallback));
  const ch = isObject(body) && isObject(body.changed) ? body.changed : {};
  const parts = [];
  if (num(ch.on) !== null) parts.push('switched on ' + num(ch.on));
  if (num(ch.shadow) !== null) parts.push('shadow ' + num(ch.shadow));
  if (num(ch.released) !== null) parts.push('released ' + num(ch.released));
  if (parts.length) lines.push('  ' + parts.join(', '));
  return lines;
}

async function profileCommand(argv, deps) {
  const d = deps || {};
  const out = d.out || ((s) => console.log(s));
  const err = d.err || ((s) => console.error(s));
  const get = d.getJson || api.getJson;
  const put = d.putJson || putJson;

  const a = parseArgs(argv);
  if (a.error) { err('  ' + a.error); for (const l of USAGE) err('  ' + l); return 2; }

  if (a.cmd === 'show') {
    const res = await get(GET_PATH, { timeoutMs: TIMEOUT_MS, keepErrorBody: true });
    if (!res.ok) { err('  ' + failure(res, false)); return 1; }
    const profile = isObject(res.body) ? res.body.profile : undefined;
    if (!isObject(profile)) { err('  ' + TOO_OLD); return 1; }
    if (a.json) { out(JSON.stringify(profile, null, 2)); return 0; }
    out(renderShow(profile).join('\n'));
    return 0;
  }

  if (a.cmd === 'switch') {
    const res = await put(PUT_PATH, { enabled: a.enabled });
    if (!res.ok) { err('  ' + failure(res, true, NO_SWITCH)); return 1; }
    const profile = isObject(res.body) && isObject(res.body.profile) ? res.body.profile : {};
    const fallback = 'The savings profile is now ' + (a.enabled ? 'on' : 'off') + '.';
    out([...renderChange(res.body, fallback), ...offLines(profile), ...switchLines(profile)].join('\n'));
    return 0;
  }

  const clearing = a.cmd === 'clear';
  const res = await put(PUT_PATH, { profile: clearing ? null : a.id });
  if (!res.ok) { err('  ' + failure(res, true)); return 1; }
  out(renderChange(res.body, clearing ? 'The savings profile choice is cleared.' : 'The savings profile is now ' + a.id + '.').join('\n'));
  return 0;
}

async function run(argv, deps) {
  const code = await profileCommand(argv || [], deps);
  if (code) process.exitCode = code;
  return code;
}

module.exports = { run, profileCommand, parseArgs, renderShow, renderChange, failure, putJson, NAMES, GET_PATH, PUT_PATH, USAGE, TOO_OLD };

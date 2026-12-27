'use strict';
// `cheaper features [report|explain <id>]` and `cheaper chats` — what each token-saving
// feature did on YOUR traffic, read from the gateway's evidence routes (design-final 9, 10.4).
//
// Where the pieces live:
//   attribution_args.js    flag -> query string (pure)
//   attribution_render.js  the report table (pure)       attribution_detail.js  explain + chats (pure)
//   attribution_fmt.js     number, text and colour helpers
//   this file              the gateway client, the dispatch of one command, and the dashboard block
//
// Rules this file enforces, each pinned by cli/test/attribution.test.js:
//   * the evidence routes are requested ONLY when GET /healthz says `"attribution": true`, so an
//     older gateway is never probed with a URL it would proxy upstream;
//   * the URL and the token come from api.js, the resolution `monitor` and `reports` already use;
//   * there is NO local fallback. The local event store holds no layer data, so an unreachable or
//     older gateway gets one plain line, never a made-up number;
//   * no verdict logic lives here. The engine is Python; this file only reads what it published.

const api = require('./api');
const F = require('./attribution_fmt');
const A = require('./attribution_args');
const R = require('./attribution_render');
const D = require('./attribution_detail');

const FEATURES_PATH = '/api/v1/attribution/features';
const CHATS_PATH = '/api/v1/attribution/chats';
const SLOW_MS = 30000;                       // the first fold of a large ledger is allowed to take a while

const FLAG_FOR = { served: '--model', state: '--verdict', effort: '--effort', effort_raw: '--effort-raw', harness: '--harness',
  rank_by: '--rank-by', window: '--window', from: '--from', to: '--to' };

const NOTHING_TO_SHOW = {
  gateway_not_running: 'The gateway is not running, and feature evidence lives in its ledger, so there is nothing to show. Start it with: cheaper gateway start',
  gateway_too_old: 'This gateway build does not record feature evidence yet (its /healthz does not report attribution). Update Cheaper, then run: cheaper gateway restart',
  token_refused: 'The gateway refused this request (missing or stale ~/.cheaper/dash.token). Fix with: cheaper gateway restart',
  routes_missing: 'The gateway reports feature evidence but did not serve it (HTTP 404). Restart it with: cheaper gateway restart',
};

const nothing = (reason) => ({ state: 'unavailable', reason, message: NOTHING_TO_SHOW[reason], exit: 0 });
const broken = (reason, message) => ({ state: 'unavailable', reason, message, exit: 1 });

// One failed api.getJson result -> either "nothing to show" (exit 0, like the old verbs) or a
// real error (exit 1).
function fail(res) {
  if (res.status === 401) return nothing('token_refused');
  if (res.status === 404) return nothing('routes_missing');
  if (res.status === 400) {
    const b = res.body || {};
    const flag = FLAG_FOR[b.param] || F.clean(b.param);
    return broken('bad_param', b.param ? `The gateway refused the ${flag} value (expected ${F.clean(b.expected)}).`
      : 'The gateway refused a filter value (HTTP 400).');
  }
  if (res.status === 0 && res.error === 'timeout') {
    return broken('gateway_timeout', 'The gateway did not answer in time; it may still be reading its ledger. Try again in a minute.');
  }
  if (res.status === 0) return nothing('gateway_not_running');
  return broken('gateway_error', 'The gateway answered ' + F.clean(res.error || 'HTTP ' + res.status) + '.');
}

// GET /healthz, then ask for the routes only if it says they exist.
async function probe(get) {
  const h = await get('/healthz', { timeoutMs: 5000 });
  if (!h.ok) return h.status === 404 ? nothing('gateway_too_old') : fail(h);
  if (!h.body || h.body.attribution !== true) return nothing('gateway_too_old');
  return { state: 'ready' };
}

async function fetchBody(path, params, deps) {
  const get = deps.getJson || api.getJson;
  const p = await probe(get);
  if (p.state !== 'ready') return p;
  const res = await get(path + api.qs(params), { timeoutMs: SLOW_MS, keepErrorBody: true });
  if (!res.ok) return fail(res);
  if (!res.body || typeof res.body !== 'object') return broken('gateway_error', 'The gateway answered with something that is not a report.');
  return { state: 'ready', body: res.body };
}

function say(u, json, out) {
  out(json ? JSON.stringify({ ok: false, available: false, reason: u.reason, message: u.message }, null, 2)
    : '  ' + u.message);
  return u.exit;
}

const candidate = (r) => !!(r && r.verdict && r.verdict.sunset_candidate === true);

async function featuresCommand(argv, deps) {
  const d = deps || {};
  const out = d.out || ((s) => console.log(s));
  // `open` hands the rest of the arguments to the same launcher the other verbs use, on the
  // Features tab. It starts nothing of its own and probes nothing.
  if ((argv || [])[0] === 'open') {
    await (d.launch || require('./launch').run)(argv.slice(1), { tab: 'features' });
    return 0;
  }
  const o = A.parseFeaturesArgs(argv);
  if (o.error) { out('  ' + o.error + ' See: cheaper features --help'); return 1; }
  const color = d.color !== undefined ? d.color : F.colorEnabled();
  const r = await fetchBody(FEATURES_PATH, A.featuresParams(o, { now: d.now, tz: d.tz }), d);
  if (r.state !== 'ready') return say(r, o.json, out);
  const body = r.body;
  if (!Array.isArray(body.features)) return say(broken('gateway_error', 'The gateway answered with something that is not a feature report.'), o.json, out);

  if (o.sub === 'explain') {
    const row = body.features.concat(body.unregistered || []).find((x) => x && x.id === o.id);
    if (!row) {
      const m = 'No feature has the id "' + F.clean(o.id) + '". List them with: cheaper features';
      out(o.json ? JSON.stringify({ ok: false, error: 'unknown_feature', message: m }, null, 2) : '  ' + m);
      return 1;
    }
    out(o.json ? JSON.stringify(body, null, 2) : D.renderExplain(row, body, { color }).join('\n'));
    return 0;
  }

  const shown = o.sunset
    ? Object.assign({}, body, { features: body.features.filter(candidate), unregistered: (body.unregistered || []).filter(candidate) })
    : body;
  if (o.json) { out(JSON.stringify(shown, null, 2)); return 0; }
  const notes = [];
  if (o.sunset) {
    const th = body.thresholds || {};
    if (!shown.features.length && !shown.unregistered.length) {
      notes.push('No feature is a sunset candidate in this window.'
        + (th.SUNSET_DAYS && th.SUNSET_AGE_DAYS ? ' A candidate needs ' + F.clean(th.SUNSET_DAYS) + ' days of evidence and '
          + F.clean(th.SUNSET_AGE_DAYS) + ' days in its current mode.' : ''));
    }
    notes.push('A sunset candidate is a prompt to decide, not an instruction: nothing is turned off automatically.');
  }
  // The short view is the default (spec 009 FR-097). The whole list is printed when `--all` is given, and also when
  // `--verdict` is: asking for one verdict (even "off") means the person wants those rows, not a summary of them.
  out(R.renderReport(shown, { color, notes, all: !!o.all || !!o.verdict }).join('\n'));
  return 0;
}

async function chatsCommand(argv, deps) {
  const d = deps || {};
  const out = d.out || ((s) => console.log(s));
  const o = A.parseChatsArgs(argv);
  if (o.error) { out('  ' + o.error + ' See: cheaper chats --help'); return 1; }
  const color = d.color !== undefined ? d.color : F.colorEnabled();
  const r = await fetchBody(CHATS_PATH, A.chatsParams(o, { tz: d.tz }), d);
  if (r.state !== 'ready') return say(r, o.json, out);
  if (o.json) { out(JSON.stringify(r.body, null, 2)); return 0; }
  out(D.renderChats(r.body, { color, tz: d.tz }).join('\n'));
  return 0;
}

// The fourth labelled block of `cheaper dashboard --json`. Counts by verdict family, the few
// features with the largest LOWER bound of estimated spend share, and the features that need a
// decision. Every figure is per feature and an estimate; there is no total and nothing summed.
function buildBlock(body) {
  const rows = (body.features || []).filter((r) => r && r.id);
  const families = { contributing: 0, lab_only: 0, decide: 0, fix_first: 0, unmeasured: 0, waiting: 0, inactive: 0, warming: 0, unrecognised: 0 };
  for (const r of rows) {
    const fam = R.familyOf(r);
    families[Object.prototype.hasOwnProperty.call(families, fam) ? fam : 'unrecognised'] += 1;
  }
  const lo = (r) => (r.effect && r.effect.spend_fraction ? Number(r.effect.spend_fraction.lo) : NaN);
  const net = (r) => Number((r.effect && r.effect.net_tokens) || 0);
  const leaders = rows.filter((r) => r.verdict && ['meaningful', 'minor', 'tune', 'marginal'].includes(r.verdict.code) && Number.isFinite(lo(r)))
    .sort((a, b) => (lo(b) - lo(a)) || (net(b) - net(a)) || (a.id < b.id ? -1 : 1)).slice(0, 5);
  const decide = rows.filter((r) => r.verdict && r.verdict.family === 'decide')
    .sort((a, b) => (candidate(b) - candidate(a)) || (a.id < b.id ? -1 : 1));
  return {
    available: true, schema: body.schema, policy_v: body.policy_v, instr_v: body.instr_v,
    scope: { window: (body.scope || {}).window, from: (body.scope || {}).from, to: (body.scope || {}).to },
    verdict_families: families,
    top_contributors: {
      rank_by: 'lower bound of the estimated share of API-equivalent spend, per feature', grade: 'estimate',
      value_label: R.VALUE_LABEL,
      items: leaders.map((r) => ({ id: r.id, label: r.label, verdict: r.verdict.code,
        estimated_share_of_spend: { lo: r.effect.spend_fraction.lo, hi: r.effect.spend_fraction.hi },
        value_grade: (r.grade || {}).value || null })),
    },
    needs_a_decision: {
      count: decide.length, truncated: decide.length > 20,
      items: decide.slice(0, 20).map((r) => ({ id: r.id, label: r.label, verdict: r.verdict.code, action: r.verdict.action,
        confidence: r.verdict.confidence, sunset_candidate: candidate(r) })),
    },
    note: 'Per-feature estimates. They are never added to each other, to the routing figures, or across features.',
  };
}

async function dashboardBlock(deps) {
  const r = await fetchBody(FEATURES_PATH, {}, deps || {});
  if (r.state !== 'ready') return { available: false, reason: r.reason, note: r.message };
  if (!Array.isArray(r.body.features)) return { available: false, reason: 'gateway_error', note: 'The gateway answered with something that is not a feature report.' };
  return buildBlock(r.body);
}

async function run(argv, deps) {
  const code = await featuresCommand(argv || [], deps);
  if (code) process.exitCode = code;
  return code;
}

async function runChats(argv, deps) {
  const code = await chatsCommand(argv, deps);
  if (code) process.exitCode = code;
  return code;
}

module.exports = { run, runChats, featuresCommand, chatsCommand, dashboardBlock, buildBlock, probe, fail,
  renderReport: R.renderReport, renderExplain: D.renderExplain, renderChats: D.renderChats,
  parseFeaturesArgs: A.parseFeaturesArgs, parseChatsArgs: A.parseChatsArgs, featuresParams: A.featuresParams,
  chatsParams: A.chatsParams, FEATURES_PATH, CHATS_PATH };

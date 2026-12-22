'use strict';
// Stub answers for tests/e2e/attribution.spec.js. The gateway side of feature evidence is built in another work
// package and is not on origin/dev yet, so the spec stands in for it with page.route(), exactly as analytics.spec.js
// does for /analytics/v1: the real gateway serves the page and the unrelated routes; these answer the attribution
// routes and the Features tab's own list. The attribution answers are the canonical fixture the page was built against
// (cli/test/fixtures/attribution-features-dashboard.json), with the design critic's renames applied when an older copy
// of it is read.

const fs = require('fs');
const path = require('path');

const RAW = JSON.parse(fs.readFileSync(path.join(__dirname, '..', '..', 'cli', 'test', 'fixtures', 'attribution-features-dashboard.json'), 'utf8'));
const CODE = { saving: 'meaningful', modest: 'minor' };

function features() {
  const fx = JSON.parse(JSON.stringify(RAW));
  fx.features.forEach((f) => {
    if (!f.verdict) return;
    if (f.verdict.family === 'working') f.verdict.family = 'contributing';
    if (CODE[f.verdict.code]) f.verdict.code = CODE[f.verdict.code];
    if (Array.isArray(f.verdict.caveats)) f.verdict.caveats = f.verdict.caveats.map((c) => String(c).replace(/^Savings are estimates/, 'Figures are estimates'));
    if (/^Estimated between/.test(f.verdict.label || '')) f.verdict.label = 'Estimated reduction of 0.4% to 4.9% of API-equivalent spend (a price range; estimator error is not included).';
  });
  return fx;
}

// The Features tab's own list (GET /api/v1/features), one editable row per fixture id.
function baseFeatures(states) {
  return { features: features().features.map((f) => ({ id: f.id, label: f.label, group: f.group, summary: 'What ' + f.label + ' does.', states: ['off', 'shadow', 'on'],
    state: (states && states[f.id]) || f.state_now, source: 'default', env: 'CHEAPER_LAYER_' + f.id.toUpperCase(), live: true, wired: true, editable: true, locked_by: null,
    proof: 'Estimate only.', docs: 'docs/x.md', tier: null })), kill_switch: false, store: { error: null } };
}

const layerRow = { events: 3, tokens_avoided: 12400, tokens_spent: 0, dollars_avoided: 0.09, calls_avoided: 0, events_unpriced: 0, bases: ['gross_cache_read'] };
const layers = () => ({ events: { layers: { hoist: layerRow, tool_subset: Object.assign({}, layerRow, { bases: ['net_cache_estimate'], dollars_avoided: null }) } } });

function timeline() {
  const now = Math.floor(Date.now() / 1000);
  return { features: [{ id: 'hoist', intervals: [{ mode: 'on', from: now - 20 * 86400, to: now + 86400, source: 'override' }] },
    { id: 'tool_subset', intervals: [{ mode: 'shadow', from: now - 2 * 86400, to: now + 86400, source: 'api' }] }] };
}
// The detail route as the API work package writes it (attribution_report.feature_detail).
const slices = (by) => ({ slices: { by, rows: [
  { key: by === 'day' ? '2026-12-20' : 'claude-code', seen: 100, applied: 15, would_apply: 3, est_applied_tokens: 1200, n_ok: 98 },
  { key: by === 'day' ? '2026-12-21' : 'codex', seen: 40, applied: 5, would_apply: 0, est_applied_tokens: 300, n_ok: 40 }], unattributed: { ledger_rows_without_call: 5 } },
  skip_reasons: [{ reason: 'no_session', class: 'plumbing', n: 143 }], overhead_hist: { edges_ms: [1, 5, 20], counts: [90, 8, 2, 1] }, history: [], calibration: null });
const chats = () => ({ chats: [
  { chat_ref: '~ab12cd34', key_kind: 'inferred', start_ts: 1766102400, end_ts: 1766106000, duration_s: 3600, calls: 12, first_headers_ms: 412, first_total_ms: 1803, harness: 'claude-code',
    harness_basis: 'inferred', served_classes: ['opus', 'sonnet'], efforts: ['high'], features_on: 3, features_applied: 1, est_layer_tokens: 12400 },
  { chat_ref: 'h1', key_kind: 'header', start_ts: 1766010000, end_ts: 1766011000, duration_s: 1000, calls: 4, first_headers_ms: 380, first_total_ms: 900, harness: 'codex',
    harness_basis: 'x_cheaper_source', served_classes: ['sonnet'], efforts: ['low'], features_on: 2, features_applied: 0, est_layer_tokens: 0 }], next_cursor: null });

module.exports = { features, baseFeatures, layers, timeline, slices, chats };

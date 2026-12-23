'use strict';
// Reader of limits.json, the one list of limits (spec 002, contracts/machine.md "Limits"). The gateway reads the
// same file with assets/gateway/app/limits.py; keep the two readers in step.
//
// Nothing here throws. A missing or broken file gives no limits, and anything doubtful about one limit makes it
// "proposed": shown, never acted on.
const fs = require('fs');
const path = require('path');

const DEFAULT_FILE = path.join(__dirname, '..', 'assets', 'gateway', 'app', 'limits.json');
const STATUSES = ['owner', 'policy', 'design', 'calibrated', 'proposed'];

const isFigure = (v) => typeof v === 'number' && Number.isFinite(v);
const isObject = (v) => v !== null && typeof v === 'object' && !Array.isArray(v);

function normalise(raw) {
  let doubtful = false;
  const figure = (v) => {
    if (v === null || v === undefined) return null;
    if (isFigure(v)) return v;
    doubtful = true;
    return null;
  };
  const warn = figure(raw.warn);
  const hard = figure(raw.hard);
  const measured = isObject(raw.measured) ? raw.measured : null;
  let status = STATUSES.includes(raw.status) ? raw.status : 'proposed';
  if ((warn === null && hard === null) || (warn !== null && hard !== null && warn > hard)) doubtful = true;
  // Calibration needs both runs: one chat and full load (FR-069).
  if (status === 'calibrated' && !(measured && isFigure(measured.one_chat) && isFigure(measured.full_load))) doubtful = true;
  if (doubtful) status = 'proposed';
  const level = [0, 1, 2, 3].includes(raw.max_level) ? raw.max_level : 0;
  const text = (v) => (typeof v === 'string' ? v : '');
  return { id: raw.id, warn, hard, unit: text(raw.unit), window: text(raw.window), source: text(raw.source),
    status, max_level: level, measured };
}

// { limits: {id: limit}, error: null | 'missing' | 'unreadable' | 'invalid' }
function load(file = DEFAULT_FILE) {
  const out = { limits: {}, error: null };
  let text;
  try {
    text = fs.readFileSync(file, 'utf8');
  } catch (e) {
    out.error = e.code === 'ENOENT' ? 'missing' : 'unreadable';
    return out;
  }
  let doc;
  try { doc = JSON.parse(text); } catch { doc = null; }
  if (!isObject(doc) || doc.v !== 1 || !Array.isArray(doc.limits)) {
    out.error = 'invalid';
    return out;
  }
  for (const raw of doc.limits) {
    if (!isObject(raw) || typeof raw.id !== 'string' || !raw.id) continue;
    if (Object.prototype.hasOwnProperty.call(out.limits, raw.id)) continue;
    out.limits[raw.id] = normalise(raw);
  }
  return out;
}

function acts(limit) {
  return !!limit && limit.status !== 'proposed';
}

module.exports = { load, acts, DEFAULT_FILE, STATUSES };

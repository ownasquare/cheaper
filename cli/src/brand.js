'use strict';
// CLI entry for the brand registry: the shared runtime (the same file the gateway pages
// inline), initialised from the shipped wire registry, plus the terminal cell helpers.
// Fail-soft: if either file cannot be read, ready() is false and every resolver answers
// "unknown", so a broken install never breaks a report or a hook.

const path = require('path');
const marks = require('./peek/marks');

const APP = path.join(__dirname, '..', 'assets', 'gateway', 'app');
let core = null;
let loadError = null;
try {
  core = require(path.join(APP, 'brand_core.js'));
  core.init(require(path.join(APP, 'brand_registry.json')));
} catch (e) {
  loadError = e && e.message ? String(e.message) : 'brand registry unreadable';
}

// label for a harness key as the CLI prints it, or the key itself when the registry cannot say
function harnessLabel(key) {
  if (core && core.ready()) { const h = core.harnessByKey(key); if (h) return h.label; }
  const l = marks.label('harness', key);
  return l || key;
}

module.exports = Object.assign({}, core || {}, {
  ready: () => !!(core && core.ready()),
  loadError: () => loadError,
  harnessLabel,
  termCaps: marks.termCaps,
  cell: marks.cell,
  tag: marks.tag,
  CELL_W: marks.CELL_W,
  MARK_W: marks.MARK_W,
});

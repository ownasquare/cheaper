'use strict';
// Terminal brand cells. Pure key lookup against the generated ./marks.data (no alias logic,
// no imports outside this folder, so peek/ stays vendorable). Cells are ASCII so
// String.length equals the visible width and pad()/vis() in render.js need no change:
//   harness [CX]   provider (OA)   unknown [--]
// New cells are gated by termCaps(): off in a pipe, a file, CI or a test harness (output
// byte-identical to before), on in a TTY. NO_COLOR strips the colour of the new cells only.

const DATA = require('./marks.data');

const CELL_W = 4; // "[CX]"
const MARK_W = CELL_W + 1; // the cell and one space

function termCaps(stream, env) {
  const s = stream === undefined ? process.stdout : stream;
  const e = env || process.env;
  const tty = !!(s && s.isTTY === true);
  const marks = String(e.CHEAPER_MARKS || 'auto').toLowerCase(); // auto | always | never
  const color = String(e.CHEAPER_COLOR || 'auto').toLowerCase(); // auto | always | never
  const forced = !!(e.FORCE_COLOR && e.FORCE_COLOR !== '0');
  const colorOk = !e.NO_COLOR && e.TERM !== 'dumb';
  return {
    marks: marks === 'always' || (marks === 'auto' && tty),
    color: colorOk && color !== 'never' && (color === 'always' || forced || tty),
  };
}

function entry(kind, key) {
  const t = kind === 'provider' ? DATA.provider : DATA.harness;
  return Object.prototype.hasOwnProperty.call(t, key) ? t[key] : null;
}

// plain tag, always exactly CELL_W characters
function tag(kind, key) {
  const e = entry(kind, key);
  if (!e) return '[--]';
  return kind === 'provider' ? `(${e.m})` : `[${e.m}]`;
}

// the cell, wrapped in SGR only when caps.color. An unknown key is never coloured.
function cell(kind, key, caps) {
  const t = tag(kind, key);
  const e = entry(kind, key);
  if (!e || !(caps && caps.color)) return t;
  return `\x1b[38;5;${e.a}m${t}\x1b[0m`;
}

function label(kind, key) {
  const e = entry(kind, key);
  return e ? e.l : null;
}

module.exports = { termCaps, tag, cell, label, CELL_W, MARK_W, DATA };

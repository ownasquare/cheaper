'use strict';
// Small pure helpers shared by the feature-evidence renderers (attribution_render.js).
//
// Two rules live here because every printed number passes through them:
//   * a figure that is unknown prints as a dash, NEVER as 0 (an unpriced stratum is NULL,
//     and a zero would claim a measurement that was never made);
//   * text that came from the gateway is stripped of control characters before it reaches
//     a terminal, so a label can never carry an escape sequence onto the user's screen.

// Colour only when stdout is a terminal and NO_COLOR is not on (https://no-color.org: a
// present, non-empty value turns it off). `cli/src/util.js` `c` always emits escapes, which
// is right for the older commands and wrong for something a script will pipe.
function colorEnabled(stream, env) {
  const e = env || process.env;
  if (e.NO_COLOR !== undefined && e.NO_COLOR !== '') return false;
  const s = stream === undefined ? process.stdout : stream;
  return !!(s && s.isTTY);
}

function palette(on) {
  const w = (code) => (s) => (on ? `\x1b[${code}m${s}\x1b[0m` : String(s));
  return { bold: w('1'), dim: w('2'), red: w('31'), green: w('32'), amber: w('38;5;208') };
}

const finite = (n) => n !== null && n !== undefined && n !== '' && Number.isFinite(Number(n));

function int(n) {
  return finite(n) ? Math.round(Number(n)).toLocaleString('en-US') : '—';
}

// A fraction (0.154) as a percentage with one decimal, two below 0.1% so a small estimate is
// not rounded to a flat zero. It is the same rounding the gateway's fixed verdict wording uses,
// so a figure here reads the same as the label beside it.
function pct(fraction) {
  if (!finite(fraction)) return '—';
  const p = Number(fraction) * 100;
  if (p === 0) return '0%';
  // "100.0%" and "97.0%" lose the pointless decimal; "0.4%" and "15.4%" keep theirs.
  return (Math.abs(p) < 0.1 ? p.toFixed(2) : p.toFixed(1)).replace(/\.0$/, '') + '%';
}

function usd(n) {
  if (!finite(n)) return '—';
  return '$' + Number(n).toLocaleString('en-US', { minimumFractionDigits: 2, maximumFractionDigits: 2 });
}

function ms(n) {
  if (!finite(n)) return '—';
  const v = Number(n);
  return v >= 1000 ? (v / 1000).toFixed(1) + ' s' : (v >= 10 ? Math.round(v) : v.toFixed(1)) + ' ms';
}

function duration(seconds) {
  if (!finite(seconds)) return '—';
  const s = Math.round(Number(seconds));
  if (s < 60) return s + 's';
  const m = Math.floor(s / 60);
  if (m < 60) return m + 'm ' + (s % 60) + 's';
  return Math.floor(m / 60) + 'h ' + (m % 60) + 'm';
}

// Server text, made safe for a terminal: control characters (including ESC) become spaces.
function clean(s) {
  return String(s === null || s === undefined ? '' : s)
    .replace(/[\u0000-\u001f\u007f-\u009f\u2028\u2029]/g, ' ').replace(/ {2,}/g, ' ').trim();
}

function wrap(text, width, indent) {
  const pad = ' '.repeat(indent);
  const out = [];
  let line = '';
  for (const word of clean(text).split(' ')) {
    if (line && (pad + line + ' ' + word).length > width) { out.push(pad + line); line = word; }
    else line = line ? line + ' ' + word : word;
  }
  if (line) out.push(pad + line);
  return out;
}

// Wall-clock `YYYY-MM-DD HH:MM` in a named zone (the system zone when none is given).
function stamp(epochSeconds, tz) {
  if (!finite(epochSeconds)) return '—';
  let parts;
  try {
    parts = new Intl.DateTimeFormat('en-CA', {
      timeZone: tz || undefined, hourCycle: 'h23', year: 'numeric', month: '2-digit',
      day: '2-digit', hour: '2-digit', minute: '2-digit',
    }).formatToParts(new Date(Number(epochSeconds) * 1000));
  } catch { return '—'; }
  const g = (t) => (parts.find((p) => p.type === t) || {}).value || '';
  return `${g('year')}-${g('month')}-${g('day')} ${g('hour')}:${g('minute')}`;
}

// The local calendar date (YYYY-MM-DD) in a zone, for the `today` window.
function localDate(nowMs, tz) {
  const parts = new Intl.DateTimeFormat('en-CA', {
    timeZone: tz || undefined, year: 'numeric', month: '2-digit', day: '2-digit',
  }).formatToParts(new Date(nowMs));
  const g = (t) => (parts.find((p) => p.type === t) || {}).value;
  return `${g('year')}-${g('month')}-${g('day')}`;
}

function localZone() {
  try { return Intl.DateTimeFormat().resolvedOptions().timeZone || 'UTC'; } catch { return 'UTC'; }
}

module.exports = { colorEnabled, palette, finite, int, pct, usd, ms, duration, clean, wrap, stamp,
  localDate, localZone };

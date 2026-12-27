'use strict';
// Small PURE helpers for the words and times that the terminal reports print (spec 009 T075, FR-098).
// Display only: nothing here changes a figure, a row, `--json` or a CSV file.
//
//   zoneNote(tz, own)  the one phrase that names the time zone a header uses
//   stampIn(ms, tz)    a time as a person writes it in that zone, `YYYY-MM-DD HH:MM`
//   plainPlurals(s)    "2 call(s)" -> "2 calls", "1 call(s) are" -> "1 call is"
//   splitCommands(s)   a command in backticks inside a sentence becomes a line of its own
//   fit(s, width)      a name that fits its cell, or is shortened with an ellipsis, never cut mid-word silently
//   sayOnce(short, none, seen)  a sentence that says nothing about the call is printed once, then a dash
//   once(lines, seen)  a block of lines that was already printed once is replaced by one short line

const F = require('./attribution_fmt');

const machineZone = () => F.localZone();

// "time zone America/Los_Angeles (this computer's)". `own` is true when the zone was not asked for, so the person
// knows the day boundaries follow the clock of the machine they are sitting at (the dashboard follows the browser,
// which is the same clock).
function zoneNote(tz, own) {
  return 'time zone ' + (tz || machineZone()) + (own ? " (this computer's)" : '');
}

// Wall-clock `YYYY-MM-DD HH:MM` for an instant in milliseconds, in the zone named. An absent zone is UTC, which is what
// these tables printed before this was a choice.
function stampIn(ms, tz) {
  if (ms === null || ms === undefined || !Number.isFinite(Number(ms))) return '—';
  return F.stamp(Number(ms) / 1000, tz || 'UTC');
}

const WORD = { call: 'calls', window: 'windows', segment: 'segments', row: 'rows', chat: 'chats' };

// The gateway writes "N call(s)". A person reads one or many. The verb that follows is corrected too ("1 call are" is
// not a sentence). Only a number directly in front of the word decides; "2 of 6 call(s)" is about six.
function plainPlurals(s) {
  return String(s === null || s === undefined ? '' : s).replace(
    /(\d[\d,]*)(\s+(?:priced\s+)?)(call|window|segment|row|chat)\(s\)(\s+(?:are|have))?/g,
    (m, num, mid, word, verb) => {
      const one = Number(String(num).replace(/,/g, '')) === 1;
      const v = verb ? (one ? (verb.trim() === 'are' ? ' is' : ' has') : verb) : '';
      return num + mid + (one ? word : WORD[word]) + v;
    });
}

// A command written between backticks inside a sentence is hard to read in a terminal and cannot be told from the
// words around it. "- refresh with `cheaper update`." leaves the sentence (a full stop in its place) and the command
// comes back in `commands`, to be printed on a line of its own after "Type this in a terminal:". Any other backticked
// word keeps its letters and loses the marks.
function splitCommands(s) {
  const commands = [];
  const text = String(s === null || s === undefined ? '' : s)
    .replace(/\s*([—–-]\s*)?[Rr]efresh with `([^`]+)`\.?/g, (m, dash, cmd) => { commands.push(cmd); return dash ? '.' : ''; })
    .replace(/`([^`]+)`/g, '$1')
    .replace(/\.\s*\./g, '.').replace(/\s+$/, '');
  return { text, commands };
}

// A cell that is too narrow shows an ellipsis; one that fits is printed whole. Callers size their columns from the
// widest value first, so the ellipsis only appears past a real limit.
function fit(s, width) {
  const t = String(s === null || s === undefined ? '' : s);
  return t.length <= width ? t : t.slice(0, Math.max(1, width - 1)) + '…';
}

// `seen` is a Map kept by the caller for one printed output. The first time a block of lines is printed it comes
// back whole; every later time it is one short line, so a sentence that is the same for four periods is read once.
function once(lines, seen) {
  if (!lines || lines.length < 2) return lines || [];
  const key = lines.join('\n');
  if (!seen.has(key)) { seen.set(key, lines[0]); return lines; }
  return [lines[0] + ' (explained above)'];
}

// A reason that is only "no plain reason is available" says the same nothing on every row. `none` lists such sentences;
// the first time one is printed it comes back whole, every later time it is a dash (as the dashboard does). Any other
// sentence is returned as it is.
function sayOnce(short, none, seen) {
  if (!none.includes(short)) return short;
  if (seen.has(short)) return '—';
  seen.add(short);
  return short;
}

module.exports = { zoneNote, stampIn, plainPlurals, splitCommands, fit, once, sayOnce, machineZone };

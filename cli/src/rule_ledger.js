'use strict';
// Rule compaction (specs/014-rule-compaction, FR-007 to FR-010): the line ledger and the checks a program can make.
// Pure: reads files only, writes nothing but the word-for-word search's planted reader (in a temp folder).
// Doc: docs/plugin/2026-12-29-rule-compaction-ledger.md.
//
// RULES THAT MATTER
//   * These checks only refuse. Passing them proves nothing about meaning (FR-011 judges that).
//   * Rule text appears only in the `text` of a finding, which is shown to the user. Never in a ledger or a result field.

const fs = require('fs');
const os = require('os');
const path = require('path');
const crypto = require('crypto');

const sha = (s) => crypto.createHash('sha256').update(s).digest('hex');
const REASONS = ['history', 'repetition', 'rationale', 'example'];

function splitLines(text) {
  const out = text.split('\n');
  if (out.length && out[out.length - 1] === '') out.pop();
  return out;
}

// Frontmatter and block comments, which Claude Code strips before loading: 1-based line numbers.
function notLoaded(lines) {
  const out = new Set();
  let i = 0;
  if (lines[0] === '---') {
    const end = lines.indexOf('---', 1);
    if (end > 0) for (; i <= end; i++) out.add(i + 1);
  }
  let fence = false;
  for (; i < lines.length; i++) {
    const t = lines[i].trim();
    if (/^(```|~~~)/.test(t)) fence = !fence;
    if (fence || !t.startsWith('<!--')) continue;
    let j = i;
    while (j < lines.length && !lines[j].includes('-->')) j++;
    if (j === lines.length || !lines[j].trim().endsWith('-->')) continue;
    for (; i <= j; i++) out.add(i + 1);
    i = j;
  }
  return out;
}

// Fenced blocks: the lines between the fences, with their 1-based numbers.
function fencedBlocks(lines) {
  const out = [];
  let open = null;
  lines.forEach((l, i) => {
    if (!/^\s*(```|~~~)/.test(l)) return;
    if (open === null) { open = i; return; }
    out.push({ from: open + 1, to: i + 1, body: lines.slice(open + 1, i).join('\n') });
    open = null;
  });
  return out;
}

// ---------------------------------------------------------------------------- words and numbers (FR-008)

const UNITS = { '%': '%', kb: 'kb', mb: 'mb', gb: 'gb', byte: 'byte', bytes: 'byte', ms: 'ms', s: 's', sec: 's',
  second: 's', seconds: 's', min: 'min', minute: 'min', minutes: 'min', h: 'h', hour: 'h', hours: 'h', day: 'day',
  days: 'day', week: 'week', weeks: 'week', month: 'month', months: 'month', year: 'year', years: 'year',
  token: 'token', tokens: 'token', x: 'x' };
const NUMBER_WORDS = 'zero|one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|thirteen|fourteen|fifteen|sixteen|seventeen|eighteen|nineteen|twenty|thirty|forty|fifty|sixty|seventy|eighty|ninety|hundred|thousand|million|half|twice|thrice|dozen';
const MONTHS = 'January|February|March|April|May|June|July|August|September|October|November|December';
const DATE_RE = new RegExp(`\\b\\d{4}-\\d{2}-\\d{2}\\b|\\b\\d{1,2} (?:${MONTHS})(?: \\d{4})?\\b|\\b(?:${MONTHS}) \\d{1,2}(?:, \\d{4})?\\b`, 'g');
const UNIT_ALT = Object.keys(UNITS).filter((u) => u !== '%').sort((a, b) => b.length - a.length).join('|');
const NUMBER_RE = new RegExp(`\\d+(?:[.,]\\d+)*(?:\\s?%|\\s?(?:${UNIT_ALT})(?![A-Za-z0-9]))?`, 'gi');

const normalNumber = (m) => {
  const num = m.match(/^\d+(?:[.,]\d+)*/)[0];
  const unit = m.slice(num.length).trim().toLowerCase();
  return unit ? `${num} ${UNITS[unit]}` : num;
};

// An environment variable's name in plain text: `$NAME`, or capitals joined by `_`.
const VARIABLE = /\$\{?[A-Z_][A-Z0-9_]+|\b[A-Z][A-Z0-9]*(?:_[A-Z0-9]+)+\b/g;

// The literal things a line holds. Each kind is taken out before the next is looked for.
function literals(text) {
  const out = { code: [], url: [], path: [], flag: [], date: [], number: [], word: [] };
  let rest = text;
  const take = (re, kind, pick) => {
    rest = rest.replace(re, (m, ...g) => {
      const v = pick ? pick(m, g) : m;
      out[kind].push(v);
      return ' ';
    });
  };
  take(/`([^`\n]+)`/g, 'code', (m, g) => g[0]);
  take(/\bhttps?:\/\/[^\s)>\]"']+/g, 'url', (m) => m.replace(/[.,;:]+$/, ''));
  take(/(?:~|\.{1,2})?\/?(?:[A-Za-z0-9_.@-]+\/)+[A-Za-z0-9_.@-]*|(?<![\w.-])\.env(?:\.[A-Za-z0-9_-]+)*|(?<![A-Za-z0-9_])[A-Za-z0-9_-]+(?:\.[A-Za-z0-9_-]+)*\.(?:md|js|mjs|cjs|jsx|ts|tsx|json|py|sh|toml|yaml|yml|txt|csv|env)(?:\.(?:backup|bak|example|local|dev|prod))*\b|(?<![\w.])\/[A-Za-z0-9_.-]{2,}/g,
    'path', (m) => m.replace(/\.+$/, ''));
  take(/(?<=^|[\s(])--?[A-Za-z][\w-]*/g, 'flag');
  take(DATE_RE, 'date');
  take(NUMBER_RE, 'number', normalNumber);
  take(new RegExp(`\\b(?:${NUMBER_WORDS})\\b`, 'gi'), 'word', (m) => m.toLowerCase());
  return out;
}

const CLASSES = {
  forbid: /\b(?:never|not|no|none|nor|cannot|refuse[sd]?|prohibit(?:ed|s)?|avoid(?:s|ed)?)\b/i,
  require: /\b(?:must|always|required?|requires|mandatory|needs? to)\b/i,
  advise: /\b(?:should|prefer(?:red|s)?|recommended)\b/i,
  allow: /\b(?:may(?!\s+\d)|can|allowed|optional)\b/i,
  only: /\b(?:only|solely)\b/i,
  except: /\b(?:unless|except|without|other than)\b/i,
  condition: /\b(?:if|when|whenever|before|after|until|while|during|once)\b/i,
  ask: /\b(?:ask(?:s|ed|ing)?|approv(?:al|e|es|ed)|confirm(?:s|ed|ation)?|permission)\b/i,
};

const plain = (text) => text.replace(/[’]/g, "'").replace(/n't\b/gi, ' not');
// FR-011: a line with one of these is a requirement, whatever a writer calls it, so it is never only linked.
const STRONG = /\b(?:never|must|always|required|shall|do not|ask first|only|except|unless|forbidden|mandatory)\b/i;
const binding = (text) => {
  const lit = literals(text);
  return STRONG.test(plain(text)) || directions(text).size > 0 || lit.flag.length > 0 || lit.code.length > 0;
};

const classesOf = (text) => new Set(Object.keys(CLASSES).filter((k) => CLASSES[k].test(plain(text))));

// A comparison word beside a number keeps its direction.
function directions(text) {
  const out = new Set();
  const N = `(?:\\d|(?:${NUMBER_WORDS})\\b)`;
  let rest = plain(text);
  const take = (re, dir) => { rest = rest.replace(re, () => { out.add(dir); return ' '; }); };
  take(new RegExp(`\\b(?:no|not) more than\\s+(?=${N})`, 'gi'), 'max');
  take(new RegExp(`\\b(?:no|not) (?:less|fewer) than\\s+(?=${N})`, 'gi'), 'min');
  take(new RegExp(`(?:\\b(?:at least|minimum(?: of)?|over|more than)|>=)\\s*(?=${N})`, 'gi'), 'min');
  take(new RegExp(`(?:\\b(?:at most|maximum(?: of)?|under|less than|fewer than|up to|below)|<=)\\s*(?=${N})`, 'gi'), 'max');
  take(new RegExp(`${N}\\d*(?:[.,]\\d+)*(?:\\s?[%A-Za-z]+)? or (?:more|over)\\b`, 'gi'), 'min');
  take(new RegExp(`${N}\\d*(?:[.,]\\d+)*(?:\\s?[%A-Za-z]+)? or (?:less|fewer|under)\\b`, 'gi'), 'max');
  return out;
}

// Mostly English, or the word table cannot read it.
function english(lines) {
  const text = lines.join(' ');
  const letters = text.match(/\p{L}/gu) || [];
  const other = letters.filter((ch) => ch.charCodeAt(0) > 127).length;
  if (letters.length && other / letters.length > 0.2) return false;
  const words = text.toLowerCase().match(/[a-z]+/g) || [];
  if (words.length < 60) return true;
  const common = words.filter((w) => /^(the|a|an|and|or|of|to|in|is|it|for|be|with|on|not)$/.test(w)).length;
  return common / words.length > 0.04;
}

// ---------------------------------------------------------------------------- the check

const stripCode = (s) => s.replace(/`[^`\n]*`/g, ' ');
const strengthsOf = (s) => classesOf(stripCode(s));
const directionsOf = (s) => directions(stripCode(s));
const holds = (text, v) => new RegExp(`(?<![\\w./-])${v.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')}(?![\\w-])`).test(text);
const union = (lines, fn) => new Set(lines.flatMap((l) => [...fn(l)]));
const allNumbers = (text) => new Set((text.match(NUMBER_RE) || []).map(normalNumber));
const MARKER = /\b[A-Z][A-Z0-9_]*=v\d+\b/g;
const OPPOSITE = { min: 'max', max: 'min' };

// Where the text of a source line went: compacted, verbatim and repetition entries claim copy lines.
const claims = (e) => e.how === 'compacted' || e.how === 'verbatim' || (e.how === 'moved' && e.why === 'repetition');

// Does a file load by itself, without anybody asking for it?
function loadsItself(file, configDir) {
  const f = path.resolve(file);
  if (/^(CLAUDE|CLAUDE\.local|AGENTS|GEMINI)\.md$/.test(path.basename(f))) return true;
  if (f.split(path.sep).join('/').includes('/.claude/rules/')) return true;
  return !!configDir && f.startsWith(path.join(path.resolve(configDir), 'rules') + path.sep);
}

function check(opts) {
  const { source, copy, ledger, signals = [], movedTo, linkedPath, configDir, sourcePath } = opts;
  const src = splitLines(source);
  const out = splitLines(copy);
  const findings = [];
  const seen = new Set();
  const add = (code, at = {}) => {
    const f = { code, ...at };
    if (f.line) f.text = src[f.line - 1];
    else if (f.copyLine) f.text = out[f.copyLine - 1];
    const key = JSON.stringify(f);
    if (!seen.has(key)) { seen.add(key); findings.push(f); }
  };
  if (!english(src)) add('cannot_check');
  if (ledger.source.sha !== sha(source)) add('source_digest');
  if (ledger.copy.sha !== sha(copy)) add('copy_digest');

  const skipped = notLoaded(src);
  const blocks = fencedBlocks(src);
  const inFence = new Set(blocks.flatMap((b) => Array.from({ length: b.to - b.from + 1 }, (x, i) => b.from + i)));
  const covered = new Map();
  const valid = [];
  for (const e of ledger.entries) {
    if (!Number.isInteger(e.from) || !Number.isInteger(e.to) || e.from < 1 || e.to < e.from || e.to > src.length
      || !['verbatim', 'compacted', 'moved', 'not_loaded'].includes(e.how)) { add('bad_entry'); continue; }
    for (let n = e.from; n <= e.to; n++) covered.set(n, (covered.get(n) || 0) + 1);
    const lines = [];
    for (let n = e.from; n <= e.to; n++) if (src[n - 1].trim()) lines.push(n);
    if (e.how === 'not_loaded') {
      for (const n of lines) if (!skipped.has(n)) add('not_loaded_wrong', { line: n });
      continue;
    }
    if (e.how === 'moved' && !REASONS.includes(e.why)) add('bad_reason', { line: e.from });
    if (claims(e)) {
      if (e.file && path.resolve(e.file) !== path.resolve(sourcePath || '')) { add('repetition_elsewhere', { line: e.from }); continue; }
      if (!Array.isArray(e.at)) { add(e.how === 'moved' ? 'repetition_elsewhere' : 'bad_entry', { line: e.from }); continue; }
      const [a, b] = e.at;
      if (!Number.isInteger(a) || !Number.isInteger(b) || a < 1 || b < a || b > out.length) { add('range_outside', { line: e.from }); continue; }
    }
    if (e.how === 'moved' && e.why !== 'repetition') {
      for (const n of lines) if (binding(src[n - 1])) add('moved_requirement', { line: n });
    }
    valid.push({ e, lines });
  }
  src.forEach((l, i) => {
    if (!l.trim()) return;
    if (!covered.has(i + 1)) add('uncovered', { line: i + 1 });
    else if (covered.get(i + 1) > 1) add('covered_twice', { line: i + 1 });
  });

  const claimed = new Map(); // copy line -> source line numbers that stand in it
  for (const { e, lines } of valid) {
    if (!claims(e)) continue;
    for (let n = e.at[0]; n <= e.at[1]; n++) claimed.set(n, [...(claimed.get(n) || []), ...lines]);
    if (e.how === 'verbatim' && src.slice(e.from - 1, e.to).join('\n') !== out.slice(e.at[0] - 1, e.at[1]).join('\n')) {
      add('verbatim_changed', { line: e.from });
    }
  }
  out.forEach((l, i) => { if (i > 0 && l.trim() && !claimed.has(i + 1)) add('added', { copyLine: i + 1 }); });

  const changed = new Set();
  for (const { e, lines } of valid) {
    if (e.how !== 'compacted') continue;
    const at = { copyLine: e.at[0] };
    const range = out.slice(e.at[0] - 1, e.at[1]).join('\n');
    const rangeLit = literals(range);
    const stands = [];
    for (let n = e.at[0]; n <= e.at[1]; n++) for (const s of claimed.get(n) || []) stands.push(src[s - 1]);
    for (const b of blocks) {
      if (lines.some((n) => n >= b.from && n <= b.to) && !range.includes(b.body)) add('command_lost', { line: b.from });
    }
    const missing = [];
    for (const n of lines.filter((x) => !inFence.has(x))) {
      const lit = literals(src[n - 1]);
      const here = { line: n, ...at };
      for (const v of lit.code) if (!rangeLit.code.includes(v)) add('command_lost', here);
      for (const v of lit.url) if (!holds(range, v)) add('url_lost', here);
      // Or the same reading of the range finds it: `*.test.js` yields `test.js`, which `holds` rejects after a dot.
      for (const v of lit.path) if (!holds(range, v) && !rangeLit.path.includes(v)) add('path_lost', here);
      for (const v of lit.flag) if (!holds(range, v)) add('flag_lost', here);
      for (const v of lit.date) if (!range.includes(v)) add('date_lost', here);
      for (const v of lit.word) if (!rangeLit.word.includes(v)) add('number_word_lost', here);
      for (const v of lit.number) if (!rangeLit.number.includes(v)) missing.push(here);
      const inRange = strengthsOf(range);
      for (const c of strengthsOf(src[n - 1])) if (!inRange.has(c)) add(`${c}_lost`, here);
      const dirs = directionsOf(range);
      for (const d of directionsOf(src[n - 1])) {
        if (!dirs.has(d)) add(dirs.has(OPPOSITE[d]) ? 'comparison_flipped' : 'comparison_lost', here);
      }
    }
    const had = union(stands, strengthsOf);
    for (const c of strengthsOf(range)) if (!had.has(c)) add(`${c}_added`, at);
    const hadDirs = union(stands, directionsOf);
    for (const d of directionsOf(range)) if (!hadDirs.has(d) && !hadDirs.has(OPPOSITE[d])) add('comparison_added', at);
    const extra = rangeLit.number.filter((v) => !allNumbers(stands.join('\n')).has(v));
    if (missing.length && extra.length) { add('number_changed', missing[0]); extra.forEach((v) => changed.add(v)); }
    else missing.forEach((m) => add('number_lost', m));
  }

  // Nothing invented (the first copy line names the linked document and is exempt).
  const srcLit = literals(source);
  const srcNumbers = allNumbers(source);
  const srcCode = new Set(src.flatMap((l) => literals(l).code));
  const srcWords = new Set((source.toLowerCase().match(new RegExp(`\\b(?:${NUMBER_WORDS})\\b`, 'g'))) || []);
  const bare = (v) => v.replace(/^\$\{?/, '');
  // Read the source the same way: `holds` alone rejects a name after a dot, as in `process.env.NAME`.
  const srcVars = new Set((source.match(VARIABLE) || []).map(bare));
  out.slice(1).forEach((l, i) => {
    const lit = literals(l);
    const at = { copyLine: i + 2 };
    for (const v of lit.number) if (!srcNumbers.has(v) && !changed.has(v)) add('number_invented', at);
    for (const v of lit.word) if (!srcWords.has(v)) add('number_invented', at);
    for (const v of lit.date) if (!srcLit.date.includes(v)) add('date_invented', at);
    for (const v of lit.code) if (!srcCode.has(v)) add('code_invented', at);
    for (const v of lit.url) if (!holds(source, v)) add('url_invented', at);
    for (const v of lit.path) if (!holds(source, v) && !srcLit.path.includes(v)) add('path_invented', at);
    for (const v of lit.flag) if (!holds(source, v) && !srcLit.flag.includes(v)) add('flag_invented', at);
    for (const v of (l.match(VARIABLE) || []).map(bare)) if (!srcVars.has(v) && !holds(source, v)) add('variable_invented', at);
  });

  // Word for word (FR-009): what the search recorded, and every NAME=v1 marker.
  const whole = out.join('\n');
  for (const w of ledger.wordForWord || []) {
    if (!src[w.line - 1]) { add('bad_entry'); continue; }
    const text = src[w.line - 1].slice(w.at, w.at + w.len);
    const own = valid.find(({ e }) => w.line >= e.from && w.line <= e.to && (e.how === 'compacted' || e.how === 'verbatim'));
    const target = own ? out.slice(own.e.at[0] - 1, own.e.at[1]).join('\n') : whole;
    if (!target.includes(text)) add('wordforword_changed', { line: w.line });
  }
  src.forEach((l, i) => {
    for (const m of l.match(MARKER) || []) if (!holds(whole, m)) add('wordforword_changed', { line: i + 1 });
  });

  // FR-010: 013 signals stay, the linked document is named and holds what moved.
  const lower = copy.toLowerCase();
  if (signals.filter((s) => lower.includes(s.toLowerCase())).length < Math.min(3, signals.length)) add('signal_lost');
  if (linkedPath && !(out[0] || '').includes(linkedPath)) add('first_line', { copyLine: 1 });
  if (movedTo) {
    let linked = null;
    try { linked = new Set(splitLines(fs.readFileSync(movedTo, 'utf8'))); } catch { add('linked_unreadable'); }
    if (linked) {
      for (const { e, lines } of valid) {
        if (e.how === 'moved') for (const n of lines) if (!linked.has(src[n - 1])) add('moved_missing', { line: n });
      }
    }
    if (loadsItself(movedTo, configDir) || copy.includes(`@${movedTo}`)) add('linked_loads');
  }
  return { ok: findings.length === 0, findings, counts: { sourceLines: src.length, copyLines: out.length, entries: ledger.entries.length } };
}

// The signals 013 reads for one rule file, for FR-010.
function signalsFor(file, rulesDir) {
  const rule = require('./rule_diet').loadRules({ rulesDir }).find((r) => path.resolve(r.file) === path.resolve(file));
  return rule ? rule.signals : [];
}

// ---------------------------------------------------------------------------- word-for-word search (FR-009)

const READER_DIRS = ['hooks', 'bin', 'skills', 'agents', 'commands'];
const MAX_READER = 1024 * 1024;

function walkReaders(dir, files, seen, skipped) {
  const real = fs.realpathSync(dir);
  if (seen.has(real)) return;
  seen.add(real);
  for (const n of fs.readdirSync(dir).sort()) {
    if (n === '.git' || n === 'node_modules') continue;
    const f = path.join(dir, n);
    const st = fs.statSync(f);
    if (st.isDirectory()) { walkReaders(f, files, seen, skipped); continue; }
    if (!st.isFile()) continue;
    if (st.size > MAX_READER) { skipped.push({ file: f, why: 'over 1 MB' }); continue; }
    const text = fs.readFileSync(f, 'utf8');
    if (text.includes('\0')) skipped.push({ file: f, why: 'binary' });
    else files.push({ file: f, text });
  }
}

// Hook commands in a settings file, and the scripts they name.
function settingsReaders(file, files, skipped, projectDir) {
  if (!fs.existsSync(file)) return;
  const json = JSON.parse(fs.readFileSync(file, 'utf8'));
  const commands = Object.values(json.hooks || {}).flatMap((groups) => [].concat(groups))
    .flatMap((g) => (g && g.hooks) || []).map((h) => h && h.command).filter((c) => typeof c === 'string');
  for (const command of commands) {
    files.push({ file, text: command });
    for (const token of command.match(/[^\s"']+/g) || []) {
      let f = token.replace(/^(~|\$HOME|\$\{HOME\})(?=\/)/, os.homedir());
      if (projectDir) f = f.replace(/^\$\{?CLAUDE_PROJECT_DIR\}?(?=\/)/, projectDir);
      if (path.isAbsolute(f) && fs.existsSync(f) && fs.statSync(f).isFile()) files.push({ file: f, text: fs.readFileSync(f, 'utf8') });
      else if (/\.(sh|js|py|mjs|cjs|rb)$/.test(f)) skipped.push({ file: token, why: 'script not found' });
    }
  }
}

function namesSource(text, sourcePath) {
  const dir = path.dirname(sourcePath);
  const folder = path.basename(dir);
  return [sourcePath, path.basename(sourcePath), dir, `${folder}/`, `'${folder}'`, `"${folder}"`].some((n) => text.includes(n));
}

// Quoted strings of 8 or more characters, in files that read or name the source, that stand in the source.
function quotedHits(files, sourcePath, text) {
  const src = splitLines(text);
  const hits = new Map();
  for (const { file, text: body } of files) {
    if (!namesSource(body, sourcePath)) continue;
    body.split('\n').forEach((line, i) => {
      for (const q of ['"', "'", '`']) {
        for (const m of line.matchAll(new RegExp(`${q}((?:[^${q}\\\\]|\\\\.){8,})${q}`, 'g'))) {
          for (const s of new Set([m[1], m[1].replace(/\\(.)/g, '$1')])) {
            src.forEach((l, n) => {
              const at = l.indexOf(s);
              const key = `${n}:${at}:${s.length}`;
              if (at >= 0 && !hits.has(key)) hits.set(key, { line: n + 1, at, len: s.length, reader: file, readerLine: i + 1 });
            });
          }
        }
      }
    });
  }
  return [...hits.values()];
}

// The search must first find a reader it planted itself; if it cannot, or a folder cannot be read, it stops with a
// reason instead of returning an empty list.
function findWordForWord(opts) {
  const { sourcePath, text, configDir, projectDir, readers = [], search = quotedHits } = opts;
  const planted = `planted-reader-${crypto.randomBytes(8).toString('hex')}`;
  let tmp = null;
  try {
    tmp = fs.mkdtempSync(path.join(os.tmpdir(), 'cheaper-reader-'));
    fs.writeFileSync(path.join(tmp, 'planted.js'), `// reads ${path.basename(sourcePath)}\nconst want = "${planted}";\n`);
    const probe = [];
    walkReaders(tmp, probe, new Set(), []);
    if (!search(probe, sourcePath, planted).length) return { ok: false, reason: 'the search did not find its own planted reader' };

    const files = [];
    const seen = new Set();
    const skipped = [];
    for (const d of READER_DIRS.map((n) => configDir && path.join(configDir, n))) {
      if (d && fs.existsSync(d)) walkReaders(d, files, seen, skipped);
    }
    for (const d of readers) walkReaders(d, files, seen, skipped);
    if (configDir) settingsReaders(path.join(configDir, 'settings.json'), files, skipped, projectDir);
    for (const n of projectDir ? ['settings.json', 'settings.local.json'] : []) {
      settingsReaders(path.join(projectDir, '.claude', n), files, skipped, projectDir);
    }
    return { ok: true, searched: files.length, skipped, strings: search(files, sourcePath, text) };
  } catch (e) {
    return { ok: false, reason: `a reader could not be read (${e.code || e.name}${e.path ? `: ${e.path}` : ''})` };
  } finally {
    if (tmp) fs.rmSync(tmp, { recursive: true, force: true });
  }
}

module.exports = {
  check, findWordForWord, quotedHits, signalsFor, literals, classesOf, directions, notLoaded, fencedBlocks,
  splitLines, loadsItself, sha, REASONS,
};

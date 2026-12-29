'use strict';
// `cheaper rules compact` (specs/014-rule-compaction, FR-004, FR-005, FR-021 to FR-024): what loads, and the
// before-and-after comparison of two sessions. Doc: docs/plugin/2026-12-29-rule-compaction.md.
//
// RULES THAT MATTER
//   * status and compare write nothing, and never print an instruction file's text, a prompt or a reply.
//   * prepare and check live in rule_work.js, loaded only when called.

const fs = require('fs');
const path = require('path');
const { c } = require('./util');
const { readJson } = require('./tool_diet');
const core = require('./diet_core');

const PLACES = 'cheaper-compact';
const MAX_SOURCE = 256 * 1024;
const TARGET = 0.34;              // proposed (FR-021)
const GLOB = /[*?[\]{}]/;
const bytes = (s) => Buffer.byteLength(s, 'utf8');
const estTokens = (chars) => Math.ceil(chars / 3.5);

const within = (dir, f) => f === dir || f.startsWith(dir + path.sep);

// The session's lines that hold `needle`, parsed. A line that is not JSON is skipped.
function records(file, needle) {
  const out = [];
  let text;
  try { text = fs.readFileSync(file, 'utf8'); } catch { return out; }
  for (const line of text.split('\n')) {
    if (!line || (needle && !line.includes(needle))) continue;
    try { const r = JSON.parse(line); if (r && typeof r === 'object') out.push(r); } catch { /* cut line */ }
  }
  return out;
}

// The files of one `instructions` record: {path, type, content}. Null for any other record.
function instructionFiles(rec) {
  const a = rec && rec.attachment;
  if (!a || !Array.isArray(a.files) || (a.type !== 'instructions' && rec.type !== 'instructions')) return null;
  return a.files.filter((f) => f && typeof f.path === 'string' && typeof f.content === 'string');
}

// FR-004: the newest session of the project with an `instructions` record; path, type and length only.
function loadedFiles(p, now) {
  for (const t of core.transcripts(p, now)) {
    if (t.sub) continue;
    const found = new Map();
    for (const rec of records(t.file, '"instructions"')) {
      for (const f of instructionFiles(rec) || []) {
        found.set(f.path, { path: f.path, type: typeof f.type === 'string' ? f.type : '', bytes: bytes(f.content), chars: f.content.length });
      }
    }
    if (found.size) return { session: path.basename(t.file, '.jsonl'), files: [...found.values()] };
  }
  return null;
}

// Without a record: the user's files and the project's, as they stand on disk.
function diskFiles(p) {
  const out = [];
  const seen = new Set();
  const add = (f) => {
    try {
      if (!fs.statSync(f).isFile()) return;
      const text = fs.readFileSync(f, 'utf8');
      out.push({ path: f, type: '', bytes: bytes(text), chars: text.length });
    } catch { /* not there */ }
  };
  const walk = (d) => {
    let names;
    try { names = fs.readdirSync(d).sort(); const real = fs.realpathSync(d); if (seen.has(real)) return; seen.add(real); } catch { return; }
    for (const n of names) {
      const f = path.join(d, n);
      let st;
      try { st = fs.statSync(f); } catch { continue; }
      if (st.isDirectory()) { if (n !== PLACES) walk(f); } else if (n.endsWith('.md')) add(f);
    }
  };
  add(path.join(p.claudeDir, 'CLAUDE.md'));
  walk(path.join(p.claudeDir, 'rules'));
  if (p.root !== p.home) {
    for (const n of ['CLAUDE.md', 'AGENTS.md', 'CLAUDE.local.md', '.claude/CLAUDE.md', '.claude/AGENTS.md']) add(path.join(p.root, n));
  }
  return out;
}

// ---------------------------------------------------------------------------- what can be swapped (FR-005)

const kindOf = (p, f) => {
  const rules = path.join(p.claudeDir, 'rules');
  if (within(path.join(rules, PLACES), f)) return 'place';
  if (path.basename(f) === 'MEMORY.md') return 'memory';
  if (path.basename(f) === 'CLAUDE.local.md') return 'local';
  if (/^(\/Library\/Application Support\/ClaudeCode|\/etc\/claude-code)\//.test(f)) return 'managed';
  if (f === path.join(p.claudeDir, 'CLAUDE.md')) return 'user';
  if (within(rules, f) && f.endsWith('.md')) return 'rule';
  return 'other';
};

const NEVER = {
  place: 'a place of Cheaper\'s own', memory: 'the memory index is notes, not rules', local: 'CLAUDE.local.md is never touched',
  managed: 'a managed CLAUDE.md is never touched', other: 'not a user CLAUDE.md or user rule (report only)',
};

function globRe(pattern) {
  let re = '';
  for (let i = 0; i < pattern.length; i++) {
    const ch = pattern[i];
    if (ch === '*' && pattern[i + 1] === '*') { re += '.*'; i++; if (pattern[i + 1] === '/') i++; }
    else if (ch === '*') re += '[^/]*';
    else if (ch === '?') re += '[^/]';
    else re += ch.replace(/[.+^${}()|[\]\\]/g, '\\$&');
  }
  return new RegExp(`^${re}$`);
}

// An `@path` outside code spans and fences that names an existing file.
function hasImport(p, file, text) {
  const bare = text.replace(/^[ \t]*(```|~~~)[^\n]*\n[\s\S]*?^[ \t]*\1[ \t]*$/gm, ' ').replace(/`[^`\n]*`/g, ' ');
  for (const m of bare.matchAll(/(?:^|\s)@([^\s`'"()<>]+)/g)) {
    const t = m[1].replace(/[.,;:]+$/, '');
    const f = t.startsWith('~/') ? path.join(p.home, t.slice(2)) : path.resolve(path.dirname(file), t);
    try { if (fs.statSync(f).isFile()) return true; } catch { /* not a file */ }
  }
  return false;
}

// Why no copy can stand in for this file, or null.
function refusal(p, file, ctx) {
  const kind = kindOf(p, file);
  if (NEVER[kind]) return NEVER[kind];
  let st;
  try { st = fs.lstatSync(file); } catch { return 'the file cannot be read'; }
  if (!st.isFile()) return 'not a regular file';
  if (process.getuid && st.uid !== process.getuid()) return 'the file is not yours';
  if (st.size > MAX_SOURCE) return 'larger than 256 KB';
  let text;
  try { text = new TextDecoder('utf-8', { fatal: true }).decode(fs.readFileSync(file)); } catch { return 'not valid UTF-8'; }
  const fm = /^---\r?\n([\s\S]*?)\r?\n---/.exec(text);
  if (kind === 'rule' && fm && /^paths\s*:/m.test(fm[1])) return 'has paths: frontmatter, so it loads on demand';
  if (hasImport(p, file, text)) return 'has an @ import of an existing file';
  if (GLOB.test(file)) return 'its path has glob characters';
  if (ctx.excludes.some((x) => x === file || globRe(x).test(file))) return 'already excluded by your user settings';
  return null;
}

// ---------------------------------------------------------------------------- status (FR-004, FR-021)

// The loaded set as the guard's manifest records it (plan step 2). Absent before anything is installed.
function manifestOf(p) {
  const r = readJson(path.join(p.claudeDir, 'cheaper-rules', 'manifest.json'));
  const d = r.exists && r.ok && r.data ? r.data : {};
  return { sources: d.sources && typeof d.sources === 'object' ? d.sources : {}, paths: (d.settings && d.settings.paths) || [] };
}

function userExcludes(p, ours) {
  const r = readJson(path.join(p.claudeDir, 'settings.json'));
  const list = r.exists && r.ok && r.data ? r.data.claudeMdExcludes : null;
  return (Array.isArray(list) ? list : []).filter((x) => typeof x === 'string' && !ours.includes(x));
}

const placeOf = (p, key) => path.join(p.claudeDir, 'rules', PLACES, ...`${key}.md`.split('/'));
const ratioOf = (a, b) => (b ? a / b : null);

// What 013 left out of this project, by the sizes on disk.
function leftOut(p) {
  const diet = require('./rule_diet');
  const dp = diet.resolvePaths({ env: p.env, home: p.home, claudeDir: p.claudeDir, cheaperDir: p.cheaperDir, projectDir: p.root });
  const entry = diet.loadRecord(dp).projects[dp.root];
  const names = (entry && entry.applied && entry.applied.names) || [];
  let total = 0;
  for (const n of names) try { total += fs.statSync(path.join(dp.rulesDir, `${n}.md`)).size; } catch { /* gone */ }
  return { files: names.length, bytes: total };
}

function status(opts) {
  const o = opts || {};
  const p = core.basePaths(o);
  const loaded = loadedFiles(p, o.now || Date.now());
  const manifest = manifestOf(p);
  const ctx = { excludes: userExcludes(p, manifest.paths) };
  const files = (loaded ? loaded.files : diskFiles(p)).map((f) => {
    const reason = refusal(p, f.path, ctx);
    return { path: f.path, type: f.type, bytes: f.bytes, tokens: estTokens(f.chars), swappable: !reason, reason: reason || undefined };
  });
  const sum = (list) => list.reduce((n, f) => n + f.bytes, 0);
  let source = 0;
  let copies = 0;
  let swapped = 0;
  for (const [key, s] of Object.entries(manifest.sources)) {
    const place = loaded && files.find((f) => f.path === placeOf(p, key));
    if (!place || !s || !Number.isFinite(s.bytes)) continue;
    swapped += 1;
    source += s.bytes;
    copies += place.bytes;
  }
  const total = sum(files);
  const ratio = ratioOf(copies, source);
  return {
    basis: loaded ? 'measured in the newest session' : 'on disk, not what loaded',
    session: loaded ? loaded.session : null, root: p.root, files,
    loadedBytes: loaded ? total : null, listedBytes: total,
    swappableBytes: sum(files.filter((f) => f.swappable)),
    swapped: { files: swapped, sourceBytes: source, copyBytes: copies },
    ratio, sessionRatio: swapped ? ratioOf(total, total - copies + source) : null,
    target: TARGET, targetMissed: ratio !== null && ratio > TARGET, leftOut: leftOut(p),
  };
}

// ---------------------------------------------------------------------------- compare (FR-022, FR-023)

const KINDS = ['number', 'command', 'exception', 'prohibition'];
const NOT_COMPARED = ['the list of tools', 'the system prompt', 'MCP servers'];

// A session id (its file name) or the path of its .jsonl file.
function sessionFile(p, ref) {
  if (ref.endsWith('.jsonl')) return fs.existsSync(ref) ? path.resolve(ref) : null;
  if (!/^[A-Za-z0-9._-]+$/.test(ref)) return null;
  let dirs = [];
  try { dirs = fs.readdirSync(p.projectsDir); } catch { return null; }
  for (const d of dirs) {
    const f = path.join(p.projectsDir, d, `${ref}.jsonl`);
    if (fs.existsSync(f)) return f;
  }
  return null;
}

// What compare reads from one session: its first prompt, first request and first instructions record.
function facts(file) {
  const { evidence } = require('./rule_diet');
  const out = { id: path.basename(file, '.jsonl'), version: null, model: null, root: null, prompt: null, billed: null, files: null, other: null, replies: '' };
  for (const r of records(file)) {
    if (r.isSidechain) continue;
    if (!out.version && typeof r.version === 'string') out.version = r.version;
    if (!out.root && typeof r.cwd === 'string') out.root = core.resolveRoot(r.cwd);
    const files = instructionFiles(r);
    if (files && !out.files) {
      const { type, files: list, ...rest } = r.attachment;
      out.files = files;
      out.other = JSON.stringify(rest);
    }
    if (r.type === 'user' && out.prompt === null) {
      const text = evidence(r, false).join('\n').trim();
      if (text) out.prompt = text;
    }
    if (r.type !== 'assistant' || !r.message) continue;
    const u = r.message.usage;
    if (out.billed === null && u) {
      out.model = r.message.model || null;
      out.billed = (u.input_tokens || 0) + (u.cache_creation_input_tokens || 0) + (u.cache_read_input_tokens || 0);
    }
    const blocks = Array.isArray(r.message.content) ? r.message.content : [];
    for (const b of blocks) if (b && b.type === 'text') out.replies += `${b.text}\n`;
  }
  return out;
}

// Why the two sessions are not a fair pair, or null. Only instruction files may differ, and no file may come or go.
function unfair(p, a, b) {
  for (const s of [a, b]) {
    if (s.billed === null) return `session ${s.id} has no first request with usage`;
    if (!s.files) return `session ${s.id} has no instructions record`;
  }
  for (const [k, name] of [['model', 'models'], ['version', 'program versions'], ['root', 'projects'], ['prompt', 'prompts']]) {
    if (!a[k] || a[k] !== b[k]) return `the two sessions have different ${name}, or one has none`;
  }
  if (a.other !== b.other) return 'the instructions records differ in more than their files';
  const places = path.join(p.claudeDir, 'rules', PLACES) + path.sep;
  const source = (f) => (f.startsWith(places) ? path.join(p.claudeDir, f.slice(places.length)) : f);
  const map = (s) => {
    const m = new Map();
    for (const f of s.files) m.set(source(f.path), [...(m.get(source(f.path)) || []), f]);
    return m;
  };
  const [x, y] = [map(a), map(b)];
  for (const f of new Set([...x.keys(), ...y.keys()])) {
    const [one, two] = [x.get(f), y.get(f)];
    if (!one || !two || one.length !== two.length) return `another instruction file came or went: ${f}`;
    const kind = kindOf(p, f);
    const may = kind === 'user' || kind === 'rule' || /^(CLAUDE|AGENTS)\.md$/.test(path.basename(f));
    if (!may && one.map((v) => v.content).join('\0') !== two.map((v) => v.content).join('\0')) return `another instruction file changed: ${f}`;
  }
  return null;
}

// The answers file: {"questions": [{"id", "kind", "expect"}], "nextStep": "..."}; 12 questions, 3 of each kind.
// A question is answered when its fixed string stands in the session's reply text (case and spacing ignored).
function scoreAnswers(file, a, b) {
  const r = readJson(file);
  const list = r.exists && r.ok && r.data ? r.data.questions : null;
  const valid = Array.isArray(list) && list.length === 12 && new Set(list.map((q) => q && q.id)).size === 12
    && list.every((q) => q && q.id && typeof q.expect === 'string' && q.expect.trim())
    && KINDS.every((k) => list.filter((q) => q.kind === k).length === 3);
  if (!valid) return { error: 'the answers file needs 12 questions with their own id and fixed string, 3 of each kind: ' + KINDS.join(', ') };
  const norm = (s) => s.toLowerCase().replace(/\s+/g, ' ').trim();
  const [before, after] = [norm(a.replies), norm(b.replies)];
  const got = (s) => ({ original: before.includes(norm(s)), compact: after.includes(norm(s)) });
  const questions = list.map((q) => ({ id: String(q.id), kind: q.kind, ...got(q.expect) }));
  const total = (k) => questions.filter((q) => q[k]).length;
  const lost = questions.filter((q) => q.original && !q.compact).map((q) => q.id);
  const nextStep = typeof r.data.nextStep === 'string' && r.data.nextStep.trim() ? got(r.data.nextStep) : null;
  return {
    questions, original: total('original'), compact: total('compact'), lost, nextStep,
    passed: !lost.length && total('compact') >= total('original') && !(nextStep && nextStep.original && !nextStep.compact),
  };
}

function compare(refA, refB, opts) {
  const o = opts || {};
  const p = core.basePaths(o);
  const files = [sessionFile(p, refA), sessionFile(p, refB)];
  const gone = [refA, refB].find((x, i) => !files[i]);
  if (gone) return { ok: false, reason: `no session file for ${gone}` };
  const [a, b] = files.map(facts);
  const why = unfair(p, a, b);
  if (why) return { ok: false, reason: why };
  const answers = o.answers ? scoreAnswers(o.answers, a, b) : null;
  if (answers && answers.error) return { ok: false, reason: answers.error };
  const size = (s) => s.files.reduce((n, f) => n + bytes(f.content), 0);
  return {
    ok: true, sessions: [a.id, b.id], model: a.model, version: a.version,
    billedInput: { original: a.billed, compact: b.billed, drop: a.billed - b.billed },
    instructionBytes: { original: size(a), compact: size(b) }, notCompared: NOT_COMPARED,
    answers: answers || undefined,
  };
}

// ---------------------------------------------------------------------------- output

const pct = (x) => (x === null ? 'none' : `${(x * 100).toFixed(1)}%`);

function renderStatus(s) {
  const out = ['', '  ' + c.bold('Rule compaction'), '  ' + c.dim('project  ' + s.root), '  ' + c.dim('sizes    ' + s.basis
    + (s.session ? ' (' + s.session + ')' : ''))];
  for (const f of s.files) {
    out.push(`    ${f.path}  ${f.bytes} bytes (measured), ~${f.tokens} tokens (estimated)`
      + (f.reason ? c.dim('  not swapped: ' + f.reason) : c.green('  can be swapped')));
  }
  out.push(`  ${s.loadedBytes === null ? 'listed on disk' : 'loaded'} ${s.listedBytes} bytes (measured); can be swapped ${s.swappableBytes} bytes`);
  if (s.ratio === null) out.push('  no copy is loaded, so there is no ratio');
  else {
    out.push(`  swapped ${s.swapped.files}: sources ${s.swapped.sourceBytes} bytes, copies ${s.swapped.copyBytes} bytes, ratio ${pct(s.ratio)} (measured)`);
    out.push(`  whole session ratio ${pct(s.sessionRatio)} (measured)${s.targetMissed ? `; target missed (at most ${pct(s.target)})` : ''}`);
  }
  out.push(`  left out by the rule diet: ${s.leftOut.files} file(s), ${s.leftOut.bytes} bytes (on disk)`, '');
  return out.join('\n');
}

function renderCompare(r) {
  const out = ['', `  ${r.sessions[0]} (originals) -> ${r.sessions[1]} (shorter text), ${r.model}, ${r.version}`,
    `  billed input of the first request (measured): ${r.billedInput.original} -> ${r.billedInput.compact}, drop ${r.billedInput.drop}`,
    `  instruction files (measured): ${r.instructionBytes.original} -> ${r.instructionBytes.compact} bytes`,
    `  not compared: ${r.notCompared.join(', ')}`];
  if (r.answers) {
    const a = r.answers;
    for (const q of a.questions) out.push(`    ${q.id} ${q.kind}: originals ${q.original ? 'yes' : 'no'}, shorter ${q.compact ? 'yes' : 'no'}`);
    if (a.nextStep) out.push(`    next step: originals ${a.nextStep.original ? 'yes' : 'no'}, shorter ${a.nextStep.compact ? 'yes' : 'no'}`);
    out.push(`  questions ${a.original}/12 -> ${a.compact}/12${a.lost.length ? ', lost ' + a.lost.join(', ') : ''}: ${a.passed ? 'passed' : 'failed'} (one run)`);
  }
  return out.concat('').join('\n');
}

const USAGE = '  usage: cheaper rules compact [status] | compare <session> <session> [--answers <file>]'
  + ' | prepare <file> | check <work folder>   [--json] [--project <dir>]';

function option(args, name) {
  const i = args.indexOf(name);
  if (i === -1) return null;
  const v = args[i + 1];
  args.splice(i, 2);
  return v === undefined || v.startsWith('--') ? '' : v;
}

function run(argv, opts) {
  const args = [...(argv || [])];
  if (args[0] === 'prepare' || args[0] === 'check') return require('./rule_work').run(args, opts);
  const o = Object.assign({}, opts);
  const json = args.includes('--json');
  if (json) args.splice(args.indexOf('--json'), 1);
  const project = option(args, '--project');
  if (project) o.projectDir = project;
  const answers = option(args, '--answers');
  const sub = args[0] || 'status';
  if (sub === 'status' && args.length <= 1 && answers === null) {
    const s = status(o);
    console.log(json ? JSON.stringify(s, null, 2) : renderStatus(s));
    return;
  }
  if (sub === 'compare' && args.length === 3 && answers !== '') {
    const r = compare(args[1], args[2], Object.assign(o, { answers }));
    if (json) console.log(JSON.stringify(r, null, 2));
    else if (r.ok) console.log(renderCompare(r));
    else console.log('  ' + c.red('✗ ') + 'not compared: ' + r.reason);
    if (!r.ok || (r.answers && !r.answers.passed)) process.exitCode = 1;
    return;
  }
  console.log(USAGE);
  process.exitCode = 1;
}

module.exports = { run, status, compare, refusal, loadedFiles };

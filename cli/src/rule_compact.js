'use strict';
// `cheaper rules compact` (specs/014-rule-compaction, FR-004, FR-005, FR-013, FR-016 to FR-018, FR-021 to FR-024):
// what loads, install, off, the self-check and the comparison of two sessions. Doc: docs/plugin/2026-12-29-rule-compaction.md.
//
// RULES THAT MATTER
//   * status and compare write nothing, and never print an instruction file's text, a prompt or a reply.
//   * Install writes copies and places first, then excludes and hook in ONE settings write. Restore reads the
//     settings back before a place is removed. A crash may load a rule twice, never not at all.
//   * prepare and check live in rule_work.js, loaded only when called.

const fs = require('fs');
const os = require('os');
const path = require('path');
const { c } = require('./util');
const { readJson } = require('./tool_diet');
const core = require('./diet_core');
const { globRe, placeFor, folderPlace, folderSource, ownsPlace, noteWritten, keepEdit, editedDir, storeDoc, sourceRefusal, hookBase, notRun } = require('../assets/plugin/hooks/rule_guard');

const PLACES = 'cheaper-compact';
const TARGET = 0.34;              // proposed (FR-021)
// FR-019 (T010). False until a real session has been seen to get an edited folder file back in that same session
// (research P10, P11, P14 and the edit): until then a project or folder file is reported and not swapped.
const FOLDER_SWAP = false;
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

// Without a record anywhere, status stops reading here and lists the files on disk.
const LOOK_SESSIONS = 40;
const LOOK_BYTES = 256 * 1024 * 1024;

// FR-004: the newest session of the project with an `instructions` record; path, type and length only.
function loadedFiles(p, now) {
  let read = 0;
  let looked = 0;
  // A subagent's file never counts, so those folders are not listed at all.
  for (const t of core.transcripts(p, now, { mainOnly: true })) {
    if (looked >= LOOK_SESSIONS || read >= LOOK_BYTES) break;
    looked += 1;
    read += t.size;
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
  if (folderSource(f) && !within(p.claudeDir, f)) return 'folder';
  return 'other';
};

const NEVER = {
  place: 'a place of Cheaper\'s own', memory: 'the memory index is notes, not rules', local: 'CLAUDE.local.md is never touched',
  managed: 'a managed CLAUDE.md is never touched', other: 'not a user CLAUDE.md or user rule (report only)',
};


// ---- project and folder files (FR-019)

// Git, if there is any, has to ignore the place. No `.git` upwards means no git; anything unsure is a refusal.
function gitRefusal(p, file) {
  const folder = path.dirname(file);
  for (let d = folder; !fs.existsSync(path.join(d, '.git')); d = path.dirname(d)) {
    if (d === path.dirname(d)) return null;
  }
  const env = { ...process.env, ...p.env };
  for (const k of ['GIT_DIR', 'GIT_WORK_TREE', 'GIT_INDEX_FILE', 'GIT_COMMON_DIR']) delete env[k];
  const place = `.claude/${path.basename(file)}`;
  const { status: code } = require('child_process').spawnSync('git', ['-C', folder, 'check-ignore', '-q', '--', place],
    { env, stdio: 'ignore', timeout: 5000 });
  if (code === 0) return null;
  return code === 1 ? `git would show or already tracks ${place} (report only)` : `git could not say whether it ignores ${place} (report only)`;
}

// An exclusion that leaves out the place and not the original would lose the rule.
function placeExcluded(p, file, userList) {
  const place = folderPlace(file);
  const lists = [userList];
  for (const dir of new Set([path.dirname(file), p.root].filter(Boolean))) {
    for (const n of ['settings.json', 'settings.local.json']) {
      const f = path.join(dir, '.claude', n);
      if (f === path.join(p.claudeDir, n)) continue;
      const list = (readJson(f).data || {}).claudeMdExcludes;
      if (Array.isArray(list)) lists.push(list);
    }
  }
  const hits = (x, f) => typeof x === 'string' && (x === f || globRe(x).test(f));
  return lists.some((list) => list.some((x) => hits(x, place) && !hits(x, file)));
}

function folderRefusal(p, file, ctx) {
  const place = folderPlace(file);
  if (within(p.claudeDir, place)) return 'its other place lies in the Claude config folder (report only)';
  const dir = path.dirname(place);
  if (isLink(dir)) return `${dir} is a symlink (report only)`;
  const held = Object.entries((ctx.record && ctx.record.sources) || {}).find(([, s]) => s.folder && s.path === file);
  let there = true;
  try { fs.lstatSync(place); } catch (e) { there = e.code !== 'ENOENT'; }
  if (there && !(held && ownsPlace(layout(p).root, held[0], held[1]))) return `the other place, ${place}, is taken (report only)`;
  if (placeExcluded(p, file, ctx.excludes)) return 'an exclusion would leave out its other place (report only)';
  const git = gitRefusal(p, file);
  if (git) return git;
  return ctx.folderSwap ? null
    : 'report only: not yet seen that a session gets an edited project or folder file back at once';
}

// Why no copy can stand in for this file, or null.
function refusal(p, file, ctx) {
  if (ctx.places && ctx.places.has(file)) return NEVER.place;
  const kind = kindOf(p, file);
  if (NEVER[kind]) return NEVER[kind];
  const alone = sourceRefusal(p.home, file, kind === 'rule');
  if (alone) return alone;
  const hits = (f) => (x) => x === f || globRe(x).test(f);
  if (ctx.excludes.some(hits(file))) return 'already excluded by your user settings';
  const managed = ctx.managed || [];
  if (managed.some(hits(file))) return 'already excluded by the managed settings';
  // A pattern that leaves out the copy and not the original would leave the rule out altogether (FR-016).
  if (kind !== 'folder' && [...ctx.excludes, ...managed].some(hits(placeOf(p, placeKey(p, file))))) {
    return 'an exclusion would leave out its copy';
  }
  return kind === 'folder' ? folderRefusal(p, file, ctx) : null;
}

const folderSwapOf = (o) => (o.folderSwap === undefined ? FOLDER_SWAP : Boolean(o.folderSwap));

// ---------------------------------------------------------------------------- status (FR-004, FR-021)

// The loaded set as the guard's manifest records it (plan step 2). Absent before anything is installed.
function manifestOf(p) {
  const r = readJson(path.join(p.claudeDir, 'cheaper-rules', 'manifest.json'));
  const d = r.exists && r.ok && r.data ? r.data : {};
  const s = d.settings || {};
  return { sources: d.sources && typeof d.sources === 'object' ? d.sources : {}, paths: [...(s.paths || []), ...(s.pending || [])] };
}

const excludeList = (file) => {
  const r = readJson(file);
  const list = r.exists && r.ok && r.data ? r.data.claudeMdExcludes : null;
  return (Array.isArray(list) ? list : []).filter((x) => typeof x === 'string');
};
const userExcludes = (p, ours) => excludeList(path.join(p.claudeDir, 'settings.json')).filter((x) => !ours.includes(x));
const managedFileOf = (p, o) => o.managedFile || (p.platform === 'darwin'
  ? '/Library/Application Support/ClaudeCode/managed-settings.json' : '/etc/claude-code/managed-settings.json');
// The two lists that leave a source out: the user's own entries (`ours` are Cheaper's) and the managed ones.
const exclusionsOf = (p, o, ours) => ({ excludes: userExcludes(p, ours), managed: excludeList(managedFileOf(p, o)) });

const placeOf = (p, key) => path.join(p.claudeDir, 'rules', PLACES, ...`${key}.md`.split('/'));
const placesOf = (p, sources) => new Map(Object.entries(sources).filter(([, s]) => s)
  .map(([key, s]) => [placeFor(p.claudeDir, key, s), s.path]));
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
  const ctx = {
    ...exclusionsOf(p, o, manifest.paths), record: manifest, places: placesOf(p, manifest.sources), folderSwap: folderSwapOf(o),
  };
  const installed = new Set(Object.values(manifest.sources).map((s) => s && s.path));
  const files = (loaded ? loaded.files : diskFiles(p)).map((f) => {
    const reason = refusal(p, f.path, ctx);
    return {
      path: f.path, type: f.type, bytes: f.bytes, tokens: estTokens(f.chars), swappable: !reason, reason: reason || undefined,
      installed: installed.has(f.path) || undefined,
    };
  });
  const sum = (list) => list.reduce((n, f) => n + f.bytes, 0);
  let source = 0;
  let copies = 0;
  let swapped = 0;
  for (const [key, s] of Object.entries(manifest.sources)) {
    const place = loaded && s && files.find((f) => f.path === placeFor(p.claudeDir, key, s));
    if (!place || !s || !Number.isFinite(s.bytes)) continue;
    swapped += 1;
    source += s.bytes;
    copies += place.bytes;
  }
  // FR-019: the sibling `.claude/CLAUDE.md` is read by Copilot CLI too.
  const copilot = [...new Set([
    ...files.filter((f) => path.basename(f.path) === 'CLAUDE.md' && kindOf(p, f.path) === 'folder' && !ctx.places.has(f.path)).map((f) => f.path),
    ...Object.values(manifest.sources).filter((s) => s && s.folder && path.basename(s.path) === 'CLAUDE.md').map((s) => s.path),
  ])];
  const notes = copilot.length
    ? [`Copilot CLI also reads .claude/CLAUDE.md, so with a copy there it would see both texts: ${copilot.join(', ')}`] : [];
  if (p.platform === 'win32') notes.push('on Windows rule compaction only reports: nothing is built or loaded');
  if (lost(o)) notes.push('the record of the swapped set is missing or cannot be read while your settings still hold it: run `cheaper rules compact off`');
  let edits = [];
  try { edits = fs.readdirSync(editedDir(p.claudeDir)); } catch { /* none */ }
  if (edits.length) notes.push(`edits made in a copy are kept in ${editedDir(p.claudeDir)} (${edits.length}): put them into your own files, then delete them there`);
  const hooksOff = hooksOffIn(p, o);
  if (hooksOff && readRecord(p)) notes.push(`hooks are switched off in ${hooksOff}, so no copy is kept up to date: the next look restores the originals`);
  const total = sum(files);
  const ratio = ratioOf(copies, source);
  return {
    basis: loaded ? 'measured in the newest session' : 'on disk, not what loaded',
    session: loaded ? loaded.session : null, root: p.root, files,
    switch: require('./rule_watch').switchState(o),
    loadedBytes: loaded ? total : null, listedBytes: total,
    swappableBytes: sum(files.filter((f) => f.swappable)),
    swapped: { files: swapped, sourceBytes: source, copyBytes: copies },
    ratio, sessionRatio: swapped ? ratioOf(total, total - copies + source) : null,
    target: TARGET, targetMissed: ratio !== null && ratio > TARGET, leftOut: leftOut(p),
    others: require('./rule_watch').others(o),
    notes, handRemoved: handRemoved(p), watch: require('./rule_watch').report(o),
  };
}

const handRemoved = (p) => { const m = readRecord(p); return Boolean(m && !m.bad && removedByHand(m)); };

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
  const held = placesOf(p, manifestOf(p).sources);
  const source = (f) => held.get(f) || (f.startsWith(places) ? path.join(p.claudeDir, f.slice(places.length)) : f);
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

// ---------------------------------------------------------------------------- install and off (FR-013, FR-018)

const HOOK_LIST = [['claudeMdExcludes'], ['hooks', 'SessionStart']];
const NOTE = 'cheaper-restored-note.md';
const DAY_MS = 86400000;

const layout = (p) => {
  const root = path.join(p.claudeDir, 'cheaper-rules');
  return {
    root, manifest: path.join(root, 'manifest.json'), guard: path.join(root, 'guard.js'), lock: path.join(root, '.lock'),
    places: path.join(p.claudeDir, 'rules', PLACES), settings: path.join(p.claudeDir, 'settings.json'),
  };
};
const note = (p) => path.join(layout(p).places, NOTE);
// The `echo` speaks when the guard cannot run at all (no `node`, or the folder gone): the model is then told to read.
const hookCommand = (p) => `node "${layout(p).guard}" || echo "${notRun(layout(p).settings)}"`;
const isOurs = (command, hook) => Boolean(command) && hookBase(command) === hookBase(hook);
const placeKey = (p, file) => path.relative(p.claudeDir, file).split(path.sep).join('/').replace(/\.md$/, '');
const sha = (x) => require('crypto').createHash('sha256').update(x).digest('hex');
const folderKey = (file) => `folder/${sha(file).slice(0, 16)}/${path.basename(file, '.md')}`;

// A folder place goes only while it holds Cheaper's bytes, and its `.claude` only when an install made it.
function removePlace(p, key, s) {
  const at = layout(p);
  const place = placeFor(p.claudeDir, key, s);
  if (s.folder) {
    if (ownsPlace(at.root, key, s)) fs.rmSync(place, { force: true });
    if (s.madeDir) try { fs.rmdirSync(path.dirname(place)); } catch { /* holds other files, or gone */ }
    return;
  }
  // An edited text that cannot be kept stays where it is: it then loads beside the original.
  if (keepEdit(at.root, p.claudeDir, key, s) === undefined) return;
  fs.rmSync(place, { force: true });
  for (let d = path.dirname(place); d !== at.places; d = path.dirname(d)) {
    try { fs.rmdirSync(d); } catch { break; }
  }
}
const isLink = (f) => { try { return fs.lstatSync(f).isSymbolicLink(); } catch { return false; } };
const ours = (m) => [...(m.settings.paths || []), ...(m.settings.pending || [])];

// Written beside the target and renamed. The temporary name never ends in `.md`.
function putFile(file, data, tmpDir) {
  fs.mkdirSync(path.dirname(file), { recursive: true });
  const tmp = path.join(tmpDir || path.dirname(file), `.tmp-${process.pid}-${path.basename(file)}.part`);
  fs.writeFileSync(tmp, data, { mode: 0o600 });
  fs.renameSync(tmp, file);
}

// null: nothing installed. {bad}: a record that cannot be used, so nothing is touched.
function readRecord(p) {
  const r = readJson(layout(p).manifest);
  if (!r.exists) return r.ok ? null : { bad: true };
  const d = r.data;
  const good = r.ok && d.sources && d.settings && Array.isArray(d.settings.paths) && typeof d.settings.hook === 'string';
  return good ? d : { bad: true };
}
const writeRecord = (p, m) => putFile(layout(p).manifest, `${JSON.stringify(m, null, 2)}\n`);

// ---- the second list (FR-018): what each config folder's set left out, kept outside that folder so that a record
// that is deleted or damaged can be made again. One file per config folder.

const setsDir = (p) => path.join(p.cheaperDir, 'rule-compact-sets');
const setFile = (p) => path.join(setsDir(p), `${sha(path.resolve(p.claudeDir)).slice(0, 16)}.json`);

function readSet(p) {
  const d = readJson(setFile(p)).data;
  return d && d.claudeDir && Array.isArray(d.paths) && typeof d.hook === 'string' && d.sources ? d : null;
}

function writeSet(p, m) {
  const sources = Object.fromEntries(Object.entries(m.sources).map(([key, s]) => [key, {
    path: s.path, sha: s.sha, bytes: s.bytes, copySha: s.copySha, folder: s.folder, madeDir: s.madeDir,
  }]));
  putFile(setFile(p), `${JSON.stringify({
    claudeDir: path.resolve(p.claudeDir), hook: m.settings.hook, paths: ours(m),
    createdKeys: m.settings.createdKeys, createdFile: m.settings.createdFile, sources,
  }, null, 2)}\n`);
}

function forgetSet(p) {
  fs.rmSync(setFile(p), { force: true });
  try { fs.rmdirSync(setsDir(p)); } catch { /* holds other folders' lists, or absent */ }
}

// False while another process writes the set of this folder.
function idle(opts) {
  const at = layout(paths(opts || {}));
  if (!fs.existsSync(at.root)) return true;
  const release = core.tryLock(at.lock, 60000);
  if (release) release();
  return Boolean(release);
}

// FR-018: the line `off` leaves for a day goes at the next look or command after it.
const sweep = (opts) => sweepNote(paths(opts || {}), (opts || {}).now || Date.now());

// Every config folder that holds a set (FR-018a: an uninstall takes back all of them).
function setDirs(opts) {
  const p = paths(opts || {});
  let names = [];
  try { names = fs.readdirSync(setsDir(p)); } catch { return []; }
  return names.map((n) => (readJson(path.join(setsDir(p), n)).data || {}).claudeDir).filter((d) => typeof d === 'string');
}

// What the settings file holds now of what Cheaper writes.
function wiredIn(p) {
  const r = readJson(layout(p).settings);
  if (!r.exists || !r.ok) return { unreadable: r.exists || !r.ok, hook: false, excludes: [] };
  const groups = (r.data.hooks && r.data.hooks.SessionStart) || [];
  return {
    unreadable: false,
    hook: Array.isArray(groups) && groups.some((g) => (g.hooks || []).some((h) => isOurs(h.command, hookCommand(p)))),
    excludes: Array.isArray(r.data.claudeMdExcludes) ? r.data.claudeMdExcludes : [],
  };
}

const stillSet = (set, now) => Boolean(set) && (now.unreadable || now.hook || set.paths.some((x) => now.excludes.includes(x)));

// The record is gone or cannot be read while something of the set stands in the settings.
function lost(opts) {
  const p = paths(opts || {});
  const m = readRecord(p);
  if (m && !m.bad) return false;
  const now = wiredIn(p);
  return now.hook || stillSet(readSet(p), now);
}

// FR-018: makes a missing or damaged record again from the second list. Returns why it cannot, or null.
function recover(p) {
  const m = readRecord(p);
  if (m && !m.bad) return null;
  const set = readSet(p);
  const now = wiredIn(p);
  if (stillSet(set, now)) {
    writeRecord(p, {
      version: 1, epoch: 1, checkedVersions: [],
      settings: {
        file: layout(p).settings, paths: set.paths, pending: [], hook: set.hook,
        createdKeys: set.createdKeys, createdFile: set.createdFile,
      },
      sources: set.sources,
    });
    return null;
  }
  // Without the list, Cheaper's entries cannot be told from the user's own: nothing is taken out.
  if (now.hook) {
    return `${layout(p).settings} holds Cheaper's SessionStart hook, but ${m ? 'its record cannot be read' : 'no record of it is here'}. `
      + 'Remove that hook by hand, and those of these claudeMdExcludes entries that name a rule file you want to load again: '
      + `${now.excludes.join(', ')}`;
  }
  if (m) return `${layout(p).manifest} cannot be read; nothing was removed`;
  if (set) forgetSet(p);
  return null;
}

// ---- the stored choice (FR-002)

function readStore(p) {
  const r = readJson(p.features);
  if (!r.exists) return { ok: r.ok, doc: { version: 1, overrides: {} }, text: '' };
  let good = false;
  try { good = r.ok && Boolean(storeDoc(fs.readFileSync(p.features))); } catch { /* not UTF-8: not usable */ }
  return { ok: good, doc: r.data, text: r.text };
}

function storeChoice(p, state) {
  const s = readStore(p);
  if (!s.ok) return `${p.features} cannot be read, so the choice cannot be stored`;
  s.doc.overrides.rule_compact = state;
  s.doc.updated_at = Math.floor(Date.now() / 1000);
  require('./tool_diet').writeJsonAtomic(p.features, s.doc, s.text, 0o600);
  return null;
}

// ---- refusals (FR-013): nothing has been written when one is returned

function foreignPlace(p, allowed) {
  const walk = (d) => {
    let list;
    try { list = fs.readdirSync(d, { withFileTypes: true }); } catch (e) { return e.code === 'ENOENT' ? null : d; }
    for (const n of list) {
      if (n.name === '.DS_Store') continue; // the file manager's, in any folder a user has opened
      const f = path.join(d, n.name);
      const bad = n.isDirectory() ? walk(f) : n.isFile() && allowed.has(f) ? null : f;
      if (bad) return bad;
    }
    return null;
  };
  return walk(layout(p).places);
}

// The settings file that switches the user's hooks off, so that no session runs the guard; null when none does.
function hooksOffIn(p, o) {
  const managed = managedFileOf(p, o);
  return [layout(p).settings, managed].find((f) => {
    const d = readJson(f).data || {};
    return d.disableAllHooks === true || (f === managed && d.allowManagedHooksOnly === true);
  }) || null;
}

// What refuses every install, whatever the file: asked before a model call is paid for, and again by the install.
function setupRefusal(p, m, o) {
  const at = layout(p);
  if (p.platform === 'win32') return 'on Windows rule compaction only reports';
  if (/["$`\\]/.test(p.claudeDir)) return 'the config folder path cannot stand in a hook command';
  for (const d of [p.claudeDir, path.dirname(at.places), at.places, at.root]) if (isLink(d)) return `${d} is a symlink`;
  const why = require('./rule_diet').unreadableReason(at.settings, HOOK_LIST);
  if (why) return why;
  const hooksOff = hooksOffIn(p, o);
  if (hooksOff) return `hooks are switched off in ${hooksOff}`;
  if (m && m.bad) return `${at.manifest} cannot be read`;
  if (!m && wiredIn(p).hook && !readSet(p)) return `${at.settings} holds Cheaper's hook without its record; run \`cheaper rules compact off\``;
  if (/^(1|true|yes|on)$/i.test(String(p.env.CHEAPER_LAYERS_DISABLE || '').trim())) return 'CHEAPER_LAYERS_DISABLE is set, so rule compaction is off';
  return readStore(p).ok ? null : `${p.features} cannot be read, so the choice cannot be stored`;
}

// `files` are the sources about to be built.
function preflight(opts, files = []) {
  const p = paths(opts);
  const m = readRecord(p);
  const why = setupRefusal(p, m, opts || {});
  if (why) return why;
  const keys = [...Object.keys((m && m.sources) || {}), ...files.map((f) => placeKey(p, f))];
  const foreign = foreignPlace(p, new Set([note(p), ...keys.map((k) => placeOf(p, k))]));
  return foreign ? `${foreign} is not a file of Cheaper's` : null;
}

// FR-017 before any call is paid for: a result that could not be installed is not asked for. A failed check restores.
async function proveSwap(opts) {
  const o = opts || {};
  const p = paths(o);
  const m = readRecord(p);
  const check = await selfCheck(p, o, (m && !m.bad && m.checkedVersions) || []);
  if (check.result === 'failed' && m) restore(p, o);
  return check;
}

function installRefusal(p, m, item, o) {
  const setup = setupRefusal(p, m, o);
  if (setup) return setup;
  const keys = [...Object.keys((m && m.sources) || {}), item.key];
  const foreign = foreignPlace(p, new Set([note(p), ...keys.map((k) => placeOf(p, k))]));
  if (foreign) return `${foreign} is not a file of Cheaper's`;
  if (item.folder) {
    const taken = refusal(p, item.path, { ...exclusionsOf(p, o, m ? ours(m) : []), record: m, folderSwap: folderSwapOf(o) });
    if (taken) return `${item.path}: ${taken}`;
  }
  return null;
}

// The passed work folder, checked against the source's present bytes.
function workItem(p, dir, ctx) {
  const L = require('./rule_ledger');
  let meta;
  let source;
  let copy;
  let ledger;
  try {
    meta = JSON.parse(fs.readFileSync(path.join(dir, 'meta.json'), 'utf8'));
    source = fs.readFileSync(meta.sourcePath);
    copy = `${L.splitLines(fs.readFileSync(path.join(dir, 'copy.md'), 'utf8')).join('\n')}\n`;
    ledger = fs.readFileSync(path.join(dir, 'ledger.json'), 'utf8');
  } catch (e) { return { reason: `cannot read the work folder (${e.code || e.message})` }; }
  const done = meta.passed;
  if (meta.state !== 'passed' || !done || !done.writer || !done.reviewer) return { reason: 'the work folder has not passed a full judgement' };
  if (sha(source) !== done.sourceSha) return { reason: 'the source changed since it was checked; build the copy again' };
  if (sha(copy) !== done.copySha) return { reason: 'the copy changed since it was judged' };
  const file = meta.sourcePath;
  const why = refusal(p, file, ctx);
  if (why) return { reason: `${file}: ${why}` };
  const folder = kindOf(p, file) === 'folder';
  return {
    folder, key: folder ? folderKey(file) : placeKey(p, file), path: file, sha: done.sourceSha, bytes: source.length, copy, ledger,
    putBack: meta.putBack || 0, writer: done.writer, reviewer: done.reviewer,
  };
}

// ---- the writes (FR-013): copies and places first, read back, then excludes and hook in ONE settings write

// Runs `fn` holding the lock of the installed set.
function locked(p, fn) {
  const at = layout(p);
  fs.mkdirSync(at.root, { recursive: true, mode: 0o700 });
  const release = core.tryLock(at.lock, 60000);
  if (!release) return { ok: false, reason: 'another process is writing; try again' };
  try { return fn(); } finally { release(); }
}

function commit(p, item, checked, step) {
  const at = layout(p);
  const old = readRecord(p);
  const { writeSettings } = require('./rule_diet');
  const prior = readJson(at.settings);
  if (!prior.ok) return { ok: false, reason: `${at.settings} is not readable` };
  const hook = hookCommand(p);
  const hooks = (prior.data.hooks || {});
  const hooked = (hooks.SessionStart || []).some((g) => (g.hooks || []).some((h) => isOurs(h.command, hook)));
  const created = [['claudeMdExcludes', prior.data.claudeMdExcludes], ['hooks', prior.data.hooks], ['hooks.SessionStart', hooks.SessionStart]]
    .filter(([, v]) => v === undefined).map(([k]) => k);
  const kept = (old && old.settings) || {};
  const m = {
    version: 1, epoch: ((old && old.epoch) || 0) + 1, installedAt: new Date().toISOString(), checkedVersions: checked,
    settings: {
      file: at.settings, paths: kept.paths || [], pending: [...new Set([...(kept.pending || []), item.path])], hook,
      createdKeys: [...new Set([...(kept.createdKeys || []), ...created])], createdFile: old ? kept.createdFile : !prior.exists,
    },
    sources: { ...((old && old.sources) || {}) },
  };
  m.sources[item.key] = {
    path: item.path, sha: item.sha, bytes: item.bytes, copySha: sha(item.copy), copyBytes: bytes(item.copy),
    putBack: item.putBack, writer: item.writer, reviewer: item.reviewer,
  };
  if (item.folder) {
    const before = old && old.sources[item.key];
    const madeDir = before ? before.madeDir : !fs.existsSync(path.dirname(folderPlace(item.path)));
    Object.assign(m.sources[item.key], { folder: true, madeDir });
  }
  const verified = path.join(at.root, 'verified', `${item.key}.md`);
  const place = placeFor(p.claudeDir, item.key, m.sources[item.key]);
  putFile(verified, item.copy, at.root); step('verified');
  putFile(path.join(at.root, 'ledger', `${item.key}.json`), item.ledger || '{}\n', at.root); step('ledger');
  putFile(at.guard, fs.readFileSync(require.resolve('../assets/plugin/hooks/rule_guard'))); step('guard');
  const before = old && old.sources[item.key];
  if (before && keepEdit(at.root, p.claudeDir, item.key, before) === undefined) return { ok: false, reason: `an edit in ${place} cannot be kept` };
  writeRecord(p, m); writeSet(p, m); step('record');
  noteWritten(at.root, item.key, sha(item.copy));
  // Beside the target for a folder place, which may be on another volume than the config folder.
  putFile(place, item.copy, item.folder ? undefined : at.root); step('place');
  if (sha(fs.readFileSync(place)) !== sha(item.copy) || sha(fs.readFileSync(verified)) !== sha(item.copy)) {
    return { ok: false, reason: 'the copy did not read back' };
  }
  fs.rmSync(note(p), { force: true });
  if (sha(fs.readFileSync(item.path)) !== item.sha) return { ok: false, reason: 'the source changed while it was being installed' };
  const data = prior.data;
  data.claudeMdExcludes = data.claudeMdExcludes || [];
  if (!data.claudeMdExcludes.includes(item.path)) data.claudeMdExcludes.push(item.path);
  if (!hooked) {
    data.hooks = data.hooks || {};
    data.hooks.SessionStart = [...(data.hooks.SessionStart || []), { hooks: [{ type: 'command', command: hook }] }];
  } else renewHook(data, hook);
  fs.mkdirSync(p.claudeDir, { recursive: true });
  if (!writeSettings(p, at.settings, data, prior)) return { ok: false, reason: `${at.settings} changed while it was being written` };
  step('settings');
  m.settings.paths = [...new Set([...m.settings.paths, item.path])];
  m.settings.pending = m.settings.pending.filter((x) => x !== item.path);
  writeRecord(p, m); step('done');
  return { ok: true, key: item.key, settings: at.settings, paths: m.settings.paths, sourceBytes: item.bytes, copyBytes: bytes(item.copy) };
}

// An entry written by an earlier version of Cheaper is brought to today's command. True when it changed.
function renewHook(data, hook) {
  let changed = false;
  for (const g of (data.hooks && data.hooks.SessionStart) || []) {
    for (const h of g.hooks || []) if (isOurs(h.command, hook) && h.command !== hook) { h.command = hook; changed = true; }
  }
  return changed;
}

// ---- restore (FR-018) and hand removal

// An exclusion or the hook entry that the settings file no longer holds. An unparsable file proves nothing.
function removedByHand(m) {
  // A first install that was stopped half way: nothing of it can have been taken out yet.
  if (!m.settings.paths.length && (m.settings.pending || []).length) return false;
  const r = readJson(m.settings.file);
  if (!r.exists) return r.ok;
  if (!r.ok) return false;
  const list = r.data.claudeMdExcludes || [];
  const groups = (r.data.hooks && r.data.hooks.SessionStart) || [];
  const hooked = groups.some((g) => (g.hooks || []).some((h) => isOurs(h.command, m.settings.hook)));
  return !hooked || m.settings.paths.some((x) => !list.includes(x));
}

// Removes what was recorded as added, and nothing else. Returns why the file was left, or null.
function unwire(p, m) {
  const at = layout(p);
  const { unreadableReason, writeSettings } = require('./rule_diet');
  const why = unreadableReason(at.settings, HOOK_LIST);
  if (why) return why;
  const prior = readJson(at.settings);
  if (!prior.exists) return null;
  const data = prior.data;
  const mine = new Set(ours(m));
  const made = new Set(m.settings.createdKeys || []);
  let changed = false;
  if (Array.isArray(data.claudeMdExcludes)) {
    const left = data.claudeMdExcludes.filter((x) => !mine.has(x));
    changed = left.length !== data.claudeMdExcludes.length;
    data.claudeMdExcludes = left;
    if (!left.length && made.has('claudeMdExcludes')) delete data.claudeMdExcludes;
  }
  const groups = data.hooks && data.hooks.SessionStart;
  if (Array.isArray(groups)) {
    const left = [];
    for (const g of groups) {
      const keep = (g.hooks || []).filter((h) => !isOurs(h.command, m.settings.hook));
      if (keep.length === (g.hooks || []).length) left.push(g);
      else { changed = true; if (keep.length) left.push({ ...g, hooks: keep }); }
    }
    data.hooks.SessionStart = left;
    if (!left.length && made.has('hooks.SessionStart')) delete data.hooks.SessionStart;
    if (made.has('hooks') && !Object.keys(data.hooks).length) delete data.hooks;
  }
  if (!changed) return null;
  if (m.settings.createdFile && !Object.keys(data).length) fs.unlinkSync(at.settings);
  else if (!writeSettings(p, at.settings, data, prior)) return `${at.settings} changed while it was being written`;
  return null;
}

// Read back: no original is excluded and our hook is gone.
function stillWired(p, m) {
  const r = readJson(layout(p).settings);
  if (!r.exists) return !r.ok;
  if (!r.ok) return true;
  const list = r.data.claudeMdExcludes || [];
  const groups = (r.data.hooks && r.data.hooks.SessionStart) || [];
  return ours(m).some((x) => list.includes(x)) || groups.some((g) => (g.hooks || []).some((h) => isOurs(h.command, m.settings.hook)));
}

// The order: the originals' text into the places, then the settings, then read back, and only then the places go.
function restore(p, o) {
  const step = o.step || (() => {});
  const cannot = recover(p);
  if (cannot) return { ok: false, reason: cannot };
  const seen = readRecord(p);
  if (!seen) return { ok: true, restored: [] };
  return locked(p, () => {
    const at = layout(p);
    const m = readRecord(p);
    if (!m || m.bad) return { ok: !m, restored: [], reason: m ? `${at.manifest} cannot be read` : undefined };
    m.epoch += 1;
    writeRecord(p, m); step('epoch');
    require('../assets/plugin/hooks/rule_guard').run({ configDir: p.claudeDir, env: { ...p.env, CHEAPER_LAYERS_DISABLE: '1' } });
    step('originals');
    const why = unwire(p, m);
    step('settings');
    if (why || stillWired(p, m)) {
      return { ok: false, reason: `${why || `${at.settings} still holds an entry of Cheaper's`}; the places, the guard and the record stay` };
    }
    const originals = Object.values(m.sources).map((s) => s.path);
    for (const [key, s] of Object.entries(m.sources)) removePlace(p, key, s);
    step('places');
    if (originals.length) {
      putFile(note(p), `Rule compaction is off. A session opened before this must read these files now: ${originals.join(', ')}\n`, at.root);
    }
    step('note');
    for (const n of ['verified', 'ledger', 'written', 'guard.js']) fs.rmSync(path.join(at.root, n), { recursive: true, force: true });
    fs.rmSync(at.manifest, { force: true }); // last, so that a stopped restore can be run again
    forgetSet(p);
    step('record');
    return { ok: true, restored: originals };
  });
}

// The line left for open sessions goes after a day.
function sweepNote(p, now) {
  try {
    if (now - fs.statSync(note(p)).mtimeMs < DAY_MS) return;
    fs.rmSync(note(p));
    fs.rmdirSync(layout(p).places);
  } catch { /* no line, or other files beside it */ }
}

function cleanRoot(p) {
  try { fs.rmdirSync(layout(p).root); } catch { /* not empty */ }
}

const paths = (opts) => {
  const p = core.basePaths(opts);
  p.backups = path.join(p.cheaperDir, 'rule-compact-backups');
  return p;
};

// `cheaper rules compact off`: the user's own choice, stored, and the originals back at once. `ok` is the restore
// alone, which is what an uninstall needs; `unstored` says why the choice could not be kept (a store that cannot be
// used reads as off meanwhile), and the command reports that as a failure.
function off(opts) {
  const o = opts || {};
  const p = paths(o);
  sweepNote(p, o.now || Date.now());
  const unstored = storeChoice(p, 'off');
  const r = restore(p, o);
  cleanRoot(p);
  return { ...r, unstored: unstored || undefined, reason: [r.reason, unstored].filter(Boolean).join('; ') || undefined };
}

// Restore without a stored choice: an uninstall is not the user switching the feature off.
function restoreAll(opts) {
  const o = opts || {};
  const p = paths(o);
  sweepNote(p, o.now || Date.now());
  const r = restore(p, o);
  cleanRoot(p);
  return r;
}

// Sources that left the set (deleted, skipped, given `paths:`): each file's exclude goes, then its copy. The record
// says the path is leaving before the settings change, so no guard or look takes it for a removal by hand; a stop
// anywhere loads the rule at least once and the next call finishes. With no source left, everything is restored.
function drop(files, opts) {
  const o = opts || {};
  const p = paths(o);
  const step = o.step || (() => {});
  const seen = readRecord(p);
  if (!seen || seen.bad) return { ok: !seen, dropped: [] };
  const gone = Object.entries(seen.sources).filter(([, s]) => files.includes(s.path));
  if (!gone.length) return { ok: true, dropped: [] };
  const names = gone.map(([, s]) => s.path);
  if (gone.length === Object.keys(seen.sources).length) {
    const r = restoreAll(o);
    return { ...r, dropped: r.ok ? names : [] };
  }
  return locked(p, () => {
    const at = layout(p);
    const m = readRecord(p);
    if (!m || m.bad) return { ok: false, dropped: [], reason: `${at.manifest} cannot be read` };
    m.epoch += 1;
    m.settings.paths = m.settings.paths.filter((x) => !names.includes(x));
    m.settings.pending = [...new Set([...(m.settings.pending || []), ...names])];
    writeRecord(p, m); step('leaving');
    const { unreadableReason, writeSettings } = require('./rule_diet');
    const why = unreadableReason(at.settings, HOOK_LIST);
    if (why) return { ok: false, dropped: [], reason: why };
    const prior = readJson(at.settings);
    const list = prior.exists && Array.isArray(prior.data.claudeMdExcludes) ? prior.data.claudeMdExcludes : [];
    if (list.some((x) => names.includes(x))) {
      prior.data.claudeMdExcludes = list.filter((x) => !names.includes(x));
      if (!writeSettings(p, at.settings, prior.data, prior)) {
        return { ok: false, dropped: [], reason: `${at.settings} changed while it was being written` };
      }
    }
    step('settings');
    // The files before the record, so that a stopped call still finds them on the next one.
    for (const [key, s] of gone) {
      removePlace(p, key, s);
      for (const f of [path.join(at.root, 'verified', `${key}.md`), path.join(at.root, 'ledger', `${key}.json`),
        path.join(at.root, 'written', key)]) fs.rmSync(f, { force: true });
    }
    step('places');
    for (const [key] of gone) delete m.sources[key];
    m.settings.pending = m.settings.pending.filter((x) => !names.includes(x));
    m.epoch += 1;
    writeRecord(p, m);
    writeSet(p, m);
    return { ok: true, dropped: names };
  });
}

// A folder set that has to end: someone else's file stands in the place, or git would show it now.
function folderBroken(p, s) {
  if (!s.folder) return false;
  const key = folderKey(s.path);
  return !ownsPlace(layout(p).root, key, s) || Boolean(gitRefusal(p, s.path));
}

// A path still `pending` belongs to an install or a drop that was stopped. Held by the lock: what the settings leave
// out stays and counts as installed; the rest goes, so that no rule loads twice for good. Returns how many stay.
function finish(p, m) {
  const at = layout(p);
  const now = wiredIn(p);
  if (now.unreadable) return;
  for (const file of m.settings.pending) {
    if (now.hook && now.excludes.includes(file)) m.settings.paths = [...new Set([...m.settings.paths, file])];
    else {
      for (const [key, s] of Object.entries(m.sources)) {
        if (s.path !== file) continue;
        removePlace(p, key, s);
        for (const f of [path.join(at.root, 'verified', `${key}.md`), path.join(at.root, 'ledger', `${key}.json`),
          path.join(at.root, 'written', key)]) fs.rmSync(f, { force: true });
        delete m.sources[key];
      }
      m.settings.paths = m.settings.paths.filter((x) => x !== file);
    }
  }
  m.settings.pending = [];
  m.epoch += 1;
  writeRecord(p, m);
  writeSet(p, m);
}

// Every look, while a set is installed. With hooks switched off no session runs the guard, so the originals come back.
// Else the guard and the hook entry are brought to this version and the guard's check is run from here.
function upkeep(opts) {
  const o = opts || {};
  const p = paths(o);
  const m = readRecord(p);
  if (!m || m.bad) return { ok: !m };
  const hooksOff = hooksOffIn(p, o);
  if (hooksOff) return { ...restore(p, o), hooksOff };
  const at = layout(p);
  if ((m.settings.pending || []).length) {
    const done = locked(p, () => {
      const half = readRecord(p);
      if (half && !half.bad) finish(p, half);
      return { ok: true, empty: Boolean(half && !half.bad && !Object.keys(half.sources).length) };
    });
    if (!done.ok) return done;
    if (done.empty) { const r = restore(p, o); cleanRoot(p); return r; }
    Object.assign(m, readRecord(p));
  }
  const got = locked(p, () => {
    const code = fs.readFileSync(require.resolve('../assets/plugin/hooks/rule_guard'));
    let held = null;
    try { held = fs.readFileSync(at.guard); } catch { /* gone */ }
    if (!held || !held.equals(code)) putFile(at.guard, code);
    const { unreadableReason, writeSettings } = require('./rule_diet');
    if (unreadableReason(at.settings, HOOK_LIST)) return { ok: false };
    const prior = readJson(at.settings);
    const hook = hookCommand(p);
    if (!prior.exists || !isOurs(m.settings.hook, hook) || !renewHook(prior.data, hook)) return { ok: true };
    if (!writeSettings(p, at.settings, prior.data, prior)) return { ok: false };
    m.settings.hook = hook;
    m.epoch += 1;
    writeRecord(p, m);
    writeSet(p, m);
    return { ok: true };
  });
  require('../assets/plugin/hooks/rule_guard').run({
    configDir: p.claudeDir, env: { ...p.env, CHEAPER_FEATURES_FILE: p.features }, managedFile: managedFileOf(p, o),
  });
  return got;
}

// Spec, "by hand": a removed entry means "I do not want this". T013's look calls this.
function settle(opts) {
  const o = opts || {};
  const m = readRecord(paths(o));
  if (!m || m.bad || !removedByHand(m)) return { ok: true, removed: false };
  return { ...off(o), removed: true };
}

// ---------------------------------------------------------------------------- self-check (FR-017)
// The user's `claude` in a throwaway config folder, against a stand-in on 127.0.0.1. No account, no paid token.

const RUN_MS = 30000;
const ALL_MS = 90000;

// Only what is named here reaches the program: no key, token or proxy of the user's.
const checkEnv = (dir, url) => ({
  PATH: [path.dirname(process.execPath), '/usr/bin', '/bin'].join(path.delimiter),
  HOME: dir, TMPDIR: dir, CLAUDE_CONFIG_DIR: path.join(dir, '.claude'), ANTHROPIC_BASE_URL: url,
  ANTHROPIC_API_KEY: 'self-check-not-a-key', CHEAPER_RULE_COMPACT: '1', NO_PROXY: '127.0.0.1',
  CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC: '1', DISABLE_AUTOUPDATER: '1',
});

function exec(program, args, env, cwd, ms) {
  return new Promise((resolve) => {
    require('child_process').execFile(program, args, { env, cwd, timeout: ms, killSignal: 'SIGKILL', maxBuffer: 1 << 20 },
      (error, stdout) => resolve({ error, stdout: String(stdout || '') }));
  });
}

function standIn() {
  const got = [];
  const server = require('http').createServer((req, res) => {
    const parts = [];
    req.on('data', (d) => parts.push(d));
    req.on('end', () => {
      got.push(Buffer.concat(parts).toString('utf8')); // kept in memory, never stored
      res.writeHead(400, { 'content-type': 'application/json' });
      res.end('{"type":"error","error":{"type":"invalid_request_error","message":"self-check"}}');
    });
  });
  return new Promise((resolve, reject) => {
    server.on('error', reject);
    server.listen(0, '127.0.0.1', () => resolve({ got, url: `http://127.0.0.1:${server.address().port}`, close: () => { server.closeAllConnections(); server.close(); } }));
  });
}

// Baseline, swap, freshness, in one throwaway folder under `base`.
async function checkIn(program, base, stand, left) {
  fs.mkdirSync(base, { recursive: true });
  const dir = fs.realpathSync(fs.mkdtempSync(path.join(base, 'selfcheck-')));
  try {
    const claude = path.join(dir, '.claude');
    const mine = { claudeDir: claude, cheaperDir: path.join(dir, '.cheaper'), backups: path.join(dir, 'backups'), env: {}, platform: process.platform };
    const env = checkEnv(dir, stand.url);
    const mark = require('crypto').randomBytes(4).toString('hex');
    const keys = ['CLAUDE', 'rules/billing-steps', 'rules/tone-notes'];
    const long = keys.map((k, i) => `INVENTED-ORIGINAL-${i}-${mark}`);
    const short = keys.map((k, i) => `INVENTED-SHORT-${i}-${mark}`);
    const edited = `INVENTED-EDITED-${mark}`;
    const file = (k) => path.join(claude, `${k}.md`);
    keys.forEach((k, i) => putFile(file(k), `${long[i]}\n`));
    const send = async () => {
      stand.got.length = 0;
      if (left() <= 0) return null;
      await exec(program, ['-p', 'Reply with OK.', '--no-session-persistence'], env, dir, Math.min(RUN_MS, left()));
      return stand.got.length ? stand.got.join('\n') : null; // an empty request is still a request
    };
    const has = (text, list) => list.every((x) => text.includes(x));
    const none = (text, list) => list.every((x) => !text.includes(x));
    const first = await send();
    if (first === null || !has(first, long)) return { result: 'inconclusive', why: 'the baseline did not show the invented files' };
    for (let i = 0; i < keys.length; i++) {
      const item = { key: keys[i], path: file(keys[i]), sha: sha(`${long[i]}\n`), bytes: long[i].length + 1, copy: `${short[i]}\n` };
      const made = commit(mine, item, [], () => {});
      if (!made.ok) return { result: 'inconclusive', why: made.reason };
    }
    const swap = await send();
    if (swap === null) return { result: 'inconclusive', why: 'no request for the swapped files' };
    if (!has(swap, short) || !none(swap, long)) return { result: 'failed', why: 'the copies did not stand in for the originals' };
    putFile(file(keys[1]), `${edited}\n`);
    const fresh = await send();
    if (fresh === null) return { result: 'inconclusive', why: 'no request after the edit' };
    if (!has(fresh, [edited, short[0], short[2]]) || !none(fresh, [short[1], long[0], long[2]])) {
      return { result: 'failed', why: 'an edited original did not reach the same session' };
    }
    return { result: 'passed' };
  } finally {
    fs.rmSync(dir, { recursive: true, force: true });
  }
}

// The `claude` on the PATH and the newest one in the desktop app's folder.
function programs(p) {
  const found = [];
  for (const d of String(p.env.PATH || '').split(path.delimiter)) {
    const f = d && path.join(d, 'claude');
    try { if (f && fs.statSync(f).isFile()) { found.push(f); break; } } catch { /* not here */ }
  }
  const app = path.join(p.home, 'Library', 'Application Support', 'Claude', 'claude-code');
  const list = (d) => { try { return fs.readdirSync(d); } catch { return []; } };
  const newest = list(app).filter((v) => /^\d+(\.\d+)*$/.test(v)).sort((a, b) => b.localeCompare(a, undefined, { numeric: true }))[0];
  for (const h of newest ? list(path.join(app, newest)) : []) {
    const f = path.join(app, newest, h, 'claude.app', 'Contents', 'MacOS', 'claude');
    if (fs.existsSync(f)) { found.push(f); break; }
  }
  return found;
}

// passed | failed | inconclusive, for every program whose version the record does not hold yet.
async function selfCheck(p, o, checked) {
  const list = o.claude ? [].concat(o.claude) : programs(p);
  if (!list.length) return { result: 'inconclusive', why: 'the claude program was not found', versions: checked };
  const started = Date.now();
  const left = () => ALL_MS - (Date.now() - started);
  const versions = [...checked];
  let stand = null;
  try {
    for (const program of list) {
      const probe = fs.mkdtempSync(path.join(os.tmpdir(), 'cheaper-version-'));
      const v = await exec(program, ['--version'], checkEnv(probe, 'http://127.0.0.1:9'), probe, 10000);
      fs.rmSync(probe, { recursive: true, force: true });
      const version = (/\d+\.\d+\.\d+\S*/.exec(v.stdout) || [])[0];
      if (!version) return { result: 'inconclusive', why: `${program} did not give its version`, versions: checked };
      if (versions.includes(version)) continue;
      stand = stand || await standIn();
      // A temporary folder that Claude Code refuses gives no baseline; then one try under ~/.cheaper.
      let got = await checkIn(program, os.tmpdir(), stand, left);
      if (got.result === 'inconclusive') got = await checkIn(program, path.join(p.cheaperDir, 'rule-compact'), stand, left);
      if (got.result !== 'passed') return { ...got, version, versions: checked };
      versions.push(version);
    }
    return { result: 'passed', versions };
  } catch (e) {
    return { result: 'inconclusive', why: e.code || e.message, versions: checked };
  } finally {
    if (stand) stand.close();
  }
}

// `cheaper rules compact install <work folder>`.
async function install(dir, opts) {
  const o = opts || {};
  const p = paths(o);
  const fail = (reason, extra) => ({ ok: false, reason, ...extra });
  sweepNote(p, o.now || Date.now());
  let m = readRecord(p);
  if (o.choose === false && m && !m.bad && removedByHand(m)) {
    off(o);
    return fail('an entry was removed from your settings by hand; rule compaction is off now', { stopped: true });
  }
  if (lost(o) || (m && !m.bad && removedByHand(m))) {
    const r = restore(p, o);
    if (!r.ok) return fail(r.reason);
    m = null;
  }
  const item = workItem(p, path.resolve(dir), {
    ...exclusionsOf(p, o, m && !m.bad ? ours(m) : []), record: m && !m.bad ? m : null, folderSwap: folderSwapOf(o),
  });
  if (item.reason) return fail(item.reason);
  const why = installRefusal(p, m, item, o);
  if (why) return fail(why);
  const offBefore = storedOff(p);
  const storeBefore = storeStamp(p);
  // The self-check takes time. An uninstall meanwhile removes this folder, and the marker with it: then nothing is
  // written back. It covers a work folder that stands outside ~/.cheaper too.
  const at = layout(p);
  const marker = path.join(at.root, `.installing-${process.pid}`);
  fs.mkdirSync(at.root, { recursive: true, mode: 0o700 });
  fs.writeFileSync(marker, '');
  try {
    return await checkedInstall(p, o, m, item, marker, offBefore, storeBefore);
  } finally {
    fs.rmSync(marker, { force: true });
    cleanRoot(p);
  }
}

// Every write of the store makes a new file, also one that stores the same choice again.
const storeStamp = (p) => { try { const s = fs.statSync(p.features); return `${s.ino} ${s.mtimeMs} ${s.size}`; } catch { return ''; } };
const storedOff = (p) => ((readStore(p).doc || {}).overrides || {}).rule_compact === 'off';

const SWITCHED_OFF = 'rule compaction is off here (your stored choice, CHEAPER_RULE_COMPACT or the Quality profile); '
  + 'switch it on in the Features tab (`cheaper features open`) first';

// A command by hand must not leave its set to be taken back at the next look, so it removes a stored `off`. It never
// stores `on`, which would be the yes for every other file too (FR-003): off by a variable or a profile it is refused.
function keepOn(p, o) {
  const s = readStore(p);
  if (!s.ok) return `${p.features} cannot be read, so the choice cannot be stored`;
  const wasOff = s.doc.overrides.rule_compact === 'off';
  if (wasOff) {
    delete s.doc.overrides.rule_compact;
    require('./tool_diet').writeJsonAtomic(p.features, s.doc, s.text, 0o600);
  }
  const guard = require('../assets/plugin/hooks/rule_guard');
  const on = guard.stateOf('rule_compact', { ...p.env, CHEAPER_FEATURES_FILE: p.features }, o.defaultOn === undefined ? guard.DEFAULT : o.defaultOn);
  if (on) return null;
  if (wasOff) storeChoice(p, 'off'); // refused: the user's choice stays
  return SWITCHED_OFF;
}

async function checkedInstall(p, o, m, item, marker, offBefore, storeBefore) {
  const fail = (reason, extra) => ({ ok: false, reason, ...extra });
  const check = await selfCheck(p, o, [...new Set([...((m && m.checkedVersions) || []), ...(o.checked || [])])]);
  if (check.result === 'failed') {
    const r = restore(p, o);
    return fail(`the self-check failed (${check.why}); ${m ? (r.ok ? 'the installed set was restored' : r.reason) : 'nothing was installed'}`, { selfCheck: 'failed' });
  }
  if (check.result !== 'passed') return fail(`the self-check is inconclusive (${check.why}); nothing new was installed, try again`, { selfCheck: 'inconclusive' });
  // The self-check took time: everything it was decided on is read again under the lock.
  const got = locked(p, () => {
    if (!fs.existsSync(marker) || (o.stillMine && !o.stillMine())) return fail('Cheaper was uninstalled meanwhile; nothing was installed', { stopped: true });
    const now = readRecord(p);
    // The watch's install is not the user's choice and stores none.
    const choose = o.choose !== false;
    // Whoever started it: an `off` typed since then wins.
    if (!offBefore && storedOff(p)) return fail('the switch was turned off', { stopped: true });
    // An `off` from before the command is taken back by it, but not one written again meanwhile. The store does not say
    // which switch was written, so any write during the install counts.
    if (offBefore && storedOff(p) && storeStamp(p) !== storeBefore) {
      return fail('the feature choices were written during the install and rule compaction is off in them; nothing was installed, run it again to install', { stopped: true });
    }
    if (!choose && now && !now.bad && removedByHand(now)) return { handRemoved: true };
    const again = installRefusal(p, now, item, o) || (choose ? keepOn(p, o) : null);
    if (again) return fail(again);
    if (o.step) o.step('store');
    return { ...commit(p, item, check.versions, o.step || (() => {})), selfCheck: 'passed' };
  });
  if (!got.handRemoved) return got;
  off(o); // taken as "I do not want this": nothing is put back
  return fail('an entry was removed from your settings by hand; rule compaction is off now', { stopped: true });
}

// ---------------------------------------------------------------------------- output

const pct = (x) => (x === null ? 'none' : `${(x * 100).toFixed(1)}%`);

function renderStatus(s) {
  const out = ['', '  ' + c.bold('Rule compaction'), '  ' + c.dim('switch   ' + s.switch), '  ' + c.dim('project  ' + s.root), '  ' + c.dim('sizes    ' + s.basis
    + (s.session ? ' (' + s.session + ')' : ''))];
  for (const f of s.files) {
    out.push(`    ${f.path}  ${f.bytes} bytes (measured), ~${f.tokens} tokens (estimated)`
      + (f.reason ? c.dim('  not swapped: ' + f.reason) : c.green(f.installed ? '  swapped: a copy of it is installed' : '  can be swapped')));
  }
  out.push(`  ${s.loadedBytes === null ? 'listed on disk' : 'loaded'} ${s.listedBytes} bytes (measured); can be swapped ${s.swappableBytes} bytes`);
  if (s.ratio === null) out.push('  no copy is loaded, so there is no ratio');
  else {
    out.push(`  swapped ${s.swapped.files}: sources ${s.swapped.sourceBytes} bytes, copies ${s.swapped.copyBytes} bytes, ratio ${pct(s.ratio)} (measured)`);
    out.push(`  whole session ratio ${pct(s.sessionRatio)} (measured)${s.targetMissed ? `; target missed (at most ${pct(s.target)})` : ''}`);
  }
  for (const f of s.others) {
    const since = f.state === 'same' ? 'unchanged' : f.state;
    out.push(`    ${f.path}  ${f.bytes} bytes (measured), ${since} since the last look` + c.dim('  watched only, never compacted'));
  }
  if (s.others.length) {
    out.push(c.dim('  Why watched only: no other harness has been shown to both leave the original out and see an edit before it reads the file.'),
      c.dim('  In Codex an AGENTS.override.md replaces AGENTS.md, but no hook can refresh it within the session.'));
  }
  for (const n of s.notes) out.push('  ' + n);
  if (s.handRemoved) out.push('  an entry of Cheaper\'s was removed from your settings by hand; run `cheaper rules compact off` to restore the rest');
  out.push(`  left out by the rule diet: ${s.leftOut.files} file(s), ${s.leftOut.bytes} bytes (on disk)`);
  out.push(...renderRuns(s.watch), '');
  return out.join('\n');
}

// FR-028: what ran and what it used, from the run list (paths, results and counts, never rule text).
function renderRuns(w) {
  const out = w.runs.slice(-5).map((r) => `    ${r.path}  ${r.result}, ${r.putBack || 0} put back, ${r.tokens || 0} tokens`);
  if (out.length) {
    out.unshift('  last runs');
    out.push(`  tokens used ${w.tokensUsed} (${w.tokensToday} in 24 hours); saved for each session start ${w.bytesSavedPerStart} bytes`);
  }
  for (const f of w.changesTooOften) out.push(`  ${f} changes too often to pay: cheaper rules compact skip ${f}`);
  if (w.waitUntil) out.push(`  ${w.paused ? 'paused' : 'waiting'} until ${new Date(w.waitUntil).toISOString()}`);
  if (w.skipped.length) out.push(`  skipped, as you asked: ${w.skipped.join(', ')}`);
  if (w.noAutoBuild) out.push(`  nothing is built by itself here: ${w.noAutoBuild}`);
  return out;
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

const USAGE = '  usage: cheaper rules compact [status] | compare <session> <session> [--answers <file>] | install <work folder> | off'
  + ' | prepare <file> | check <work folder>   [--json] [--project <dir>]';

function said(r, json, lines) {
  if (json) console.log(JSON.stringify(r, null, 2));
  else if (lines) console.log(lines.map((l) => '  ' + l).join('\n'));
  else console.log('  ' + c.red('✗ ') + r.reason);
  if (!r.ok) process.exitCode = 1;
}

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
  if (sub === 'install' && args.length === 2 && answers === null) {
    return install(args[1], o).then((r) => said(r, json, r.ok && [
      `${r.key}: ${r.sourceBytes} bytes to ${r.copyBytes}; the self-check passed`,
      `added to ${r.settings}: claudeMdExcludes and one SessionStart hook; rule compaction is on`,
      require('./rule_watch').byItself(o),
      'new sessions load the copy; `cheaper rules compact off` takes it back']));
  }
  if (sub === 'off' && args.length === 1 && answers === null) {
    const got = off(o);
    const r = { ...got, ok: got.ok && !got.unstored };
    return said(r, json, r.ok && [`off; ${r.restored.length} original(s) load again in new sessions`,
      r.restored.length ? 'restart sessions that are open now' : 'nothing was installed']);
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

module.exports = { SWITCHED_OFF, sweep, proveSwap, idle, exclusionsOf, managedFileOf, lost, upkeep, setDirs, run, preflight, status, compare, refusal, loadedFiles, install, off, settle, selfCheck, restore: restoreAll, drop, folderBroken, renderStatus };

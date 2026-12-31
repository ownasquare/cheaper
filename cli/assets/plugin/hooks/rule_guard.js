#!/usr/bin/env node
'use strict';
// 014 rule compaction: decides what stands in each place, and reads the switch.
// Installed as cheaper-rules/guard.js in the Claude config folder; the CLI and thrift.js require it too.
// Contract and reasons: docs/plugin/2026-12-29-rule-compaction-guard.md.
const fs = require('node:fs');
const os = require('node:os');
const path = require('node:path');
const crypto = require('node:crypto');

const DEFAULT = true; // the same default as the `rule_compact` row in features.py
const VARIABLES = { rule_compact: 'CHEAPER_RULE_COMPACT', idle_thread_advisor: 'CHEAPER_IDLE_ADVISOR' };
const TRUE = /^(1|true|yes|on)$/i;
const LINE_MAX = 600;

/** Kill switch (not for the advisor), stored choice, variable, Quality profile, default. */
function stateOf(id, env, def) {
  if (id === 'rule_compact' && TRUE.test(String(env.CHEAPER_LAYERS_DISABLE || '').trim())) return false;
  // A blank CHEAPER_RULE_COMPACT is no choice; other switches keep reading a blank variable as off.
  const value = id === 'rule_compact' && !String(env[VARIABLES[id]] || '').trim() ? undefined : env[VARIABLES[id]];
  const fromEnv = value === undefined ? null : TRUE.test(value.trim());
  const file = env.CHEAPER_FEATURES_FILE || path.join(os.homedir(), '.cheaper', 'features.json');
  // A store that exists and cannot be used: rule compaction is off whatever the variable says (FR-001).
  const unusable = id === 'rule_compact' ? false : fromEnv ?? false;
  try {
    const doc = storeDoc(fs.readFileSync(file));
    if (!doc) return unusable;
    const chosen = doc.overrides[id];
    if (chosen === 'on' || chosen === 'off') return chosen === 'on';
    if (chosen !== undefined) return fromEnv ?? false;
    const members = doc.profile && doc.profile.id === 'quality' ? doc.profile.members : null;
    const quality = Boolean(members) && typeof members === 'object' && !Array.isArray(members); // as features.py
    return fromEnv ?? (!quality && def);
  } catch (e) {
    return e.code === 'ENOENT' ? fromEnv ?? def : unusable;
  }
}

/** The feature store's document, or null when its shape cannot be used. Throws on bytes that are no UTF-8 JSON. */
function storeDoc(bytes) {
  // Fatal, as features.py: Node's own 'utf8' read would put a stand-in character for a bad byte and go on.
  const doc = JSON.parse(new TextDecoder('utf-8', { fatal: true, ignoreBOM: true }).decode(bytes));
  const o = doc && doc.version === 1 ? doc.overrides : null;
  return o && typeof o === 'object' && !Array.isArray(o) ? doc : null;
}

const sha = (bytes) => crypto.createHash('sha256').update(bytes).digest('hex');

/** The file's bytes, null when there is none, undefined when it cannot be read. */
function bytesOf(file) {
  try {
    return fs.readFileSync(file);
  } catch (e) {
    return e.code === 'ENOENT' ? null : undefined;
  }
}

function isFile(file) {
  try {
    return fs.statSync(file).isFile();
  } catch {
    return false;
  }
}

// latin1 keeps every byte; a name is read as UTF-8 only to look for the file. Not \s: in latin1 it takes the
// byte 0xA0, which is half of a letter such as U+00E0.
function absoluteImports(bytes, dir) {
  const folder = Buffer.from(dir).toString('latin1');
  const utf8 = (text) => Buffer.from(text, 'latin1').toString('utf8');
  let fence = null;
  const lines = bytes.toString('latin1').split('\n').map((line) => {
    const mark = /^\s*(```|~~~)/.exec(line);
    if (mark) fence = fence === null ? mark[1] : fence === mark[1] ? null : fence;
    if (mark || fence !== null) return line;
    return line.replace(/(`+)[\s\S]*?\1|(^|[ \t\r])@((?:\\ |[^ \t\r])+)/g, (all, ticks, before, name) => {
      if (ticks || name.startsWith('/') || name.startsWith('~')) return all;
      const plain = name.replace(/\\ /g, ' ');
      if (!isFile(path.resolve(dir, utf8(plain)))) return all;
      return `${before}@${path.posix.resolve(folder, plain).replace(/ /g, '\\ ')}`;
    });
  });
  return Buffer.from(lines.join('\n'), 'latin1');
}

// FR-019: a project or folder file. Its place is its sibling in the folder's `.claude/`, derived, never stored.
const FOLDER_NAMES = ['CLAUDE.md', 'AGENTS.md'];
const folderPlace = (file) => path.join(path.dirname(file), '.claude', path.basename(file));
const folderSource = (file) => FOLDER_NAMES.includes(path.basename(file)) && path.basename(path.dirname(file)) !== '.claude';
const placeFor = (dir, key, entry) => (entry && entry.folder
  ? folderPlace(entry.path) : path.join(dir, 'rules', 'cheaper-compact', `${key}.md`));

const writtenFile = (root, key) => path.join(root, 'written', key);
const writtenBefore = (root, key) => String(bytesOf(writtenFile(root, key)) || '').split('\n').filter(Boolean);

/** Kept before a folder place is written, so that the next run knows the bytes as Cheaper's. */
function noteWritten(root, key, digest) {
  try {
    fs.mkdirSync(path.dirname(writtenFile(root, key)), { recursive: true });
    // The same bytes noted twice (two runs at once) keep the digest before them.
    fs.writeFileSync(writtenFile(root, key), [...writtenBefore(root, key).filter((d) => d !== digest).slice(-1), digest].join('\n'));
  } catch { /* an unknown place is left alone and its original is named */ }
}

/** A folder place stands among the user's files: only an absent one, or one holding Cheaper's bytes, is touched. */
function ownsPlace(root, key, entry) {
  const place = folderPlace(entry.path);
  try {
    if (fs.lstatSync(path.dirname(place)).isSymbolicLink()) return false;
    if (!fs.lstatSync(place).isFile()) return false;
  } catch (e) {
    return e.code === 'ENOENT';
  }
  const held = bytesOf(place);
  if (!held) return false;
  const source = bytesOf(entry.path);
  const full = source ? [sha(absoluteImports(source, path.dirname(entry.path)))] : [];
  return [entry.copySha, ...writtenBefore(root, key), ...full].includes(sha(held));
}

// FR-014: an edit made in a copy is the user's. Its bytes are kept outside what an uninstall removes.
const editedDir = (dir) => path.join(dir, 'cheaper-rules-edited');

/** Before a place under `rules/cheaper-compact/` is written over or removed: null when it holds Cheaper's bytes or
 *  none, the path where an edited text was kept, undefined when it could not be kept. A folder place is never
 *  written over unless it is Cheaper's (`ownsPlace`). */
function keepEdit(root, dir, key, entry) {
  if (entry.folder) return null;
  const now = bytesOf(placeFor(dir, key, entry));
  if (!now || !now.length) return null;
  const source = bytesOf(entry.path);
  const ours = [entry.copySha, ...writtenBefore(root, key),
    ...(source ? [sha(source), sha(absoluteImports(source, path.dirname(entry.path)))] : [])];
  if (ours.includes(sha(now))) return null;
  const to = path.join(editedDir(dir), `${key.replace(/[\\/]/g, '__')}.${sha(now).slice(0, 8)}.md`);
  try {
    fs.mkdirSync(editedDir(dir), { recursive: true });
    fs.writeFileSync(to, now);
    return to;
  } catch { return undefined; }
}

/** The manifest, null when there is none, undefined when it cannot be used. */
function manifestOf(root) {
  const bytes = bytesOf(path.join(root, 'manifest.json'));
  if (bytes === null) return null;
  try {
    const doc = JSON.parse(bytes.toString('utf8'));
    const { settings, sources, version } = doc;
    const ok = version === 1
      && typeof settings.file === 'string' && Array.isArray(settings.paths) && typeof settings.hook === 'string'
      && Object.entries(sources).every(([key, s]) => !path.isAbsolute(key) && !key.split(/[\\/]/).includes('..')
        && path.isAbsolute(s.path) && typeof s.sha === 'string' && typeof s.copySha === 'string'
        && (!s.folder || folderSource(s.path)));
    return ok ? doc : undefined;
  } catch {
    return undefined;
  }
}

/** What the model is told when the check did not run; the hook entry's `echo` says the same. */
const notRun = (settingsFile) => 'Cheaper rule compaction: its check did not run. '
  + `Read now every file that claudeMdExcludes names in ${settingsFile}.`;

/** The hook entry without the `echo` that speaks when the guard cannot run: the part that says it is Cheaper's. */
const hookBase = (command) => String(command).split(' || ')[0];

/** True only when the settings file shows that an entry of ours is gone. */
function removedByHand({ file, paths, hook, pending }) {
  // A first install that was stopped half way: nothing of it can have been taken out yet.
  if (!paths.length && (pending || []).length) return false;
  const bytes = bytesOf(file);
  if (bytes === undefined) return false;
  if (bytes === null) return true;
  try {
    const doc = JSON.parse(bytes.toString('utf8'));
    const excluded = new Set(doc.claudeMdExcludes || []);
    const hooked = (doc.hooks?.SessionStart || []).some((g) => (g.hooks || []).some((h) => h.command && hookBase(h.command) === hookBase(hook)));
    return !hooked || paths.some((p) => !excluded.has(p));
  } catch {
    return false;
  }
}

// `root` holds the temporary file: beside a folder place, which may be on another volume than the config folder.
function put(root, place, wanted) {
  const temp = path.join(root, `.tmp-${process.pid}-${crypto.randomBytes(6).toString('hex')}`);
  try {
    fs.mkdirSync(path.dirname(place), { recursive: true });
    fs.writeFileSync(temp, wanted);
    fs.renameSync(temp, place);
    return true;
  } catch {
    fs.rmSync(temp, { force: true });
    return false;
  }
}

// FR-005, the part that looks at the file alone. Here, so that the CLI and the plugin hook's size floor count the
// same files: a copy of the plugin has no CLI beside it.
const MAX_SOURCE = 256 * 1024;
const GLOB = /[*?[\]{}]/;

// An `@path` outside code spans and fences that names an existing file.
function hasImport(home, file, text) {
  const bare = text.replace(/^[ \t]*(```|~~~)[^\n]*\n[\s\S]*?^[ \t]*\1[ \t]*$/gm, ' ').replace(/`[^`\n]*`/g, ' ');
  for (const m of bare.matchAll(/(?:^|\s)@([^\s`'"()<>]+)/g)) {
    const t = m[1].replace(/[.,;:]+$/, '');
    const f = t.startsWith('~/') ? path.join(home, t.slice(2)) : path.resolve(path.dirname(file), t);
    try { if (fs.statSync(f).isFile()) return true; } catch { /* not a file */ }
  }
  return false;
}

/** Why this file can have no copy, or null. `rule`: a file under rules/, which `paths:` makes load on demand. */
function sourceRefusal(home, file, rule) {
  let st;
  try { st = fs.lstatSync(file); } catch { return 'the file cannot be read'; }
  if (!st.isFile()) return 'not a regular file';
  if (process.getuid && st.uid !== process.getuid()) return 'the file is not yours';
  if (st.size > MAX_SOURCE) return 'larger than 256 KB';
  let text;
  try { text = new TextDecoder('utf-8', { fatal: true }).decode(fs.readFileSync(file)); } catch { return 'not valid UTF-8'; }
  const fm = /^---\r?\n([\s\S]*?)\r?\n---/.exec(text);
  if (rule && fm && /^paths\s*:/m.test(fm[1])) return 'has paths: frontmatter, so it loads on demand';
  if (hasImport(home, file, text)) return 'has an @ import of an existing file';
  return GLOB.test(file) ? 'its path has glob characters' : null;
}

// FR-020: user-level files of the harnesses that are watched and never built, under the home folder.
const HARNESS_FILES = [
  ['codex', '.codex/AGENTS.md'], ['codex', '.codex/AGENTS.override.md'], ['grok', '.grok/AGENTS.md'], ['pi', '.pi/AGENTS.md'],
  ['copilot', '.copilot/AGENTS.md'], ['gemini', '.gemini/GEMINI.md'], ['opencode', '.config/opencode/AGENTS.md'],
];

// As 013 matches `claudeMdExcludes` (rule_compact.js requires this one).
function globRe(pattern) {
  return new RegExp(`^${globSource(pattern)}$`);
}

// `{a,b}` is one of the alternatives; a brace without a comma, or one that holds another, is itself.
function globSource(pattern) {
  let re = '';
  for (let i = 0; i < pattern.length; i++) {
    const ch = pattern[i];
    // `+(a|b)`, `@(a)`, `*(a)` and `?(a)`, which the program reads too.
    const group = '+@*?'.includes(ch) && /^.\(([^()/]*)\)/.exec(pattern.slice(i));
    if (group) {
      re += `(?:${group[1].split('|').map(globSource).join('|')})${ch === '@' ? '' : ch}`;
      i += group[0].length - 1;
      continue;
    }
    const braced = ch === '{' && /^\{([^{}]*,[^{}]*)\}/.exec(pattern.slice(i));
    if (braced) { re += `(?:${braced[1].split(',').map(globSource).join('|')})`; i += braced[0].length - 1; }
    else if (ch === '*' && pattern[i + 1] === '*') { re += '.*'; i++; if (pattern[i + 1] === '/') i++; }
    else if (ch === '*') re += '[^/]*';
    else if (ch === '?') re += '[^/]';
    else re += ch.replace(/[.+^${}()|[\]\\]/g, '\\$&');
  }
  return re;
}

const MANAGED = process.platform === 'darwin'
  ? '/Library/Application Support/ClaudeCode/managed-settings.json' : '/etc/claude-code/managed-settings.json';

const real = (file) => {
  try { return fs.realpathSync(file); } catch { return file; }
};

const excludesOf = (file) => {
  try {
    const list = JSON.parse(fs.readFileSync(file, 'utf8')).claudeMdExcludes;
    return list.filter((entry) => typeof entry === 'string');
  } catch {
    return []; // none, or not readable as a list
  }
};

/**
 * What the managed, project and user settings leave out, as a test of one path. `ours` are the entries Cheaper added
 * to the user's file: they leave the originals out on purpose and say nothing about a project.
 */
function exclusions(projectDir, userSettings, managed, ours) {
  const own = ['settings.json', 'settings.local.json'].map((name) => path.join(projectDir, '.claude', name));
  const lists = [managed, ...own].filter((file) => real(file) !== real(userSettings)).flatMap(excludesOf);
  lists.push(...excludesOf(userSettings).filter((entry) => !ours.has(entry)));
  const found = lists.map((entry) => [entry, globRe(entry), real(entry)]);
  // Since 2.1.239 either side of a symlink matches (research R3).
  return (file) => {
    if (!found.length) return false;
    const to = real(file); // resolved once: SC-009
    return found.some(([entry, re, at]) => entry === file || re.test(file) || re.test(to) || at === to);
  };
}

const listed = (names) => (names.length > 3 ? `${names.slice(0, 3).join(', ')} and ${names.length - 3} more` : names.join(', '));

/**
 * One check of every source. Writes a place only when it differs.
 * Returns {line, fellBack, unread, unwritable}; `line` is for the model, '' when there is nothing to say.
 */
function run({ configDir, env = process.env, managedFile = MANAGED } = {}) {
  const dir = configDir || env.CLAUDE_CONFIG_DIR || path.join(os.homedir(), '.claude');
  const root = path.join(dir, 'cheaper-rules');
  const result = { line: '', fellBack: [], unread: [], unwritable: [] };
  const goneNames = [];
  const excluded = [];
  const copyLeftOut = [];
  const edited = [];
  const manifest = manifestOf(root);
  if (manifest === null) return result;
  if (manifest === undefined) {
    result.line = 'Cheaper rule compaction: its record cannot be read, so the shorter rules were not checked.';
    return result;
  }
  const byHand = removedByHand(manifest.settings);
  const on = !byHand && stateOf('rule_compact', env, DEFAULT);
  const ours = new Set([...manifest.settings.paths, ...(manifest.settings.pending || [])]);
  const dropped = exclusions(env.CLAUDE_PROJECT_DIR || process.cwd(), manifest.settings.file, managedFile, ours);
  for (const [key, entry] of Object.entries(manifest.sources)) {
    const place = placeFor(dir, key, entry);
    const name = entry.folder ? entry.path : key;
    const source = bytesOf(entry.path);
    // FR-016: a name pattern leaves the copy out too; a path does not, so the model is told.
    if (source !== null && dropped(entry.path) !== dropped(place)) {
      // The other way round nothing would load at all: the original by Cheaper's entry, the copy by this pattern.
      if (dropped(place)) copyLeftOut.push(entry.path);
      else excluded.push(name);
    }
    if (source === undefined) {
      result.unread.push(entry.path);
      continue;
    }
    let wanted = null;
    if (source !== null && on && sha(source) === entry.sha) {
      const copy = bytesOf(path.join(root, 'verified', `${key}.md`));
      if (copy && sha(copy) === entry.copySha) wanted = copy;
    }
    if (!wanted) {
      if (on && source === null) goneNames.push(name);
      else if (on) result.fellBack.push(name);
      wanted = source === null ? Buffer.alloc(0) : absoluteImports(source, path.dirname(entry.path));
    }
    // A folder file that is gone takes its place with it: an empty CLAUDE.md there could still keep AGENTS.md out.
    const gone = entry.folder && source === null;
    const now = bytesOf(place);
    if (gone ? now === null : now && now.equals(wanted)) continue;
    if (manifestOf(root)?.epoch !== manifest.epoch) break; // an install or restore is running
    if (entry.folder && !ownsPlace(root, key, entry)) {
      if (!gone) result.unwritable.push(entry.path); // someone else's file stands there: it stays
      continue;
    }
    const kept = keepEdit(root, dir, key, entry);
    if (kept === undefined) { result.unwritable.push(entry.path); continue; }
    if (kept) edited.push(`${kept} (a copy of ${entry.path})`);
    if (gone) {
      try { fs.rmSync(place, { force: true }); } catch { result.unwritable.push(entry.path); }
      continue;
    }
    noteWritten(root, key, sha(wanted));
    if (!put(entry.folder ? path.dirname(place) : root, place, wanted)) result.unwritable.push(entry.path);
  }
  // The line is cut at LINE_MAX, so what the model has to read now comes first.
  const parts = [];
  if (copyLeftOut.length) {
    const all = copyLeftOut.length > 3 ? ` (every source is named in ${path.join(root, 'manifest.json')})` : '';
    parts.push(`these rules apply but their copies are left out, read these files now: ${listed(copyLeftOut)}${all}`);
  }
  if (result.unwritable.length) parts.push(`a rule could not be written, read this now: ${listed(result.unwritable)}`);
  if (result.unread.length) parts.push(`cannot be read: ${listed(result.unread)}`);
  if (edited.length) parts.push(`an edit made in a copy was set aside, nothing is lost and the user decides where it goes: ${listed(edited)}`);
  if (goneNames.length) parts.push(`no longer there, nothing loads for: ${listed(goneNames)}`);
  if (byHand) parts.push('a settings entry was removed by hand, so the full rules are used');
  if (excluded.length) parts.push(`in this project these rules do not apply, although they loaded: ${excluded.join(', ')}`);
  if (result.fellBack.length) parts.push(`changed since checked, full text used: ${listed(result.fellBack)}`);
  if (parts.length) result.line = `Cheaper rule compaction: ${parts.join('; ')}.`.replace(/\s+/g, ' ').slice(0, LINE_MAX);
  return result;
}

module.exports = {
  hookBase, notRun, run, stateOf, storeDoc, sourceRefusal, HARNESS_FILES, DEFAULT, globRe, placeFor, folderPlace, folderSource, ownsPlace, noteWritten, keepEdit, editedDir };

if (require.main === module) {
  try {
    // The installed copy lies in <config>/cheaper-rules/, which names the config folder.
    const configDir = path.dirname(__dirname);
    // Run as the hook with no record beside it, nothing can be checked: without this line it would end well and say
    // nothing, and the `echo` would not speak either.
    const line = fs.existsSync(path.join(__dirname, 'manifest.json'))
      ? run({ configDir }).line : notRun(path.join(configDir, 'settings.json'));
    if (line) process.stdout.write(`${line}\n`);
  } catch {
    // A hook never breaks a session.
  }
}

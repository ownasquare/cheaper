'use strict';
// Reader of stores.json, the list of every file Cheaper writes (spec 002, contracts/machine.md "Registries",
// data-model.md "Store"): which store a file belongs to, how big each store is, and pruning of temporary ones.
//
// A path is relative to a named root. `dir/*` means everything below that folder; a `*` after part of a name means
// the rest of that name, in that folder only. When two stores match a file, the longer path wins.
//
// Nothing here follows a link, and only a plain file of a temporary store with `clean: maintenance` is removed.
const fs = require('fs');
const os = require('os');
const path = require('path');

const DEFAULT_FILE = path.join(__dirname, '..', 'assets', 'gateway', 'app', 'stores.json');
const DAY_MS = 86_400_000;

// The stores, or an empty list when the file is missing or broken.
function list(file = DEFAULT_FILE) {
  try {
    const doc = JSON.parse(fs.readFileSync(file, 'utf8'));
    return doc && doc.v === 1 && Array.isArray(doc.stores) ? doc.stores : [];
  } catch {
    return [];
  }
}

function roots({ env = process.env, home = os.homedir() } = {}) {
  const cheaper = path.join(home, '.cheaper');
  let hookState = env.CHEAPER_HOOK_STATE || env.CLAUDE_PLUGIN_DATA || null;
  if (!hookState) {
    // Only a hook process knows its folder, so the session-start hook writes it down here.
    try { hookState = JSON.parse(fs.readFileSync(path.join(cheaper, 'run', 'hooks.json'), 'utf8')).state_dir || null; } catch { /* not written yet */ }
  }
  return { cheaper, hook_state: typeof hookState === 'string' ? hookState : null,
    claude_config: env.CLAUDE_CONFIG_DIR || path.join(home, '.claude') };
}

// Where a store is on this machine: {base, kind}. `env` names the variable that moves it: one ending in _DIR
// replaces the first folder of the path, any other replaces the whole file name.
function locate(store, at, env) {
  const star = store.path.endsWith('*');
  const literal = star ? store.path.slice(0, -1) : store.path;
  const kind = !star ? 'exact' : literal.endsWith('/') ? 'tree' : 'segment';
  const moved = store.env && env[store.env];
  let base;
  if (moved && store.env.endsWith('_DIR')) base = `${path.resolve(moved)}/${literal.slice(literal.indexOf('/') + 1)}`;
  else if (moved) base = path.resolve(moved);
  else if (at[store.root]) base = `${at[store.root]}/${literal}`;
  else return null;
  const trailing = base.endsWith('/') ? path.sep : '';
  return { base: path.normalize(base).replace(/[\\/]+$/, '') + trailing, kind };
}

const covers = (loc, file) => (loc.kind === 'exact' ? file === loc.base
  : file.startsWith(loc.base) && (loc.kind === 'tree' || !file.slice(loc.base.length).includes(path.sep)));

function context(options = {}) {
  const env = options.env || process.env;
  const at = options.roots || roots({ env, home: options.home });
  const located = [];
  for (const store of options.stores || list()) {
    const loc = locate(store, at, env);
    if (loc) located.push({ store, loc });
  }
  // Exact paths first, then the longest.
  located.sort((a, b) => (b.loc.kind === 'exact') - (a.loc.kind === 'exact') || b.loc.base.length - a.loc.base.length);
  return { at, located, find: (file) => (located.find((x) => covers(x.loc, file)) || {}).store || null };
}

function match(file, options) { return context(options).find(path.resolve(file)); }

function walk(dir, out) {
  let entries;
  try { entries = fs.readdirSync(dir, { withFileTypes: true }); } catch { return out; }
  for (const e of entries) {
    const p = path.join(dir, e.name);
    if (e.isDirectory()) walk(p, out);
    else out.push(p);
  }
  return out;
}

// The plain files of one store, each counted for the one store that matches it.
function filesOf({ store, loc }, ctx) {
  let paths;
  if (loc.kind === 'exact') paths = [loc.base];
  else if (loc.kind === 'tree') paths = walk(loc.base.slice(0, -1), []);
  else {
    const dir = path.dirname(`${loc.base}_`);
    try { paths = fs.readdirSync(dir).map((n) => path.join(dir, n)); } catch { paths = []; }
  }
  const out = [];
  for (const file of paths) {
    if (ctx.find(file) !== store) continue;
    try {
      const st = fs.lstatSync(file);
      if (st.isFile()) out.push({ file, size: st.size, mtime: st.mtimeMs });
    } catch { /* gone since it was listed */ }
  }
  return out;
}

function sizes(options) {
  const ctx = context(options);
  return ctx.located.map((x) => {
    const files = filesOf(x, ctx);
    return { id: x.store.id, bytes: files.reduce((n, f) => n + f.size, 0), files: files.length };
  });
}

// Every file below `dir` that no store names. The tests use it: a new file must be added to stores.json.
function unlisted(dir, options) {
  const ctx = context(options);
  return walk(path.resolve(dir), []).filter((file) => !ctx.find(file)).sort();
}

// The name a backup belongs to, so the newest copy of each settings file can be kept.
const backupOf = (file) => file.replace(/\.bak$/, '').replace(/\.\d{4}-\d\d-\d\dT[\d-]+Z$/, '');

// Stores whose age is judged for a whole folder, by its newest file: a folder in use never loses single files.
const WHOLE_FOLDERS = new Set(['rule_compact_work']);

// Apply one store's limit at `now`. Age first, then the number of files, then bytes, oldest out first.
function prune(id, now = Date.now(), options = {}) {
  const ctx = context(options);
  const result = { removed: [], bytes: 0 };
  const found = ctx.located.find((x) => x.store.id === id);
  if (!found) return result;
  const { store } = found;
  if (!store.temporary || store.clean !== 'maintenance' || store.counts_as === 'history') return result;
  const limit = store.limit || {};
  const files = filesOf(found, ctx).sort((a, b) => b.mtime - a.mtime);
  const keep = new Set();
  if (store.counts_as === 'settings') {
    const seen = new Set();
    for (const f of files) {
      if (!seen.has(backupOf(f.file))) keep.add(f.file);
      seen.add(backupOf(f.file));
    }
  }
  // `files` is newest first, so the first one seen of a folder is its newest.
  const newest = new Map();
  const unitOf = (f) => (WHOLE_FOLDERS.has(id) ? f.file.slice(found.loc.base.length).split(path.sep)[0] : f.file);
  for (const f of files) if (!newest.has(unitOf(f))) newest.set(unitOf(f), f.mtime);
  let count = 0;
  let bytes = 0;
  for (const f of files) {
    const old = limit.age_days !== null && now - newest.get(unitOf(f)) > limit.age_days * DAY_MS;
    const over = (limit.files !== null && count + 1 > limit.files) || (limit.bytes !== null && bytes + f.size > limit.bytes);
    if (!keep.has(f.file) && (old || over)) {
      try {
        fs.unlinkSync(f.file);
        result.removed.push(f.file);
        result.bytes += f.size;
        continue;
      } catch { /* left for the next pass */ }
    }
    count += 1;
    bytes += f.size;
  }
  return result;
}

module.exports = { list, roots, match, sizes, prune, unlisted, DEFAULT_FILE };

'use strict';
// `cheaper rules`: the rule diet (specs/013-rule-diet, docs/plugin/2026-12-29-rule-diet.md).
//
// Claude Code loads every rule file under `<claude dir>/rules` without `paths:` frontmatter into every new session.
// This module reads a project's own history to find rules it shows no sign of, reports them (switch `shadow`), and,
// with the switch `on`, keeps them out of new sessions of that project through `claudeMdExcludes`.
//
// RULES THAT MATTER
//   * No rule file is edited or moved. Under `off` nothing is scanned.
//   * Stored data is rule names, verdicts, counts, digests of signals and of transcript paths, and project root
//     folders. Never a prompt, a matched text or a transcript path.
//   * An unread part of the history never makes a candidate; a sign found in a partial scan does keep a rule.

const fs = require('fs');
const os = require('os');
const path = require('path');
const { c } = require('./util');
const { readJson, writeJsonAtomic } = require('./tool_diet');
const core = require('./diet_core');

const { DAY_MS, sha, resolveRoot, encode, transcripts, withWriteLock, tryLock } = core;
const MIN_SIGNALS = 3;          // proposed thresholds (FR-008)
const MIN_SESSIONS = 10;
const MIN_SPAN_DAYS = 7;
const MIN_AGE_DAYS = 7;
const FORGET_PROJECT_DAYS = 90;
const CHARS_PER_TOKEN = 3.5;
const PROTECTED = /security|secret|safety|privacy|permission|credential|destructive/i;
const estTokens = (chars) => Math.ceil(chars / CHARS_PER_TOKEN);

// ---------------------------------------------------------------------------- where things are

function resolvePaths(opts) {
  const p = core.basePaths(opts);
  return Object.assign(p, {
    rulesDir: path.join(p.claudeDir, 'rules'),
    record: path.join(p.cheaperDir, 'rule-diet.json'),
    scan: path.join(p.cheaperDir, 'rule-diet-scan.json'),
    backups: path.join(p.cheaperDir, 'rule-diet-backups'),
  });
}

// FR-001: the kill switch, the stored choice, the variable (`shadow` and `on` only), off.
const mode = (opts) => core.mode(resolvePaths(opts), 'rule_diet', 'CHEAPER_RULE_DIET');

// ---------------------------------------------------------------------------- rules and signals

function frontmatter(text) {
  if (!text.startsWith('---')) return '';
  const end = text.indexOf('\n---', 3);
  return end === -1 ? '' : text.slice(3, end);
}

// Identifiers in code spans and code blocks: 5 or more characters with an inner `_ . -` or a lower-to-upper change.
function identifiers(text) {
  const code = [];
  const rest = text.replace(/^[ \t]*(```|~~~)[^\n]*\n([\s\S]*?)^[ \t]*\1[ \t]*$/gm, (m, f, body) => { code.push(body); return ''; });
  for (const m of rest.matchAll(/`([^`\n]+)`/g)) code.push(m[1]);
  const out = new Set();
  for (const chunk of code) {
    for (const raw of chunk.match(/[A-Za-z0-9_.-]+/g) || []) {
      const word = raw.replace(/^[._-]+|[._-]+$/g, '');
      if (word.length >= 5 && (/[_.-]/.test(word) || /[a-z][A-Z]/.test(word))) out.add(word.toLowerCase());
    }
  }
  return out;
}

function ruleFiles(dir) {
  const out = [];
  const seen = new Set();
  const walk = (d) => {
    let names;
    try { names = fs.readdirSync(d).sort(); } catch { return; }
    let real;
    try { real = fs.realpathSync(d); } catch { return; }
    if (seen.has(real)) return;
    seen.add(real);
    for (const n of names) {
      if (d === dir && n === 'cheaper-compact') continue; // 014's places hold copies of rules judged here
      const f = path.join(d, n);
      let st;
      try { st = fs.statSync(f); } catch { continue; }
      if (st.isDirectory()) walk(f);
      else if (n.endsWith('.md')) out.push({ file: f, st });
    }
  };
  walk(dir);
  return out;
}

function loadRules(p) {
  const rules = [];
  const counts = new Map();
  for (const { file, st } of ruleFiles(p.rulesDir)) {
    let text;
    try { text = fs.readFileSync(file, 'utf8'); } catch { continue; }
    const fm = frontmatter(text);
    const found = identifiers(text);
    for (const s of found) counts.set(s, (counts.get(s) || 0) + 1);
    const name = path.relative(p.rulesDir, file).split(path.sep).join('/').replace(/\.md$/, '');
    rules.push({
      name, file, chars: text.length, birth: st.birthtimeMs, changed: st.ctimeMs, found,
      onDemand: /^paths\s*:/m.test(fm),
      marked: /^cheaper\s*:\s*["']?keep["']?\s*$/m.test(fm),
    });
  }
  for (const r of rules) {
    const own = path.posix.basename(r.name).toLowerCase();
    r.signals = [...r.found].filter((s) => counts.get(s) <= 2 && s !== own).sort();
    r.needles = [own, ...r.signals];
    r.sig = sha(r.needles.join('\n')).slice(0, 16);
    delete r.found;
  }
  return rules;
}

// ---------------------------------------------------------------------------- history

function strings(value, out) {
  if (typeof value === 'string') out.push(value);
  else if (value && typeof value === 'object') for (const v of Object.values(value)) strings(v, out);
}

const stripReminders = (t) => t.replace(/<system-reminder>[\s\S]*?(<\/system-reminder>|$)/g, '');

// FR-005, an allow-list read by field: the texts of one transcript record that are evidence. Everything else,
// above all attachments and tool results (which hold the rule text), gives none.
function evidence(rec, sub) {
  const out = [];
  if (!rec || typeof rec !== 'object') return out;
  const content = rec.message && rec.message.content;
  if (rec.type === 'assistant') {
    if (typeof content === 'string') out.push(content);
    else if (Array.isArray(content)) {
      for (const b of content) {
        if (b && b.type === 'text' && typeof b.text === 'string') out.push(b.text);
        else if (b && b.type === 'tool_use') strings(b.input, out);
      }
    }
  } else if (rec.type === 'user' && !sub) {
    const origin = rec.origin && typeof rec.origin === 'object' ? rec.origin.kind : rec.origin;
    if (rec.isMeta || rec.isCompactSummary || rec.isSidechain || rec.toolUseResult !== undefined) return out;
    if (origin !== undefined && origin !== null && origin !== 'human') return out;
    if (typeof content === 'string') out.push(stripReminders(content));
    else if (Array.isArray(content) && !content.some((b) => b && b.type === 'tool_result')) {
      for (const b of content) if (b && b.type === 'text' && typeof b.text === 'string') out.push(stripReminders(b.text));
    }
  }
  return out;
}

// ---------------------------------------------------------------------------- saved state

function loadRecord(p) {
  const r = readJson(p.record);
  const d = r.exists && r.ok ? r.data : {};
  const obj = (v) => (v && typeof v === 'object' && !Array.isArray(v) ? v : {});
  return {
    version: 1, epoch: Number.isInteger(d.epoch) ? d.epoch : 0,
    keep: Array.isArray(d.keep) ? d.keep.filter((n) => typeof n === 'string') : [],
    firstSeen: obj(d.firstSeen), projects: obj(d.projects),
  };
}

function loadScan(p) {
  const r = readJson(p.scan);
  const roots = r.exists && r.ok && r.data.roots && typeof r.data.roots === 'object' ? r.data.roots : {};
  return { version: 1, roots };
}

const emptyRoot = () => ({ gen: 0, rules: {}, files: {} });

// A changed or new rule takes a new number, so entries read before it no longer cover it.
function syncRules(state, rules) {
  const changed = rules.filter((r) => !state.rules[r.name] || state.rules[r.name].sig !== r.sig);
  if (changed.length) {
    state.gen += 1;
    for (const r of changed) state.rules[r.name] = { sig: r.sig, gen: state.gen };
  }
  const names = new Set(rules.map((r) => r.name));
  for (const n of Object.keys(state.rules)) if (!names.has(n)) delete state.rules[n];
}

const covers = (state, t, name) => {
  const e = state.files[t.key];
  return !!e && e.size === t.size && e.gen >= state.rules[name].gen;
};

function seenNames(state) {
  const seen = new Set();
  for (const e of Object.values(state.files)) {
    for (const n of e.seen || []) if (state.rules[n] && e.gen >= state.rules[n].gen) seen.add(n);
  }
  return seen;
}

// Drops entries of transcripts that left the window, vanished or shrank.
function pruneFiles(state, list) {
  const live = new Map(list.map((t) => [t.key, t]));
  for (const [k, e] of Object.entries(state.files)) {
    // A transcript missing from an incomplete list may still be there: its signs are kept.
    if (live.has(k) ? e.size > live.get(k).size : !list.incomplete) delete state.files[k];
  }
}

// The rule diet's part of the shared read pass (diet_core.scan).
function scanner(state, rules) {
  const judged = rules.filter((r) => !r.onDemand);
  const seen = seenNames(state);
  return {
    finished: () => judged.every((r) => seen.has(r.name)),
    needs: (t) => !judged.filter((r) => !seen.has(r.name)).every((r) => covers(state, t, r.name)),
    open(t) {
      const found = new Set();
      let any = false;
      return {
        wants: (text) => text.includes('"type":"assistant"') || text.includes('"type":"user"'),
        record(rec) {
          const parts = evidence(rec, t.sub);
          if (!parts.length) return;
          any = true;
          const hay = parts.join('\n').toLowerCase();
          for (const r of judged) if (!found.has(r.name) && r.needles.some((n) => hay.includes(n))) found.add(r.name);
        },
        end(done) {
          const prior = state.files[t.key];
          if (!done && prior) for (const n of prior.seen || []) if (state.rules[n] && prior.gen >= state.rules[n].gen) found.add(n);
          // A transcript read in part never covers a rule (size -1), and its signs still count.
          state.files[t.key] = {
            size: done ? t.size : -1, day: t.day, counted: !!(t.counted && !t.sub && (any || (prior && prior.counted))),
            gen: state.gen, seen: [...found],
          };
          for (const n of found) seen.add(n);
        },
      };
    },
  };
}

// ---------------------------------------------------------------------------- verdicts

function history(state, list) {
  let total = 0;
  let read = 0;
  let sessions = 0;
  const days = [];
  for (const t of list) {
    total += t.size;
    const e = state.files[t.key];
    if (e && e.size === t.size) read += t.size;
    if (e && e.counted) { sessions += 1; days.push(e.day); }
  }
  return {
    sessions, days: days.length ? Math.max(...days) - Math.min(...days) : 0,
    readShare: total ? Math.round((read / total) * 1000) / 1000 : 1,
  };
}

function judge(rules, state, list, rec, now) {
  const seen = seenNames(state);
  const h = history(state, list);
  const out = {};
  for (const r of rules) {
    const first = Date.parse(rec.firstSeen[r.name] || '');
    const old = [r.birth, r.changed, first].some((t) => t > 0 && now - t >= MIN_AGE_DAYS * DAY_MS);
    let v = 'candidate';
    if (r.onDemand) v = 'loads on demand';
    else if (PROTECTED.test(r.name) || r.marked) v = 'protected';
    else if (rec.keep.includes(r.name)) v = 'kept';
    else if (seen.has(r.name)) v = 'used';
    else if (r.signals.length < MIN_SIGNALS) v = 'cannot judge';
    else if (list.incomplete || list.some((t) => !covers(state, t, r.name))) v = 'still reading';
    else if (h.sessions < MIN_SESSIONS || h.days < MIN_SPAN_DAYS) v = 'not enough history';
    else if (!old) v = 'too new';
    out[r.name] = v;
  }
  return { verdicts: out, history: h };
}

// ---------------------------------------------------------------------------- the project's settings file

const KEY = 'claudeMdExcludes';
const GLOB = /[*?[\]{}]/;
// Verdicts that take an exclusion back. "still reading" and "not enough history" only stop a new one.
const HEAL = ['used', 'protected', 'kept', 'loads on demand', 'cannot judge'];

// Which folders held this project's history before, so a removed worktree's transcripts still count (digests only).
function folders(p) {
  const root = loadScan(p).roots[p.root];
  return (root && root.folders) || [];
}

// A property of the object itself. A rule's name is a key here, and a rule may be called `constructor`.
const ownOf = (o, k) => (o && Object.prototype.hasOwnProperty.call(o, k) ? o[k] : undefined);
const isObject = (v) => !!v && typeof v === 'object' && !Array.isArray(v);

// What diet_core needs to know about the rule diet's record shape.
const DIET = {
  label: 'rule diet',
  what: 'rules',
  command: 'cheaper rules',
  render,
  folders,
  lists: [[KEY]],
  paths: resolvePaths,
  mode,
  load: loadRecord,
  prepare,
  // A name holds its rule's path and, while rule compaction has a copy of it, the copy's path (`copies`, spec 014).
  items: (a) => a.names.flatMap((n, i) => [a.paths[i], ownOf(a.copies, n)].filter(Boolean)
    .map((value) => ({ name: n, list: [KEY], value, sig: ownOf(a.sigs, n) }))),
  retain(a, keep) {
    const left = new Set(DIET.items(a).filter((x, i) => keep.has(i)).map((x) => x.value));
    const names = [];
    const paths = [];
    const sigs = {};
    const copies = {};
    a.names.forEach((n, i) => {
      if (!left.has(a.paths[i])) return;
      names.push(n);
      paths.push(a.paths[i]);
      if (ownOf(a.sigs, n)) sigs[n] = a.sigs[n];
      const copy = ownOf(a.copies, n);
      if (copy && left.has(copy)) copies[n] = copy;
    });
    return Object.assign({}, a, { names, paths, sigs, copies });
  },
  createdKeys: (a) => (a.createdKey ? [KEY] : []),
  addCreated(a, keys) { if (keys.includes(KEY)) a.createdKey = true; },
  made: (file, notes) => ({ file, names: [], paths: [], sigs: {}, createdKey: false, createdFile: notes.createdFile, createdDir: notes.createdDir }),
  add(a, x) {
    if (x.copy) { a.copies = Object.assign({}, a.copies, { [x.name]: x.value }); return; }
    a.names.push(x.name); a.paths.push(x.value); a.sigs[x.name] = x.sig;
  },
  refuse: (open) => (open.some((x) => GLOB.test(x.value)) ? 'a rule path has glob characters' : null),
};

// FR-011: why no exclusion is added to this project, or null.
const addRefusal = (p) => core.addRefusal(p, DIET.lists, DIET.label);

// 014 FR-016: where rule compaction's copy of a rule is, or null. An exclusion by path does not leave the copy out.
// A record of compaction that cannot be read changes nothing, and neither does one without a usable `sources`, which
// rule_compact.js reads as broken and does not touch: the copies it lists may still be in their places.
function copyPaths(p, entry) {
  const r = readJson(path.join(p.claudeDir, 'cheaper-rules', 'manifest.json'));
  const sources = r.exists ? r.data.sources : {};
  if (!r.ok || !isObject(sources)) {
    const held = entry.applied && entry.applied.copies;
    return (name) => ownOf(held, name) || null;
  }
  return (name) => (ownOf(sources, 'rules/' + name) ? path.join(p.rulesDir, 'cheaper-compact', 'rules', ...`${name}.md`.split('/')) : null);
}

function reconcile(p, entry, rules, verdicts, persist) {
  const byName = new Map(rules.map((r) => [r.name, r]));
  const a = entry.applied;
  // An exclusion that stays is asked for again, so that its copy can join or leave it whatever the history says now.
  const held = (r) => !!a && !HEAL.includes(verdicts[r.name]) && a.paths[a.names.indexOf(r.name)] === r.file
    && ownOf(a.sigs, r.name) === r.sig;
  const copyOf = copyPaths(p, entry);
  const wanted = rules.filter((r) => verdicts[r.name] === 'candidate' || held(r)).flatMap((r) => {
    const item = { name: r.name, list: [KEY], value: r.file, sig: r.sig };
    const copy = copyOf(r.name);
    return copy ? [item, Object.assign({}, item, { value: copy, copy: true })] : [item];
  });
  return core.reconcile(p, DIET, entry, wanted, (x) => {
    const r = byName.get(x.name);
    return !r || HEAL.includes(verdicts[x.name]) || x.sig !== r.sig;
  }, persist);
}

const byUser = (o, change) => core.byUser(DIET, o, change);
const removeEverywhere = (p, rec, names) => core.removeEverywhere(p, DIET, rec, names);

const restore = (opts) => byUser(opts, { run: (p, rec) => core.removeEverywhere(p, DIET, rec, undefined, !!(opts && opts.forgetMissing)) });

const cleanName = (n) => String(n || '').replace(/\.md$/, '');

// The one of `names` that the user's word means: the whole name, or a file name that only one of them has.
function findRule(names, word) {
  const short = names.filter((x) => path.posix.basename(x) === word);
  return names.includes(word) ? word : short.length === 1 ? short[0] : null;
}

function keep(name, opts) {
  const word = cleanName(name);
  return byUser(opts, { creates: true, run: (p, rec) => {
    // A name that means no rule is refused, so a typo is not reported as kept.
    const names = loadRules(p).map((r) => r.name);
    const n = rec.keep.includes(word) ? word : findRule(names, word);
    if (!n) return { error: 'no rule called ' + word + '; rules: ' + (names.join(', ') || 'none') };
    if (!rec.keep.includes(n)) rec.keep.push(n);
    return removeEverywhere(p, rec, [n]);
  } });
}

function unkeep(name, opts) {
  const word = cleanName(name);
  return byUser(opts, { creates: true, run: (p, rec) => {
    const held = [...new Set([...rec.keep, ...Object.values(rec.projects).flatMap((e) => e.declined || [])])];
    const n = findRule(held, word);
    if (!n) return { error: word + ' is not kept; kept: ' + (held.join(', ') || 'none') };
    rec.keep = rec.keep.filter((x) => x !== n);
    for (const e of Object.values(rec.projects)) if (e.declined) e.declined = e.declined.filter((x) => x !== n);
    return [];
  } });
}

// Projects that still hold an exclusion by Cheaper.
const recordCount = (opts) => core.recordCount(DIET, opts);

// ---------------------------------------------------------------------------- status and sync

function ruleRows(rules, verdicts, excluded) {
  return rules.map((r) => ({
    name: r.name, verdict: verdicts[r.name], tokens: estTokens(r.chars), excluded: excluded.has(r.name), signals: r.signals.length,
  }));
}

function report(p, state, rules, verdicts, h) {
  const rec = loadRecord(p);
  core.adopt(p, DIET, rec);                           // not saved: a renamed project shows its entries as Cheaper's
  const entry = rec.projects[p.root] || {};
  const excluded = new Set((entry.applied && entry.applied.names) || []);
  const rows = ruleRows(rules, verdicts, excluded);
  const always = rows.filter((r) => r.verdict !== 'loads on demand');
  const sum = (list) => list.reduce((n, r) => n + r.tokens, 0);
  return {
    ok: true, state, root: p.root, history: h, rules: rows,
    tokens: {
      estimate: true, loaded: sum(always.filter((r) => !r.excluded)), excluded: sum(always.filter((r) => r.excluded)),
      candidate: sum(always.filter((r) => r.verdict === 'candidate')),
    },
  };
}

function status(opts) {
  const o = opts || {};
  const p = resolvePaths(o);
  const state = mode(o);
  const rules = loadRules(p);
  const verdicts = {};
  let h = null;
  if (state === 'off') for (const r of rules) verdicts[r.name] = 'not checked';
  else {
    const now = o.now || Date.now();
    const scan = loadScan(p).roots[p.root] || emptyRoot();
    p.folders = new Set(folders(p));
    const list = transcripts(p, now);
    syncRules(scan, rules);
    pruneFiles(scan, list);
    const res = judge(rules, scan, list, loadRecord(p), now);
    Object.assign(verdicts, res.verdicts);
    h = res.history;
  }
  const out = report(p, state, rules, verdicts, h);
  if (state === 'on') out.refused = addRefusal(p) || undefined;
  return out;
}

// The rule diet's run: what it needs before the read pass, and what it writes after it.
function prepare(p, now, list) {
  const rules = loadRules(p);
  const all = loadScan(p);
  const root = all.roots[p.root] || emptyRoot();
  all.roots[p.root] = root;
  syncRules(root, rules);
  pruneFiles(root, list);
  root.folders = [...new Set([...(root.folders || []), ...list.folders])].slice(-200);
  root.at = now;
  for (const [key, r] of Object.entries(all.roots)) {
    if (!r.at) r.at = now;
    else if (now - r.at > FORGET_PROJECT_DAYS * DAY_MS) delete all.roots[key];
  }
  return {
    scanner: scanner(root, rules),
    save: () => writeJsonAtomic(p.scan, all, null, 0o600),
    commit(rec, at, state) {
      const today = new Date(at).toISOString().slice(0, 10);
      for (const r of rules) if (!rec.firstSeen[r.name]) rec.firstSeen[r.name] = today;
      for (const n of Object.keys(rec.firstSeen)) if (!rules.some((r) => r.name === n)) delete rec.firstSeen[n];
      const res = judge(rules, root, list, rec, at);
      const entry = rec.projects[p.root] || {};
      const persist = () => { rec.projects[p.root] = entry; core.saveRecord(p, rec); };
      const refused = state === 'on' ? reconcile(p, entry, rules, res.verdicts, persist) : null;
      rec.projects[p.root] = Object.assign(entry, { at: new Date(at).toISOString(), history: res.history, verdicts: res.verdicts });
      for (const [key, v] of Object.entries(rec.projects)) {
        // An entry the user deleted stays away until `unkeep`, however long the project is not opened.
        if (!v.applied && !(v.declined || []).length && at - Date.parse(v.at || '') > FORGET_PROJECT_DAYS * DAY_MS) delete rec.projects[key];
      }
      core.saveRecord(p, rec);
      return Object.assign(report(p, state, rules, res.verdicts, res.history), { refused: refused || undefined });
    },
  };
}

// One run of the scan, then a report. `auto` is the detached run the plugin hook starts.
const sync = (opts) => core.sync([DIET], opts)[0];

// ---------------------------------------------------------------------------- output

function render(s) {
  const lines = ['', '  ' + c.bold('Rule diet') + '  ' + (s.state === 'off' ? c.dim('off') : c.green(s.state))];
  lines.push('  ' + c.dim('project  ' + s.root));
  if (s.history) {
    lines.push('  ' + c.dim('history  ' + s.history.sessions + ' session(s) over ' + s.history.days + ' day(s), '
      + Math.floor(s.history.readShare * 100) + '% of the bytes read' + (s.history.readShare < 1 ? '  (run `cheaper rules sync` to read on)' : '')));
  }
  if (s.refused) lines.push('  ' + c.amber('! nothing is excluded here: ' + s.refused));
  if (!s.rules.length) lines.push('  no rules');
  for (const r of s.rules) {
    lines.push('    ' + r.name.padEnd(36) + (r.excluded ? 'excluded' : r.verdict).padEnd(22) + c.dim('~' + r.tokens + ' tokens (estimate)'));
  }
  lines.push('  ' + c.dim('tokens, estimate (characters / 3.5): ' + s.tokens.loaded + ' loaded, ' + s.tokens.excluded
    + ' excluded, ' + s.tokens.candidate + ' candidate'));
  lines.push('');
  return lines.join('\n');
}

function flag(argv, name) { const i = argv.indexOf(name); return i === -1 ? null : (argv[i + 1] && !argv[i + 1].startsWith('--') ? argv[i + 1] : true); }

const USAGE = '  usage: cheaper rules [status|sync|restore [--forget-missing]|keep <name>|unkeep <name>] [--json] [--project <dir>]';

function run(argv, opts) {
  const a = argv || [];
  const sub = a[0] && !a[0].startsWith('--') ? a[0] : 'status';
  const o = Object.assign({}, opts || {});
  const pd = flag(a, '--project');
  if (typeof pd === 'string') o.projectDir = pd;
  if (sub === 'status') {
    const s = status(o);
    console.log(a.includes('--json') ? JSON.stringify(s, null, 2) : render(s));
    return;
  }
  if (sub === 'sync') {
    o.auto = a.includes('--auto');
    o.restoreOnly = a.includes('--restore-only');
    if (o.auto) { try { os.setPriority(19); } catch { /* best effort */ } }
    core.printSync(DIET, sync(o), a.includes('--json'));
    return;
  }
  if (sub === 'restore') {
    o.forgetMissing = a.includes('--forget-missing');
    const r = restore(o);
    core.said(r, core.restoredText(DIET, r.results));
    if (mode(o) === 'on') console.log('  the switch is still on: the next sync excludes them again; set it to off to keep them loaded');
    return;
  }
  if (sub === 'keep' || sub === 'unkeep') {
    if (!a[1] || a[1].startsWith('--')) { console.log(USAGE); process.exitCode = 1; return; }
    const r = sub === 'keep' ? keep(a[1], o) : unkeep(a[1], o);
    core.said(r, [cleanName(a[1]) + (sub === 'keep' ? ' is kept' : ' can be excluded again')]);
    return;
  }
  console.log(USAGE);
  process.exitCode = 1;
}

module.exports = {
  run, status, sync, mode, resolveRoot, resolvePaths, loadRules, identifiers, evidence, transcripts, loadRecord,
  saveRecord: core.saveRecord, writeSettings: core.writeSettings, unreadableReason: core.unreadableReason, withWriteLock, tryLock, render, encode, restore, keep, unkeep, recordCount, addRefusal, DIET,
};

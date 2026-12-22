'use strict';
// Harness adapters: turn each tool's on-disk chat history into a stream of
// NORMALIZED call records that peek can classify + price. A record is:
//   { harness, ts, model, inTokens, outTokens, text, source, estimated }
// where `text` is USER-AUTHORED prompt text only (never tool-output bodies — see
// pullUserText), `source` is 'user' | 'subagent', and `estimated` marks records
// whose token counts we had to infer from text length.
//
// Formats were reverse-engineered from public docs/source (see docs). Key hazards
// handled here: (1) Claude Code splits one API turn across multiple JSONL lines
// that repeat the SAME message.id + usage — we dedupe by message.id so tokens
// aren't inflated. (2) sub-agents appear either as isSidechain:true inline OR in a
// sibling <session>/subagents/agent-*.jsonl file. (3) Codex per-turn token counts
// are version-fragile and cumulative in places, so we estimate codex tokens from
// text rather than risk an N× inflation.

const path = require('path');
const { findFiles, readJsonl, readJson, expand, exists, fileIdentity } = require('./fsutil');
const { execSync } = require('child_process');

const CAP = { maxFiles: 300 };

// ---- installed-tool detection ----------------------------------------------
// A harness counts as "installed" if its known history dir exists on disk OR
// its CLI binary is resolvable on PATH. Fails soft: any problem -> false.
function commandExists(bin) {
  if (!bin) return false;
  try {
    const checkCmd = process.platform === 'win32' ? `where ${bin}` : `command -v ${bin}`;
    execSync(checkCmd, { stdio: ['ignore', 'ignore', 'ignore'] });
    return true;
  } catch { return false; }
}

function historyDirFor(def) {
  if (def.key === 'claude-code') {
    return process.env.CLAUDE_CONFIG_DIR ? process.env.CLAUDE_CONFIG_DIR + '/projects' : '~/.claude/projects';
  }
  if (def.key === 'codex') {
    return process.env.CODEX_HOME ? process.env.CODEX_HOME + '/sessions' : '~/.codex/sessions';
  }
  return def.dir || null;
}

function isInstalled(def) {
  try {
    const dir = historyDirFor(def);
    if (dir && exists(expand(dir))) return true;
    // A harness whose history dir is narrower than its home (Pi) is still installed
    // when only the home exists.
    if (def.home && exists(expand(def.home))) return true;
    return commandExists(def.bin);
  } catch { return false; }
}

// ---- text extraction (safety-critical) -------------------------------------
// Pull only user/assistant-authored TEXT. Content may be a string or an array of
// typed blocks; we keep 'text'/'input_text'/'output_text' and DROP tool_use,
// tool_result, function_call(_output), images — those can carry command output,
// file dumps, or secrets that must never surface in a savings estimate.
function pullUserText(content) {
  if (content == null) return '';
  if (typeof content === 'string') return content;
  if (Array.isArray(content)) {
    const parts = [];
    for (const b of content) {
      if (typeof b === 'string') { parts.push(b); continue; }
      if (b && typeof b === 'object') {
        const t = b.type;
        if ((t === 'text' || t === 'input_text' || t === 'output_text' || t === undefined) && typeof b.text === 'string') {
          parts.push(b.text);
        }
      }
    }
    return parts.join('\n');
  }
  if (typeof content === 'object' && typeof content.text === 'string') return content.text;
  return '';
}

function parseTs(v) {
  if (v == null) return 0;
  if (typeof v === 'number') return v < 1e12 ? v * 1000 : v; // sec -> ms
  const n = Date.parse(v);
  return Number.isNaN(n) ? 0 : n;
}
function estTokens(text) { return Math.max(1, Math.ceil((text || '').length / 4)); }
const IS_SUB_PATH = /(^|[\/\\])subagents[\/\\]/;

// ---- session / transcript scoping ------------------------------------------
// `peek --tagline` reports ONE conversation, not all history. These helpers pare
// a findFiles() result down to the chat we care about:
//   opts.transcript  — an exact transcript file path (what a Stop hook passes).
//   opts.session     — a session id; matches a transcript by basename stem.
//   opts.current     — the newest PRIMARY (non-subagent) transcript = active chat.
// With none of these set, scanning is unchanged (all history).
function sessionStem(file) { return path.basename(String(file)).replace(/\.jsonl?$/i, ''); }

// A single session id gathers the WHOLE conversation. Claude Code stores a chat's
// main transcript at <project>/<id>.jsonl and that SAME chat's sub-agent transcripts
// under a sibling <project>/<id>/ directory — both carry the id in their path. So
// matching on the id rolls the sub-agent (Haiku/Sonnet) savings into the chat's
// total, instead of measuring only the (usually top-tier) main loop and reporting $0.
function fileMatchesSession(file, id) {
  const f = String(file);
  return sessionStem(f) === id || f.includes(id);
}

// Which session to scope to: an id string, null (no scoping — all history), or false
// (--current asked but this harness has no top-level transcript here).
function resolveSessionId(files, opts) {
  if (opts.session) return String(opts.session);
  if (opts.transcript) {
    const first = Array.isArray(opts.transcript) ? opts.transcript[0] : opts.transcript;
    return sessionStem(first);
  }
  if (opts.current) {
    // Current chat = the newest TOP-LEVEL transcript in THIS project (never a sub-agent
    // sidecar, never another repo's concurrent chat). We then pull that id's sub-agents.
    const primary = files.filter((f) => !IS_SUB_PATH.test(f.file));
    if (!primary.length) return false;
    const slug = String(process.cwd()).replace(/[/.]/g, '-');
    const inProject = slug ? primary.filter((f) => String(f.file).includes(slug)) : [];
    const pool = inProject.length ? inProject : primary; // findFiles is newest-first
    return sessionStem(pool[0].file);
  }
  return null;
}

function filterFilesBySession(files, opts) {
  const id = resolveSessionId(files, opts || {});
  if (id === null) return files;   // unscoped
  if (id === false) return [];     // --current with nothing here
  return files.filter((f) => fileMatchesSession(f.file, id));
}

// The stable session id for a harness under the current scope — the key the lifetime
// ledger uses so the SAME chat maps to the SAME entry across every tagline run
// (Stop hook + manual append). Mirrors how each collector resolves its files, so the
// key matches the records actually summed. Returns null when nothing can be resolved
// (an explicit id/transcript, or --current's newest top-level transcript in-project).
function sessionIdFor(def, opts) {
  const o = opts || {};
  if (o.session) return String(o.session);
  if (o.transcript) {
    // Grok and Copilot name the session by its directory, not the transcript file.
    if (def && (def.key === 'grok' || def.key === 'copilot')) return explicitScopeId(o);
    const first = Array.isArray(o.transcript) ? o.transcript[0] : o.transcript;
    return sessionStem(first);
  }
  if (!o.current || !def) return null;
  // Grok and Copilot key a session by its DIRECTORY, not a transcript basename; resolve
  // the id exactly the way their collectors scope, so the ledger key matches the rows.
  if (def.key === 'grok' || def.key === 'copilot') {
    try {
      const grok = def.key === 'grok';
      const { dirs } = listSessionDirs(grok ? grokRoot() : copilotRoot(), grok ? 'usage.json' : 'events.jsonl', o, grok);
      const id = grok ? grokScopeId(dirs, grokChildren(dirs), o) : copilotScopeId(dirs, o);
      return id || null;
    } catch { return null; }
  }
  try {
    const dir = historyDirFor(def) || def.dir;
    if (!dir) return null;
    const files = findFiles(expand(dir), ['.jsonl'], { maxFiles: CAP.maxFiles, sinceDays: o.sinceDays, maxDepth: 5 });
    const id = resolveSessionId(files, o);
    return id && id !== false ? id : null;
  } catch { return null; }
}

// An explicit --transcript names ONE chat, so read that file and the sibling <id>/
// folder where Claude Code keeps the same chat's sub-agent transcripts, and nothing
// else. This used to walk the whole history root and keep any path containing the id:
// the hooks run this on every turn under an 8 s timeout, and on a large ~/.claude the
// walk alone outran it, so the savings line silently vanished. The walk was also capped
// at the 300 newest files (a chat's own older sub-agents could be dropped) and matched
// by substring (a short id such as "sess" pulled in ".../sessions/..." from other chats).
function transcriptFiles(transcript, exts, findOpts) {
  const out = [];
  const add = (f) => { if (!out.some((x) => x.file === f.file)) out.push(f); };
  for (const p of (Array.isArray(transcript) ? transcript : [transcript])) {
    const abs = p && expand(p);
    if (!abs || !exists(abs)) continue;
    add({ file: abs, size: 0, mtime: 0 });
    const side = path.join(path.dirname(abs), sessionStem(abs));
    if (exists(side)) for (const f of findFiles(side, exts, findOpts)) add(f);
  }
  out.skipped = 0;
  return out;
}

// The files a harness adapter should read under the current scope: the whole session
// (main transcript + its sub-agent transcripts), or all history when unscoped.
function scopedFiles(dir, opts, exts, findOpts) {
  const o = opts || {};
  if (o.transcript) return transcriptFiles(o.transcript, exts, findOpts);
  const all = findFiles(dir, exts, findOpts);
  const hit = filterFilesBySession(all, o);
  // Unscoped reads report what the file cap left out (see capNote).
  hit.skipped = hit === all ? Math.max(0, (all.total || all.length) - all.length) : 0;
  return hit;
}

// ---- Claude Code (~/.claude/projects/**/*.jsonl) ---------------------------
function collectClaudeCode(opts) {
  const dir = expand(process.env.CLAUDE_CONFIG_DIR ? process.env.CLAUDE_CONFIG_DIR + '/projects' : '~/.claude/projects');
  const records = [];
  const files = scopedFiles(dir, opts, ['.jsonl'], { maxFiles: CAP.maxFiles, sinceDays: opts.sinceDays, maxDepth: 5 });
  // One API turn is written to the transcript MANY times as it streams, and the repeats
  // are not identical: usage GROWS with each line as more output is produced. Measured
  // over 120 real transcripts (12,966 assistant rows, 5,246 distinct message ids):
  // 774 ids grew, ZERO shrank, and keeping the FIRST occurrence under-counted output
  // tokens by 18.9% (6,603,234 vs 8,138,036). The original comment here assumed the
  // repeats carried identical usage; they do not. Because usage is monotonic, MAX is
  // both correct and immune to lines arriving out of order.
  //
  // The map is also hoisted OUT of the per-file loop. 157 message ids appear in more
  // than one file — Claude Code copies history forward when a session is resumed or
  // forked — so a per-file set counted those turns twice.
  const byId = new Map();
  for (const f of files) {
    const subFile = IS_SUB_PATH.test(f.file);
    let lastUser = { text: '', ts: 0 };
    // Path-free provenance for the event store. `sfile` is sha256(abs path)[:12] and
    // `sbase` a uuid basename — never the path itself, which names the user and often
    // their client. `fsha` lets an export state whether the source still matches.
    const ident = fileIdentity(f.file);
    // readJsonl fires onMeta after reading the bytes and BEFORE parsing any line, so
    // this is populated by the time the first record is built.
    let fsha = null;
    readJsonl(f.file, (o) => {
      const msg = o.message || o;
      const role = o.type === 'user' || o.type === 'assistant' ? o.type : msg.role;
      const sidechain = subFile || o.isSidechain === true;
      if (role === 'user') {
        const t = pullUserText(msg.content != null ? msg.content : o.content);
        if (t) lastUser = { text: t, ts: parseTs(o.timestamp || o.ts) };
        return;
      }
      if (role === 'assistant') {
        const model = msg.model;
        if (!model) return;
        // Dedupe key for one API turn; see the note on `byId` above.
        const id = msg.id || o.requestId || null;
        const u = msg.usage || {};
        const hasUsage = u && (u.input_tokens != null || u.output_tokens != null);
        const inTok = hasUsage
          ? (u.input_tokens || 0) + (u.cache_creation_input_tokens || 0) + (u.cache_read_input_tokens || 0)
          : estTokens(lastUser.text);
        const outTok = hasUsage ? (u.output_tokens || 0) : 0;
        // Cache writes bill by TTL: a 5-minute entry costs 1.25x input, a 1-hour entry
        // 2x. Claude Code writes 1h entries, so collapsing the two (as a single
        // cache_creation_input_tokens total would) understates a real session's bill by
        // ~37% of its write volume. Split them when the transcript reports the split;
        // fall back to the aggregate (priced as the cheaper 5m) when it doesn't.
        const cc = (hasUsage && u.cache_creation) || null;
        const cc5m = cc ? (cc.ephemeral_5m_input_tokens || 0) : 0;
        const cc1h = cc ? (cc.ephemeral_1h_input_tokens || 0) : 0;
        const ccTotal = hasUsage ? (u.cache_creation_input_tokens || 0) : 0;
        const rec = {
          harness: 'claude-code', ts: parseTs(o.timestamp || o.ts) || lastUser.ts,
          model, inTokens: inTok, outTokens: outTok,
          // Token breakdown for cache-aware pricing. Absent => treated as plain input.
          // outTokens already includes reasoning/thinking tokens — every provider bills
          // reasoning at the output rate and folds it into output_tokens, so there is
          // nothing extra to add for a higher reasoning/effort setting.
          inFresh: hasUsage ? (u.input_tokens || 0) : inTok,
          cacheCreate5m: cc5m,
          cacheCreate1h: cc1h,
          // Only carry the unsplit total when no split was reported, so a call is
          // never counted under both the split and the aggregate.
          cacheCreate: cc ? Math.max(0, ccTotal - cc5m - cc1h) : ccTotal,
          cacheRead: hasUsage ? (u.cache_read_input_tokens || 0) : 0,
          // Billing modifiers: 'fast' is a premium SKU (2x on Opus), 'batch' is half
          // price. Both are recorded per-call by Claude Code.
          speed: (hasUsage && u.speed) || null,
          serviceTier: (hasUsage && u.service_tier) || null,
          text: lastUser.text, source: sidechain ? 'subagent' : 'user',
          estimated: !hasUsage,
          // ---- identity + provenance, for the per-call event store ----
          // The PROVIDER's own keys. `requestId` is 1:1 with the API call and survives
          // a resume, a fork and a transcript rotation; a positional index does not
          // (files sort newest-first, and anything over 32 MB is read tail-only, so a
          // single `touch` reshuffles every index).
          requestId: o.requestId || null,
          messageId: msg.id || null,
          // The session id read from INSIDE the record, never from the filename.
          // `--current` resolves by cwd-slug + newest-mtime, which can select another
          // harness's concurrent chat in the same project; the record cannot lie.
          sessionId: o.sessionId || null,
          sub: sidechain,
          // Path-FREE provenance: a hash of the path, plus a uuid basename. Never the
          // path itself — it names the user and often their client.
          sfile: ident.sfile, sbase: ident.sbase, fsha,
        };
        // An un-keyed line cannot be deduped, so it stands alone. A keyed one keeps
        // whichever occurrence reports the MOST usage: the repeats are the same turn
        // observed mid-stream, and usage only ever grows.
        if (!id) { records.push(rec); return; }
        const prev = byId.get(id);
        if (!prev || (rec.outTokens || 0) > (prev.outTokens || 0)
                  || (rec.inTokens || 0) > (prev.inTokens || 0)) {
          byId.set(id, rec);
        }
      }
    }, { onMeta: (m) => { fsha = m.sha; } });
  }
  for (const rec of byId.values()) records.push(rec);
  return { records, filesScanned: files.length, note: capNote(files.skipped, 'file') };
}

// ---- Codex (~/.codex/sessions/YYYY/MM/DD/rollout-*.jsonl) -------------------
// Lines are {timestamp, type, payload}. type: session_meta | turn_context |
// response_item | event_msg. Model lives on turn_context.payload.model; messages
// live on response_item payloads (Responses-API items). Tokens are estimated
// (codex token_count is cumulative/version-fragile — summing it would inflate).
function collectCodex(opts) {
  const dir = expand(process.env.CODEX_HOME ? process.env.CODEX_HOME + '/sessions' : '~/.codex/sessions');
  const records = [];
  const files = scopedFiles(dir, opts, ['.jsonl'], { maxFiles: CAP.maxFiles, sinceDays: opts.sinceDays });
  if (!files.length) return { records: [], filesScanned: 0, note: exists(dir) ? '' : 'no history directory found' };
  for (const f of files) {
    let model = null;
    let lastUser = '';
    readJsonl(f.file, (o) => {
      const type = o.type;
      const p = o.payload || {};
      if (type === 'session_meta') { if (typeof p.model === 'string') model = p.model; return; }
      if (type === 'turn_context') { if (typeof p.model === 'string') model = p.model; return; }
      if (type === 'response_item') {
        const item = p.type ? p : (p.item || p);
        const role = item.role || item.type;
        if (item.type && item.type !== 'message') return; // skip function_call / tool items
        const text = pullUserText(item.content);
        if (/user/i.test(role)) { if (text) lastUser = text; return; }
        if (/assistant/i.test(role)) {
          if (!model) return;
          // Codex's own token_count events are cumulative and version-fragile, so we
          // estimate from text rather than risk an N-fold inflation. Output MUST be
          // estimated too, not left at zero: output bills at 4-8x the input rate on
          // every provider, so a zero here would understate a Codex session's cost by
          // most of its actual value. Marked `estimated` so the tagline can qualify it.
          const answer = text || '';
          records.push({
            harness: 'codex', ts: parseTs(o.timestamp), model,
            inTokens: estTokens(lastUser || text), outTokens: estTokens(answer),
            inFresh: estTokens(lastUser || text), outTok: estTokens(answer),
            text: lastUser || text, source: 'user', estimated: true,
          });
        }
      }
    });
  }
  return { records, filesScanned: files.length, note: joinNotes(records.length ? 'token counts estimated from prompt length' : 'no parseable model calls found', capNote(files.skipped, 'file')) };
}

// ---- Per-session directory listing (Grok, Copilot) -------------------------
// Both tools keep ONE DIRECTORY PER SESSION and both, on real machines, put that tree
// behind a symlink (`~/.grok/sessions -> <volume>/grok/sessions`). The generic walker
// (findFiles) skips symlinked directories because a Dirent for a symlink is not a
// directory, so it saw none of it: measured 2026-12-15, findFiles('~/.grok') returned 2
// .jsonl files and 0 under sessions/, against ~13k on disk. It also stops at 20,000
// visited entries, which one Grok tree exceeds on its own (terminal logs, locks), so even
// a symlink-following walk would truncate it in arbitrary order.
//
// So these two harnesses list exactly the shape they write — <root>[/<group>]/<id>/<file>
// — with path-based stat (which follows symlinks), filter on the mtime of the ONE file
// they read, and report how many sessions the cap left out instead of dropping them
// silently.
function listSessionDirs(root, file, opts, groups) {
  const fs = require('fs');
  const o = opts || {};
  const sinceMs = o.sinceDays ? Date.now() - o.sinceDays * 86400 * 1000 : 0;
  const out = [];
  let parents;
  try {
    parents = groups ? fs.readdirSync(root).map((g) => path.join(root, g)) : [root];
  } catch { return { dirs: [], skipped: 0 }; }
  for (const parent of parents) {
    let ids;
    try { ids = fs.readdirSync(parent); } catch { continue; }
    for (const id of ids) {
      if (id.startsWith('.')) continue;
      const f = path.join(parent, id, file);
      let st;
      try { st = fs.statSync(f); } catch { continue; }
      if (!st.isFile() || (sinceMs && st.mtimeMs < sinceMs)) continue;
      out.push({ dir: path.join(parent, id), id, group: groups ? path.basename(parent) : null, file: f, mtime: st.mtimeMs });
    }
  }
  out.sort((a, b) => b.mtime - a.mtime);
  const skipped = Math.max(0, out.length - CAP.maxFiles);
  return { dirs: out.slice(0, CAP.maxFiles), skipped };
}

function capNote(skipped, unit) {
  return skipped ? `${skipped} older ${unit || 'session'}(s) not read (cap ${CAP.maxFiles}); narrow with --days` : '';
}
function joinNotes(...n) { return n.filter(Boolean).join('; '); }

// ---- Grok (~/.grok/sessions/<url-encoded cwd>/<session id>/) ----------------
// Measured on grok CLI sessions, 2026-12-15 (structure only, no content read):
//   usage.json         { sessionId, session:{...}, turns:[{ turnNumber, endedAt,
//                        primaryModelId, modelUsage:{ <model id>: { inputTokens,
//                        outputTokens, cachedReadTokens, cacheCreationTokens,
//                        reasoningTokens, totalTokens, modelCalls } } }] }
//   chat_history.jsonl one row per item; `type` is user | assistant | reasoning |
//                        tool_result | system. Assistant rows carry `model_id` (not
//                        `model`) and NO usage — which is why the generic engine, which
//                        looks for `model`, produced zero records from 24 files.
//   subagents/<id>/meta.json { child_session_id, parent_session_id, ... }
// Token semantics: in all 477 modelUsage rows measured, totalTokens == inputTokens +
// outputTokens, so cache reads/writes are INSIDE inputTokens (OpenAI/xAI convention) and
// are subtracted out of fresh input here rather than added on top.
function grokRoot() {
  return expand(process.env.GROK_HOME ? path.join(process.env.GROK_HOME, 'sessions') : '~/.grok/sessions');
}

// The person's prompts in file order, as { idx, text }. `idx` is the row's
// `prompt_index` when Grok wrote one, else null.
function grokUserPrompts(dir) {
  const prompts = [];
  readJsonl(path.join(dir, 'chat_history.jsonl'), (o) => {
    // Only what the person typed. tool_result rows also carry string `content` (command
    // output, file dumps) and must never reach the classifier or the event store.
    if (!o || o.type !== 'user' || o.synthetic_reason) return;
    const t = pullUserText(o.content);
    const idx = Number.isInteger(o.prompt_index) ? o.prompt_index : null;
    if (t) prompts.push({ idx, text: t });
  });
  return prompts;
}

// The prompt a turn answered. Measured on live sessions 2026-12-15 (structure only, 15
// multi-turn sessions, 92 turns): a prompt's `prompt_index` is its turn's turnNumber - 1
// (15 of 16 indexed prompts), turn numbers have gaps ("1,4,5", "2,3,4,5,6"), and Grok
// drops older prompts from chat_history, so only 15 of the 92 turns still had their own
// prompt. Pairing by position therefore gave most turns the wrong text, and its "latest
// prompt" fallback handed earlier turns words the person typed AFTER them.
//   1. The prompt whose prompt_index is turnNumber - 1.
//   2. Else the latest prompt typed before that turn: an indexed prompt with a smaller
//      index, or an unindexed row that precedes the first indexed one. Never a later one.
//   3. Sessions with no prompt_index at all (the older format) keep position order.
function grokPromptFor(prompts, turnNumber) {
  const n = Number(turnNumber) || 0;
  if (!prompts.some((p) => p.idx !== null)) {
    const p = prompts[n - 1] || prompts[prompts.length - 1];
    return p ? p.text : '';
  }
  let pick = '';
  let eff = -1; // an unindexed row inherits the index of the indexed row before it
  for (const p of prompts) {
    if (p.idx !== null) eff = p.idx;
    if (p.idx === n - 1) return p.text;
    if ((p.idx !== null ? p.idx < n - 1 : eff < n - 1)) pick = p.text;
  }
  return pick;
}

function grokChildren(dirs) {
  // Sub-agents run as their own sessions; the parent names them in subagents/*/meta.json.
  const fs = require('fs');
  const children = new Map(); // child id -> parent id
  for (const d of dirs) {
    let subs;
    try { subs = fs.readdirSync(path.join(d.dir, 'subagents')); } catch { continue; }
    for (const s of subs) {
      const m = readJson(path.join(d.dir, 'subagents', s, 'meta.json'));
      if (m && typeof m.child_session_id === 'string') children.set(m.child_session_id, d.id);
    }
  }
  return children;
}

// Scoping, mirroring the other adapters: an explicit id (its sub-agents come along), or
// the newest top-level session in THIS project's directory (Grok names the directory by
// the url-encoded cwd). null = unscoped; false = --current with nothing here.
function explicitScopeId(o) {
  if (o.session) return String(o.session);
  if (o.transcript) {
    const first = Array.isArray(o.transcript) ? o.transcript[0] : o.transcript;
    return path.basename(path.dirname(String(first)));
  }
  return null;
}
function grokScopeId(dirs, children, o) {
  const id = explicitScopeId(o);
  if (id || !o.current) return id;
  const top = dirs.filter((d) => !children.has(d.id));
  const here = top.filter((d) => d.group === encodeURIComponent(process.cwd()));
  const pick = (here.length ? here : top)[0];
  return pick ? pick.id : false;
}

// The Grok CLI writes its OWN cost for every model row: `costUsdTicks`, in 1e-10 USD.
// The scale is measured, not assumed: one grok-4.7 API call on 2026-12-20 returned
// 15,080,000 ticks, which is that call's tokens priced at the published $2 / $0.50 / $6
// per M to the tick, and a plain `grok-4.7` row in a real usage.json came out at exactly
// 1.0000 of the same arithmetic.
//
// WHY IT IS CARRIED AT ALL. Grok Build serves its models under ids like `grok-4.7-build`,
// which the catalogue does not hold and xAI publishes no price for, so peek cannot price
// those rows and withholds every dollar. This is the vendor client's own figure for them. It
// is NOT a catalogue price and is never mixed into one: scan.js keeps it in its own
// accumulators and render.js prints it on its own labelled line. On this machine it is
// 0.34x the published grok-4.7 list for `-build` rows and 1.0x for the plain id, a factor no
// xAI page states, which is exactly why it is labelled as the CLI's figure and not as a rate.
//
// ROW-LEVEL ONLY. `turns[].costUsdTicks` and `session.costUsdTicks` are roll-ups of these
// rows, so reading them as well would double count. A zero, negative, non-finite or
// non-number value is "not reported" (null), never $0.00, and a row the CLI itself flags
// `usageIsIncomplete` reports nothing because its tokens, and so its cost, are partial.
const GROK_TICKS_PER_USD = 1e10;
function grokReportedCostUsd(m) {
  if (!m || m.usageIsIncomplete === true) return null;
  const t = m.costUsdTicks;
  if (typeof t !== 'number' || !Number.isFinite(t) || t <= 0) return null;
  return t / GROK_TICKS_PER_USD;
}

function collectGrok(opts) {
  const o = opts || {};
  const root = grokRoot();
  if (!exists(root)) return { records: [], filesScanned: 0, note: 'no history directory found' };
  let { dirs, skipped } = listSessionDirs(root, 'usage.json', o, true);

  const children = grokChildren(dirs);
  const scopeId = grokScopeId(dirs, children, o);
  if (scopeId === false) return { records: [], filesScanned: 0, note: '' };
  if (scopeId) {
    dirs = dirs.filter((d) => d.id === scopeId || children.get(d.id) === scopeId);
    skipped = 0;
  }

  const records = [];
  for (const d of dirs) {
    const u = readJson(d.file);
    if (!u || !Array.isArray(u.turns)) continue;
    const prompts = grokUserPrompts(d.dir);
    const ident = fileIdentity(d.file);
    const sub = children.has(d.id);
    for (const t of u.turns) {
      const text = grokPromptFor(prompts, t.turnNumber);
      for (const [model, m] of Object.entries(t.modelUsage || {})) {
        if (!model || !m || typeof m !== 'object') continue;
        const input = m.inputTokens || 0;
        const cacheRead = m.cachedReadTokens || 0;
        const cacheCreate = m.cacheCreationTokens || 0;
        records.push({
          harness: 'grok', ts: parseTs(t.endedAt), model,
          inTokens: input, outTokens: m.outputTokens || 0,
          inFresh: Math.max(0, input - cacheRead - cacheCreate),
          cacheRead, cacheCreate, cacheCreate5m: 0, cacheCreate1h: 0,
          text, source: sub ? 'subagent' : 'user', estimated: false,
          sessionId: u.sessionId || d.id, sub,
          reportedCostUsd: grokReportedCostUsd(m),
          sfile: ident.sfile, sbase: ident.sbase,
        });
      }
    }
  }
  return {
    records, filesScanned: dirs.length,
    note: joinNotes(records.length ? '' : 'no parseable model calls found', capNote(skipped)),
  };
}

// ---- Copilot CLI (~/.copilot/session-state/<session id>/events.jsonl) ------
// Measured 2026-12-15 (structure only): one JSON event per line,
//   { type, id, parentId, timestamp, data }.
// Every billed model call is a `session.usage_record` whose data.usage carries
//   { model, inputTokens, outputTokens, cacheReadTokens, cacheWriteTokens,
//     reasoningTokens, initiator, accounting:{ usageId }, providerCallId }.
// That is the record to count — NOT `assistant.message` (streamed in chunks: 94 of them
// against 56 calls in one session) and NOT session.usage_checkpoint / accountingSnapshot
// (running totals). The person's prompt is `user.message` data.content; its
// `transformedContent` is the harness-expanded prompt and is deliberately not used.
// The generic engine read top-level `usage` only, so it found nothing here.
function copilotRoot() {
  return expand(process.env.COPILOT_HOME ? path.join(process.env.COPILOT_HOME, 'session-state') : '~/.copilot/session-state');
}

// Copilot keeps no per-project index, so --current is the newest session overall.
function copilotScopeId(dirs, o) {
  const id = explicitScopeId(o);
  if (id || !o.current) return id;
  return dirs[0] ? dirs[0].id : false;
}

function collectCopilot(opts) {
  const o = opts || {};
  const root = copilotRoot();
  if (!exists(root)) return { records: [], filesScanned: 0, note: 'no history directory found' };
  let { dirs, skipped } = listSessionDirs(root, 'events.jsonl', o, false);
  const scopeId = copilotScopeId(dirs, o);
  if (scopeId === false) return { records: [], filesScanned: 0, note: '' };
  if (scopeId) { dirs = dirs.filter((d) => d.id === scopeId); skipped = 0; }

  const records = [];
  const seen = new Set();
  for (const d of dirs) {
    let lastUser = '';
    const ident = fileIdentity(d.file);
    readJsonl(d.file, (ev) => {
      const data = ev && ev.data;
      if (!data || typeof data !== 'object') return;
      if (ev.type === 'user.message') {
        if (typeof data.content === 'string' && data.content) lastUser = data.content;
        return;
      }
      if (ev.type !== 'session.usage_record') return;
      const u = data.usage;
      if (!u || typeof u.model !== 'string' || !u.model) return;
      const key = (u.accounting && u.accounting.usageId) || u.providerCallId || null;
      if (key) { if (seen.has(key)) return; seen.add(key); }
      const input = u.inputTokens || 0;
      const cacheRead = u.cacheReadTokens || 0;
      const cacheCreate = u.cacheWriteTokens || 0;
      records.push({
        harness: 'copilot', ts: parseTs(ev.timestamp), model: u.model,
        inTokens: input, outTokens: u.outputTokens || 0,
        // Cache reads/writes are treated as INCLUDED in inputTokens (the OpenAI usage
        // convention Copilot's field names follow). See the coverage doc for the
        // measurement status of that assumption.
        inFresh: Math.max(0, input - cacheRead - cacheCreate),
        cacheRead, cacheCreate, cacheCreate5m: 0, cacheCreate1h: 0,
        text: lastUser, source: 'user', estimated: false,
        requestId: u.providerCallId || null, sessionId: d.id, sub: false,
        sfile: ident.sfile, sbase: ident.sbase,
      });
    });
  }
  return {
    records, filesScanned: dirs.length,
    note: joinNotes(records.length ? '' : 'no parseable model calls found', capNote(skipped)),
  };
}

// ---- Generic engine (experimental) -----------------------------------------
const SUBAGENT_HINT = /(sub-?agent|sidechain|delegated|task-tool|"agent")/i;

function pushFromMessages(records, harness, messages, sessionModel, fileTs) {
  let lastUser = '';
  for (const m of messages) {
    if (!m || typeof m !== 'object') continue;
    const role = m.role || m.type || '';
    const model = m.model || m.response_model || sessionModel;
    const text = pullUserText(m.content != null ? m.content : (m.text != null ? m.text : m.parts));
    const u = m.usage || (m.message && m.message.usage) || {};
    const hasUsage = u && (u.input_tokens != null || u.output_tokens != null ||
      u.prompt_tokens != null || u.completion_tokens != null);
    if (/user|human|prompt/i.test(role)) { if (text) lastUser = text; continue; }
    if (/assistant|model|response|agent/i.test(role) || hasUsage) {
      if (!model) continue;
      const inTok = hasUsage ? (u.input_tokens || u.prompt_tokens || 0) : estTokens(lastUser || text);
      // Output must be estimated when unreported, never zeroed — it bills at several
      // times the input rate, so a zero silently erases most of the call's cost.
      const outTok = hasUsage ? (u.output_tokens || u.completion_tokens || 0) : estTokens(text || '');
      // OpenAI-shaped usage reports cache hits under prompt_tokens_details.cached_tokens
      // and reasoning under completion_tokens_details.reasoning_tokens. Both are already
      // INCLUDED in the prompt/completion totals: cached tokens must be subtracted out
      // of fresh input so they bill at the (much cheaper) cache-read rate, while
      // reasoning tokens need no adjustment — they already bill as output.
      const cacheRead = hasUsage
        ? ((u.prompt_tokens_details && u.prompt_tokens_details.cached_tokens) ||
           u.cache_read_input_tokens || 0)
        : 0;
      records.push({
        harness, ts: parseTs(m.timestamp || m.ts) || fileTs, model,
        inTokens: inTok, outTokens: outTok,
        inFresh: Math.max(0, inTok - cacheRead), cacheRead, outTok,
        text: lastUser || text,
        source: SUBAGENT_HINT.test(role) ? 'subagent' : 'user', estimated: !hasUsage,
      });
    }
  }
}

function collectGeneric(harness, dir, opts) {
  const root = expand(dir);
  if (!exists(root) && !(opts && opts.transcript)) return { records: [], filesScanned: 0, note: 'no history directory found' };
  const records = [];
  const jsonl = scopedFiles(root, opts, ['.jsonl'], { maxFiles: CAP.maxFiles, sinceDays: opts.sinceDays });
  for (const f of jsonl) {
    let sessionModel = null;
    const turns = [];
    readJsonl(f.file, (o) => {
      if (o && o.model && typeof o.model === 'string') sessionModel = o.model;
      const inner = o.message && typeof o.message === 'object' ? o.message : o;
      turns.push(inner);
    });
    pushFromMessages(records, harness, turns, sessionModel, 0);
  }
  // An explicit --transcript path is already consumed by the .jsonl pass above;
  // don't re-read it as a .json array too.
  const jsonAll = (opts && opts.transcript) ? [] : findFiles(root, ['.json'], { maxFiles: CAP.maxFiles, sinceDays: opts.sinceDays });
  const json = (opts && opts.transcript) ? [] : filterFilesBySession(jsonAll, opts || {});
  const jsonSkipped = json === jsonAll ? Math.max(0, (jsonAll.total || jsonAll.length) - jsonAll.length) : 0;
  for (const f of json) {
    const o = readJson(f.file);
    if (!o || typeof o !== 'object') continue;
    const arr = o.messages || o.conversation || o.turns || o.history || o.items;
    if (!Array.isArray(arr)) continue;
    pushFromMessages(records, harness, arr, o.model || o.default_model || null, f.mtime);
  }
  return { records, filesScanned: jsonl.length + json.length, note: joinNotes(records.length ? '' : 'no parseable model calls found', capNote((jsonl.skipped || 0) + jsonSkipped, 'file')) };
}

// ---- registry --------------------------------------------------------------
// status: 'supported' (verified parser, real token counts)
//         | 'experimental' (best-effort / estimated tokens)
//         | 'sqlite' (stored in a DB we don't read yet).
const HARNESSES = [
  { key: 'claude-code', label: 'Claude Code', status: 'supported', collect: collectClaudeCode, bin: 'claude' },
  { key: 'codex', label: 'Codex', status: 'experimental', collect: collectCodex, bin: 'codex' },
  { key: 'gemini', label: 'Gemini CLI', status: 'experimental', dir: '~/.gemini/tmp', bin: 'gemini' },
  { key: 'grok', label: 'Grok', status: 'experimental', collect: collectGrok, dir: '~/.grok', bin: 'grok' },
  { key: 'opencode', label: 'OpenCode', status: 'experimental', dir: '~/.local/share/opencode', bin: 'opencode' },
  { key: 'copilot', label: 'Copilot', status: 'experimental', collect: collectCopilot, dir: '~/.copilot', bin: 'copilot' },
  // Sessions only. The generic collector opens every .json under its dir, and ~/.pi
  // also holds agent/auth.json (credentials) and agent/worktrees. Pi writes its chat
  // sessions to ~/.pi/agent/sessions (CodeBurn docs/providers/pi.md).
  { key: 'pi', label: 'PI.dev', status: 'experimental', dir: '~/.pi/agent/sessions', home: '~/.pi', bin: 'pi' },
  // No custom note: render.js prints the clean 'DB-backed (not yet readable)' fallback
  // for sqlite harnesses (matches the README sample and avoids a "Cursor … Cursor …"
  // double-word in the output).
  { key: 'cursor', label: 'Cursor', status: 'sqlite', bin: 'cursor' },
];

function collectHarness(def, opts) {
  if (def.status === 'sqlite') return { records: [], filesScanned: 0, note: def.note };
  if (def.collect) return def.collect(opts);
  if (def.dir) return collectGeneric(def.key, def.dir, opts);
  return { records: [], filesScanned: 0, note: 'no adapter' };
}

module.exports = { HARNESSES, collectHarness, isInstalled, pullUserText, parseTs, estTokens, sessionStem, sessionIdFor };

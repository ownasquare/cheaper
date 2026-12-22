/* brand_core.js: the one shared brand runtime (dependency-free, UMD, ES5 syntax).
 *
 * Loaded by the gateway pages (inlined by app.py, like chart_primitives.js), by the CLI
 * (src/brand.js), by the desktop (through its bundled CLI) and by cheaper-web (vendored copy
 * pinned by sha256). It holds NO roster: every name, hue, monogram, mark and word comes from
 * the registry JSON passed to init(). Resolution is exact and ASCII-only (no regular
 * expressions inside the matching, so the Python twin brand.py cannot disagree); the pinned
 * fixture cli/test/fixtures/brand/resolve.json runs through both.
 *
 * Nothing here ever guesses: an unrecognised client or model yields a neutral tile and the
 * sanitised raw text, never an invented brand.
 */
(function (root, factory) {
  if (typeof module === 'object' && module && module.exports) module.exports = factory();
  else root.CheaperBrand = factory();
})(typeof self !== 'undefined' ? self : this, function () {
  'use strict';

  var R = null; // the wire registry
  var IDX = null;

  // ---- normalisation: ASCII lowercase, controls out, whitespace collapsed, 64 max ----------
  function norm(s) {
    if (typeof s !== 'string') return '';
    var out = '';
    var lastSpace = true; // leading whitespace is dropped
    for (var i = 0; i < s.length; i++) {
      var c = s.charCodeAt(i);
      if (c === 9 || c === 10 || c === 11 || c === 12 || c === 13 || c === 32) {
        if (!lastSpace) { out += ' '; lastSpace = true; }
        continue;
      }
      if (c < 32 || c === 127) continue; // other controls are stripped
      if (c >= 65 && c <= 90) c += 32; // ASCII A-Z only
      out += String.fromCharCode(c);
      lastSpace = false;
    }
    if (out.length > 64) out = out.slice(0, 64);
    while (out.length && out.charCodeAt(out.length - 1) === 32) out = out.slice(0, -1);
    return out;
  }

  function isTokenChar(c) { // [a-z0-9._-]
    return (c >= 97 && c <= 122) || (c >= 48 && c <= 57) || c === 46 || c === 95 || c === 45;
  }
  function isFamilyChar(c) { // [a-z0-9-]
    return (c >= 97 && c <= 122) || (c >= 48 && c <= 57) || c === 45;
  }

  // ---- registry ------------------------------------------------------------------------
  // Every index is a null-prototype object: a client-sent name such as "constructor" or
  // "__proto__" must find nothing, never a built-in (the desktop found harness('constructor')
  // answering with Object's constructor).
  function bare() { return Object.create(null); }
  function indexSpace(list) {
    var by = bare();
    for (var i = 0; i < list.length; i++) {
      var e = list[i];
      var names = [e.key, e.label, e.labelLong].concat(e.aliases || []);
      for (var j = 0; j < names.length; j++) {
        var n = norm(names[j]);
        if (n && !(n in by)) by[n] = e;
      }
    }
    return by;
  }
  function keyIndex(list) {
    var by = bare();
    for (var i = 0; i < list.length; i++) by[list[i].key] = list[i];
    return by;
  }

  // The registry must be one this runtime knows: schema 1 and every part the helpers read.
  // Anything else is rejected so callers fall back to the built-in family table instead of
  // rendering with a half-understood file.
  function acceptable(reg) {
    return !!reg && typeof reg === 'object' && reg.schema === 1 && Array.isArray(reg.harnesses) && Array.isArray(reg.providers) &&
      !!reg.copy && typeof reg.copy === 'object' && Array.isArray(reg.efforts);
  }

  function init(reg) {
    try {
      if (!acceptable(reg)) { R = null; IDX = null; return false; }
      var keyAliases = bare();
      var tokens = bare();
      for (var i = 0; i < reg.harnesses.length; i++) {
        var h = reg.harnesses[i];
        var ka = [h.key].concat(h.aliases || []);
        for (var j = 0; j < ka.length; j++) { var n = norm(ka[j]); if (n && !(n in keyAliases)) keyAliases[n] = h; }
        var ua = (h.match && h.match.ua) || [];
        for (var k = 0; k < ua.length; k++) if (ua[k] && ua[k].verified === true && ua[k].token) tokens[ua[k].token] = h;
      }
      R = reg;
      IDX = {
        harness: indexSpace(reg.harnesses), provider: indexSpace(reg.providers),
        harnessKey: keyIndex(reg.harnesses), providerKey: keyIndex(reg.providers),
        keyAliases: keyAliases, tokens: tokens,
      };
      return true;
    } catch (e) { R = null; IDX = null; return false; }
  }
  function ready() { return !!R; }
  function registry() { return R; }

  // ---- resolution ------------------------------------------------------------------------
  function clipRaw(raw, n) {
    var t = typeof raw === 'string' ? raw : '';
    var out = '';
    for (var i = 0; i < t.length && out.length < n; i++) {
      var c = t.charCodeAt(i);
      if (c < 32 || c === 127) { if (c === 9 || c === 10 || c === 13) out += ' '; continue; }
      out += t.charAt(i);
    }
    return out.replace(/^\s+|\s+$/g, '');
  }
  function unknownEntity(kind, raw) {
    var label = clipRaw(raw, 40);
    var letter = '?';
    for (var i = 0; i < label.length; i++) { var c = label.charCodeAt(i); if ((c >= 48 && c <= 57) || (c >= 65 && c <= 90) || (c >= 97 && c <= 122)) { letter = label.charAt(i).toUpperCase(); break; } }
    return { kind: kind, key: null, label: label || (R ? R.copy.unknown : 'unknown'), mono: letter, hue: 0, mark: null, known: false };
  }
  function entity(kind, e) {
    return { kind: kind, key: e.key, label: e.label, labelLong: e.labelLong || null, mono: e.mono, hue: e.hue, mark: e.mark || null, known: true };
  }
  function harness(raw) {
    if (!R) return unknownEntity('harness', raw);
    var n = norm(raw);
    if (!n) return unknownEntity('harness', '');
    var e = IDX.harness[n];
    return e ? entity('harness', e) : unknownEntity('harness', raw);
  }
  function provider(raw) {
    if (!R) return unknownEntity('provider', raw);
    var n = norm(raw);
    if (!n) return unknownEntity('provider', '');
    var e = IDX.provider[n];
    return e ? entity('provider', e) : unknownEntity('provider', raw);
  }
  function harnessByKey(key) { return R && IDX.harnessKey[key] ? entity('harness', IDX.harnessKey[key]) : null; }
  function providerByKey(key) { return R && IDX.providerKey[key] ? entity('provider', IDX.providerKey[key]) : null; }

  function stripFamilySuffix(s) {
    // strip ONE trailing " (<[a-z0-9-]+>)", the OpenAI-compatible route's family suffix
    if (s.length < 5 || s.charAt(s.length - 1) !== ')') return s;
    var open = s.lastIndexOf(' (');
    if (open < 0) return s;
    var inner = s.slice(open + 2, -1);
    if (!inner.length) return s;
    for (var i = 0; i < inner.length; i++) if (!isFamilyChar(inner.charCodeAt(i))) return s;
    return s.slice(0, open);
  }
  function classifySource(source) {
    var out = { key: null, basis: null, sub: false };
    if (!R) return out;
    var s = norm(source);
    if (!s) return out;
    out.sub = s.indexOf('subagent') >= 0 || s.indexOf('sub-agent') >= 0 || s.indexOf('sidechain') >= 0;
    var t = stripFamilySuffix(s);
    var h = IDX.keyAliases[t];
    if (h) { out.key = h.key; out.basis = 'reported'; return out; }
    var end = 0;
    while (end < t.length && isTokenChar(t.charCodeAt(end))) end++;
    var tok = t.slice(0, end);
    if (tok && Object.prototype.hasOwnProperty.call(IDX.tokens, tok)) { out.key = IDX.tokens[tok].key; out.basis = 'reported'; }
    return out;
  }
  // The harness of one stored row: the transcript's own field when it has one, else the
  // request source. "" and the literal "unknown" are treated as empty.
  function harnessOfRow(row) {
    var th = norm(row && row.harness);
    if (th && th !== 'unknown') {
      var e = harness(row.harness);
      return { entity: e, basis: 'transcript', sub: !!(row && row.sub) };
    }
    var c = classifySource(row && row.source);
    if (c.key) return { entity: harnessByKey(c.key), basis: c.basis, sub: c.sub };
    return { entity: unknownEntity('harness', row && row.source), basis: null, sub: c.sub };
  }

  // ---- levels (reasoning) ------------------------------------------------------------------
  // The gateway stores four buckets today (metrics.normalize_effort folds xhigh and max into
  // high). The fold below describes THAT data only: it is off once capabilities.effortRaw is
  // true, i.e. once the gateway records the level the tool actually sent.
  function effortRaw() { return !!(R && R.capabilities && R.capabilities.effortRaw === true); }
  function level(raw) {
    var n = norm(raw);
    if (!R) return null;
    var f = !effortRaw() && R.effortFold && Object.prototype.hasOwnProperty.call(R.effortFold, n) ? R.effortFold[n] : null;
    if (f) n = f;
    for (var i = 0; i < R.efforts.length; i++) if (R.efforts[i].key === n) return R.efforts[i];
    return null;
  }

  // ---- chips (HTML strings; every interpolated value is escaped) ------------------------------
  function esc(s) {
    return String(s === null || s === undefined ? '' : s).replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;').replace(/'/g, '&#39;');
  }
  function markFor(e, surface) {
    if (!R || !e || !e.mark || !R.marks || !R.marks[e.mark]) return null;
    var m = R.marks[e.mark];
    var allowed = m.s || (R.marksPolicy && R.marksPolicy.surfaces) || [];
    if (surface && allowed.indexOf(surface) < 0) return null;
    return e.mark;
  }
  // kind: 'harness' | 'provider'. `e` is an entity from harness()/provider()/…ByKey().
  function chip(e, opts) {
    opts = opts || {};
    var cls = 'bm' + (e.kind === 'provider' ? ' p' : '') + (e.known ? '' : ' unk');
    var hue = e.known ? Math.round(e.hue) : 0;
    var style = e.known ? ' style="--bm-h:' + hue + '"' : '';
    var data = ' data-bm="' + esc(e.known ? e.kind + ':' + e.key : 'unknown') + '"';
    var mk = markFor(e, opts.surface || 'dashboard');
    if (mk) return '<span class="' + cls + '"' + style + data + ' aria-hidden="true"><svg viewBox="' + esc(R.marks[mk].vb) + '" focusable="false"><use href="#bm-' + esc(mk) + '"/></svg></span>';
    return '<span class="' + cls + '"' + style + data + ' data-m="' + esc(e.mono) + '" aria-hidden="true"></span>';
  }
  function chipWithLabel(e, opts) {
    return chip(e, opts) + '<span class="bm-l">' + esc(e.label) + '</span>';
  }

  // Tile colours: explicit pairs per theme, never derived one from the other. [saturation %, lightness %]
  var TILE = {
    dark: { bg: [38, 20], fg: [85, 82], bd: [40, 42] },
    light: { bg: [60, 92], fg: [70, 26], bd: [45, 55] },
  };
  function hsl(h, s, l, a) { return 'hsl(' + h + ' ' + s + '% ' + l + '%' + (a ? ' / ' + a : '') + ')'; }
  function tileColors(hue, theme) {
    var t = TILE[theme === 'light' ? 'light' : 'dark'];
    return { bg: hsl(hue, t.bg[0], t.bg[1]), fg: hsl(hue, t.fg[0], t.fg[1]), bd: hsl(hue, t.bd[0], t.bd[1]), hsl: { bg: [hue, t.bg[0], t.bg[1]], fg: [hue, t.fg[0], t.fg[1]] } };
  }
  function tileRule(theme, sel) {
    var t = TILE[theme];
    var bdA = theme === 'dark' ? '.8' : '.55';
    return sel + '{background:hsl(var(--bm-h) ' + t.bg[0] + '% ' + t.bg[1] + '%);color:hsl(var(--bm-h) ' + t.fg[0] + '% ' + t.fg[1] + '%);border-color:hsl(var(--bm-h) ' + t.bd[0] + '% ' + t.bd[1] + '% / ' + bdA + ')}';
  }
  // The chip stylesheet for a host page. profile: 'dashboard' (dark default, light by OS or
  // data-theme), 'report' (light default, dark by OS or data-theme; print is monochrome),
  // 'web' (light default, dark by html[data-theme=dark]).
  function css(profile) {
    var base = '.bm{--bm-h:200;--bm-s:22px;display:inline-flex;align-items:center;justify-content:center;flex:none;width:var(--bm-s);height:var(--bm-s);box-sizing:border-box;border-radius:6px;overflow:hidden;vertical-align:-6px;margin-right:6px;user-select:none;font:700 calc(var(--bm-s)*.42)/1 ui-sans-serif,-apple-system,"Segoe UI",Roboto,sans-serif;letter-spacing:.02em;border:1px solid transparent}' +
      '.bm.p{border-radius:50%}.bm.unk{border-radius:50%;background:transparent;color:inherit;border:1px dashed currentColor;opacity:.75}' +
      '.bm::before{content:attr(data-m)}.bm svg{width:72%;height:72%;display:block;fill:currentColor}' +
      '.bm-l{vertical-align:middle}';
    var out = base;
    var NOT_UNK = ':not(.unk)';
    if (profile === 'report') {
      out += tileRule('light', '.bm' + NOT_UNK);
      out += '@media (prefers-color-scheme: dark){:root:not([data-theme="light"]):not([data-force-light]) ' + tileRule('dark', '.bm' + NOT_UNK) + '}';
      out += tileRule('dark', ':root[data-theme="dark"] .bm' + NOT_UNK);
      out += tileRule('light', ':root[data-theme="light"] .bm' + NOT_UNK);
      out += '@media print{.bm{background:none!important;color:#000!important;border-color:#000!important}}';
    } else if (profile === 'web') {
      out += tileRule('light', '.bm' + NOT_UNK);
      out += tileRule('dark', 'html[data-theme="dark"] .bm' + NOT_UNK);
    } else { // dashboard
      out += tileRule('dark', '.bm' + NOT_UNK);
      out += '@media (prefers-color-scheme: light){:root:not([data-theme="dark"]) ' + tileRule('light', '.bm' + NOT_UNK) + '}';
      out += tileRule('light', ':root[data-theme="light"] .bm' + NOT_UNK);
      out += tileRule('dark', ':root[data-theme="dark"] .bm' + NOT_UNK);
    }
    // The selector repeats :root and .bm so it out-ranks every theme layer above (the deepest
    // is :root[data-theme] .bm:not(.unk) and its media-query twins); a plain .bm would lose.
    out += '@media (forced-colors: active){:root:root:root:root .bm.bm{background:Canvas;color:CanvasText;border:1px solid CanvasText;forced-color-adjust:none;opacity:1}:root:root:root:root .bm.bm.unk{border-style:dashed}}';
    return out;
  }
  var PATH_OK = /^[MmLlHhVvCcSsQqTtAaZz0-9eE.,+\- \t\n]*$/;
  // The hidden sprite, built with DOM calls only (never innerHTML). A mark that fails
  // re-validation is dropped, so that entity falls back to its monogram.
  function sprite(doc, surface) {
    var NS = 'http://www.w3.org/2000/svg';
    var svg = doc.createElementNS(NS, 'svg');
    svg.setAttribute('width', '0'); svg.setAttribute('height', '0');
    svg.setAttribute('aria-hidden', 'true'); svg.setAttribute('focusable', 'false');
    svg.setAttribute('style', 'position:absolute');
    var n = 0;
    var marks = (R && R.marks) || {};
    for (var id in marks) {
      if (!Object.prototype.hasOwnProperty.call(marks, id)) continue;
      var m = marks[id];
      if (!/^[a-z0-9-]{1,32}$/.test(id) || !m || !Array.isArray(m.d) || typeof m.vb !== 'string' || !/^-?[0-9.]+ -?[0-9.]+ [0-9.]+ [0-9.]+$/.test(m.vb)) { delete marks[id]; continue; }
      var allowed = m.s || (R.marksPolicy && R.marksPolicy.surfaces) || [];
      if (surface && allowed.indexOf(surface) < 0) continue;
      var ok = true;
      for (var i = 0; i < m.d.length; i++) if (typeof m.d[i] !== 'string' || !PATH_OK.test(m.d[i])) ok = false;
      if (!ok) { delete marks[id]; continue; }
      var sym = doc.createElementNS(NS, 'symbol');
      sym.setAttribute('id', 'bm-' + id);
      sym.setAttribute('viewBox', m.vb);
      for (var j = 0; j < m.d.length; j++) {
        var p = doc.createElementNS(NS, 'path');
        p.setAttribute('d', m.d[j]);
        if (m.eo) p.setAttribute('fill-rule', 'evenodd');
        sym.appendChild(p);
      }
      svg.appendChild(sym);
      n++;
    }
    return n ? svg : null;
  }

  // ---- the display contract: the same facts in the same words on every surface -------------
  function copy() { return R ? R.copy : {}; }
  function clip(s, n) { s = String(s); return s.length > n ? s.slice(0, n - 1) + '\u2026' : s; }
  function money(v) { return (v < 0 ? '-' : '') + '$' + Math.abs(v).toFixed(2); }
  function fmtTok(n) { return n >= 1e6 ? (n / 1e6).toFixed(1) + 'M' : n >= 1e3 ? (n / 1e3).toFixed(1) + 'K' : String(n); }
  var LEVEL_ORDER = ['none', 'minimal', 'low', 'medium', 'high', 'xhigh', 'max'];
  // What a level is CALLED on screen. While the data is bucketed, "high" is not a level the
  // tool chose, it is "high or above"; saying plain "high" would be wrong for a max request.
  function levelName(k, compact) {
    var S = copy();
    if (k === 'high' && !effortRaw()) return compact ? S.highBucketShort : S.highBucket;
    return k;
  }
  function finite(v) { return typeof v === 'number' && isFinite(v); }
  function rowOf(r) { return r && typeof r === 'object' ? r : {}; }
  var REASON = { model_not_in_catalog: 'reasonModelNotInCatalog', cache_state_indeterminate: 'reasonCacheStateIndeterminate', non_2xx: 'reasonNon2xx', estimated_usage: 'reasonEstimatedUsage', undatable: 'reasonUndatable' };

  // r is a normalised attribution row: { harness_id, sub, source, served_basis, status,
  // requested, served, base, requested_effort, delta_usd, basis, unpriced_reason,
  // layer_tokens_avoided, layer_basis }. Surfaces build it from their own row shape.
  function harnessCell(r) {
    if (!R) return '';
    var S = copy();
    r = rowOf(r);
    var h = typeof r.harness_id === 'string' && r.harness_id ? harnessByKey(r.harness_id) : null;
    if (h) return h.label + (r.sub ? ' (' + S.subagent + ')' : '');
    if (r.source) return clip(r.source, 24) + ' (' + S.unidentifiedTag + ')';
    return S.unknown;
  }
  function servedVerb(r) { var S = copy(); return r.served_basis === 'transcript-reported' || r.served_basis === 'confirmed' ? S.ranOn : S.routedTo; }
  function modelCell(r, sentence) {
    if (!R) return '';
    var S = copy();
    r = rowOf(r);
    if (r.served_basis === 'not-served') return '\u2014 ' + S.notServed.replace('{status}', String(r.status)) + (r.requested ? ' \u00b7 ' + S.requestedWord + ' ' + r.requested : '');
    var used = r.served, req = r.requested;
    if (!used) return S.notRecorded;
    if (sentence) {
      if (req && req !== used) return servedVerb(r) + ' ' + used + ' (' + S.requestedWord + ' ' + req + ')';
      if (req) return servedVerb(r) + ' ' + used + ' (' + S.asRequested + ')';
      return servedVerb(r) + ' ' + used + ' (' + S.requestedWord + ' model ' + S.notRecorded + (r.base ? '; ' + S.baseline + ' ' + r.base + ', ' + S.ceiling : '') + ')';
    }
    return req && req !== used ? req + ' \u2192 ' + used : used;
  }
  function compactReasoning(r) {
    if (!R) return '';
    var S = copy();
    var e = rowOf(r).requested_effort;
    if (e === null || e === undefined) return S.notRecordedShort;
    return e === 'none' ? S.noneShort : levelName(String(e), true);
  }
  function reasoningCell(r, sentence) {
    if (!R) return '';
    var S = copy();
    r = rowOf(r);
    if (r.effort_req_src !== undefined) { // PHASE 2 grammar: needs the Router-owner patch; unreachable while capabilities.effortServed is false
      if (!r.effort_req_src) return S.notRecorded;
      var req = r.effort_req_raw || S.modelDefault;
      if (r.effort_srv_raw !== r.effort_req_raw) return (r.effort_srv_raw || S.modelDefault) + ' (' + S.changedByCheaper + '; ' + S.requestedWord + ' ' + req + ')';
      return sentence && r.effort_req_raw ? req + ' (' + S.asRequested + ')' : req;
    }
    var e = r.requested_effort;
    if (e === null || e === undefined) return S.notRecorded;
    if (e === 'none') return S.noneOrNotCaptured;
    var nm = levelName(String(e), false);
    return sentence ? nm + ' (' + S.requestedWord + ')' : nm;
  }
  function savedCell(r) {
    if (!R) return '';
    var S = copy();
    r = rowOf(r);
    var t;
    if (!finite(r.delta_usd)) t = '\u2014 (' + (Object.prototype.hasOwnProperty.call(REASON, r.unpriced_reason) && S[REASON[r.unpriced_reason]] || (typeof r.unpriced_reason === 'string' && r.unpriced_reason) || S.notRecorded) + ')';
    else t = money(r.delta_usd) + ' ' + (r.basis === 'measured' ? S.measured : S.estimated);
    if (finite(r.layer_tokens_avoided)) t += ' \u00b7 ' + fmtTok(r.layer_tokens_avoided) + ' tokens avoided by layers (' + String(r.layer_basis) + ')';
    return t;
  }
  function describe(r) {
    if (!R) return EMPTY_DESCRIBE();
    var S = copy();
    r = rowOf(r);
    var h = harnessCell(r), m = modelCell(r, false), rs = reasoningCell(r, false), sv = savedCell(r);
    var sentence = S.harness + ': ' + h + ' \u00b7 ' + modelCell(r, true) + ' \u00b7 ' + S.reasoning + ': ' + reasoningCell(r, true) + ' \u00b7 ' + S.saved + ': ' + sv;
    return { harness: h, model: m, reasoning: rs, reasoningCompact: compactReasoning(r), saved: sv, sentence: sentence };
  }
  // m = { levels: { high: 31, medium: 7 }, notCaptured: 0, notRecorded: 2 }
  function mixCell(m) {
    if (!R) return '';
    var S = copy();
    var lv = [];
    var levels = (m && m.levels) || {};
    for (var k in levels) if (Object.prototype.hasOwnProperty.call(levels, k) && levels[k] > 0) lv.push([k, levels[k]]);
    lv.sort(function (a, b) { return b[1] - a[1] || LEVEL_ORDER.indexOf(a[0]) - LEVEL_ORDER.indexOf(b[0]); });
    var rec = 0; for (var i = 0; i < lv.length; i++) rec += lv[i][1];
    var tail = [];
    if (m && m.notCaptured) tail.push(m.notCaptured + ' ' + (m.notCaptured === 1 ? 'call' : 'calls') + ' ' + S.noneOrNotCaptured);
    if (m && m.notRecorded) tail.push(m.notRecorded + ' ' + S.notRecorded);
    var head;
    if (!rec) head = m && m.notCaptured ? S.noneOrNotCaptured : S.notRecorded;
    else if (lv.length === 1) head = levelName(lv[0][0], false);
    else if (lv[0][1] / rec >= 0.6) head = 'mostly ' + levelName(lv[0][0], false) + ' (' + lv[0][1] + ' of ' + rec + ' calls)';
    else { var top = []; for (var j = 0; j < lv.length && j < 3; j++) top.push(levelName(lv[j][0], false) + ' ' + lv[j][1]); head = 'mixed (' + top.join(', ') + (lv.length > 3 ? ', +' + (lv.length - 3) + ' more' : '') + ')'; }
    return rec && tail.length ? head + ', ' + tail.join(', ') : head;
  }
  // The end-of-chat clause: ONE short ASCII sentence, no "$", no newline, appended to the
  // chat line before its logs suffix. Returns '' unless the label is plain ASCII.
  function contextSentence(label, mix) {
    if (!R) return '';
    var S = copy();
    var lab = String(label || '');
    if (!lab || /[^\x20-\x7e]/.test(lab) || /\$/.test(lab)) return '';
    var hasLevel = !!(mix && mix.levels && Object.keys(mix.levels).some(function (k) { return mix.levels[k] > 0; }));
    var out = ' ' + S.harness + ': ' + lab + '.' + (hasLevel ? ' ' + S.reasoning + ': ' + mixCell(mix) + '.' : '');
    return /[^\x20-\x7e]/.test(out) || /\$/.test(out) ? '' : out;
  }

  // ---- fail open ---------------------------------------------------------------------------
  // A brand helper runs inside the page's table renderers, so a throw would blank a whole
  // table (a row with brand:null, a numeric model, a missing key from an older gateway). Every
  // public function below therefore answers a safe value for ANY input: the unknown tile, an
  // empty string, or null. The raw text stays visible next to it, never an invented brand.
  var SAFE_UNKNOWN = function (kind) { return function () { return { kind: kind, key: null, label: 'unknown', mono: '?', hue: 0, mark: null, known: false }; }; };
  function safe(fn, fallback) {
    return function () {
      try { return fn.apply(this, arguments); } catch (e) { return typeof fallback === 'function' ? fallback.apply(this, arguments) : fallback; }
    };
  }
  var EMPTY_DESCRIBE = function () { return { harness: '', model: '', reasoning: '', reasoningCompact: '', saved: '', sentence: '' }; };
  var SAFE_CHIP = function () { return '<span class="bm unk" data-bm="unknown" aria-hidden="true"></span>'; };

  return {
    norm: safe(norm, ''), init: init, ready: ready, registry: registry, copy: safe(copy, function () { return {}; }),
    harness: safe(harness, SAFE_UNKNOWN('harness')), provider: safe(provider, SAFE_UNKNOWN('provider')),
    harnessByKey: safe(harnessByKey, null), providerByKey: safe(providerByKey, null),
    unknown: safe(unknownEntity, function (kind) { return SAFE_UNKNOWN(kind === 'provider' ? 'provider' : 'harness')(); }),
    classifySource: safe(classifySource, function () { return { key: null, basis: null, sub: false }; }),
    harnessOfRow: safe(harnessOfRow, function () { return { entity: SAFE_UNKNOWN('harness')(), basis: null, sub: false }; }),
    level: safe(level, null),
    chip: safe(chip, SAFE_CHIP), chipWithLabel: safe(chipWithLabel, SAFE_CHIP),
    css: safe(css, ''), sprite: safe(sprite, null),
    tileColors: safe(tileColors, function () { return { bg: 'transparent', fg: 'inherit', bd: 'currentColor', hsl: { bg: [0, 0, 0], fg: [0, 0, 0] } }; }),
    esc: safe(esc, ''),
    describe: safe(describe, EMPTY_DESCRIBE), harnessCell: safe(harnessCell, ''), modelCell: safe(modelCell, ''),
    reasoningCell: safe(reasoningCell, ''), savedCell: safe(savedCell, ''),
    compactReasoning: safe(compactReasoning, ''), mixCell: safe(mixCell, ''), contextSentence: safe(contextSentence, ''),
    TILE: TILE,
  };
});

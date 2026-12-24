'use strict';
// Validation of the SOURCE registry (src/brand/registry.json). Pure: returns a list of
// violations (empty means valid). Used by scripts/sync-brand.js (which refuses to write on a
// violation) and by test/brand_registry.test.js (which also proves each rule can fail).

const KEY_RE = /^[a-z0-9][a-z0-9-]{0,31}$/;
const MONO_RE = /^[A-Z0-9]{2}$/;
const TOKEN_RE = /^[a-z0-9._-]+$/;
const COVERAGE = ['transcripts', 'sqlite', 'detection', 'display-only'];
const PEEK_KEYS = ['claude-code', 'codex', 'gemini', 'grok', 'opencode', 'copilot', 'pi', 'cursor'];
const COPY_KEYS = [
  'harness', 'provider', 'requested', 'served', 'saved', 'routedTo', 'ranOn', 'asRequested', 'notServed', 'notRecorded',
  'noneOrNotCaptured', 'noneShort', 'notRecordedShort', 'modelDefault', 'changedByCheaper', 'unidentifiedTag', 'unknown',
  'subagent', 'baseline', 'ceiling', 'measured', 'estimated', 'reasoning', 'requestedWord',
  'appliedNotRecorded', 'highBucket', 'highBucketShort', 'highBucketTip',
];
// An alias is a NAME the tool is called, never an annotation such as "claude-agent-sdk (web only)".
const ALIAS_RE = /^[a-z0-9][a-z0-9 ._-]*$/;
const FLOORS = { harnesses: 55, providers: 10 };

// the same normalisation brand_core.norm applies, so uniqueness is checked on what matches
function norm(s) {
  if (typeof s !== 'string') return '';
  let out = '';
  let lastSpace = true;
  for (let i = 0; i < s.length; i++) {
    let c = s.charCodeAt(i);
    if (c === 9 || c === 10 || c === 11 || c === 12 || c === 13 || c === 32) { if (!lastSpace) { out += ' '; lastSpace = true; } continue; }
    if (c < 32 || c === 127) continue;
    if (c >= 65 && c <= 90) c += 32;
    out += String.fromCharCode(c);
    lastSpace = false;
  }
  return out.slice(0, 64).replace(/ +$/, '');
}

function validate(reg, opts) {
  const v = [];
  const bad = (m) => v.push(m);
  const markIds = (opts && opts.markIds) || null; // ids with a cleared provenance record
  if (!reg || typeof reg !== 'object') return ['registry is not an object'];
  if (reg.schema !== 1) bad('schema must be 1');
  for (const k of ['brand', 'copy', 'efforts', 'effortFold', 'capabilities', 'harnesses', 'providers']) if (reg[k] === undefined) bad(`missing top-level field ${k}`);
  if (v.length) return v;
  if (!reg.brand.token || !reg.brand.wordmark || !reg.brand.colors || !reg.brand.legalNotice) bad('brand needs token, wordmark, colors and legalNotice');
  for (const k of COPY_KEYS) if (typeof reg.copy[k] !== 'string' || !reg.copy[k]) bad(`copy.${k} missing`);
  if (!Array.isArray(reg.harnesses) || reg.harnesses.length < FLOORS.harnesses) bad(`fewer than ${FLOORS.harnesses} harnesses`);
  if (!Array.isArray(reg.providers) || reg.providers.length < FLOORS.providers) bad(`fewer than ${FLOORS.providers} providers`);
  if (v.length) return v;

  const monos = new Map();
  const spaces = { harness: reg.harnesses, provider: reg.providers };
  const providerKeys = new Set(reg.providers.map((p) => p.key));
  for (const [space, list] of Object.entries(spaces)) {
    const keys = new Set();
    const names = new Map();
    for (const e of list) {
      const where = `${space} ${e && e.key}`;
      if (!e || !KEY_RE.test(e.key || '')) { bad(`${where}: bad key`); continue; }
      if (keys.has(e.key)) bad(`${where}: duplicate key`);
      keys.add(e.key);
      if (typeof e.label !== 'string' || !e.label.trim()) bad(`${where}: label missing`);
      if (!MONO_RE.test(e.mono || '')) bad(`${where}: mono must be exactly two of A-Z0-9`);
      else if (monos.has(e.mono)) bad(`${where}: mono ${e.mono} already used by ${monos.get(e.mono)}`);
      else monos.set(e.mono, `${space} ${e.key}`);
      if (!Number.isInteger(e.hue) || e.hue < 60 || e.hue > 359) bad(`${where}: hue must be an integer 60 to 359`);
      if (e.mark !== undefined && e.mark !== null) {
        if (!KEY_RE.test(e.mark)) bad(`${where}: bad mark id`);
        else if (markIds && !markIds.has(e.mark)) bad(`${where}: mark ${e.mark} has no cleared provenance record`);
      }
      for (const a of e.aliases || []) if (!ALIAS_RE.test(norm(a))) bad(`${where}: alias "${a}" is not a plain name (no brackets, slashes or notes)`);
      for (const n of [e.key, e.label, e.labelLong].concat(e.aliases || [])) {
        const nn = norm(n);
        if (!nn) continue;
        const owner = names.get(nn);
        if (owner && owner !== e.key) bad(`${where}: name "${nn}" is also used by ${owner}`);
        else names.set(nn, e.key);
      }
      if (space === 'harness') {
        if (!COVERAGE.includes(e.coverage)) bad(`${where}: coverage must be one of ${COVERAGE.join(', ')}`);
        if (e.provider !== null && e.provider !== undefined && !providerKeys.has(e.provider)) bad(`${where}: provider ${e.provider} is not a provider key`);
        const ua = (e.match && e.match.ua) || [];
        for (const u of ua) {
          if (!u || typeof u.token !== 'string' || !TOKEN_RE.test(u.token)) bad(`${where}: ua token must match ${TOKEN_RE}`);
          if (typeof u.verified !== 'boolean') bad(`${where}: ua token needs verified true or false`);
          else if (u.verified && !(typeof u.evidence === 'string' && u.evidence.trim().length >= 20)) bad(`${where}: a verified ua token needs an evidence note (where and when the string was captured)`);
        }
        if (e.defaults !== null && e.defaults !== undefined && !(e.defaults.model && e.defaults.sourceUrl && e.defaults.verifiedOn)) bad(`${where}: defaults needs model, sourceUrl and verifiedOn`);
      } else if (!e.company) bad(`${where}: company missing`);
    }
  }
  const effortKeys = new Set((reg.efforts || []).map((x) => x && x.key));
  for (const k of ['none', 'low', 'medium', 'high', 'xhigh', 'max']) if (!effortKeys.has(k)) bad(`efforts: level ${k} missing`);
  for (const [from, to] of Object.entries(reg.effortFold || {})) if (!effortKeys.has(to) || !effortKeys.has(from)) bad(`effortFold ${from} -> ${to} names a level that is not in efforts`);
  if (typeof (reg.capabilities || {}).effortRaw !== 'boolean') bad('capabilities.effortRaw must be true or false');
  const hkeys = new Set(reg.harnesses.map((h) => h.key));
  for (const k of PEEK_KEYS) if (!hkeys.has(k)) bad(`peek key ${k} missing from the registry`);
  return v;
}

module.exports = { validate, norm, KEY_RE, MONO_RE, TOKEN_RE, COVERAGE, PEEK_KEYS, COPY_KEYS, FLOORS };

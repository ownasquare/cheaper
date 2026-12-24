'use strict';

// Signature check of the signed model list (spec 006, data-model.md section 9).
// Mirrored by cli/assets/gateway/app/catalog_sig.py; both run cli/test/fixtures/catalog/sig/cases.json.
//
// The envelope is read before anything is trusted, so every fault in reading it is `bad_envelope`.

const crypto = require('crypto');

const ALG = 'RS256'; // fixed here, never taken from the file
const MAX_BYTES = 2 * 1024 * 1024;
const MAX_SIGNATURES = 4;
const SIG_BYTES = 384; // RSA-3072
const MAX_DEPTH = 20; // data-model.md section 5; Python's parser gives up far sooner than Node's
// Position is rank: a key can be ended only by a later one, never by itself or an earlier one.
const KEY_ORDER = ['cheaper-catalog-1', 'cheaper-catalog-2'];
// The public halves, as JWK `n` values. Empty until the owner makes the keys (spec 006 O1, T028), so
// every signed list is refused until then. Tests pass their own keys in; the environment never does.
const PUBLIC_KEYS = Object.freeze({});
const BASE64_RE = /^(?:[A-Za-z0-9+/]{4})*(?:[A-Za-z0-9+/]{2}==|[A-Za-z0-9+/]{3}=)?$/;

function strictBase64(text) {
  if (typeof text !== 'string' || !BASE64_RE.test(text)) throw new Error('base64');
  return Buffer.from(text, 'base64');
}

function tooDeep(text) {
  let depth = 0;
  let quoted = false;
  for (let i = 0; i < text.length; i++) {
    const c = text[i];
    if (quoted) {
      if (c === '\\') i++;
      else if (c === '"') quoted = false;
    } else if (c === '"') quoted = true;
    else if (c === '[' || c === '{') { if (++depth > MAX_DEPTH) return true; }
    else if (c === ']' || c === '}') depth--;
  }
  return false;
}

function readEnvelope(bytes) {
  const text = new TextDecoder('utf-8', { fatal: true, ignoreBOM: true }).decode(bytes);
  if (tooDeep(text)) throw new Error('depth');
  const doc = JSON.parse(text);
  if (!doc || typeof doc !== 'object' || Array.isArray(doc) || doc.envelope !== 1) throw new Error('shape');
  const list = doc.signatures;
  if (!Array.isArray(list) || list.length < 1 || list.length > MAX_SIGNATURES) throw new Error('signatures');
  const signatures = list.map((s) => {
    if (!s || typeof s !== 'object' || Array.isArray(s) || typeof s.kid !== 'string' || s.alg !== ALG) {
      throw new Error('signature entry');
    }
    return { kid: s.kid, sig: strictBase64(s.sig) };
  });
  return { payload: strictBase64(doc.payload), signatures };
}

function publicKey(n) {
  const modulus = Buffer.from(n, 'base64url');
  if (modulus.length !== SIG_BYTES || modulus[0] < 0x80) throw new Error('key size');
  return { modulus, key: crypto.createPublicKey({ key: { kty: 'RSA', n, e: 'AQAB' }, format: 'jwk' }) };
}

function signatureIsValid(payload, sig, n) {
  try {
    const { modulus, key } = publicKey(n);
    // A number that is not below the modulus is no signature, even if it verifies after reduction.
    if (sig.length !== SIG_BYTES || Buffer.compare(sig, modulus) >= 0) return false;
    return crypto.verify('sha256', payload, { key, padding: crypto.constants.RSA_PKCS1_PADDING }, sig);
  } catch {
    return false; // a malformed held key verifies nothing
  }
}

// Returns {ok:true, payload, signers} or {ok:false, code}. `revoked` lists the keys ended earlier.
function verifyEnvelope(bytes, options) {
  const keys = (options && options.keys) || PUBLIC_KEYS;
  const revoked = new Set((options && options.revoked) || []);
  if (bytes.length > MAX_BYTES) return { ok: false, code: 'too_large' };
  let envelope;
  try { envelope = readEnvelope(bytes); } catch { return { ok: false, code: 'bad_envelope' }; }
  const signers = [];
  let sawBad = false;
  let sawRevoked = false;
  for (const { kid, sig } of envelope.signatures) {
    if (!Object.prototype.hasOwnProperty.call(keys, kid)) continue;
    if (revoked.has(kid)) { sawRevoked = true; continue; }
    if (signatureIsValid(envelope.payload, sig, keys[kid])) signers.push(kid);
    else sawBad = true;
  }
  if (signers.length) return { ok: true, payload: envelope.payload, signers };
  return { ok: false, code: sawBad ? 'bad_signature' : sawRevoked ? 'revoked_key' : 'unknown_key' };
}

// Which keys the `revokes` of a verified document really ends, given who signed it.
function endedKeys(revokes, signers) {
  const ended = [];
  const ignored = [];
  const rank = (kid) => KEY_ORDER.indexOf(kid);
  const strongest = Math.max(-1, ...signers.map(rank));
  for (const kid of Array.isArray(revokes) ? revokes : []) {
    (rank(kid) >= 0 && rank(kid) < strongest ? ended : ignored).push(kid);
  }
  return { ended, ignored };
}

module.exports = { ALG, KEY_ORDER, MAX_BYTES, PUBLIC_KEYS, verifyEnvelope, endedKeys };

'use strict';
// PKCE (RFC 7636) S256 plus the loopback `state`. Randomness from crypto.webcrypto (Node >= 15), digest from
// crypto.createHash. The verifier and state live in memory for the length of one login and are never logged,
// written to disk or put in an argv.

const crypto = require('crypto');

function b64url(buf) {
  return Buffer.from(buf).toString('base64').replace(/\+/g, '-').replace(/\//g, '_').replace(/=+$/, '');
}

function randomToken(bytes) {
  const a = new Uint8Array(bytes || 32);
  crypto.webcrypto.getRandomValues(a);
  return b64url(a);                         // 32 bytes -> 43 characters
}

function challengeFor(verifier) {
  return b64url(crypto.createHash('sha256').update(String(verifier), 'ascii').digest());
}

function generate() {
  const verifier = randomToken(32);
  return { verifier, challenge: challengeFor(verifier), state: randomToken(32) };
}

// Constant-time string equality (hash both sides first so unequal lengths do not leak through timing).
function safeEqual(a, b) {
  const ha = crypto.createHash('sha256').update(String(a)).digest();
  const hb = crypto.createHash('sha256').update(String(b)).digest();
  return crypto.timingSafeEqual(ha, hb) && String(a).length === String(b).length;
}

module.exports = { b64url, randomToken, challengeFor, generate, safeEqual };

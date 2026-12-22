'use strict';
// Optional Cheaper account: where the account service is, and the constants the CLI shares with it.
//
// THE PACKAGED BASE IS THE EMPTY STRING (design S10). With an empty base nothing account-related is visible and
// no network is touched: `cheaper login|logout|whoami` answer "not open yet", help does not list them, install,
// uninstall and peek behave exactly as before. The constant is filled in the release that ships after the account
// Worker is deployed and read back (docs/account/2026-12-21-account-overview.md, "Release-time checklist").
//
// CHEAPER_ACCOUNT_BASE overrides it ONLY for exactly https://account.cheaper.app or an http loopback origin with a
// port (tests). Anything else, including userinfo, a path, a query, a fragment, another host or another port, is
// treated as EMPTY: a hostile environment must not be able to point a token at another host (errata A3).

const PACKAGED_BASE = '';
const PRODUCTION_BASE = 'https://account.cheaper.app';
const LOOPBACK_BASE = /^http:\/\/(?:127\.0\.0\.1|localhost):([1-9][0-9]{0,4})$/;

const CLIENT_ID = 'cheaper-cli';
const LOGIN_TIMEOUT_MS = 10 * 60 * 1000;   // the loopback listener's lifetime
const REQUEST_TIMEOUT_MS = 8000;           // token exchange and /me
const REVOKE_TIMEOUT_MS = 3000;            // logout and uninstall: best effort, never blocks for longer
const KEYCHAIN_SERVICE = 'cheaper-account';

// Contract constants this client enforces on what it receives (kept equal to the vendored contract by
// cli/test/account-contract.test.js).
const RX = {
  deviceToken: /^chd_[A-Za-z0-9_-]{43}$/,
  deviceId: /^dev_[A-Za-z0-9_-]{8,64}$/,
  code: /^[A-Za-z0-9_-]{43}$/,
  state: /^[A-Za-z0-9_-]{16,128}$/,
};

// Returns the normalised base, or '' when `raw` is not an accepted origin.
function validateBase(raw) {
  if (typeof raw !== 'string') return '';
  if (raw === PRODUCTION_BASE) return raw;
  const m = LOOPBACK_BASE.exec(raw);
  if (m && Number(m[1]) >= 1 && Number(m[1]) <= 65535) return raw;
  return '';
}

// The account base in force: '' (closed) or an accepted origin. A set-but-invalid override is '' (fail closed), not
// a fall-back to the packaged value.
function resolveBase(env) {
  env = env || process.env;
  if (env.CHEAPER_ACCOUNT === '0') return '';
  const override = env.CHEAPER_ACCOUNT_BASE;
  if (override !== undefined && override !== '') return validateBase(override);
  return validateBase(PACKAGED_BASE);
}

function platformEnum(p) {
  p = p || process.platform;
  return p === 'darwin' || p === 'win32' || p === 'linux' ? p : 'other';
}

module.exports = {
  PACKAGED_BASE, PRODUCTION_BASE, CLIENT_ID, LOGIN_TIMEOUT_MS, REQUEST_TIMEOUT_MS, REVOKE_TIMEOUT_MS,
  KEYCHAIN_SERVICE, RX, validateBase, resolveBase, platformEnum,
};

'use strict';
// Which URL `cheaper dashboard` hands the browser. Local use needs no token since
// 2026-12-15, so a gateway reporting local_no_token gets the bare URL (no secret in
// browser history); anything else -- an older gateway, CHEAPER_REQUIRE_TOKEN=1 -- still
// gets the token appended.
const test = require('node:test');
const assert = require('node:assert');
const fs = require('fs');
const os = require('os');
const path = require('path');

const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'cheaper-launch-url-'));
process.env.CHEAPER_TOKEN_FILE = path.join(dir, 'dash.token');
fs.writeFileSync(process.env.CHEAPER_TOKEN_FILE, 'ab'.repeat(32), { mode: 0o600 });
const { dashboardOpenUrl } = require('../src/launch');
const BARE = 'http://localhost:8787/dashboard#logs';

test('a gateway that allows local access gets the bare URL', () => {
  assert.strictEqual(dashboardOpenUrl(BARE, { ok: true, local_no_token: true }), BARE);
});

test('a token-required or older gateway still gets the token, before the fragment', () => {
  for (const h of [{ ok: true, local_no_token: false }, { ok: true }, null]) {
    const u = dashboardOpenUrl(BARE, h);
    assert.strictEqual(u, 'http://localhost:8787/dashboard?token=' + 'ab'.repeat(32) + '#logs');
  }
});

test.after(() => fs.rmSync(dir, { recursive: true, force: true }));

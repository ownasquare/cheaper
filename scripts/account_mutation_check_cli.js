'use strict';
// CLI mutants for scripts/account_mutation_check.js (group `cli`): each breaks ONE rule in cli/src/account, the
// dispatcher, uninstall.js or a test helper, and names the test that must go red. Loaded by the main script when this
// file exists. Anchors must occur exactly once in the file; the runner asserts it, and asserts the edit landed.

const A = 'cli/src/account/';
const T = 'cli/test/';

module.exports = function register({ GROUPS, add }) {
  GROUPS.cli = {
    copy: ['cli/src', 'cli/bin', 'cli/package.json', 'cli/assets', 'scripts/account_keychain_smoke.js', T + 'helpers', T + 'fixtures/account-contract-v1.json',
      T + 'account-contract.test.js', T + 'account-config.test.js', T + 'account-loopback.test.js', T + 'account-store.test.js',
      T + 'account-client.test.js', T + 'account-cli.test.js', T + 'account-bin.test.js', T + 'account-no-socket.test.js',
      T + 'account-uninstall.test.js', T + 'account-opener.test.js'],
    tests: [T + 'account-contract.test.js', T + 'account-config.test.js', T + 'account-loopback.test.js', T + 'account-store.test.js',
      T + 'account-client.test.js', T + 'account-cli.test.js', T + 'account-bin.test.js', T + 'account-no-socket.test.js',
      T + 'account-uninstall.test.js', T + 'account-opener.test.js'],
  };
  const m = (id, file, find, repl, tests, killedBy) => add({ id, group: 'cli', file, find, repl, tests: tests.map((t) => T + t), killedBy });

  // ---- config.js
  m('C1', A + 'config.js', "const PACKAGED_BASE = '';", "const PACKAGED_BASE = 'https://account.cheaper.app';", ['account-config.test.js'], ['the packaged base is the empty string']);
  m('C2', A + 'config.js', '([1-9][0-9]{0,4})$/;', '([1-9][0-9]{0,4})/;', ['account-config.test.js'], ['validateBase treats every hostile']);
  m('C3', A + 'config.js', 'if (raw === PRODUCTION_BASE) return raw;', 'if (raw.startsWith(PRODUCTION_BASE)) return raw;', ['account-config.test.js'], ['validateBase treats every hostile']);
  m('C4', A + 'config.js', "if (env.CHEAPER_ACCOUNT === '0') return '';", '', ['account-config.test.js'], ['CHEAPER_ACCOUNT=0 is a kill switch']);
  m('C5', A + 'config.js', 'const REVOKE_TIMEOUT_MS = 3000;', 'const REVOKE_TIMEOUT_MS = 30000;', ['account-uninstall.test.js'], ['service HANGING']);
  m('C6', A + 'config.js', "p === 'darwin' || p === 'win32' || p === 'linux' ? p : 'other'", 'p', ['account-config.test.js'], ['platformEnum maps']);

  // ---- pkce.js
  m('P1', A + 'pkce.js', "createHash('sha256').update(String(verifier), 'ascii')", "createHash('sha1').update(String(verifier), 'ascii')", ['account-config.test.js'], ['PKCE: the RFC 7636 Appendix B pair']);
  m('P2', A + 'pkce.js', 'return crypto.timingSafeEqual(ha, hb) && String(a).length === String(b).length;', 'return true;', ['account-config.test.js'], ['safeEqual is exact']);
  // (`bytes || 32` is an equivalent mutant: generate() always passes 32 explicitly. The state size is the live one.)
  m('P3', A + 'pkce.js', 'state: randomToken(32) }', 'state: randomToken(8) }', ['account-config.test.js'], ['generated material has the contract shapes']);

  // ---- loopback.js
  m('L1', A + 'loopback.js', ' || !safeEqual(state, expectedState)) return reply(400', ') return reply(400', ['account-loopback.test.js'], ['a WRONG state is rejected']);
  m('L2', A + 'loopback.js', "rawPath !== '/callback'", "!rawPath.startsWith('/callback')", ['account-loopback.test.js'], ['a WRONG path or method gets 404']);
  m('L3', A + 'loopback.js', "if (host !== `127.0.0.1:${port}` && host !== `localhost:${port}`) return reply(400, 'Not valid.');", '', ['account-loopback.test.js'], ['a Host header that is not this listener']);
  m('L4', A + 'loopback.js', 'try { server.close(); } catch (e) { /* already closed */ }', '', ['account-loopback.test.js'], ['the first valid callback wins']);
  m('L5', A + 'loopback.js', "|| !RX.code.test(code)) return reply(400, 'Not valid.');", ") return reply(400, 'Not valid.');", ['account-loopback.test.js'], ['a code that is not the contract shape']);
  m('L6', A + 'loopback.js', 'timer = setTimeout(() => settle({ timeout: true }), timeoutMs);', 'timer = null;', ['account-loopback.test.js'], ['the timeout closes the listener']);
  m('L7', A + 'loopback.js', "if (error !== 'access_denied') return reply(400, 'Not valid.');", '', ['account-loopback.test.js'], ['Cancel in the browser']);

  // ---- store.js
  m('S1', A + 'store.js', 'return rawLoad() === value;', 'return true;', ['account-store.test.js'], ['READS BACK a save']);
  m('S2', A + 'store.js', 'return rawLoad() === null;', 'return true;', ['account-store.test.js'], ['clear deletes and reads back']);
  m('S3', A + 'store.js', "const r = run('security', ['-i'], { input: line });",
    "const r = run('security', ['add-generic-password', '-U', '-a', user, '-s', svc, '-w', value]);", ['account-store.test.js'], ['the token was only ever on stdin', 'the interactive command is one add-generic-password']);
  m('S4', A + 'store.js', "run('security', ['-i'], { input: line })", "run('security', ['-i'], { input: line, env: { T: value } })", ['account-store.test.js'], ['the token was only ever on stdin']);
  m('S5', A + 'store.js', '    } else kindCache = null;', "    } else kindCache = 'macos-keychain';", ['account-store.test.js'], ['NO OS store']);
  m('S6', A + 'store.js', "const quoteSec = (s) => '\"' + String(s).replace(/\\\\/g, '\\\\\\\\').replace(/\"/g, '\\\\\"') + '\"';",
    "const quoteSec = (s) => '\"' + String(s) + '\"';", ['account-store.test.js'], ['is escaped, not injected']);
  m('S7', A + 'store.js', "if (typeof o.token !== 'string' || !RX.deviceToken.test(o.token)) return null;", "if (typeof o.token !== 'string') return null;", ['account-store.test.js'], ['decodeBlob accepts only a well-formed credential']);
  m('S8', A + 'store.js', '      if (!detect()) return false;\n      const value = encodeBlob',
    "      if (!detect()) { try { fs.mkdirSync(path.dirname(blobPath), { recursive: true }); fs.writeFileSync(blobPath, JSON.stringify(cred)); } catch (e) { /* none */ } return false; }\n      const value = encodeBlob",
    ['account-store.test.js'], ['there is no file fallback']);

  // ---- client.js
  m('K1', A + 'client.js', "const headers = { Accept: 'application/json', 'User-Agent': 'cheaper-cli' };",
    "const headers = { Accept: 'application/json', 'User-Agent': 'cheaper-cli', Origin: 'http://x.invalid' };", ['account-client.test.js'], ['exchangeCode: success returns token']);
  m('K2', A + 'client.js', 'message: messageFor(code, ra) };', 'message: e.message };', ['account-client.test.js'], ['a server message is never echoed']);
  m('K3', A + 'client.js', '}, timeoutMs || REQUEST_TIMEOUT_MS);', '}, 600000);', ['account-client.test.js'], ['timeouts and network failures']);
  m('K4', A + 'client.js', "if (res.status === 401 && res.json && res.json.error && res.json.error.code === 'unauthorized') return { ok: true, already: true };", '', ['account-client.test.js'], ['revoke: ok, idempotent']);
  m('K5', A + 'client.js', 'const device = { platform: platformEnum(o.platform) };', "const device = { platform: platformEnum(o.platform), label: 'Cheaper CLI' };", ['account-client.test.js'], ['exchangeCode: success returns token']);
  m('K6', A + 'client.js', 'return { id: a.id, email: a.email, emailVerified: a.email_verified };', 'return { id: a.id, email: a.email, emailVerified: a.email_verified, plan: a.plan };', ['account-client.test.js'], ['extra response fields']);
  m('K7', A + 'client.js', 'typeof j.access_token === \'string\' && RX.deviceToken.test(j.access_token) ? j.access_token : null', "typeof j.access_token === 'string' ? j.access_token : null", ['account-client.test.js'], ['a reply the CLI cannot use is a failure']);
  m('K8', A + 'client.js', 'if (size > MAX_BODY) {', 'if (false) {', ['account-client.test.js'], ['a reply larger than the cap']);
  m('K9', A + 'client.js', "if (o.deviceId && RX.deviceId.test(o.deviceId)) device.id = o.deviceId;", '', ['account-client.test.js'], ['re-auth presents the stored non-secret device id']);
  m('K10', A + 'client.js', 'const base = Object.prototype.hasOwnProperty.call(MESSAGES, code) ? MESSAGES[code] : MESSAGES.unavailable;',
    'const base = MESSAGES[code] || code;', ['account-client.test.js'], ['a server message is never echoed']);

  // ---- index.js
  m('I1', A + 'index.js', "if (argv.some((a) => a !== '--no-browser')) {", 'if (false) {', ['account-cli.test.js'], ['login takes NO password']);
  m('I2', A + 'index.js', 'if (!d.store.kind) {', 'if (false) {', ['account-cli.test.js'], ['login with NO OS credential store']);
  m('I3', A + 'index.js', 'if (!saved) {', 'if (false) {', ['account-cli.test.js'], ['a store that cannot keep the sign-in revokes']);
  m('I4', A + 'index.js', 'if (!verify) { show(cred.account); return 0; }', '', ['account-cli.test.js'], ['whoami offline']);
  m('I5', A + 'index.js', '  if (!d.store.clear()) {\n    fail(d, [\'Could not remove the saved sign-in from the OS keychain.\'', '  if (false) {\n    fail(d, [\'Could not remove the saved sign-in from the OS keychain.\'', ['account-cli.test.js'], ['logout: a store that will not delete']);
  m('I6', A + 'index.js', "  if (!cred) { say(d, SIGNED_OUT); return 0; }\n  // Revoke only against an origin this client would accept, never one read back from storage unchecked.\n  const target = cfg.validateBase(cred.base);",
    "  if (!cred) { say(d, SIGNED_OUT); return 0; }\n  const target = cred.base;", ['account-cli.test.js'], ['logout never sends a stored token to an origin']);
  m('I7', A + 'index.js', 'async function login(argv, d) {\n  if (!d.base) return closed(d);', 'async function login(argv, d) {', ['account-cli.test.js'], ['an EMPTY base']);
  m('I8', A + 'index.js', '  writeDeviceId(x.device.id, d.stateDir);', '', ['account-cli.test.js'], ['sign out then sign in again presents the stored device id']);
  m('I9', A + 'index.js', "say(d, ['Signed in as ' + safeText(x.account.email) + '.'", "say(d, ['Signed in as ' + safeText(x.account.email) + ' ' + x.token + '.'", ['account-cli.test.js'], ['browser flow end to end']);
  m('I10', A + 'index.js', "const safeText = (s) => String(s).replace(/[\\u0000-\\u001f\\u007f-\\u009f]/g, '?');", 'const safeText = (s) => String(s);', ['account-cli.test.js'], ['control characters is neutralised']);
  m('I11', A + 'index.js', 'const d = makeDeps(over);\n  if (!d.base) return null;', 'const d = makeDeps(over);', ['account-uninstall.test.js'], ['uninstallSignOut with an EMPTY base']);
  m('I12', A + 'index.js', 'if (!d.base) return false;\n    return d.store.clear();', 'return d.store.clear();', ['account-uninstall.test.js'], ['clearCredentialSync (the purge path) is local']);
  m('I13', A + 'index.js', 'return cred && cred.base === d.base ? cred : null;', 'return cred || null;', ['account-cli.test.js'], ['a credential issued for a different base']);
  m('I14', A + 'index.js', "if (r.timeout) { fail(d, ['Sign-in timed out. Run `cheaper login` to try again.']); return 1; }", '', ['account-cli.test.js'], ['Cancel in the browser, a timeout and Ctrl-C']);

  // ---- dispatcher, help and uninstall wiring
  m('B1', 'cli/bin/cheaper.js', "const ACCOUNT_HELP = require('../src/account/help').helpText();", "const ACCOUNT_HELP = '\\n' + require('../src/account/help').ENTRIES.join('\\n');", ['account-bin.test.js'], ['empty base: `--help` lists none of the three']);
  m('B2', 'cli/bin/cheaper.js', "    case 'whoami':\n", '', ['account-bin.test.js'], ['empty base: login, logout and whoami exit 0']);
  m('U1', 'cli/src/uninstall.js', "try { acct = await require('./account').uninstallSignOut(); } catch (e) { acct = null; }", '', ['account-uninstall.test.js'], ['real bin: `uninstall --purge hook` with a stored sign-in revokes it']);
  m('U2', 'cli/src/uninstall.js', "if (purge || !components || components.includes('cli')) {", 'if (true) {', ['account-uninstall.test.js'], ['a scoped `uninstall skill` leaves the sign-in alone']);
  m('U3', 'cli/src/uninstall.js', "try { require('./account').clearCredentialSync(); } catch (e) { /* best effort: purge never depends on the account */ }", '', ['account-uninstall.test.js'], ['programmatic purge']);

  // ---- opener.js
  m('O1', A + 'opener.js', "cmd = 'rundll32.exe'; args = ['url.dll,FileProtocolHandler', url];", "cmd = 'cmd'; args = ['/c', 'start', '\"\"', url];", ['account-opener.test.js'], ['Windows: rundll32']);
  m('O2', A + 'opener.js', "if (child && typeof child.on === 'function') child.on('error', () => { if (typeof onError === 'function') onError(); });", '', ['account-opener.test.js'], ['a launcher that is missing reports through onError']);
  m('O3', A + 'opener.js', 'detached: true, stdio: \'ignore\'', 'detached: false, stdio: \'inherit\'', ['account-opener.test.js'], ['the launcher is detached']);
  m('O4', A + 'index.js', "const { openUrl } = require('./opener');", "const { open: openUrl } = require('../openurl');", ['account-opener.test.js'], ['the opener is the one index.js uses']);

  // ---- the spy itself, and a command that must stay socket-free
  m('Z1', T + 'helpers/socket-spy.js', "  const record = (kind, detail) => {\n", "  const record = (kind, detail) => {\n    return;\n", ['account-no-socket.test.js'], ['POSITIVE CONTROL: the spy records']);
  m('Z2', 'cli/src/install.js', 'async function run(argv) {\n  const hIdx', "async function run(argv) {\n  require('net').connect(9, '127.0.0.1').on('error', () => {});\n  const hIdx", ['account-no-socket.test.js'], ['`cheaper install --all` opens NO socket']);
  m('Z3', 'cli/src/uninstall.js', "try { acct = await require('./account').uninstallSignOut(); }", "try { require('net').connect(9, '127.0.0.1').on('error', () => {}); acct = await require('./account').uninstallSignOut(); }",
    ['account-uninstall.test.js'], ['uninstall --purge with NO sign-in, or with no base, is silent']);
};

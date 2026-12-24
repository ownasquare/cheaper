#!/usr/bin/env node
'use strict';
// Mutation check for the optional-account work in cheaper-app (dashboard gate, copy pins, CLI).
//
// A green test only means something if it can go red. This breaks the code ONE rule at a time, in a
// private temporary copy of just the files the tests read, and requires the NAMED test to fail each
// time. A mutant the tests do not catch is reported and makes the run exit 1.
//
//   node scripts/account_mutation_check.js [--group dashboard|cli|all] [<mutant id prefix> ...]
//
// Per mutant it asserts, in the same step as the edit: the anchor text occurs exactly once, and after
// the write the new text is in the file and the old text is not. The CONTROL (no mutation) must pass
// first, or every "caught" would only mean "the suite was already red". Nothing here touches the
// working tree: edits land only in the temporary copy, which is removed at the end.
//
// Node only (no pytest), so a remote heavy-run host with no pytest can run it:
//   heavy-run.py --remote-only --reason acct-mutation -- node scripts/account_mutation_check.js

const fs = require('fs');
const os = require('os');
const path = require('path');
const { spawnSync } = require('child_process');

const ROOT = path.resolve(__dirname, '..');
const DASH = 'cli/assets/gateway/app/dashboard.html';

// group -> { files copied into the scratch tree, tests run }
const GROUPS = {
  dashboard: {
    copy: ['cli/test/account-dashboard-gate.test.js', DASH, 'cli/assets/gateway/app/chart_primitives.js',
      'cli/test/fixtures/account-contract-v1.json', 'docs/account/2026-12-21-account-overview.md'],
    tests: ['cli/test/account-dashboard-gate.test.js'],
  },
};

// { id, group, file, find, repl, killedBy: [substring of a test name that MUST be among the failures] }
const MUTANTS = [];
function add(m) { MUTANTS.push(m); }

// ---- dashboard gate ------------------------------------------------------------------------------
const OPEN = "return !!(a && a.upgradeAvailable === true);";
add({ id: 'D1', group: 'dashboard', file: DASH, find: OPEN, repl: 'return !!a;',
  killedBy: ['billingOpen: true only for the boolean true', 'mounted, signed-in with NO upgradeAvailable'] });
add({ id: 'D2', group: 'dashboard', file: DASH, find: OPEN, repl: 'return !!(a && a.upgradeAvailable);',
  killedBy: ['billingOpen: true only for the boolean true', 'mounted, upgradeAvailable false or a lookalike'] });
add({ id: 'D3', group: 'dashboard', file: DASH,
  find: "return !!(a && a.signedIn && billingOpen(a) && acctTier(a) === 'free');",
  repl: "return !!(a && a.signedIn && acctTier(a) === 'free');",
  killedBy: ['upgradeOpen / paidPlan: both need signed in AND the boolean gate', 'billing OFF, signed in'] });
add({ id: 'D4', group: 'dashboard', file: DASH,
  find: "return !!(a && a.signedIn && billingOpen(a) && acctTier(a) !== 'free');",
  repl: "return !!(a && a.signedIn && acctTier(a) !== 'free');",
  killedBy: ['upgradeOpen / paidPlan: both need signed in AND the boolean gate'] });
add({ id: 'D5', group: 'dashboard', file: DASH, find: 'if (up) up.hidden = !upOk;',
  repl: 'if (up) up.hidden = !(a.signedIn);',
  killedBy: ['mounted, signed-in with NO upgradeAvailable', 'markup: the fee panel is hidden in the page'] });
add({ id: 'D6', group: 'dashboard', file: DASH, find: "var text = upOk ? accountPitchText(a, cmp, false) : '';",
  repl: "var text = a.signedIn ? accountPitchText(a, cmp, false) : '';",
  killedBy: ['mounted, signed-in with NO upgradeAvailable'] });
add({ id: 'D7', group: 'dashboard', file: DASH, find: 'var feeOn = upOk || paidPlan(a);', repl: 'var feeOn = true;',
  killedBy: ['mounted, signed-in with NO upgradeAvailable', 'mounted, signed OUT (skipped)'] });
add({ id: 'D8', group: 'dashboard', file: DASH, find: 'if (feePanel) feePanel.hidden = !feeOn;', repl: 'if (feePanel) feePanel.hidden = false;',
  killedBy: ['mounted, signed-in with NO upgradeAvailable'] });
add({ id: 'D9', group: 'dashboard', file: DASH, find: 'if (offPanel) offPanel.hidden = true;', repl: '',
  killedBy: ['mounted, bridge disabled'] });
add({ id: 'D10', group: 'dashboard', file: DASH, find: ',#feePanel[hidden]{display:none !important;}', repl: ',.x-unused{display:none !important;}',
  killedBy: ['markup: the fee panel is hidden in the page'] });
add({ id: 'D11', group: 'dashboard', file: DASH, find: "fee.innerHTML = feeOn ? feeCardHtml(cmp) : '';", repl: 'fee.innerHTML = feeCardHtml(cmp);',
  killedBy: ['mounted, signed-in with NO upgradeAvailable'] });
add({ id: 'D12', group: 'dashboard', file: DASH,
  find: "return (a && typeof a.tier === 'string' && a.tier !== '') ? a.tier : 'free';",
  repl: "return (a && a.tier) ? a.tier : 'free';",
  killedBy: ['acctTier: ABSENT MEANS FREE'] });
add({ id: 'D13', group: 'dashboard', file: DASH,
  find: '    if (billingOpen(a)){\n      var sub = a.subscription || null;', repl: '    if (true){\n      var sub = a.subscription || null;',
  killedBy: ['billing OFF, signed in'] });
add({ id: 'D14', group: 'dashboard', file: DASH,
  find: 'var badgeOn = !!(a.signedIn && billingOpen(a));', repl: 'var badgeOn = !!(a.signedIn);',
  killedBy: ['mounted, signed-in with NO upgradeAvailable', 'mounted, a stale bridge sending a paid tier'] });
add({ id: 'D15', group: 'dashboard', file: DASH,
  find: 'if (billingOpen(a) && a.upgradePollTimedOut)', repl: 'if (a.upgradePollTimedOut)',
  killedBy: ['billing OFF, signed in'] });
add({ id: 'D16', group: 'dashboard', file: DASH,
  find: 'data-act="manage">Manage account</button>', repl: 'data-act="manage">Manage plan</button>',
  killedBy: ['billing OFF, signed in', 'copy: the Manage account label'] });
add({ id: 'D17', group: 'dashboard', file: DASH,
  find: "'<div class=\"acct-row\"><span>Email</span><span>' + esc(a.email) + '</span></div>';",
  repl: "'<div class=\"acct-row\"><span>Email</span><span>' + a.email + '</span></div>';",
  killedBy: ['a hostile email is escaped by esc()'] });
add({ id: 'D18', group: 'dashboard', file: DASH, find: "if (a.persisted === false){", repl: "if (a.persistd === false){",
  killedBy: ['the page reads every key the contract bridge_view lists', 'the keychain notice still shows'] });
add({ id: 'D19', group: 'dashboard', file: DASH,
  find: 'Your savings figures are computed on this computer from your local chat logs. Signing in',
  repl: 'Your savings figures are computed on this machine from your local chat logs. Signing in',
  killedBy: ['copy: the Account tab sentence'] });
add({ id: 'D20', group: 'dashboard', file: DASH,
  find: 'Your savings figures are computed on this computer from your local chat logs. Signing in',
  repl: 'Your savings figures are computed on this computer from your local chat logs and are never uploaded. Signing in',
  killedBy: ['copy: the Account tab no longer claims'] });
add({ id: 'D21', group: 'dashboard', file: DASH,
  find: 'Payment happens in your browser &mdash; this app never sees card details.',
  repl: 'Payment happens on the Own a Square checkout in your browser &mdash; this app never sees card details.',
  killedBy: ['copy: the fee panel keeps one honest payment sentence'] });
add({ id: 'D22', group: 'dashboard', file: DASH,
  find: 'Not signed in. Free-tier analytics work without an account.',
  repl: 'Not signed in. Create an account to unlock Saver.',
  killedBy: ['copy: the Manage account label and the signed-out sentence', 'signed out (skipped): Not signed in'] });
add({ id: 'D23', group: 'dashboard', file: DASH,
  find: 'Nothing is sent anywhere — the token never leaves this machine.',
  repl: 'This token never leaves this computer.',
  killedBy: ['copy: the "Nothing is sent anywhere" sentences are NOT edited yet'] });
add({ id: 'D24', group: 'dashboard', file: 'docs/account/2026-12-21-account-overview.md',
  find: '## Release-time checklist', repl: '## Later',
  killedBy: ['copy: the "Nothing is sent anywhere" sentences are NOT edited yet'] });

add({ id: 'D25', group: 'dashboard', file: DASH, find: "!badgeOn ? '' : (celebrating", repl: '(celebrating',
  killedBy: ['mounted, signed-in with NO upgradeAvailable', 'mounted, a stale bridge sending a paid tier'] });

// CLI mutants are registered by the module below when the CLI lane files exist.
const CLI_MUTANTS_FILE = path.join(__dirname, 'account_mutation_check_cli.js');
if (fs.existsSync(CLI_MUTANTS_FILE)) require(CLI_MUTANTS_FILE)({ GROUPS, add });

// ---- runner ----------------------------------------------------------------------------------------
function argv() {
  const a = process.argv.slice(2);
  let group = 'all';
  const ids = [];
  for (let i = 0; i < a.length; i++) {
    if (a[i] === '--group') group = a[++i];
    else ids.push(a[i]);
  }
  return { group, ids };
}

function scratch(groupName) {
  const g = GROUPS[groupName];
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'acct-mut-'));
  for (const rel of g.copy) {
    const src = path.join(ROOT, rel);
    if (!fs.existsSync(src)) throw new Error(`mutation scratch: missing ${rel} (is the lane merged?)`);
    const dst = path.join(dir, rel);
    fs.mkdirSync(path.dirname(dst), { recursive: true });
    fs.cpSync(src, dst, { recursive: true });
  }
  return dir;
}

function runTests(dir, tests) {
  const r = spawnSync(process.execPath, ['--test', ...tests], { cwd: dir, encoding: 'utf8', timeout: 240000 });
  const out = (r.stdout || '') + (r.stderr || '');
  const failed = new Set();
  for (const line of out.split('\n')) {
    let m = /^\s*(?:✖|not ok \d+ -)\s+(.*?)(?:\s+\([\d.]+ms\))?\s*$/.exec(line);
    if (m && !/^failing tests:?$/i.test(m[1])) failed.add(m[1]);
  }
  const num = (k) => { const m = new RegExp('^(?:ℹ|#) ' + k + ' (\\d+)', 'm').exec(out); return m ? Number(m[1]) : null; };
  return { status: r.status, out, failed: [...failed], tests: num('tests'), pass: num('pass'), fail: num('fail') };
}

function main() {
  const { group, ids } = argv();
  const names = group === 'all' ? Object.keys(GROUPS) : [group];
  let bad = 0;
  const rows = [];
  for (const gname of names) {
    if (!GROUPS[gname]) { console.error('unknown group ' + gname); process.exit(2); }
    const g = GROUPS[gname];
    // CONTROL: the unmutated copy must be fully green, with a non-zero test count.
    const cdir = scratch(gname);
    const c = runTests(cdir, g.tests);
    fs.rmSync(cdir, { recursive: true, force: true });
    const ctlOk = c.status === 0 && c.tests > 0 && c.fail === 0;
    console.log(`CONTROL ${gname}: tests=${c.tests} pass=${c.pass} fail=${c.fail} -> ${ctlOk ? 'green' : 'RED (stop: every kill would be meaningless)'}`);
    if (!ctlOk) { console.log(c.out.slice(-2000)); process.exit(1); }

    for (const m of MUTANTS.filter((x) => x.group === gname && (!ids.length || ids.some((p) => x.id.startsWith(p))))) {
      const dir = scratch(gname);
      const file = path.join(dir, m.file);
      const src = fs.readFileSync(file, 'utf8');
      const count = src.split(m.find).length - 1;
      if (count !== 1) { rows.push([m.id, 'ANCHOR', `anchor occurs ${count}x in ${m.file}`]); bad++; fs.rmSync(dir, { recursive: true, force: true }); continue; }
      const next = src.replace(m.find, () => m.repl);
      fs.writeFileSync(file, next);
      const after = fs.readFileSync(file, 'utf8');
      const landed = after !== src && after.split(m.find).length - 1 === (m.repl.includes(m.find) ? 1 : 0)
        && (m.repl === '' || after.includes(m.repl));
      if (!landed) { rows.push([m.id, 'NOEDIT', 'the edit did not land (grep for the effect failed)']); bad++; fs.rmSync(dir, { recursive: true, force: true }); continue; }
      const r = runTests(dir, m.tests || g.tests);
      fs.rmSync(dir, { recursive: true, force: true });
      const hit = m.killedBy.filter((k) => r.failed.some((f) => f.includes(k)));
      const ok = r.status !== 0 && hit.length > 0;
      if (!ok) bad++;
      rows.push([m.id, ok ? 'KILLED' : 'SURVIVED', ok ? `red: ${hit.join(' | ')} (failed=${r.failed.length})`
        : `exit=${r.status} failed=${JSON.stringify(r.failed)} wanted one of ${JSON.stringify(m.killedBy)}`]);
    }
  }
  for (const [id, verdict, detail] of rows) console.log(`${id.padEnd(5)} ${verdict.padEnd(9)} ${detail}`);
  console.log(`\n${rows.length} mutants, ${rows.filter((r) => r[1] === 'KILLED').length} killed, ${bad} not killed`);
  process.exit(bad ? 1 : 0);
}

main();

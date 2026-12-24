'use strict';
// `cheaper doctor` (readiness gap G26): one read-only report of whether Cheaper is in a state
// that will quietly hurt the user, with the exact command that fixes each finding.
//
// Build freshness (installed versus source versus running) already has a home in
// `cheaper status` (freshness.js); doctor folds that in rather than repeating it, and adds what
// nothing reported: how big everything Cheaper keeps on this machine is, whether it is
// readable by other accounts, whether the harness base URL in THIS shell points at a gateway
// that is not there, and when the automatic housekeeping last ran.
//
// WHAT IT NEVER DOES: it reads sizes, modes and counts. It does not open a database, a log,
// a token or an event segment, and it prints a base URL as host:port only (no user, password,
// path or query). `cheaper doctor --json` carries the same and nothing more.

const fs = require('fs');
const path = require('path');
const { c, bytesUnder } = require('./util');
const P = require('./paths');

const MiB = 1024 * 1024;
const DEFAULTS = {
  sealableWarnBytes: 64 * MiB,      // plain segments of finished months worth sealing now
  totalWarnBytes: 2048 * MiB,       // everything under ~/.cheaper
  logWarnBytes: 5 * MiB,            // maintenance.LOG_MAX_BYTES
};

function fmt(n) {
  if (n >= 1024 * MiB) return `${(n / 1024 / MiB).toFixed(1)} GB`;
  if (n >= MiB) return `${Math.round(n / MiB)} MB`;
  return `${Math.max(0, Math.round(n / 1024))} KB`;
}

function modeOf(p) { try { return fs.statSync(p).mode & 0o777; } catch { return null; } }
const loose = (m) => m !== null && (m & 0o077) !== 0;

// host:port of a base URL, nothing else. A URL that does not parse yields null.
function hostPort(raw) {
  try {
    const u = new URL(String(raw));
    const port = u.port || (u.protocol === 'https:' ? '443' : '80');
    return { host: u.hostname.replace(/^\[|\]$/g, ''), port, scheme: u.protocol.replace(':', '') };
  } catch { return null; }
}
const isLoopback = (h) => h === '127.0.0.1' || h === 'localhost' || h === '::1';

async function collect(opts = {}) {
  const dir = opts.dir || P.CHEAPER_DIR;
  const env = opts.env || process.env;
  const th = Object.assign({}, DEFAULTS, opts.thresholds || {});
  const checks = [];
  const add = (id, level, title, detail, fix) => checks.push({ id, level, title, detail: detail || '', fix: fix || '' });

  // ---- build freshness (installed / source / running), from the existing report -------------
  try {
    const rep = opts.report ? await opts.report() : await require('./freshness').report();
    const act = (rep.items || []).filter((i) => ['stale', 'restart', 'stopped', 'broken', 'unverified'].includes(i.state));
    if (!act.length) add('build', 'ok', 'Installed files are current and the gateway is running', '');
    for (const i of act) {
      add(`build.${i.key}`, i.state === 'broken' ? 'fail' : 'warn',
        `${i.label}: ${i.state}`, '', i.hint || '');
    }
  } catch (e) {
    add('build', 'warn', 'Could not check build freshness', String(e && e.message || e).slice(0, 120));
  }

  // ---- the CLI copy a login item runs (readiness gap G10) -----------------------------------
  // launchd and systemd run `~/.cheaper/cli/bin/cheaper.js gateway serve`: a STAGED copy that is
  // refreshed only when a newer CLI runs the `cli` install component. `serve` compares nothing, and the
  // package version string does not change when the contents do (0.4.2 against 400+ modules), so a
  // machine could serve a months-old gateway while `cheaper status` compared old with old. Compare the
  // staged copy's gateway code with the CLI that is running THIS command.
  try {
    const cliHome = opts.cliHome || P.CLI_HOME;
    const assets = opts.assets || P.ASSETS;
    const stagedGw = path.join(cliHome, 'assets', 'gateway');
    if (fs.existsSync(stagedGw) && path.resolve(assets) !== path.resolve(cliHome, 'assets')) {
      const { gatewayCodeHash } = require('./freshness');
      const a = gatewayCodeHash(stagedGw);
      const b = gatewayCodeHash(path.join(assets, 'gateway'));
      if (a && b && a !== b) {
        add('staged.cli', 'warn', `The CLI copy your login item runs (${cliHome}) is a different build than this CLI`,
          'its gateway code differs; the version number does not tell them apart',
          'cheaper install cli   then   cheaper gateway restart');
      } else if (a && b) {
        add('staged.cli', 'ok', 'The staged CLI copy is the same build as this CLI', '');
      }
    }
  } catch { /* a check that could not run is silence, not a finding */ }

  // ---- the harness base URL in this shell ----------------------------------------------------
  const probe = opts.probeHealth || ((port) => require('./gateway').probeHealth(port, 700));
  const isOurs = opts.isOurGateway || ((h) => require('./gateway').isOurGateway(h));
  for (const name of ['ANTHROPIC_BASE_URL', 'OPENAI_BASE_URL']) {
    const raw = env[name];
    if (!raw) { add(`env.${name}`, 'info', `${name} is not set in this shell`, 'calls go straight to the provider'); continue; }
    const hp = hostPort(raw);
    if (!hp) { add(`env.${name}`, 'warn', `${name} is set but is not a valid URL`, '', `unset ${name}`); continue; }
    const where = `${hp.host}:${hp.port}`;
    if (!isLoopback(hp.host)) { add(`env.${name}`, 'info', `${name} points at ${where}`, 'not this machine'); continue; }
    let h = null;
    try { h = await probe(hp.port); } catch { h = null; }
    if (h && isOurs(h)) add(`env.${name}`, 'ok', `${name} points at ${where} and a Cheaper gateway answers there`, '');
    else add(`env.${name}`, 'fail', `${name} points at ${where} but no Cheaper gateway answers there`,
      'every call from a harness started in this shell will fail until it is running or the variable is unset',
      `cheaper gateway start   (or: unset ${name})`);
  }

  // ---- what Cheaper keeps on this machine ----------------------------------------------------
  const total = bytesUnder(dir);
  const events = bytesUnder(path.join(dir, 'events'));
  let sealable = { sealableSegments: 0, sealableBytes: 0, last: null, autoSealEnabled: true };
  try { sealable = require('./maintenance').status({ dir, env, logs: [] }); } catch { /* reported below as absent */ }
  add('store.size', total >= th.totalWarnBytes ? 'warn' : 'info',
    `${dir} holds ${fmt(total)}`,
    `events ${fmt(events)}, metrics.db ${fmt(bytesUnder(path.join(dir, 'metrics.db')))}, `
    + `tool-diet backups ${fmt(bytesUnder(path.join(dir, 'tool-diet-backups')))}`,
    total >= th.totalWarnBytes ? 'cheaper maintenance --run   (seals finished months; raw events are kept, gzipped)' : '');
  if (sealable.sealableSegments) {
    add('store.plain', sealable.sealableBytes >= th.sealableWarnBytes ? 'warn' : 'info',
      `${sealable.sealableSegments} finished-month segment(s) are still plain text (${fmt(sealable.sealableBytes)})`,
      sealable.autoSealEnabled ? 'the supervised gateway seals them once a day; a machine without autostart does not'
        : 'automatic sealing is switched off (CHEAPER_AUTO_COMPACT)',
      'cheaper maintenance --run');
  } else {
    add('store.plain', 'ok', 'No finished month is waiting to be sealed', '');
  }
  const last = sealable.last;
  if (last) {
    add('maintenance', last.ok ? 'ok' : 'warn',
      `Automatic sealing last ran ${new Date(last.at).toISOString()} and ${last.ok ? 'sealed ' + last.sealed + ' month(s)' : 'did not finish cleanly'}`,
      '', last.ok ? '' : 'cheaper maintenance --run');
  }

  // ---- logs ----------------------------------------------------------------------------------
  const logs = opts.logs || require('./maintenance').logFiles(dir);
  for (const f of logs) {
    let size = null;
    try { size = fs.statSync(f).size; } catch { size = null; }
    if (size === null) continue;
    add(`log.${path.basename(f)}`, size > th.logWarnBytes ? 'warn' : 'ok',
      `${path.basename(f)} is ${fmt(size)}`, '', size > th.logWarnBytes ? 'cheaper maintenance --run   (trims it in place)' : '');
  }

  // ---- prompt text left on disk by an older build ----------------------------------------------
  // Counts keys by name; it never prints or returns a value from the file (readiness gap G07).
  const peekRows = require('./peek/persist').countFile(path.join(dir, 'peek.json'));
  if (peekRows) {
    add('peek.prompt', 'warn', `peek.json still holds ${peekRows} stored prompt snippet(s) written by an older build`,
      'current builds keep none; the next refresh or maintenance pass removes them', 'cheaper maintenance --run');
  } else if (peekRows === 0) {
    add('peek.prompt', 'ok', 'peek.json holds no prompt text', '');
  }

  // ---- who can read it (POSIX only) ----------------------------------------------------------
  if (process.platform !== 'win32') {
    const dm = modeOf(dir);
    if (dm !== null) {
      add('perms.dir', loose(dm) ? 'warn' : 'ok', `${dir} is mode ${dm.toString(8)}`,
        loose(dm) ? 'other accounts on this machine can list it' : '', loose(dm) ? `chmod 700 ${dir}` : '');
    }
    for (const [name, level] of [['dash.token', 'fail'], ['metrics.db', 'warn'], ['peek.json', 'warn'], ['install.json', 'warn']]) {
      const p = path.join(dir, name);
      const m = modeOf(p);
      if (m === null) continue;
      add(`perms.${name}`, loose(m) ? level : 'ok', `${name} is mode ${m.toString(8)}`,
        loose(m) ? 'readable by other accounts on this machine' : '', loose(m) ? `chmod 600 ${p}` : '');
    }
  }
  return { checks, summary: summarize(checks) };
}

function summarize(checks) {
  const n = { ok: 0, info: 0, warn: 0, fail: 0 };
  for (const k of checks) n[k.level] = (n[k.level] || 0) + 1;
  return n;
}

function render(report) {
  const mark = { ok: c.green('✓'), info: c.dim('·'), warn: c.amber('!'), fail: c.red('✗') };
  const lines = [''];
  for (const k of report.checks) {
    lines.push(`  ${mark[k.level]} ${k.title}`);
    if (k.detail) lines.push(`      ${c.dim(k.detail)}`);
    if (k.fix) lines.push(`      ${c.dim('fix:')} ${k.fix}`);
  }
  const s = report.summary;
  lines.push('', c.dim(`  ${s.fail} failing, ${s.warn} warning(s), ${s.ok} ok`), '');
  return lines.join('\n');
}

async function run(argv = [], opts = {}) {
  const report = await collect(opts);
  if (argv.includes('--json')) console.log(JSON.stringify(report, null, 2));
  else console.log(render(report));
  if (report.summary.fail || (argv.includes('--strict') && report.summary.warn)) process.exitCode = 1;
  return report;
}

module.exports = { collect, run, render, summarize, hostPort, DEFAULTS };

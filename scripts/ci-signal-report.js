#!/usr/bin/env node
'use strict';
// Summarise an `strace -f -q -ttt -e trace=kill,tkill,tgkill,execve` log (written by
// scripts/ci-trace-signals.sh): which processes were killed by a signal, what they were
// running, and which pid delivered the signal.
//
//   node scripts/ci-signal-report.js <trace-file>
//
// REPORTING ONLY. It always exits 0 and never throws to the caller: it runs `if: always()`
// beside a test step, and a bug in the diagnostic must not turn a green build red or hide a
// red one. A trace it cannot read is reported as such.
//
// WHAT COUNTS AS THE ANSWER. A test FILE that dies on a signal is the shape being hunted
// (a process whose last execve names a `*.test.js`). For each one this prints the signal,
// the pid and command line of the process that delivered it (strace's `si_pid`, which is the
// sender even when no kill() call was traced, e.g. a signal from outside the traced tree),
// and the kill()/tgkill() calls aimed at it. Every other signal death is only counted,
// because the suite kills its own fake gateways on purpose, many times per run.
//
// The strace lines this reads, for the record (flags -f -q -ttt):
//   12345 1703123456.123456 execve("/usr/bin/node", ["node", "--test", "t.js"], 0x7ffd /* 31 vars */) = 0
//   12345 1703123456.200000 kill(12399, SIGTERM) = 0
//   12345 1703123456.200000 tgkill(12399, 12399, SIGTERM) = 0
//   12399 1703123456.200100 --- SIGTERM {si_signo=SIGTERM, si_code=SI_USER, si_pid=12345, si_uid=1001} ---
//   12399 1703123456.200300 +++ killed by SIGTERM +++

const fs = require('fs');

// `pid [timestamp] rest`, tolerating the `[pid  N]` form older strace prints for -f output
// that goes to the terminal, and a missing timestamp.
const LINE = /^(?:\[pid\s+)?(\d+)\]?\s+(?:(\d+\.\d+)\s+)?(.*)$/;

// Pull the argv out of `execve("path", ["a", "b", ...], ...)`. strace escapes quotes and
// backslashes inside strings, and truncates long ones with `...`, so this is best effort.
function parseExecve(rest) {
  const m = /^execve\("((?:[^"\\]|\\.)*)"\s*,\s*\[(.*?)\]\s*,/.exec(rest);
  if (!m) return null;
  const argv = [];
  const re = /"((?:[^"\\]|\\.)*)"(?:\.\.\.)?/g;
  let a;
  while ((a = re.exec(m[2])) !== null) argv.push(a[1]);
  return argv.length ? argv.join(' ') : m[1];
}

function parse(text) {
  const cmd = new Map();          // pid -> last SUCCESSFUL execve command line
  const calls = [];               // {t, sender, target, sig, call}
  const delivered = new Map();    // pid -> [{t, sig, from}]  (si_pid, the kernel's word)
  const deaths = [];              // {t, pid, sig}
  let lines = 0;
  for (const raw of String(text).split('\n')) {
    const m = LINE.exec(raw);
    if (!m) continue;
    lines++;
    const pid = Number(m[1]);
    const t = m[2] ? Number(m[2]) : null;
    const rest = m[3];

    let x;
    if (/^execve\(/.test(rest)) {
      if (/\)\s*=\s*-1\b/.test(rest)) continue;          // a failed exec changed nothing
      const c = parseExecve(rest);
      if (c) cmd.set(pid, c);
    } else if ((x = /^kill\((-?\d+),\s*(SIG\w+|\d+)\)/.exec(rest))) {
      calls.push({ t, sender: pid, target: Number(x[1]), sig: x[2], call: 'kill' });
    } else if ((x = /^tkill\((\d+),\s*(SIG\w+|\d+)\)/.exec(rest))) {
      calls.push({ t, sender: pid, target: Number(x[1]), sig: x[2], call: 'tkill' });
    } else if ((x = /^tgkill\((\d+),\s*(\d+),\s*(SIG\w+|\d+)\)/.exec(rest))) {
      calls.push({ t, sender: pid, target: Number(x[1]), sig: x[3], call: 'tgkill' });
    } else if ((x = /^--- (SIG\w+) \{[^}]*?si_code=(\w+)[^}]*?si_pid=(\d+)/.exec(rest))) {
      if (!delivered.has(pid)) delivered.set(pid, []);
      delivered.get(pid).push({ t, sig: x[1], code: x[2], from: Number(x[3]) });
    } else if ((x = /^\+\+\+ killed by (SIG\w+)/.exec(rest))) {
      deaths.push({ t, pid, sig: x[1] });
    }
  }
  return { cmd, calls, delivered, deaths, lines };
}

const isTestFile = (c) => /\.test\.[cm]?js\b/.test(c || '');
const describe = (cmd, pid) => (pid == null ? '(unknown)'
  : `pid ${pid}${cmd.has(pid) ? ` "${cmd.get(pid).slice(0, 160)}"` : ' (not seen exec-ing: outside the traced tree, or started before tracing)'}`);

function report(text) {
  const { cmd, calls, delivered, deaths, lines } = parse(text);
  const out = [];
  out.push(`signal trace: ${lines} lines, ${calls.length} kill-family calls, ${deaths.length} processes killed by a signal`);
  // POSITIVE CONTROL. "No test file was killed" only means something if test-file processes
  // were recognised at all; otherwise a parser that never matches a command line would report
  // a clean run forever. Count them, and say so loudly when there are none.
  const seen = [...cmd.values()].filter(isTestFile).length;
  out.push(`  test-file processes recognised in the trace: ${seen}`);
  if (lines > 0 && seen === 0) {
    out.push('  WARNING: no test-file process was recognised, so "no test file killed" below proves nothing; the trace format may differ from what this parser reads.');
    // Show the raw material, so the next run says why instead of only that it failed.
    const sample = String(text).split('\n').filter((l) => /execve\(/.test(l) && /test/.test(l)).slice(0, 4);
    out.push(sample.length
      ? '  sample execve lines mentioning "test":\n' + sample.map((l) => '    ' + l.slice(0, 260)).join('\n')
      : '  no execve line in the trace mentions "test" at all');
  }

  const files = deaths.filter((d) => isTestFile(cmd.get(d.pid)));
  const others = deaths.filter((d) => !isTestFile(cmd.get(d.pid)));
  const bySig = {};
  for (const d of others) bySig[d.sig] = (bySig[d.sig] || 0) + 1;
  if (others.length) {
    out.push(`  not test files (the suite kills its own fakes on purpose): ${Object.entries(bySig).map(([s, n]) => `${n} x ${s}`).join(', ')}`);
  }

  if (!files.length) {
    out.push('  NO test file was killed by a signal in this run.');
    return { text: out.join('\n'), files: [] };
  }

  const found = [];
  for (const d of files) {
    const senders = (delivered.get(d.pid) || []).filter((s) => s.sig === d.sig);
    const aimed = calls.filter((c) => c.target === d.pid);
    out.push(`  *** TEST FILE KILLED BY ${d.sig}: ${describe(cmd, d.pid)}`);
    for (const s of senders) out.push(`      delivered by ${describe(cmd, s.from)}  [${s.code}]`);
    for (const c of aimed) out.push(`      ${c.call}(${c.target}, ${c.sig}) called by ${describe(cmd, c.sender)}`);
    if (!senders.length && !aimed.length) {
      out.push('      no delivery line and no kill() aimed at it were traced');
    }
    found.push({ pid: d.pid, sig: d.sig, command: cmd.get(d.pid),
      senders: senders.map((s) => ({ pid: s.from, command: cmd.get(s.from) || null, code: s.code })),
      calls: aimed.map((c) => ({ call: c.call, sender: c.sender, command: cmd.get(c.sender) || null })) });
  }
  return { text: out.join('\n'), files: found };
}

function main(argv) {
  const file = argv[2];
  if (!file) { console.log('ci-signal-report: no trace file given'); return; }
  let text;
  try { text = fs.readFileSync(file, 'utf8'); }
  catch { console.log(`ci-signal-report: no trace at ${file} (strace was unavailable, so the step ran untraced)`); return; }
  let r;
  try { r = report(text); }
  catch (e) { console.log(`::warning title=ci-signal-report failed::${String(e && e.message).slice(0, 200)}`); return; }
  console.log(r.text);
  // One annotation per killed test file, so the Actions UI shows the sender without opening the log.
  for (const f of r.files) {
    const who = f.senders.map((s) => `pid ${s.pid} ${s.command || '(unknown)'}`).concat(
      f.calls.map((c) => `${c.call} by pid ${c.sender} ${c.command || '(unknown)'}`)).join('; ') || 'sender not traced';
    console.log(`::warning title=test file killed by ${f.sig}::${(f.command || '').slice(-120)} <- ${who.slice(0, 400)}`);
  }
  if (process.env.GITHUB_STEP_SUMMARY) {
    try { fs.appendFileSync(process.env.GITHUB_STEP_SUMMARY, '### Signal trace (CLI test step)\n\n```\n' + r.text + '\n```\n'); }
    catch { /* a summary is a convenience */ }
  }
}

if (require.main === module) main(process.argv);
module.exports = { parse, report };

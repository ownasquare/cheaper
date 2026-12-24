'use strict';
// A fake OS credential store for tests. Two shapes over one core:
//   createFakeRunner(platform)  an in-memory runner with the store.js `run(cmd, args, opts)` signature, for
//                               in-process tests. It records EVERY call (cmd, args, stdin, opts) so tests can assert
//                               the secret travels on stdin only.
//   installShim(dir, platform)  writes an executable `security` / `secret-tool` into `dir` that runs the same core
//                               against a JSON state file and appends a JSON line per call (argv, the env it
//                               received, stdin) to a log, for tests that run the REAL bin as a child process with
//                               PATH pointing at `dir`.
// The core understands exactly the commands store.js issues and nothing else; an unknown command fails loudly, so a
// change in store.js's command shapes cannot pass silently.

const fs = require('fs');
const path = require('path');

// Split a `security -i` line the way its tokenizer does: whitespace separates, double quotes group, backslash escapes.
function tokenize(line) {
  const out = [];
  let cur = ''; let q = false; let has = false;
  for (let i = 0; i < line.length; i++) {
    const ch = line[i];
    if (ch === '\\' && i + 1 < line.length) { cur += line[++i]; has = true; continue; }
    if (ch === '"') { q = !q; has = true; continue; }
    if (!q && /\s/.test(ch)) { if (has) { out.push(cur); cur = ''; has = false; } continue; }
    cur += ch; has = true;
  }
  if (has) out.push(cur);
  return out;
}

const keyOf = (acct, svc) => acct + '\u0000' + svc;
const ok = (stdout) => ({ status: 0, stdout: stdout || '', stderr: '', error: null });
const bad = (msg, status) => ({ status: status === undefined ? 1 : status, stdout: '', stderr: msg || '', error: null });

// core(platform, state, cmd, args, input, flags) -> result. `state.items` maps key -> secret.
function core(platform, state, cmd, args, input, flags) {
  const f = flags || {};
  if (platform === 'darwin' && cmd === 'security') {
    if (args[0] === 'help') return bad('usage', 2);
    if (args[0] === '-i') {
      let status = 0;
      for (const line of String(input || '').split('\n').filter((l) => l.trim())) {
        const t = tokenize(line);
        if (t[0] !== 'add-generic-password') return bad('unknown interactive command', 1);
        const g = (flag) => { const i = t.indexOf(flag); return i >= 0 ? t[i + 1] : undefined; };
        const a = g('-a'); const s = g('-s'); const w = g('-w');
        if (a === undefined || s === undefined || w === undefined) return bad('bad add', 1);
        if (f.failSave) { status = 0; continue; }          // acknowledge without storing (the lying store)
        if (f.errorSave) return bad('write refused', 45);
        state.items[keyOf(a, s)] = w;
      }
      return ok('');
    }
    if (args[0] === 'find-generic-password') {
      const a = args[args.indexOf('-a') + 1]; const s = args[args.indexOf('-s') + 1];
      const k = keyOf(a, s);
      if (!(k in state.items) || args.indexOf('-w') < 0) return bad('The specified item could not be found in the keychain.', 44);
      return ok(state.items[k] + '\n');
    }
    if (args[0] === 'delete-generic-password') {
      const a = args[args.indexOf('-a') + 1]; const s = args[args.indexOf('-s') + 1];
      if (f.failClear) return ok('');
      delete state.items[keyOf(a, s)];
      return ok('');
    }
    return bad('unknown security command ' + args[0], 99);
  }
  if (platform === 'linux' && cmd === 'secret-tool') {
    const kv = (a) => { const i = a.indexOf('service'); return keyOf(a[i + 3], a[i + 1]); };
    if (args[0] === 'lookup') {
      const k = kv(args.slice(1));
      return k in state.items ? ok(state.items[k]) : bad('', 1);
    }
    if (args[0] === 'store') {
      if (f.errorSave) return bad('Cannot autolaunch D-Bus', 1);
      if (f.failSave) return ok('');
      state.items[kv(args.slice(1))] = String(input || '');
      return ok('');
    }
    if (args[0] === 'clear') {
      if (f.failClear) return ok('');
      delete state.items[kv(args.slice(1))];
      return ok('');
    }
    return bad('unknown secret-tool command', 99);
  }
  return { status: null, stdout: '', stderr: '', error: Object.assign(new Error('spawn ' + cmd + ' ENOENT'), { code: 'ENOENT' }) };
}

function createFakeRunner(platform, flags) {
  const state = { items: {} };
  const calls = [];
  const runner = {
    state, calls, flags: flags || {},
    run(cmd, args, opts) {
      calls.push({ cmd, args: args.slice(), input: opts && opts.input, opts: Object.assign({}, opts) });
      if (platform === 'win32') return runner.runWin(cmd, args, opts);
      return core(platform, state, cmd, args, opts && opts.input, runner.flags);
    },
    // A minimal Windows emulation: decode the -EncodedCommand script and honour save/load/probe.
    runWin(cmd, args, opts) {
      const i = args.indexOf('-EncodedCommand');
      const script = i >= 0 ? Buffer.from(args[i + 1], 'base64').toString('utf16le') : '';
      if (script === 'exit 0') return ok('');
      const m = /-LiteralPath '((?:[^']|'')*)'/.exec(script);
      const file = m ? m[1].replace(/''/g, "'") : null;
      if (script.includes('ConvertFrom-SecureString')) {
        if (runner.flags.errorSave) return bad('denied', 1);
        if (runner.flags.failSave) return ok('');
        fs.writeFileSync(file, 'enc:' + Buffer.from(String(opts.input).trim(), 'utf8').toString('base64') + '\n');
        return ok('');
      }
      if (script.includes('SecureStringToBSTR')) {
        const t = fs.readFileSync(file, 'utf8').trim();
        return t.startsWith('enc:') ? ok(Buffer.from(t.slice(4), 'base64').toString('utf8')) : bad('bad blob', 1);
      }
      return bad('unknown script', 99);
    },
  };
  return runner;
}

// ---- the PATH shim ---------------------------------------------------------------------------------------------
function shimMain(name) {
  const platform = name === 'security' ? 'darwin' : 'linux';
  const statePath = process.env.FAKE_KEYCHAIN_STATE;
  const logPath = process.env.FAKE_KEYCHAIN_LOG;
  let input = '';
  try { input = fs.readFileSync(0, 'utf8'); } catch (e) { input = ''; }
  let state = { items: {} };
  try { state = JSON.parse(fs.readFileSync(statePath, 'utf8')); } catch (e) { /* first call */ }
  const args = process.argv.slice(2);
  const flags = process.env.FAKE_KEYCHAIN_FLAGS ? JSON.parse(process.env.FAKE_KEYCHAIN_FLAGS) : {};
  const r = core(platform, state, name, args, input, flags);
  fs.writeFileSync(statePath, JSON.stringify(state));
  fs.appendFileSync(logPath, JSON.stringify({ name, argv: args, env: process.env, stdin: input }) + '\n');
  process.stdout.write(r.stdout || '');
  process.stderr.write(r.stderr || '');
  process.exit(r.status === null ? 1 : r.status);
}

// Writes the shim for the CURRENT platform into `dir`; returns {dir, statePath, logPath, env} where env is what the
// test must merge into the child's environment. Returns null on a platform with no shim (win32).
function installShim(dir) {
  const platform = process.platform;
  if (platform !== 'darwin' && platform !== 'linux') return null;
  const name = platform === 'darwin' ? 'security' : 'secret-tool';
  fs.mkdirSync(dir, { recursive: true });
  const file = path.join(dir, name);
  fs.writeFileSync(file, `#!${process.execPath}\nrequire(${JSON.stringify(__filename)}).shimMain(${JSON.stringify(name)});\n`, { mode: 0o755 });
  const statePath = path.join(dir, 'state.json');
  const logPath = path.join(dir, 'calls.log');
  const openedPath = path.join(dir, 'opened.log');
  fs.writeFileSync(logPath, '');
  fs.writeFileSync(openedPath, '');
  // Browser launchers are stubbed too, so a regression that reaches `open` / `xdg-open` in a test records the address
  // instead of opening a real browser on the developer's machine.
  for (const opener of ['open', 'xdg-open']) {
    fs.writeFileSync(path.join(dir, opener), `#!${process.execPath}\nrequire('fs').appendFileSync(${JSON.stringify(openedPath)}, process.argv.slice(2).join(' ') + '\\n');\n`, { mode: 0o755 });
  }
  return {
    dir, statePath, logPath, name,
    opens() { return fs.readFileSync(openedPath, 'utf8').split('\n').filter(Boolean); },
    env: { PATH: dir + path.delimiter + process.env.PATH, FAKE_KEYCHAIN_STATE: statePath, FAKE_KEYCHAIN_LOG: logPath },
    calls() { return fs.readFileSync(logPath, 'utf8').split('\n').filter(Boolean).map((l) => JSON.parse(l)); },
    items() { try { return JSON.parse(fs.readFileSync(statePath, 'utf8')).items; } catch (e) { return {}; } },
  };
}

module.exports = { createFakeRunner, installShim, shimMain, tokenize, core, keyOf };

'use strict';

/**
 * stop-trippin — install rules that stop coding agents repeating avoidable mistakes.
 *
 * WHY IT SAVES TOKENS. An agent that assumes instead of checking does the work
 * twice: once wrong, then again after it catches itself. Transcripts are full of
 * the second pass — "I was wrong", "turns out", "actually", "pre-existing". Every
 * one of those is a paid round trip that a five-second check would have avoided.
 *
 * This installs a compact rule set derived from mining real agent transcripts, and
 * writes it into every harness found on the machine, so the guidance is present
 * regardless of which tool the user opens.
 *
 * TWO SEPARATE THINGS, DELIBERATELY:
 *   install  — writes the rules. Safe, idempotent, reversible. In `--all`.
 *   scan     — reads local history to mine NEW patterns. Explicit only, NEVER
 *              part of `--all`, because scanning a machine's chat history is a
 *              much larger blast radius than writing a rule file and should be a
 *              decision the user makes on purpose.
 *
 * Managed by sentinel markers so a re-run replaces its own block and never touches
 * anything a user wrote around it.
 */

const fs = require('fs');
const os = require('os');
const path = require('path');

const START = '<!-- cheaper:stop-trippin:start (managed by `cheaper install stop-trippin` — safe to delete this whole block) -->';
const END = '<!-- cheaper:stop-trippin:end -->';

/**
 * The rule text. Workspace-agnostic on purpose: no project, product, vendor,
 * framework or cloud names, so it is correct in any repository.
 *
 * Derived from mining 2,697 self-correction moments across 62 real agent sessions.
 * The two dominant signals were "pre-existing" (35.3% — an agent deciding whether a
 * failure was its own) and "silently" (23.5%). The rules below target those first.
 */
function ruleBody() {
  return [
    '# Never assume — verify first',
    '',
    'Mistakes that come from assuming instead of checking cost two passes: the wrong work, then',
    'the correction. These checks are cheaper than the rationalisation that skips them.',
    '',
    '## The five shapes almost every avoidable mistake takes',
    '',
    '1. **The claim that ends the work gets the least scrutiny.** "Pre-existing." "Already done."',
    '   "Not my problem." "Out of scope." The sentence that lets you stop is the one to distrust.',
    '2. **A green result is evidence about the object the check inspected** — which is usually not',
    '   the artifact you ship. A mock, a stale build, an empty run, the wrong environment.',
    '3. **Acknowledgement is not effect.** Exit 0, HTTP 200, "Active", a name in a list. None of',
    '   those is the state you wanted. Read the state back.',
    '4. **Absence is a property of your query until you enumerate.** "There is no X" almost always',
    '   means "my search did not match".',
    '5. **State moves under you.** Other processes, other sessions, other people. An observation',
    '   older than the current turn is a hypothesis.',
    '',
    '## Before claiming a cause, a correlation, or a counterfactual',
    '',
    'This applies to "X broke Y", "these failures are pre-existing", "my change fixed it", "it',
    'would have worked if". Complete these before the claim leaves your session:',
    '',
    '1. **Write the claim down verbatim.** An unwritten claim cannot be checked against evidence.',
    '2. **Split observed from inferred, quoting real output.** Observed = a line you can paste,',
    '   with the command that produced it. Anything else is inference and must be labelled so.',
    '3. **Prove the instrument measured the subject.** Did the run execute anything (suites > 0 AND',
    '   tests > 0, your file named in the output)? Is a mock standing between the assertion and the',
    '   code? Is the artifact you tested the artifact that runs?',
    '4. **Establish a control and prove it is one.** Reproduce the symptom at a state WITHOUT your',
    '   change, then verify the change is really absent there.',
    '5. **Run the same experiment on both sides** — same paths, same flags, same environment.',
    '6. **Compare identities, not counts.** Equal failure counts with different names is a',
    '   regression wearing a disguise.',
    '7. **State what would falsify you, then go look for it.**',
    '8. **Publish with the evidence attached.** No control run means you write "unverified", never',
    '   "pre-existing".',
    '',
    'Topical distance is not causal distance. "I changed A, these failures are about B" is not an',
    'argument — shared fixtures, added exports and module-level side effects reach files your diff',
    'never names.',
    '',
    '## Trigger index',
    '',
    '| When you are about to… | Do this first |',
    '| --- | --- |',
    '| say a failure is "pre-existing" or "unrelated" | Run it at a state without your change. No control run means write "unverified". |',
    '| call something a bug | State in ONE sentence why it was built that way, sourced from a comment, a test, or history. |',
    '| change a file to match a pattern you inferred | Survey the siblings. If most do it the other way, you are the outlier. |',
    '| say "there is no X" | Enumerate. Read the whole small file. Otherwise say "my search did not match". |',
    '| quote a passing test as proof | Break the thing on purpose and confirm the named test goes red. Then restore. |',
    '| trust a search that returned zero | Re-run with a positive control — search for something you KNOW is there. If the control also returns zero, your query is broken. |',
    '| act on a returned 200 / exit 0 | Read the state back. Acknowledgement is not effect. |',
    '| change a shared helper | List its callers with a search. Never from memory. |',
    '| act on something you observed earlier | Re-verify. The tree moves. |',
    '| trust what another agent or a document told you | Treat it as a lead, not a finding — especially before deleting anything. |',
    '| delete, revert, force-push or overwrite | Highest bar. Establish the control first. Read the target first. |',
    '| report work as done | Say exactly what you ran and what it covered. Name what you did NOT verify. |',
    '',
    '## Searching without fooling yourself',
    '',
    '- **A truncated or timed-out search is a FAILED search, not an empty one.** Report it unrun.',
    '- **Never end an existence check with a `head`/`tail`/limited read.** Those can confirm',
    '  presence; they can never prove absence.',
    '- **Watch shell quoting.** An unquoted pattern containing `$`, `{` or `:` can be mangled by the',
    '  shell so a present thing looks absent. Single-quote patterns; re-run any surprising zero.',
    '- **Case matters when claiming absence.** Search case-insensitively before concluding.',
    '- **Search for the capability, not a filename you invented.** Grep an exported symbol or a',
    '  route string. A filename you guessed cannot prove anything.',
    '- **Never grep a build artifact for source identifiers** — bundlers rename them. Search for a',
    '  string literal instead.',
    '- **Enumerate the search roots before filtering them.** State how many paths you searched.',
    '',
    '## Half-built conventions',
    '',
    'A convention with two halves shipped as one half is a silent failure by construction, and the',
    'tests stay green because the missing half is what would have read the data. Before calling a',
    'conventional pattern done, name both ends and check both exist. If you cannot name the other',
    'half, you have not finished it.',
    '',
    '## Reporting',
    '',
    'Separate what you read from what you inferred. Scope every claim to what your check actually',
    'covered. When corrected, verify the correction too, then fix it plainly and move on.',
  ].join('\n');
}

/** Cursor consumes .mdc with frontmatter; everything else reads plain markdown. */
function mdcBody(thrift) {
  return [
    '---',
    'description: Never assume — verify first. The five shapes of avoidable agent error, a protocol for causal claims, and a trigger index.',
    'alwaysApply: true',
    '---',
    '',
    blockBody(thrift),
  ].join('\n');
}

// Inside the managed block when the person chose --thrift, so that a later install keeps the choice.
// A block with the thrift section and without this mark is from before it was a choice: an install removes it.
const THRIFT_MARK = '<!-- cheaper:thrift chosen with `cheaper stop-trippin --thrift`; `--no-thrift` removes it -->';

/**
 * Token-thrift guidance, written only when asked for (`--thrift`): it asks the model to read,
 * write and think less, which can lower the quality of answers (spec 007 FR-019). For harnesses that have no hooks (Codex, Cursor, Copilot,
 * Gemini, Grok, OpenCode, PI.dev). Claude Code gets the same guidance from the
 * Cheaper plugin's skill, policy and hooks, so its rules file does NOT carry this
 * section: ~/.claude/rules/*.md loads on every request, and a second copy there
 * would cost tokens on every turn for nothing. Kept short for the same reason;
 * cli/test/thrift_budget.test.js fails if it grows past its token budget.
 */
function thriftBody() {
  return [
    '# Spend fewer tokens',
    '',
    'Output costs about 5x input, and every turn re-sends the whole context.',
    '',
    '- Answer in the fewest words that are complete. No preamble, recap or restated question; one answer, not alternatives.',
    '- Edit with targeted diffs. Never rewrite whole files or echo code the user already has. Write minimal code.',
    '- Read line ranges or one function, not whole files. Filter logs to the error lines. Use quiet flags.',
    '- Run independent tool calls together in one turn. Do deterministic work (search, count, sort) in code.',
    '- Never poll whether background work is done. Fix a failing call instead of repeating it.',
    '- Delegate only when the helper\'s private reading outweighs the brief and its result. Brief in a few lines, size its model to the task, and ask for conclusions, not dumps.',
    '- Use a lower effort or thinking setting for mechanical work. Plan with a strong model, then execute with a cheap one.',
    '- When the context gets long, summarise or compact at a natural break. Start a fresh session for a new task.',
    '- Keep always-loaded instruction files short. Turn off tool servers you do not use; each one adds its schemas to every request.',
  ].join('\n');
}

/** What the plain-markdown and .mdc targets carry: the rules, plus the thrift section if it was chosen. */
function blockBody(thrift) {
  return thrift ? ruleBody() + '\n\n' + THRIFT_MARK + '\n' + thriftBody() : ruleBody();
}

/** Did this file's own managed block choose thrift? Text outside Cheaper's markers never counts. */
function choseThrift(t) {
  if (t.format === 'own') return false;
  let existing;
  try { existing = fs.readFileSync(t.file, 'utf8'); } catch (_) { return false; }
  if (t.format === 'mdc') return existing.includes(THRIFT_MARK);
  const range = managedBlockRange(existing);
  return !!range && existing.slice(range.startIndex, range.endIndex).includes(THRIFT_MARK);
}

/**
 * Where each harness reads always-on guidance from.
 *
 * `home` is a parameter rather than a module constant so tests can point the whole
 * table at a temporary directory. (The sibling tagline installer captures
 * os.homedir() once at module load, which makes it untestable against a fake home.)
 */
function targets(home) {
  const base = home || os.homedir();
  return [
    { key: 'claude', label: 'Claude Code', file: path.join(base, '.claude', 'rules', 'never-assume-verify-first.md'), probe: path.join(base, '.claude'), format: 'own' },
    { key: 'cursor', label: 'Cursor', file: path.join(base, '.cursor', 'rules', 'never-assume-verify-first.mdc'), probe: path.join(base, '.cursor'), format: 'mdc' },
    { key: 'codex', label: 'Codex CLI', file: path.join(base, '.codex', 'AGENTS.md'), probe: path.join(base, '.codex'), format: 'md' },
    { key: 'grok', label: 'Grok CLI', file: path.join(base, '.grok', 'AGENTS.md'), probe: path.join(base, '.grok'), format: 'md' },
    { key: 'copilot', label: 'GitHub Copilot CLI', file: path.join(base, '.copilot', 'AGENTS.md'), probe: path.join(base, '.copilot'), format: 'md' },
    { key: 'gemini', label: 'Gemini CLI', file: path.join(base, '.gemini', 'GEMINI.md'), probe: path.join(base, '.gemini'), format: 'md' },
    { key: 'opencode', label: 'OpenCode CLI', file: path.join(base, '.config', 'opencode', 'AGENTS.md'), probe: path.join(base, '.config', 'opencode'), format: 'md' },
    { key: 'pi', label: 'PI.dev CLI', file: path.join(base, '.pi', 'AGENTS.md'), probe: path.join(base, '.pi'), format: 'md' },
  ];
}

/**
 * Replace ONLY our own sentinel block, leaving everything a user wrote intact.
 *
 * A malformed or duplicate marker set is deliberately NOT guessed at. Pairing the
 * first start with a later appended end is how a second reinstall can eat user text.
 * Refuse without writing instead; the file remains recoverable exactly as it was.
 */
function managedBlockRange(existing) {
  const positions = (marker) => {
    const out = [];
    let from = 0;
    while (from <= existing.length) {
      const at = existing.indexOf(marker, from);
      if (at === -1) break;
      out.push(at);
      from = at + marker.length;
    }
    return out;
  };
  const starts = positions(START);
  const ends = positions(END);
  if (!starts.length && !ends.length) return null;
  if (starts.length !== 1 || ends.length !== 1 || ends[0] <= starts[0]) {
    throw new Error(
      'malformed managed block: expected exactly one start marker followed by exactly one end marker; file left unchanged',
    );
  }
  return { startIndex: starts[0], endIndex: ends[0] };
}

function upsertMdBlock(file, body) {
  let existing = '';
  try {
    existing = fs.readFileSync(file, 'utf8');
  } catch (_) {
    existing = '';
  }
  const block = START + '\n\n' + body + '\n\n' + END;
  const range = managedBlockRange(existing);

  let next;
  if (range) {
    next = existing.slice(0, range.startIndex) + block + existing.slice(range.endIndex + END.length);
  } else {
    const prefix = existing.trim() ? existing.replace(/\s*$/, '') + '\n\n' : '';
    next = prefix + block + '\n';
  }
  fs.mkdirSync(path.dirname(file), { recursive: true });
  fs.writeFileSync(file, next);
  return true;
}

/** Formats where we own the whole file can just be overwritten. */
function writeOwnedFile(file, body) {
  fs.mkdirSync(path.dirname(file), { recursive: true });
  fs.writeFileSync(file, body.replace(/\s*$/, '') + '\n');
  return true;
}

// thrift: true or false is the person's choice now; undefined keeps what the file already has.
function writeTarget(t, thrift) {
  if (t.format === 'own') return writeOwnedFile(t.file, ruleBody());
  const want = thrift === undefined ? choseThrift(t) : thrift;
  if (t.format === 'mdc') return writeOwnedFile(t.file, mdcBody(want));
  return upsertMdBlock(t.file, blockBody(want));
}

function removeTarget(t) {
  if (t.format === 'mdc' || t.format === 'own') {
    try {
      fs.unlinkSync(t.file);
      return true;
    } catch (_) {
      return false;
    }
  }
  let existing;
  try {
    existing = fs.readFileSync(t.file, 'utf8');
  } catch (_) {
    return false;
  }
  const range = managedBlockRange(existing);
  if (!range) return false;
  const next = (existing.slice(0, range.startIndex) + existing.slice(range.endIndex + END.length))
    .replace(/\n{3,}/g, '\n\n')
    .replace(/^\s+/, '');
  fs.writeFileSync(t.file, next);
  return true;
}

function selectTargets(argv, home) {
  const all = targets(home);
  const harnessIndex = argv.indexOf('--harness');
  if (harnessIndex !== -1) {
    if (argv.includes('--all-harnesses')) {
      throw new Error('--harness cannot be combined with --all-harnesses');
    }
    const raw = argv[harnessIndex + 1];
    if (!raw || String(raw).startsWith('-')) {
      throw new Error('--harness requires a value');
    }
    const wanted = String(raw).toLowerCase();
    const chosen = all.filter((t) => t.key === wanted);
    if (!chosen.length) {
      throw new Error('unknown harness "' + wanted + '"; known: ' + all.map((t) => t.key).join(', '));
    }
    return chosen;
  }
  if (argv.includes('--all-harnesses')) return all;
  // Default: only harnesses actually present on this machine.
  return all.filter((t) => {
    try {
      return fs.existsSync(t.probe);
    } catch (_) {
      return false;
    }
  });
}

function apply(argv, home) {
  const args = Array.isArray(argv) ? argv : [];
  const remove = args.includes('--remove') || args.includes('--uninstall');
  const chosen = selectTargets(args, home);
  const thrift = args.includes('--no-thrift') ? false : args.includes('--thrift') ? true : undefined;
  const results = [];

  for (const t of chosen) {
    try {
      const changed = remove ? removeTarget(t) : writeTarget(t, thrift);
      results.push({ key: t.key, label: t.label, file: t.file, ok: true, changed });
    } catch (error) {
      results.push({
        key: t.key,
        label: t.label,
        file: t.file,
        ok: false,
        changed: false,
        error: error && error.message ? error.message : 'failed',
      });
    }
  }

  return {
    remove,
    chosen: chosen.length,
    changed: results.filter((r) => r.changed).length,
    failed: results.filter((r) => !r.ok).length,
    results,
  };
}

function inspectTarget(t) {
  let existing;
  try {
    existing = fs.readFileSync(t.file, 'utf8');
  } catch (_) {
    return { key: t.key, label: t.label, file: t.file, installed: false, state: 'absent' };
  }
  try {
    if (t.format === 'own') {
      const expected = ruleBody().replace(/\s*$/, '') + '\n';
      return { key: t.key, label: t.label, file: t.file, installed: existing === expected, state: existing === expected ? 'current' : 'stale' };
    }
    if (t.format === 'mdc') {
      const expected = mdcBody(choseThrift(t)).replace(/\s*$/, '') + '\n';
      return { key: t.key, label: t.label, file: t.file, installed: existing === expected, state: existing === expected ? 'current' : 'stale' };
    }
    const range = managedBlockRange(existing);
    if (!range) return { key: t.key, label: t.label, file: t.file, installed: false, state: 'absent' };
    const actual = existing.slice(range.startIndex, range.endIndex + END.length);
    const expected = START + '\n\n' + blockBody(choseThrift(t)) + '\n\n' + END;
    return { key: t.key, label: t.label, file: t.file, installed: actual === expected, state: actual === expected ? 'current' : 'stale' };
  } catch (error) {
    return {
      key: t.key,
      label: t.label,
      file: t.file,
      installed: false,
      state: 'malformed',
      error: error && error.message ? error.message : 'malformed managed block',
    };
  }
}

function status(home) {
  const states = selectTargets([], home).map(inspectTarget);
  return {
    installed: states.length > 0 && states.every((s) => s.installed),
    targets: states,
  };
}

const THRIFT_WARNING = 'Warning: "Spend fewer tokens" asks Codex, Cursor, Copilot, Gemini, Grok, OpenCode and Pi for '
  + 'shorter answers, less reading and less effort. Answers can be worse. Remove it: cheaper stop-trippin --no-thrift';

function run(argv, home) {
  let outcome;
  try {
    outcome = apply(argv, home || null);
  } catch (error) {
    console.log('stop-trippin: ' + (error && error.message ? error.message : 'invalid arguments'));
    process.exitCode = 1;
    return 1;
  }

  if (!outcome.chosen) {
    console.log('stop-trippin: no supported harness found on this machine — nothing to do.');
    console.log('  (use --all-harnesses to write for every known harness anyway)');
    return 0;
  }

  for (const r of outcome.results) {
    if (!r.ok) {
      console.log('  ! ' + r.label + ': ' + r.error);
      continue;
    }
    const verb = outcome.remove ? (r.changed ? 'removed  ' : 'absent   ') : 'installed';
    console.log('  ' + verb + ' ' + r.label + '  (' + r.file + ')');
  }

  if (outcome.remove) {
    console.log('stop-trippin: removed from ' + outcome.changed + ' harness(es).');
  } else {
    console.log('stop-trippin: rules installed for ' + outcome.changed + ' harness(es).');
    console.log('  Re-run any time; it replaces its own managed block and leaves your text alone.');
    if (argv && argv.includes('--thrift') && !argv.includes('--no-thrift')) console.log('  ' + THRIFT_WARNING);
    console.log('  To mine THIS machine for new patterns: cheaper stop-trippin scan');
  }
  if (outcome.failed) {
    console.log('stop-trippin: failed for ' + outcome.failed + ' harness(es); failed files were left unchanged.');
    process.exitCode = 1;
    return 1;
  }
  return 0;
}


// ---------------------------------------------------------------------------
// scan — mine THIS machine's own agent history for new trip-over patterns.
//
// EXPLICIT ONLY. Never part of `install --all`: reading local history is a much
// larger blast radius than writing a rule file, and that has to be the user's
// decision.
//
// SANITIZED STRUCTURALLY. Transcripts replay whole tool outputs, which is where
// credentials live -- a bearer token, a key, a connection string some command
// printed months ago. Tool-call inputs and tool-result bodies are dropped
// WHOLESALE, by shape; this never inspects a payload and judges it safe. Only
// assistant/user narrative survives, which is also the only place a
// self-correction is written. Credential-shaped strings are then redacted from
// those survivors, and every emitted string is length-capped.
// ---------------------------------------------------------------------------

const REDACTIONS = [
  [/-----BEGIN[^-]{0,80}-----[\s\S]*?-----END[^-]{0,80}-----/gi, '[redacted-pem]'],
  [/-----(?:BEGIN|END)[^-\n]{0,80}-----/gi, '[redacted-pem-marker]'],
  [/\beyJ[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}\b/g, '[redacted-jwt]'],
  [/\b(?:sk|pk|rk)_(?:live|test)_[A-Za-z0-9]{8,}\b/g, '[redacted-vendor-key]'],
  [/\b(?:ghp|gho|ghu|ghs|ghr|github_pat)_[A-Za-z0-9_]{16,}\b/g, '[redacted-scm-token]'],
  [/\bxox[abposr]-[A-Za-z0-9-]{10,}\b/g, '[redacted-chat-token]'],
  [/\bAKIA[0-9A-Z]{16}\b/g, '[redacted-cloud-key-id]'],
  [/\bAIza[0-9A-Za-z_-]{35}\b/g, '[redacted-cloud-key]'],
  // An identifier ENDING in a sensitive word: \btoken\b does NOT match inside
  // SOME_API_TOKEN, because '_' is a word character.
  [/\b[A-Za-z0-9_]*(?:bearer|authorization|api[-_]?key|token|secret|password|passphrase|credential)[A-Za-z0-9_]*\s*[:=]\s*["']?[A-Za-z0-9_\-.\/+=]{8,}["']?/gi,
    '[redacted-credential-assignment]'],
  [/\b[0-9a-fA-F]{40,}\b/g, '[redacted-hex]'],
  [/\b[A-Za-z0-9+/]{60,}={0,2}\b/g, '[redacted-blob]'],
  [/\b[a-z][a-z0-9+.-]*:\/\/[^\s:@/]{1,64}:[^\s@/]{1,128}@/g, '[redacted-conn-credentials]@'],
  [/\b[\w.+-]+@[\w-]+\.[\w.]{2,}\b/g, '[redacted-email]'],
];

const MARKERS = /\b(i was wrong|you'?re right|my mistake|i mis(?:read|took|understood)|turns? out|actually|correction|i assumed|assumption|incorrectly|that was wrong|not a (?:bug|defect)|by design|pre-?existing|refuted|overstated|i should have|false (?:positive|green)|measured the wrong|does not actually|never actually|silently|without checking|root cause|regression)\b/i;

const MAX_PARAGRAPH = 1200;

function redact(text) {
  let out = String(text || '');
  for (const [pattern, replacement] of REDACTIONS) out = out.replace(pattern, replacement);
  return out;
}

/** ONLY assistant/user narrative. Tool payloads dropped by SHAPE, never inspected. */
function narrativeFrom(record) {
  const out = [];
  let message = record && record.message;
  if (!message && record && record.type === 'response_item' &&
      record.payload && record.payload.type === 'message') {
    message = record.payload;
  }
  if (!message || typeof message !== 'object') return out;
  if (message.role !== 'assistant' && message.role !== 'user') return out;
  const content = message.content;
  if (typeof content === 'string') return [content];
  if (!Array.isArray(content)) return out;
  for (const block of content) {
    if (!block || typeof block !== 'object') continue;
    // DROPPED unconditionally: tool_use, tool_result, image, document, unknown.
    if (block.type === 'text' || block.type === 'input_text' || block.type === 'output_text')
      out.push(block.text || '');
    else if (block.type === 'thinking') out.push(block.thinking || '');
  }
  return out;
}

function scanTranscript(file, seen, found, cap) {
  let raw;
  try {
    raw = fs.readFileSync(file, 'utf8');
  } catch (_) {
    return;
  }
  for (const line of raw.split('\n')) {
    if (!line.trim()) continue;
    let record;
    try {
      record = JSON.parse(line);
    } catch (_) {
      continue;
    }
    for (const text of narrativeFrom(record)) {
      for (const para of String(text).split(/\n\s*\n/)) {
        const trimmed = para.trim();
        if (!trimmed || !MARKERS.test(trimmed)) continue;
        const clean = redact(trimmed).slice(0, MAX_PARAGRAPH);
        const key = clean.slice(0, 180);
        if (seen.has(key)) continue;
        seen.add(key);
        found.push(clean);
        if (found.length >= cap) return;
      }
    }
  }
}

function transcriptFiles(root, limit) {
  const out = [];
  const stack = [root];
  while (stack.length && out.length < limit) {
    const dir = stack.pop();
    let entries;
    try {
      entries = fs.readdirSync(dir, { withFileTypes: true });
    } catch (_) {
      continue;
    }
    for (const entry of entries) {
      const full = path.join(dir, entry.name);
      if (entry.isDirectory()) stack.push(full);
      else if (entry.name.endsWith('.jsonl')) out.push(full);
      if (out.length >= limit) break;
    }
  }
  return out;
}

function historyRoots(home) {
  const base = home || os.homedir();
  return [
    path.join(base, '.claude', 'projects'),
    path.join(base, '.codex', 'sessions'),
    path.join(base, '.grok'),
    path.join(base, '.copilot'),
    path.join(base, '.config', 'opencode'),
  ].filter((p) => {
    try { return fs.existsSync(p); } catch (_) { return false; }
  });
}

function scan(argv, home) {
  const args = Array.isArray(argv) ? argv : [];
  const asJson = args.includes('--json');
  const cap = 4000;
  const seen = new Set();
  const found = [];
  const roots = historyRoots(home);

  if (!roots.length) {
    console.log('stop-trippin scan: no agent history found on this machine.');
    return 0;
  }
  for (const root of roots) {
    for (const file of transcriptFiles(root, 3000)) {
      scanTranscript(file, seen, found, cap);
      if (found.length >= cap) break;
    }
  }

  if (asJson) {
    console.log(JSON.stringify({ roots, items: found.length, findings: found }, null, 1));
    return 0;
  }

  console.log('stop-trippin scan: ' + found.length + ' self-correction moments across ' +
    roots.length + ' history root(s).');
  console.log('  Every one is a place an agent assumed, was wrong, and paid to redo the work.');
  const tally = {};
  for (const item of found) {
    const m = item.match(MARKERS);
    if (m) {
      const k = m[0].toLowerCase();
      tally[k] = (tally[k] || 0) + 1;
    }
  }
  const top = Object.entries(tally).sort((a, b) => b[1] - a[1]).slice(0, 8);
  for (const [signal, n] of top) {
    console.log('    ' + String(n).padStart(5) + '  ' + signal);
  }
  console.log('');
  console.log('  Re-run with --json and hand the output to an agent:');
  console.log('    "Cluster these by the KIND of mistake, not the topic. For each cluster give the');
  console.log('     shape, a proving quote, the TRIGGER situation, and a concrete preventive check."');
  console.log('  Then extend your harness rules with what it finds.');
  return 0;
}

module.exports = {
  START,
  END,
  ruleBody,
  mdcBody,
  thriftBody,
  THRIFT_MARK,
  THRIFT_WARNING,
  blockBody,
  targets,
  selectTargets,
  managedBlockRange,
  upsertMdBlock,
  writeOwnedFile,
  writeTarget,
  removeTarget,
  apply,
  inspectTarget,
  status,
  run,
  scan,
  redact,
  narrativeFrom,
  historyRoots,
};

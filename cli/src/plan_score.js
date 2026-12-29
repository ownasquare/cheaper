'use strict';
// `cheaper plan-score <feature-dir>`: a score from 0 to 1 for a Spec Kit plan (spec.md, plan.md, tasks.md),
// with a finding for every point lost. It checks that things are written down, not that they are right.
// The grammar is specs/011-spend-notices/spec.md "Scoring rules"; the weights and 0.80 are `proposed`.
// Reads only; no network; the same files give the same bytes. Findings hold ids and fixed wording, never
// text from the documents. All patterns are linear.

const fs = require('fs');
const path = require('path');

const SCHEMA = 'cheaper.plan_score/1';
const DEFAULT_MIN = 0.8;
const MAX_FILE = 2 * 1024 * 1024;
const MAX_RANGE = 200;
const FILES = { spec: 'spec.md', plan: 'plan.md', tasks: 'tasks.md' };
const WEIGHTS = { criteria: 0.25, traceability: 0.25, scenarios: 0.15, files_tests: 0.25, open: 0.10 };

const WORDS = {
  missing_file: 'a required file is missing',
  no_criteria: 'no success criteria (- **SC-001** ...) in spec.md',
  criterion_not_measurable: 'the success criterion has no number or code span',
  no_requirements: 'no requirements (- **FR-001** ...) in spec.md',
  requirement_uncovered: 'no task or table row in tasks.md covers the requirement',
  no_scenarios: 'no Given, When, Then scenario in spec.md',
  story_without_scenario: 'the user story has no Given, When, Then scenario',
  no_tasks: 'no tasks (- [ ] T001 ...) in tasks.md',
  task_no_file: 'the task names no file path',
  task_no_test: 'the task names no test path and no "Test: N/A (reason)"',
  open_clarification: 'a [NEEDS CLARIFICATION] marker is still open',
};

// Fenced code and HTML comments become blank text; the line count stays.
function clean(text) {
  const out = [];
  let fence = '';
  let comment = false;
  for (const line of String(text).split(/\r?\n/)) {
    if (fence) {
      const m = line.match(/^\s*(```+|~~~+)\s*$/);
      if (m && m[1][0] === fence[0] && m[1].length >= fence.length) fence = '';
      out.push('');
      continue;
    }
    if (!comment) {
      const m = line.match(/^\s*(```+|~~~+)(.*)$/);
      // A backtick fence's info string holds no backtick: ```x``` at the start of a line is a code span.
      if (m && !(m[1][0] === '`' && m[2].includes('`'))) { fence = m[1]; out.push(''); continue; }
    }
    let kept = '';
    let i = 0;
    while (i < line.length) {
      if (comment) {
        const end = line.indexOf('-->', i);
        if (end === -1) { i = line.length; } else { comment = false; i = end + 3; }
        continue;
      }
      const open = line.indexOf('<!--', i);
      const tick = line.indexOf('`', i);
      if (tick !== -1 && (open === -1 || tick < open)) {
        const close = line.indexOf('`', tick + 1);
        const to = close === -1 ? tick + 1 : close + 1;
        kept += line.slice(i, to);
        i = to;
      } else if (open !== -1) {
        kept += line.slice(i, open);
        comment = true;
        i = open + 4;
      } else {
        kept += line.slice(i);
        i = line.length;
      }
    }
    out.push(kept);
  }
  return out;
}

// An item is its first line plus the indented lines below it.
function items(lines, head) {
  const found = [];
  for (let i = 0; i < lines.length; i++) {
    const m = lines[i].match(head);
    if (!m) continue;
    let text = lines[i];
    for (let j = i + 1; j < lines.length; j++) {
      if (/^\s+\S/.test(lines[j])) text += '\n' + lines[j];
      else if (lines[j].trim()) break;
    }
    found.push({ m, text, line: i + 1 });
  }
  return found;
}

const key = (prefix, n, suffix) => prefix + Number(n) + (suffix || '');

// Every id of one prefix that a text names, a range `FR-001 to FR-004` included.
function idsIn(text, prefix) {
  const out = new Set();
  const range = new RegExp(prefix + '-?(\\d+)(?:\\*\\*)?\\s+to\\s+(?:\\*\\*)?' + prefix + '-?(\\d+)', 'g');
  let m;
  while ((m = range.exec(text))) {
    const lo = Number(m[1]);
    const hi = Math.min(Number(m[2]), lo + MAX_RANGE - 1);
    for (let n = lo; n <= hi; n++) out.add(prefix + n);
  }
  const single = new RegExp('\\b' + prefix + '-?(\\d+)([a-z])?\\b', 'g');
  while ((m = single.exec(text))) out.add(key(prefix, m[1], m[2]));
  return out;
}

const unticked = (text) => text.replace(/`[^`]*`/g, ' ');
const noIds = (text) => text.replace(/\b(?:FR|SC|US|T)-?\d+[a-z]?\b/g, ' ');

// Given, then When, then Then, in that order.
function hasScenario(text) {
  let at = 0;
  for (const word of [/\b(?:Given|GIVEN)\b/g, /\b(?:When|WHEN)\b/g, /\b(?:Then|THEN)\b/g]) {
    word.lastIndex = at;
    if (!word.exec(text)) return false;
    at = word.lastIndex;
  }
  return true;
}

const EXT = /\.(?:js|mjs|cjs|ts|tsx|jsx|py|md|json|html|css|sh|yml|yaml|toml|go|rs|swift|sql)$/;
function filePaths(text) {
  const words = text.replace(/N\/A/g, ' ').match(/[\w./-]+/g) || [];
  return words.map((w) => w.replace(/\.+$/, '')).filter((w) => /[\w.-]\/[\w.-]/.test(w) || EXT.test(w));
}
const isTestPath = (p) => /(?:^|\/)tests?\/|\.test\.|\.spec\.|test_|_test\./.test(p);
const testNotApplicable = (text) => /Test:\s*N\/A\s*\([^)\n]+\)/.test(text);

const ratio = (met, total) => (total ? met / total : 0);
const roundDown = (x) => Math.floor(x * 100 + 1e-9) / 100;

function score(docs, min) {
  const floor = min === undefined ? DEFAULT_MIN : min;
  const findings = [];
  const add = (code, id, file, line) => findings.push({ code, id, file, line, message: WORDS[code] });
  const spec = clean(docs.spec || '');
  const tasks = clean(docs.tasks || '');

  // E: a missing file, or an open marker outside a code span.
  let open = 0;
  for (const k of Object.keys(FILES)) {
    if (docs[k] === null || docs[k] === undefined) { add('missing_file', '', FILES[k], 1); open++; continue; }
    clean(docs[k]).forEach((l, i) => {
      if (unticked(l).includes('[NEEDS CLARIFICATION')) { add('open_clarification', '', FILES[k], i + 1); open++; }
    });
  }

  // A: success criteria.
  const sc = items(spec, /^[-*] (?:\*\*)?(SC-?\d+[a-z]?)(?:\*\*)?(?![\w-])/);
  let measurable = 0;
  for (const it of sc) {
    const rest = noIds(it.text);
    if (/\d/.test(rest) || /`[^`\n]+`/.test(rest)) measurable++;
    else add('criterion_not_measurable', it.m[1], FILES.spec, it.line);
  }
  if (!sc.length) add('no_criteria', '', FILES.spec, 1);

  // B: each requirement in a task, or in a table cell whose next cell names an existing task.
  const taskItems = items(tasks, /^- \[[ xX]\]\s+(?:\*\*)?T(\d+)([a-z])?(?:\*\*)?(?!\w)/);
  const taskIds = new Set(taskItems.map((t) => key('T', t.m[1], t.m[2])));
  const covered = new Set();
  for (const t of taskItems) for (const id of idsIn(t.text, 'FR')) covered.add(id);
  for (const line of tasks) {
    if (!line.startsWith('|')) continue;
    const cells = line.split('|').slice(1);
    for (let i = 0; i + 1 < cells.length; i++) {
      if (![...idsIn(cells[i + 1], 'T')].some((t) => taskIds.has(t))) continue;
      for (const id of idsIn(cells[i], 'FR')) covered.add(id);
    }
  }
  const fr = items(spec, /^[-*] (?:\*\*)?(FR-?(\d+)([a-z])?)(?:\*\*)?(?![\w-])/);
  let traced = 0;
  for (const it of fr) {
    if (covered.has(key('FR', it.m[2], it.m[3]))) traced++;
    else add('requirement_uncovered', it.m[1], FILES.spec, it.line);
  }
  if (!fr.length) add('no_requirements', '', FILES.spec, 1);

  // C: acceptance scenarios per story.
  const stories = [];
  let current = null;
  spec.forEach((l, i) => {
    const h = l.match(/^(#{1,6})\s/);
    if (h) {
      const s = l.match(/^#{2,4}\s.*?\b(?:(?:User )?Story |US)(\d+)\b/);
      if (s && !(current && h[1].length > current.level)) { current = { level: h[1].length, n: Number(s[1]), line: i + 1, text: '' }; stories.push(current); return; }
      if (current && h[1].length <= current.level) current = null;
    }
    if (current) current.text += l + '\n';
  });
  let storied = 0;
  let scenarios;
  if (stories.length) {
    for (const s of stories) {
      if (hasScenario(s.text)) storied++;
      else add('story_without_scenario', 'US' + s.n, FILES.spec, s.line);
    }
    scenarios = ratio(storied, stories.length);
  } else {
    scenarios = hasScenario(spec.join('\n')) ? 1 : 0;
    if (!scenarios) add('no_scenarios', '', FILES.spec, 1);
  }

  // D: each task names a file and a test.
  let withFile = 0;
  let withTest = 0;
  for (const t of taskItems) {
    const id = 'T' + t.m[1] + (t.m[2] || '');
    const paths = filePaths(t.text);
    if (paths.length) withFile++;
    else add('task_no_file', id, FILES.tasks, t.line);
    if (paths.some(isTestPath) || testNotApplicable(t.text)) withTest++;
    else add('task_no_test', id, FILES.tasks, t.line);
  }
  if (!taskItems.length) add('no_tasks', '', FILES.tasks, 1);

  const components = {
    criteria: ratio(measurable, sc.length),
    traceability: ratio(traced, fr.length),
    scenarios,
    files_tests: taskItems.length ? (withFile + withTest) / (2 * taskItems.length) : 0,
    open: open ? 0 : 1,
  };
  const total = roundDown(Object.keys(WEIGHTS).reduce((sum, k) => sum + WEIGHTS[k] * components[k], 0));
  const complete = Object.keys(FILES).every((k) => docs[k] !== null && docs[k] !== undefined);
  return {
    schema: SCHEMA,
    score: total,
    min: floor,
    pass: complete && total >= floor,
    components,
    counts: {
      criteria: sc.length, measurable, requirements: fr.length, covered: traced, stories: stories.length,
      stories_with_scenario: storied, tasks: taskItems.length, tasks_with_file: withFile, tasks_with_test: withTest,
      open,
    },
    findings,
  };
}

const LABELS = {
  criteria: 'A success criteria', traceability: 'B traceability', scenarios: 'C acceptance scenarios',
  files_tests: 'D files and tests', open: 'E nothing open',
};

function render(r) {
  const out = ['Plan score: ' + r.score.toFixed(2) + ' (minimum ' + r.min.toFixed(2) + '): ' + (r.pass ? 'passes' : 'does not pass')];
  for (const k of Object.keys(LABELS)) out.push('  ' + LABELS[k].padEnd(24) + r.components[k].toFixed(2) + '  (weight ' + WEIGHTS[k].toFixed(2) + ')');
  if (r.findings.length) {
    out.push('Findings:');
    for (const f of r.findings) out.push('  ' + f.code + (f.id ? ' ' + f.id : '') + '  ' + f.file + ':' + f.line + '  ' + f.message);
  } else out.push('No findings.');
  out.push('It shows that things are written down, not that they are right.');
  return out.join('\n');
}

const USAGE = 'usage: cheaper plan-score <feature-dir> [--min 0.80] [--json]';

// Exit code: 0 passes, 1 does not, 2 wrong argument or no plan file at all.
function run(argv, io) {
  const say = (io && io.out) || ((s) => console.log(s));
  const fail = (s) => { ((io && io.err) || ((m) => console.error(m)))(s); return 2; };
  let dir = null;
  let min = DEFAULT_MIN;
  let json = false;
  for (let i = 0; i < argv.length; i++) {
    const a = argv[i];
    if (a === '--json') json = true;
    else if (a === '--min' || a.startsWith('--min=')) {
      const raw = a === '--min' ? argv[++i] : a.slice(6);
      min = raw === undefined || raw.trim() === '' ? NaN : Number(raw);
      if (!(min >= 0 && min <= 1)) return fail('--min takes a number from 0 to 1\n' + USAGE);
    } else if (a.startsWith('-') || dir !== null) return fail(USAGE);
    else dir = a;
  }
  if (dir === null) return fail(USAGE);
  const docs = {};
  for (const [k, name] of Object.entries(FILES)) {
    const file = path.join(dir, name);
    let size;
    try { size = fs.statSync(file).size; } catch { docs[k] = null; continue; }
    if (size > MAX_FILE) return fail(name + ' is over 2 MB');
    try { docs[k] = fs.readFileSync(file, 'utf8'); } catch { docs[k] = null; }
  }
  if (Object.values(docs).every((v) => v === null)) return fail('no spec.md, plan.md or tasks.md in that directory\n' + USAGE);
  const r = score(docs, min);
  say(json ? JSON.stringify(r) : render(r));
  return r.pass ? 0 : 1;
}

module.exports = { score, run, roundDown, clean, SCHEMA, WEIGHTS };

# `dict_norm`, layer 1 of the dict-norm set: boundary result, no layer built

Date 2026-12-21. Branch `claude/layer-dict-norm-d29964` (the brief's `layer-dict-norm`). Side session of the dict-norm
dispatcher (board row 85). Spec: `docs/infra-savings/2026-12-21-dict-norm-set-spec.md` section 1. Measured at
`origin/dev` `db770c14518c`. Labels: **observed** = I ran it or read it in git; **inferred** = follows from
observed facts, no control run; **unverified** = not checked.

## 1. Result

**The measured ceiling is zero, and sorting saves nothing while reordering almost every literal, so no layer is built.**
This change adds no `dict_norm.py`, no name in
`layer_kit.LAYERS` and no `features.py` row. It adds the measurement that decided it: `scripts/dict_norm_ceiling.py`,
its known-answer test `cli/assets/gateway/tests/test_dict_norm_ceiling.py`, and this page.

| Spec mechanism (section 1.2) | What was measured | Verdict |
|---|---|---|
| Remove duplicate keys, keep the last | **0 duplicate keys** in 6,571 dict and object literals in the tree (685 with 6 or more keys: 118 Python, 169 JSON, 398 JavaScript). 0 again in 39,361 literals over every committed version of those files. | Saves 0 tokens on this repo's code. The most it could save, at the 95% bound, is about 0.005% of its characters (section 4). |
| Sort the remaining keys | **0 characters gained** on all 434 literals rebuilt in the tree (3,495 over history): sorting permutes the same entries into the same slots. A sort would **reorder 678 of the 680** literals it could sort. | Saves nothing by construction and reorders almost every literal it could touch. Whether a consumer breaks on that is unverified (premise 2). **Do not build it.** |
| Skip under 6 keys, skip "order-sensitive" content | Nothing to skip when nothing is saved. No order-sensitive marker exists (`x-cheaper-literal` is not in the tree: import-prune survey section 2). | Moot. |

The dispatcher's inferred reading (board row 85, survey section 4) held on each point I could measure: sorting saves
nothing, the only saving is duplicates, and none were found. Two of its claims were not established: that sorting
changes meaning (measured only as a reorder rate, premise 2) and that a linter flags duplicates (no lint configuration
in the tree, premise 6). Section 3 lists the checks.

## 2. What I read

Spec `docs/infra-savings/2026-12-21-dict-norm-set-spec.md:22-34` (design, guardrails) and `:106-114` (sequencing,
non-negotiables); survey `2026-12-21-dict-norm-set-survey.md:103-108` (the `dict_norm` premise checks) and sections 1,
1b, 3 and 4. Sibling surveys: setnorm (whole), dict-update (whole), dead-branch sections 3 to 6, import-prune section 1,
net-new section 1 to 3, layers-c sections 3 to 7, step-one section 1 to 2. Spec headings, in two passes: at the
start an unfiltered listing of every `## N.` heading of the 14 `*-set-spec.md` files then on `origin/dev` (my first
attempt, cut off by `head -220`, was discarded); before the PR a keyword-filtered pass (`dict`, `literal`, `key`,
`json`, `object`, `map`, `sort`, `dedup`) over the headings of all 18 `*-spec.md` files at `d7d997984c7d`, which found
the 15th set, the split set, whose headings and dict-pop section I then read in full.

Code (`origin/dev`): `layer_kit.py:43` (`LAYERS`, six names), `:50` (`LATENCY_BUDGET_MS = 200.0`), `:90`
(`layer_mode`), `:230` (`content_text`: only `text` blocks, a `tool_result` contributes nothing), `:262`, `:300`
(`est_tokens`, chars / 3.5 + 1, the only estimator); `more_layers.py:7-14` and `:103` (`apply_more`: no stage rewrites
existing text); `features.py:63` (`Feature`) and `:80` (`FEATURES`); `app.py:1025-1040` (`messages()` reads the body and
parses it once with `json.loads`). The three tests a bare `LAYERS` append breaks: `test_layer_kit.py:30-31`,
`test_features.py:53`, `test_layers_endpoint.py:61` (read, not run).

## 3. Premise checks

1. **Sorting saves nothing (confirmed, by construction and by rebuild).** `scripts/dict_norm_ceiling.py` rebuilds each
   literal it can with its entries permuted into the same slots and compares lengths: **delta 0 on 434 of 434** in the
   tree and **3,495 of 3,495** over history (Python 90 + 344 JavaScript in the tree). A permutation cannot change a
   character count. Tokens: **zero under `est_tokens`**; a real tokenizer is **unverified**, there is none in the
   tree, and a different merge at an entry boundary could move a token or two with no predictable sign.
2. **Sorting reorders almost everything (measured); that this changes meaning is unverified.** A sort would reorder **114 of 115**
   all-string-key Python literals, **168 of 169** JSON objects and **396 of 396** JavaScript literals with 6 or more keys
   in the tree. Over history: 543 of 547, 1,436 of 1,437, 3,435 of 3,435. Whether any consumer depends on that order is
   **unverified**; Python 3.7+ guarantees insertion order and JSON consumers sometimes rely on it.
3. **Duplicates are rare (confirmed: none found).** Tree counts, `origin/dev` `db770c14518c`:

   | kind | files | literals | 6+ keys | duplicate key groups (any size) |
   |---|---|---|---|---|
   | Python (`ast`) | 106 | 2,120 | 118 | 0 |
   | JSON (`object_pairs_hook`) | 14 | 280 | 169 | 0 |
   | JavaScript (Node's bundled acorn 8.14.0, Appendix A) | 102 | 4,171 | 398 | 0 |
   | **all** | **222** | **6,571** | **685** | **0** |

   History (every distinct blob reachable from `origin/dev`: 306 Python, 57 JSON, 374 JavaScript): 39,361 literals,
   5,431 with 6 or more keys, 0 duplicates. **History is versions of the same files, not independent samples**, so it
   says only "no committed version ever had one"; every rate below uses the tree.
   With 0 found in 685 literals at the spec's floor, the one-sided 95% upper bound is 3 / 685 = **0.44%** (rule of
   three; the literals are not fully independent, so it is optimistic). At that rate there would be about 3 duplicate
   entries; an entry is at most a sixth of an average 6+-key literal (about 420 characters), so about 70 characters
   each: roughly 210 characters, about 60 estimated tokens, in 4.4 million characters of code, **about 0.005%**
   (inferred from those counts). That is a bound on committed code in this repo. **Real traffic is unmeasured.**
   "Duplicate" covers the keys the script can compare: string, bytes, number, boolean and `None` constants and bare
   names in Python (by type and value), non-computed identifier, string and number keys in JavaScript, and every key
   in JSON. Tuple, attribute and computed keys are never compared, so a repeat spelled that way is not counted.
4. **"Keep the last occurrence" is ambiguous, and one reading changes behavior (observed).** Python evaluates
   `{"b": 1, "a": 2, "b": 3}` to `{'b': 3, 'a': 2}`: the key keeps its FIRST position and takes the LAST value;
   `json.loads` does the same. Deleting the earlier entry instead gives `['a', 'b']`, a different order. A safe
   dedupe keeps the first slot and moves the last value into it. It may also drop an entry only when its value has no
   side effect: `{"a": f(), "a": 1}` calls `f`, and dropping the first entry skips the call. The script counts that
   apart as `dup_chars` versus `dup_chars_safe`.
5. **A duplicate key is usually a bug, and removing it from the model's view hides it (inferred).** Both copies being
   visible is how the model, or the user, notices.
6. **The linter premise is not established here.** My search of the tree for lint configurations (`eslint`, `ruff`,
   `.flake8`, `pyproject`, `setup.cfg`, `tox.ini`, `.pylintrc`) did not match, and CPython accepts the duplicate
   silently (`python -W error` printed no warning). So duplicates are rare in this repo by measurement, not because a
   linter removes them. (`pyflakes` is not installed, so its rule was not run.)
7. **The request envelope cannot carry a duplicate (observed).** `messages()` parses the body with `json.loads`
   (`app.py:1040`), which keeps the last value, so a duplicate in the envelope is gone before any layer sees it. Only
   a literal inside a text block, a `tool_result` string or code the user pasted can hold one.
8. **File reads are not parseable as sent (observed here, inferred for the harness).** This session's own file reads
   come back as `N<TAB>code`. `ast.parse` on a line-numbered snippet raised `IndentationError` and `json.loads` raised
   `JSONDecodeError`. A layer would be inert on the main source of code unless it stripped and restored the prefix,
   which adds the exact-match hazard below.
9. **The original "remains in the local cache" has no wire path (inferred).** The gateway runs no tool loop: `git grep`
   for `subprocess` in `cli/assets/gateway/app` did not match (control `import json`: 13 files), and board row 68 says
   the same. The model cannot ask a proxy for the original, so a changed view that diverges from the file breaks a later
   exact-match edit and the retry costs more than the saving. Whether a harness does that is **unverified**.

## 4. Measurement

`scripts/dict_norm_ceiling.py` (Python 3, stdlib only, read-only). It counts, never prints a key, a value or a line of
source. `--history` scans every distinct blob in the ref. The Python and JSON half is committed; the JavaScript half
needs Node's internal acorn (`--expose-internals`), so it is Appendix A, not source.

```bash
python3 scripts/dict_norm_ceiling.py --repo . --ref origin/dev
python3 scripts/dict_norm_ceiling.py --repo . --ref origin/dev --history
```

Share of characters inside a 6+-key literal (the most any dict-level layer could ever touch): Python 82,315 of
2,011,000 (**4.09%**), JavaScript 134,343 of 2,396,182 (**5.61%**). Dedupe-only shrinks that by a bound of about 0.005%.

**Instrument checks (observed).** `test_dict_norm_ceiling.py`, 17 tests, every expected value worked out by hand from
the fixture (ten literals A to J, each built to break one rule), including a real temp git repo that exercises the
`rev-list` and `cat-file` path and a check that the JSON output carries no key. Mutation check: one line broken at a
time, the named test must go red (section 7). The JavaScript half was checked on a three-object fixture (a 7-key
object with one duplicate, `alpha: 2`, 10 characters; a sorted 6-key object; `{a: 1, a: 2}`, a duplicate under the
floor) and printed exactly the counts worked out by hand: 3 objects, 2 at the floor, 1 duplicate group at the floor
and 1 below it, 1 sorted, 1 reordered.

**Not measured.** Real harness traffic (no transcripts were read, as instructed); code in other languages (Go maps,
Ruby hashes, YAML, TOML); dict literals inside Markdown fences; whether code a model wrote in a long session repeats a
key more often than committed code does; a real tokenizer.

## 5. Boundary against every sibling that touches a literal

No sibling has landed code: none of `set_norm`, `array_trunc`, `string_intern`, `num_compress`, `dict_expand`,
`dict_update_collapse`, `method_collapse`, `pop_collapse`, `split_collapse`, `const_table`, `regex_simplify`,
`alias_control`, `arg_elide`, `length_prior`, `tokenizer_norm`, `substring_hoist`, `partial_eval`, `dead_code`,
`dead_branch`, `ws_norm` or `dict_norm` exists under `cli/assets/gateway/app` on `origin/dev` `d7d997984c7d` (path
listing; controls `layer_kit.py` and `hoist.py` each matched once). So there is **no shared literal-rewrite helper to
import**, and this lane does not create one: the brief's "the later one imports the first" has no first. The 13 open PRs
when checked (#25, #27 to #38), read by title only and not by code: mostly boundary docs, planners, scorers and shadow
libraries, plus #33 (`diff_context`, a real layer, off by default). No title names a dict or literal edit; the closest in
subject is #34 (`tokenizer_norm`, a whitespace normalizer, shadow only), whose code I did not read.

| Sibling (spec section) | Overlap with this layer | Boundary |
|---|---|---|
| setnorm `set_norm` (section 1) | the twin on set literals | **The arithmetic carries over:** permuting set elements into the same slots gains 0 characters, so its sort saves nothing either. Its dedupe of set literals is **not measured here** (sets, not dicts). |
| dict-update `dict_update_collapse` (section 1) | can create a repeated key in a literal by merging `d.update(...)` calls | It must resolve repeats itself while merging, with the first-slot, last-value rule of premise 4. No `dict_norm` pass will exist to clean up after it. |
| split `pop_collapse` (section 4) | merges runs of `d.pop(...)` into one construction, like `dict_update_collapse` | Removes keys, so it cannot create a repeat; no overlap with a dedupe. |
| dict-expand `dict_expand` (section 1) | expands a comprehension of 5 items or fewer into a literal | A repeated source item would write a repeated key, but its output has 5 items or fewer, below this spec's floor: never reached. |
| array-trunc `array_trunc` (section 1) | truncates long array literals | Different container (arrays, not dicts). Not affected. |
| intern `string_intern` (section 1), `num_compress` (section 3) | rewrite string and number literals in the same blocks | Not affected; they edit values, this edits keys. |
| fragment `ws_norm`, code-text `tokenizer_norm` | text-level normalization of the same blocks | Not affected. |
| dict-norm `arg_elide` (section 5) | edits `tools[].input_schema.properties`, a JSON object | A tool schema has unique keys by construction (parsed by `json.loads`, premise 7). No duplicate to remove. |

## 6. Decision, and what would reopen it

Do not build `dict_norm`. Do not register it. A future owner who wants a dedupe anyway should build **only** the
first-slot, last-value form on JSON and Python literals with side-effect-free dropped values, **never a sort**, scoped to
user `text` and `system` blocks. The reason to do so would be real-traffic evidence, which this page cannot supply: the
measurement is `scripts/dict_norm_ceiling.py` run over a corpus of code the harness actually sent, and that needs a
sanitizer the board has not authorized. No threshold is proposed: with no duplicate observed there is no per-duplicate
saving to price.

## 7. Verification

Tests (explicit path, through heavy-run, `--local`; remote hosts lack pytest):

```bash
HEAVY_RUN_STATE=/Volumes/Harness-Cache/harness/heavy-run python3 /Users/fortunevieyra/Documents/Github/harness-config/common/hooks/heavy-run.py --local --reason dictnorm-ceiling -- /Library/Frameworks/Python.framework/Versions/3.11/bin/python3 -m pytest cli/assets/gateway/tests/test_dict_norm_ceiling.py -q -p no:cacheprovider -rs
```

Observed, four heavy-run runs of this file in order: (1) 79 passed, 1 failed (run together with `test_layer_kit.py`): a
test of mine that searched the JSON output for the bare word `delta`, which is a counter name (`sort_chars_delta`); it
now searches the quoted keys. (2) `17 passed in 0.48s`, before my last test edit (one added assertion in
`test_keep_last_drops_the_earlier_duplicate`). (3) `17 passed in 0.45s`: the mutation driver's control run (no mutation)
on the script and test exactly as committed. (4) A plain rerun on the committed files was still waiting in the
heavy-run line when this page was written; its result is in the PR, not here.

**Mutation check (observed, heavy-run `dictnorm-mutation`).** One exact line of the script broken at a time, the tests
run, the file restored. The control (no change) stayed green with 17 passed; all 12 mutants went red; the script was
restored byte for byte. The mutation driver is a one-off in a scratch folder (it hard-codes this worktree's path), so the
mutants are recorded here instead:

| Mutant (what was broken) | Tests that went red |
|---|---|
| keep the FIRST occurrence (`ix[:-1]` to `ix[1:]`) | `test_keep_last_drops_the_earlier_duplicate`, `test_history_sees_every_distinct_version`, `test_only_dedupes_that_cannot_change_behavior_are_safe`, `test_non_ascii_text_keeps_the_column_arithmetic_honest` |
| Python floor: exactly 6 keys skipped (`<` to `<=`) | 13 tests, among them `test_every_dict_is_found_and_the_floor_is_six_keys` |
| JSON floor: exactly 6 keys skipped | `test_json_sort_counts` |
| key identity ignores the type (`1`, `True`, `1.0` merged) | `test_cross_type_equal_keys_are_counted_and_never_merged`, `test_keep_last_drops_the_earlier_duplicate`, `test_only_dedupes_that_cannot_change_behavior_are_safe` |
| a call counts as side-effect free | `test_only_dedupes_that_cannot_change_behavior_are_safe` |
| a `**` entry counts as safe to dedupe | `test_only_dedupes_that_cannot_change_behavior_are_safe` |
| a comment in a gap counts as a plain gap | `test_plain_gaps_and_commented_gaps_are_told_apart`, `test_sorting_gains_no_characters_when_the_literal_is_rebuilt` |
| nested dict measured by its own end (span union) | `test_characters_in_big_dicts_count_a_nested_dict_once` |
| JSON entry size with 3 separators, not 4 | `test_json_duplicates_are_seen_through_the_pairs_hook`, `test_the_tree_at_a_ref_sees_only_the_current_files`, `test_history_sees_every_distinct_version` |
| zero characters estimated as 1 token | `test_the_token_estimate_is_the_gateways_own` |
| the sort rebuild drops the gaps between entries | `test_sorting_gains_no_characters_when_the_literal_is_rebuilt` |
| text decoded as ASCII (UTF-8 byte offsets mishandled) | `test_non_ascii_text_keeps_the_column_arithmetic_honest` |

The sort-rebuild mutant is the one that matters for the headline: it shows the "0 characters gained" assertion can
fail, so the 0 on 434 and 3,495 literals is a measurement and not a vacuous pass.

## 8. Not verified, and not done

- Real request traffic, real tokens, and any consumer that depends on key order (premise 2).
- Whether a harness exact-match edit breaks on a changed view (premise 9). Moot while nothing edits a view.
- The JavaScript half is not in CI: it needs `--expose-internals` and is Appendix A only.
- CI on this branch: read it on the PR, not here. No layer code means no `LAYERS`, `features.py` or seam change.

## 9. Lock-step status

Issue-reporter, backlog-groomer and sprint-planner: the dispatcher's survey. Dev-implementer: the measurement script.
Reviewer: one advisor read of the transcript stood in (no separate reviewer session). Qa-runner: the tests and the
mutation check above. Reviewer-qa, UAT, auditor and the two plan sub-agents: **not run**, N/A for a measurement with
no product code (recorded as a process deviation on the board). Sprint-reporter: the board row.

## Appendix A. JavaScript half

Measured with Node v20.19.4 and its bundled acorn 8.14.0 (`require('internal/deps/acorn/acorn/dist/acorn')`, reachable
only with `--expose-internals`). Save the block below as `dict_norm_ceiling_js.cjs` outside the repository and run it with
`node --expose-internals dict_norm_ceiling_js.cjs --repo . --ref origin/dev`, adding `--history` for every distinct blob.
Tree counts at `db770c14518c`: 102 files, 0 parse errors, 4,171 object literals, 398 with 6 or more keys, 0 duplicate
groups at any size, 396 with all-literal keys of which 396 would be reordered, 344 rebuilt with a delta of 0 characters,
134,343 of 2,396,182 characters inside a 6+-key literal. History: 374 blobs, 30,566 literals, 3,442 with 6 or more keys,
0 duplicates, 3,125 rebuilt with a delta of 0.

```js
#!/usr/bin/env node
// dict_norm step zero, JavaScript half: object literals in this repo's own JS.
// READ-ONLY. Prints COUNTS only, never a key, a value or a line of source.
// Needs Node's bundled acorn: node --expose-internals dict_norm_ceiling_js.cjs --repo . --ref origin/dev [--history]
'use strict';
const { spawnSync } = require('node:child_process');
const acorn = require('internal/deps/acorn/acorn/dist/acorn');

const MIN_KEYS = 6;
const argv = process.argv.slice(2);
const opt = (n, d) => { const i = argv.indexOf(n); return i < 0 ? d : argv[i + 1]; };
const repo = opt('--repo', '.');
const ref = opt('--ref', 'HEAD');
const history = argv.includes('--history');

function git(args, input) {
  const r = spawnSync('git', ['-C', repo, ...args], { input, maxBuffer: 1 << 30 });
  if (r.status !== 0) throw new Error('git ' + args.join(' ') + ' failed');
  return r.stdout;
}
const estTokens = (c) => Math.floor(Math.max(0, c) / 3.5) + 1;

function pure(n) {
  if (!n) return false;
  switch (n.type) {
    case 'Literal': case 'Identifier': return true;
    case 'TemplateLiteral': return n.expressions.length === 0;
    case 'ArrayExpression': return n.elements.every((e) => e && pure(e));
    case 'ObjectExpression': return n.properties.every((p) => p.type === 'Property' && !p.computed && p.kind === 'init' && !p.method && pure(p.value));
    case 'UnaryExpression': return ['-', '+', '!'].includes(n.operator) && pure(n.argument);
    default: return false;
  }
}
function keyId(p) {
  if (p.computed) return null;
  if (p.key.type === 'Identifier') return p.key.name;
  if (p.key.type === 'Literal' && (typeof p.key.value === 'string' || typeof p.key.value === 'number')) return String(p.key.value);
  return null;
}

function* walk(n) {
  if (!n || typeof n.type !== 'string') return;
  yield n;
  for (const k of Object.keys(n)) {
    const v = n[k];
    if (Array.isArray(v)) { for (const c of v) if (c && typeof c.type === 'string') yield* walk(c); }
    else if (v && typeof v.type === 'string') yield* walk(v);
  }
}

function scan(src) {
  let ast;
  for (const sourceType of ['module', 'script']) {
    try { ast = acorn.parse(src, { ecmaVersion: 'latest', sourceType, allowHashBang: true, allowReturnOutsideFunction: true, allowAwaitOutsideFunction: true }); break; } catch (e) { ast = null; }
  }
  if (!ast) return { parse_error: 1 };
  const o = {}; const add = (k, v = 1) => { o[k] = (o[k] || 0) + v; };
  const spans = [];
  for (const n of walk(ast)) {
    if (n.type !== 'ObjectExpression') continue;
    add('objects');
    const props = n.properties;
    const unpack = props.some((p) => p.type !== 'Property');
    const plain = props.filter((p) => p.type === 'Property');
    if (plain.length < MIN_KEYS) {
      add('objects_lt6');
      const c = {}; let g = 0;
      for (const p of plain) { if (p.kind !== 'init') continue; const id = keyId(p); if (id === null) continue; c[id] = (c[id] || 0) + 1; if (c[id] === 2) g++; }
      add('dup_groups_in_lt6', g);
      continue;
    }
    add('objects_ge6');
    if (unpack) add('ge6_with_spread');
    spans.push([n.start, n.end]);
    const gaps = []; let clean = true;
    for (let i = 0; i < plain.length - 1; i++) {
      const gap = src.slice(plain[i].end, plain[i + 1].start);
      gaps.push(gap);
      if (!/^\s*,\s*$/.test(gap)) clean = false;
    }
    add(clean ? 'ge6_clean_gaps' : 'ge6_gaps_with_comment_or_other');
    const groups = new Map();
    plain.forEach((p, i) => {
      if (p.kind !== 'init') return;
      const id = keyId(p); if (id === null) return;
      if (!groups.has(id)) groups.set(id, []);
      groups.get(id).push(i);
    });
    let anyDup = false;
    for (const [, ix] of groups) {
      if (ix.length < 2) continue;
      anyDup = true;
      add('dup_groups_ge6');
      const dropped = ix.slice(0, -1);
      const chars = dropped.reduce((s, i) => s + (plain[i].end - plain[i].start) + 2, 0);
      add('dup_entries_dropped_any', dropped.length); add('dup_chars_any', chars);
      if (dropped.every((i) => pure(plain[i].value) && !plain[i].method) && clean && !unpack) {
        add('dup_entries_dropped_safe', dropped.length); add('dup_chars_safe', chars);
      }
    }
    if (anyDup) add('objects_ge6_with_dup');
    const ids = plain.map(keyId);
    if (!unpack && ids.every((x) => x !== null) && plain.every((p) => p.kind === 'init')) {
      add('ge6_all_literal_keys');
      const order = ids.map((_, i) => i).sort((a, b) => (ids[a] < ids[b] ? -1 : ids[a] > ids[b] ? 1 : 0));
      if (order.every((v, i) => v === i)) add('ge6_already_sorted'); else add('ge6_sort_would_reorder');
      if (clean && new Set(ids).size === ids.length) {
        let rebuilt = '';
        order.forEach((idx, slot) => { rebuilt += src.slice(plain[idx].start, plain[idx].end); if (slot < plain.length - 1) rebuilt += gaps[slot]; });
        const before = src.slice(plain[0].start, plain[plain.length - 1].end);
        add('sort_rebuilt'); add('sort_chars_delta', rebuilt.length - before.length);
      }
    }
  }
  spans.sort((a, b) => a[0] - b[0]);
  let merged = 0, cs = null, ce = null;
  for (const [s, e] of spans) { if (ce === null || s > ce) { if (ce !== null) merged += ce - cs; cs = s; ce = e; } else ce = Math.max(ce, e); }
  if (ce !== null) merged += ce - cs;
  add('chars_in_ge6_objects', merged); add('chars_total', src.length); add('files');
  return o;
}

function sources() {
  const want = new Map();
  const isJs = (p) => /\.(js|mjs|cjs)$/.test(p);
  if (history) {
    for (const ln of git(['rev-list', '--objects', ref]).toString('utf8').split('\n')) {
      const i = ln.indexOf(' '); if (i < 0) continue;
      const sha = ln.slice(0, i), path = ln.slice(i + 1);
      if (isJs(path) && !want.has(sha)) want.set(sha, path);
    }
  } else {
    for (const ln of git(['ls-tree', '-r', ref]).toString('utf8').split('\n')) {
      const t = ln.indexOf('\t'); if (t < 0) continue;
      const sha = ln.slice(0, t).split(' ')[2], path = ln.slice(t + 1);
      if (isJs(path)) want.set(sha, path);
    }
  }
  const shas = [...want.keys()];
  const data = shas.length ? git(['cat-file', '--batch'], shas.join('\n') + '\n') : Buffer.alloc(0);
  const out = []; let pos = 0;
  for (const sha of shas) {
    const nl = data.indexOf(0x0a, pos);
    const size = parseInt(data.slice(pos, nl).toString().split(' ')[2], 10);
    out.push([want.get(sha), data.slice(nl + 1, nl + 1 + size).toString('utf8')]);
    pos = nl + 1 + size + 1;
  }
  return out;
}

const total = {}; let n = 0, perr = 0;
for (const [path, text] of sources()) {
  n++;
  const r = scan(text);
  if (r.parse_error) { perr++; continue; }
  for (const k of Object.keys(r)) total[k] = (total[k] || 0) + r[k];
}
console.log(`ref=${ref} history=${history} js_sources=${n} parse_errors=${perr}`);
for (const k of Object.keys(total).sort()) console.log(`  ${k}: ${total[k]}`);
const safe = total.dup_chars_safe || 0, any = total.dup_chars_any || 0;
console.log(`[derived] chars_total=${total.chars_total} chars_in_ge6_objects=${total.chars_in_ge6_objects} share=${((total.chars_in_ge6_objects / total.chars_total) * 100).toFixed(4)}%`);
console.log(`[derived] dup_chars_safe=${safe} est_tokens=${safe ? estTokens(safe) : 0}; dup_chars_any=${any} est_tokens=${any ? estTokens(any) : 0}`);
```

# dup_line: collapsing runs of identical consecutive lines (constant-propagation set, layer 3)

Spec: `docs/infra-savings/2026-12-21-constprop-set-spec.md` section 3. Survey and rules:
`docs/infra-savings/2026-12-21-constprop-set-survey.md`. Labels: **observed** means I ran or read it this
session; **inferred** means not checked; **unverified** is stated where a number cannot be had.

## What it is, in one paragraph

`cli/assets/gateway/app/dup_line.py` is a pure, deterministic library. A run of three or more identical
consecutive lines, each at least 10 characters after trimming, becomes the first line plus
`[previous line repeated N more times]`; two identical lines stay. The collapse is lossless (`expand` rebuilds
the run from the first line and the count), so the spec's "original stays in the local cache" is not needed.
Everything is off by default; `shadow` records what `on` would do and never changes a request. Nothing calls it
yet: wiring into `apply_more` is a separate small change (section 7).

| File | Role |
|---|---|
| `cli/assets/gateway/app/dup_line.py` | `find_runs` (the public run-finder), `collapse_text`, `expand`, `scan`, `pre_forward` |
| `cli/assets/gateway/tests/test_dup_line.py` | known-answer tests, a groupby oracle, kill switches, p95 |
| `scripts/dup_line_measure.py` | the step-zero measurement and the independent counter the tests check against |

`tool_compress` (cp-tool-compress) is to import `find_runs` and `collapse_text` for logs and must not carry a second
copy of "what a run is".

## 1. Boundary check (survey section 2)

Nothing on `origin/dev` (f6284ff) or in an open PR collapses runs of identical lines. **Observed:** `git ls-tree`
of `cli/assets/gateway/app` on `origin/dev` names none of `dup_line`, `tool_compress`, `ws_norm`, `request_collapse`,
`substring_hoist`, `tokenizer_norm` (positive control: the same pattern matched `max_tokens_adapt.py`). Open PRs
read by file list and by a grep of their diffs for "identical lines", "consecutive duplicate", "dup_line":

| Sibling | Where | What it does (from its spec or PR) | Boundary with `dup_line` |
|---|---|---|---|
| `substring_hoist` | PR #54 | a substring that repeats across a session, over a length floor, becomes a pointer plus a table | it keeps one pointer per occurrence; `dup_line` drops the copies and is meant to run first (stage order, section 7) |
| `tokenizer_norm` | PR #34 | per-vendor whitespace and punctuation rules | its own doc says `dup_line` owns runs of identical non-blank lines; it owns blank-line runs |
| `ws_norm` (fragment spec 4) | not landed | collapses consecutive BLANK lines, strips trailing whitespace | blank and short lines are skipped here by spec 3.3, so the two never touch the same line. The fragment survey's "blank lines included" for `dup_line` is contradicted by spec 3.3 |
| `request_collapse` | worktree only | identical whole requests | different unit |
| `error_template` | PR #72 | templates repeated error blocks across turns | a block seen again later, not adjacent identical lines |
| `multiline_collapse` | PR #63 | whitespace inside string literals | its doc defers identical lines to `dup_line` |
| `tool_compress` | cp-tool-compress | by-type shrinking of one tool result | imports this finder for logs |

Unverified: I read the PR text and diff greps, not `substring_hoist.py` or `tokenizer_norm.py` in full, and I read
no uncommitted file in a sibling worktree. The verdict "unclaimed ground" rests on those greps and on three
siblings' own docs naming `dup_line` as the owner.

## 2. Step zero: how much of what is a run? (measured before anything was built)

Reproduce: `python3 -I scripts/dup_line_measure.py --root .` (add `--file LABEL=PATH` for any captured output).
It reads this repository's tracked files, `git log -p -n 150 --no-merges`, and two tracebacks it generates by running
`python3` and `node` here. It reads no transcript and no harness history (the step-one traffic data is
transcript-derived and was not opened). Its counter is `itertools.groupby`, independent of `dup_line.find_runs`; the
tests assert the two agree on 400 random inputs. Token figures are a proxy, chars / 3.5, the rate of
`layer_kit.est_tokens`; they are not a tokenizer count.

| Block type | Blocks | Chars | Runs of 3+ lines (10+ chars) |
|---|---|---|---|
| source files (py 102, js 102, json, sh, html, yml, patch, others) | 247 | 5,174,710 | **0** |
| docs prose (markdown outside fences) | 278 | 1,506,981 | **0** |
| docs fenced blocks (bash, diff, js, json, python, text, none, ...) | 150 | 139,459 | **0** |
| `git log -p`, 150 commits (diff output) | 1 | 1,952,544 | **0** |
| the same code rendered the way the Read tool prints it, numbers kept or stripped | 204 | 4,960,848 | **0** and **0** |
| total of the first four rows | 676 | 8,773,694 (142,509 lines) | **0** (also 0 with no length floor, and 0 if short lines were transparent) |
| generated: Node stack-overflow trace | 1 | 340 | 1 run of 10 frames, 49.7% of the block by proxy |
| generated: Python recursion trace | 1 | 261 | 1 run of 3, then Python's own marker (see below) |

- **Code almost never repeats a line: observed zero in 8.77 million characters.** That is the expected result for
  code, and it settles file reads: there is nothing to gain from them, so avoiding the exact-match hazard
  (section 3) costs nothing.
- **Positive controls.** The counter finds the Node trace (10 identical `at f ([eval]:1:14)` frames). Rendered in the
  Read tool's format, that same trace has 0 runs with the numbers kept and 1 run with them stripped: the prefix hides
  every run, so the finder compares after it (observed, the `control:` rows of the script).
- **Python already collapses its own recursion traces** (three frames, then `[Previous line repeated 996 more
  times]`). `dup_line` leaves a block that holds that marker alone, so it neither double-marks nor fights the
  interpreter.
- **A repeated warning is not a run.** `warnings.warn` from a script file prints a location line and a source line,
  so four warnings are four identical two-line pairs: 9 lines, 0 runs (observed). A repeated multi-line block is a
  different pattern (`boilerplate_extract`, `error_template`); this layer does not see it.
- **A 3-line run of short lines costs more than it saves.** The marker line is 38 to 45 characters, so a run of three
  12-character lines grows. That is why a net gate (`MIN_NET_CHARS`, 16) sits beside the spec's 10-character floor.

**Not measured, and why.** The share of real tool results that are command output, and how often one holds a run:
the only source is transcripts, which this task may not read. Logs with timestamps or ids have no identical
consecutive lines by construction; progress and retry spam, repeated compiler warnings without line numbers and
stack-overflow traces do. The ceiling is bounded by (command output in the input) x (the share with a run), and
**both factors are unknown**. `shadow` counts the second one (runs, lines, estimated tokens, per scope, no text) so
the owner can read it from real traffic before anything is switched on.

## 3. Decisions, each a named test in `tests/test_dup_line.py`

**Read-tool line numbers.** Identical source lines are never identical as printed (`     2→text`, `     3→text`), and
a removed line shifts every number below it. Decision: the finder compares the text after the prefix
(`number_key`; the Read tool's `NNN→` and `cat -n`'s `NNN<TAB>`), and a block counts as numbered only when every
non-blank line carries a strictly increasing number (`is_numbered`). A numbered block is a file read, so the
default is **count, never change** (`numbered="skip"`, reason `numbered`, with `found_runs` for the shadow count).
`numbered="keep"` collapses it anyway and **never renumbers**: the first line keeps its own number, the lines below
keep the numbers they have in the file, and the gap is the count (test: lines 1, 2, marker, 8). Tests:
`test_the_prefix_makes_identical_lines_differ_until_it_is_stripped`, `test_a_numbered_block_is_a_file_read_...`,
`test_collapsing_a_numbered_block_keeps_every_number_the_file_has`.

**A skipped short line ends a run.** Decision: strict adjacency. Making a closing brace or a blank transparent
would turn `A } A } A` into "A x3" and delete the braces, so the rewrite would no longer be lossless. A short line
never starts a run either. Test: `test_a_short_line_ends_a_run_and_is_never_skipped_over` (and `A A A } A A A`
gives two runs that round-trip through `expand`). The floor is measured on the trimmed line, so indentation plus
`}` (11 raw characters, 1 trimmed) is not collapsed. Frequency cannot justify the choice, since the transparent
reading finds 0 more runs in the corpus; correctness does.

**Exactness.** Indentation, trailing whitespace and case are content (`test_lines_are_compared_exactly_...`). A
trailing CR belongs to its line, so CRLF text collapses and the marker keeps the CR (`test_crlf_...`).

**The marker cannot be mistaken for content.** `[previous line repeated N more times]` is the wording Python
uses. A block that already holds a line like it, in any case and with any indentation, is left alone
(`marker_collision`): a marker in the output is always ours, a second pass is a no-op, and a Python recursion trace
is not marked twice (`test_a_block_that_holds_a_marker_is_left_alone_...`). A line that only resembles it is
content (`test_a_line_that_only_resembles_the_marker_is_content`).

**Fenced code.** Skipped unless the fence is labelled as output (`text`, `log`, `console`, `output`, `stdout`,
`stderr`, `terminal`, `plain`); an unlabelled fence is skipped; an unclosed fence keeps its rule to the end;
tildes count. Runs outside a fence still collapse.

## 4. The survey's section 4 checks

**Code the model must quote back (exact-match edits).** The gateway runs no tool loop, so the model cannot fetch an
original; the collapse is lossless on the wire (the count is in the marker) but a model that copies a collapsed
region into an `old_string` still would not match the file. Policy, all tested through `pre_forward`:

| Where | Rule |
|---|---|
| `tool_result` of a file tool (name holds read, view, edit, write, patch, cat, open, str_replace, file, notebook) | never |
| `tool_result` of a shell tool whose first command word is `cat`, `head`, `tail`, `less`, `more`, `bat`, `nl`, `tac`, `sed`, `awk`, ... (after a leading `cd x &&`) | never; a pipe such as `pytest \| tail` is command output and is collapsed |
| `tool_result` whose `tool_use` is not in the request | never (unknown tool) |
| a block with Read-format line numbers | counted, never changed |
| user text | counted in `shadow`, never changed unless `apply_scopes` is widened |
| assistant turns, `tool_use` input, thinking blocks | never (signed content; the harness runs `tool_use` input) |
| a request with `x-cheaper-literal` | `all`/`1`/`true`/`yes`: untouched; a comma list of tool names: those tools' results stay whole |

The residual risk is a command-output block the model later copies into an edit. How often that happens is **not
measured** (the code-text survey's check, "how often a later `tool_use` input contains text that exists only in the
original", needs real traffic). `shadow` cannot see it either, so it stays a reason to keep `on` behind the owner.

**Prefix stability and net tokens.** The output is a pure function of (text, parameters): no clock, no counter, no
per-session state. A re-sent history gives the same bytes every turn
(`test_the_same_history_resent_next_turn_gives_the_same_bytes`), and the request cap (`MAX_REQUEST_CHARS`,
cumulative in message order) means a block's decision depends only on the blocks before it, which a later turn does
not change. The memo only skips recomputation: bounded to 1,024 entries and 8 million characters, in memory, and a
test shows identical bytes with it off. Savings are net of the marker (`est_tokens(before) - est_tokens(after)` per
block, and at least 16 characters net per run). **Unverified:** the first turn after the layer is switched on
rewrites old blocks, so that turn pays a cache miss on the changed prefix. It is a one-time cost per session that
no figure here nets out.

**`x-cheaper-literal`.** Already landed in `array_trunc.py` and `loop_unroll.py` and named in `importance_prune.py`,
each with its own constant. `dup_line` reads it the way `array_trunc` does (`literal_marks`). A shared home for the
constant in `layer_kit.py` is a one-line follow-up for the owner of that file.

## 5. Accounting and latency

**Tokens only, in `layer_events`.** `pre_forward` emits one `LayerEvent` per request when the layer is not off:
`est_tokens_avoided` with `est_basis = "chars_div_3_5_proxy_net_of_marker"`, `overhead_ms`, and `detail` holding
counts (blocks, runs, lines removed, found runs and tokens, skipped reasons). No text and no dollars: the repo has
no dollar column, and dollars are derived from the catalog in the reader. `more_layers._Sink` writes ledger rows
only for `delta` and `hoist` today, so the wiring change adds `dup_line` there with `token_class="in_tok"`. Nothing
is blended into routing savings.

**Latency (observed, a scratch bench, cold scans, memo cleared each time, this Mac under memory pressure).** A
request of four 109 KB tool results (435 KB) with runs: p50 4.9 ms, p95 5.3 ms, max 7.9 ms. The same size with no
runs: p50 4.0 ms, p95 4.9 ms. A memo hit: 0.2 ms. A block over `MAX_BLOCK_CHARS` (500,000) is refused in 0.4 ms.
The spec's ceiling is 200 ms at p95; the test asserts under the budget and under 100 ms. The cost is linear in the
characters scanned and bounded by the 500,000-character block cap and the 4,000,000-character request cap.

## 6. Wiring, left for its own small change

Not done here, by the survey's rule (library, tests and doc first). `dup_line` is already in `layer_kit.LAYERS` and
has a `wired=False` row in `features.py`, so switching it does nothing until a caller exists. The wiring change is:

- in `more_layers.apply_more`, read `modes["dup_line"]` with the others and, when it is not off, call
  `dup_line.pre_forward(cur, provider=family, headers=req_headers, session=session, sink=sink, env=env)` on the
  body the earlier stages left, **after `tool_compress` and `branch_prune`, before `substring_hoist`** (the fixed
  stage order in the layers-c survey, section 3). It returns `(body, event)`; the event goes to the sink.
- add `dup_line` to `_ROW_LAYERS` and write its row with `token_class="in_tok"` and basis `EST_BASIS`;
- flip `wired=True` in the `features.py` row and add the id to `LIVE` in `test_features.py`.

`apply_more` is not on the hard-rule-1 list (`app.py` handlers are), but another stage may land first: follow
whichever order landed first and record it, as the survey says.

**For `tool_compress`.** Import, do not copy: `from dup_line import find_runs, collapse_text`. `find_runs(lines,
min_run=3, min_len=10, key=None)` returns `Run(start, count, text)`; `collapse_text(text)` returns a `Collapse`
(`text`, `changed`, `reason`, `est_tokens_avoided`). Both are pure. Collapsing identical lines loses nothing, so
it should run on a log before any lossy reduction.

## 7. What is unverified

- The share of real tool output that holds a run, and so the saving. Everything measured is this repository's own
  text plus two generated tracebacks.
- How often a model copies text out of a collapsed command result into a later exact-match edit.
- The cache cost of the first turn after the layer is switched on (old blocks change bytes once).
- The marker's wording against a real model: it is Python's own phrase, which models know, but no run with a model
  was made.
- Sibling code: I read PR text and diff greps, not `substring_hoist.py` or `tokenizer_norm.py` in full.
- The Read tool's prefix: I match `NNN→` and `cat -n`'s tab form; another harness's numbering (`NNN:`) is not
  recognised, so its numbered blocks would be treated as plain text.
- The file-tool words and shell tools are a conservative guess, not a list taken from a real harness; an unknown
  tool is skipped, which is the safe direction.

<!-- PART-8 -->


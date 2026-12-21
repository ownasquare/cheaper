# except_extract (set-normalization set, layer 2): step zero, measurement and recommendation

Lane `except-extract`, branch `wt/except-extract`, written 2026-12-21. Spec: `2026-12-21-setnorm-set-spec.md` section 2.
Survey: `2026-12-21-setnorm-set-survey.md` section 5 item 2. **observed** = read or run by this thread, with the command
or file; **inferred** = reasoned, not run; **relayed** = a sibling's doc says it and I did not re-run it.

## 1. Verdict

**Leave the layer off, and do not build the extraction.** Three results, each shown below:

1. **Mostly a duplicate of a mechanism that is already in review.** `substring_hoist` (PR #54, code) is the only wire-legal
   form of "repeated text becomes a short pointer", and `boilerplate_extract` (PR #64) ended at a no-go boundary doc on that
   finding. They hoist paragraphs and lines, not a multi-line handler as a unit, so repeated handlers are covered only line by
   line. The one slice left for this layer is handlers identical up to the exception-name binding. Section 2.
2. **The repeat rate is zero where it matters.** In this repository's own Python history no handler body of 80 characters
   or more repeats three times, in any file version or any commit patch. The largest body that repeats three times in one
   file version is **12 characters**; the pointer that would replace it is **54**. Every hit would lose. Section 4.
3. **The pointer is dangerous when the model copies it.** The spec's "short call to the shared handler" is not a function;
   on the wire it is a line of valid Python that swallows the exception. Section 3.

Built, all shadow, off by default and wired to nothing: `cli/assets/gateway/app/except_extract.py` (finder, planner,
exact-span applier, request scanner), its tests, and `scripts/except_extract_repeats.py`, the history measurement behind
these numbers. `scan_request` never changes the body it is given, in any mode (`on` behaves as `shadow`).

## 2. Step zero A: is it a duplicate? (sibling PRs read on 2026-12-21)

| Sibling | State | Covers repeated handlers? |
|---|---|---|
| `substring_hoist` (ast-diff 5), PR #54 | open, code and tests on `claude/layer-substring-hoist-850bc5` (head `2a6bfcf`); I read its module docstring and its two docs, not its tests | **Partly.** Units are blank-line paragraphs of 160+ characters, lines of 48+ and path prefixes of 32+; the first rewritten use defines `§n=...§` inline, later uses are `§n§`, all inside one request, so the rewrite of block `i` depends only on blocks `0..i`. A handler body inside a function has no blank line, so it is not a paragraph; of the three lines of my fixture handler only the 52-character one is a unit. Default zone is user text; `tool_result` is measured and left alone because "a pointer copied into a tool call is a broken path". |
| `boilerplate_extract` (fragment 5), PR #64 | open, boundary doc, no module, relayed from its doc | **Same mechanism as `substring_hoist`**; it ended NO-GO. Its own ceiling: 0 hits in 943 requests of 1 to 8 items for a block of 80+ estimated tokens repeated more than twice. |
| `error_template` (multi-line 2), PR #72 | open, library, shadow, unwired | No: it templates error messages in tool output, not code. |
| `string_intern` (PR #31), `const_table` | boundary doc / not built | No: literals. |

Current-code check, on the remote refs after `git fetch` (107 refs): `substring_hoist.py` is on 1 (the PR #54 branch),
`error_template.py` on 1 (PR #72), `except_extract.py` on 1 (this lane), `boilerplate_extract.py`, `string_intern.py` and
`const_table.py` on 0; controls `layer_kit.py` on 97 and `max_tokens_adapt.py` on 62. None is on `origin/dev`.

**Boundary.** `except_extract` would own one thing: a handler as a unit, identical up to its binding name. If it were ever
wanted it belongs in `substring_hoist` as a statement-block unit kind, not as a seventh pointer mechanism. Section 4 shows
that population is empty here, so there is nothing for such a unit to act on.

## 3. Step zero B: each premise, with a verdict

| # | Premise (spec section, or survey section 5) | Verdict | Evidence |
|---|---|---|---|
| 1 | "The same try/except pattern is repeated across multiple blocks. Each full copy is sent." (2.1) | **fails here** | Section 4: largest triple-repeated body in a file version is 12 characters. |
| 2 | Act only on a pattern seen "more than twice" / "at least three times" (2.2, 2.3) | holds | Both mean three: `MIN_COPIES = 3`. Copies are counted per request in `scan` (an upper bound); a rewrite that keeps the provider cache prefix stable may act only inside one message block, which is what `plan` does, because replacing copy 2 when copy 3 arrives in a later turn edits a cached turn. |
| 3 | "Later occurrences use a short call to the shared handler" (2.2) | **fails** | There is no function to call. On the wire the reference is `pass  # same body as the first identical handler above` (54 characters, `except_extract.pointer()`): valid Python, a comment, not callable and not dereferenceable by the model. |
| 4 | The first full copy must be in the same request (survey) | holds as a requirement | `scan` groups across the blocks of one request in order, so a pointer only ever refers upward. A copy the client compacted away in an earlier turn is not counted. A "session-level" reference has no wire path: the model cannot ask a proxy for anything. |
| 5 | "The original handlers remain in the local cache" (2.2) | no wire path | A measurement aid in memory, not a recovery path (survey section 4). On disk needs the owner's word. Nothing is stored here. |
| 6 | The model quotes text back (survey 5: "Text the model must quote back") | **holds as a hazard, not measured on traffic** | No raw transcripts were read. `scan` counts, per request, replaceable copies whose whitespace-collapsed text appears in a later assistant `tool_use` input (`quote_back`); proven on synthetic fixtures only (`test_a_later_tool_use_that_quotes_a_replaced_body_is_counted`). Survey scope is user text and system only; code mostly arrives as `tool_result`, so that scope is nearly inert on the main source of code. `by_source` in the shadow event shows the split. |
| 7 | File-read results are `N<TAB>code` | holds | `strip_line_numbers` takes `N<TAB>` and `N<arrow>` forms and returns the first number; a mixed text is left alone. Re-adding the prefix after a rewrite is not built: the pointer would take the first body line's number and later lines keep their own. |
| 8 | Exact-span edits, never `ast.unparse` | built | `apply_plan` replaces byte spans of the original, re-parses the result and returns None (send the original) if it does not parse; with no edits it returns the text unparsed. Multibyte text before a handler is tested. `end_lineno` needs Python 3.8; the gateway image is `python:3.11-slim`. |
| 9 | Net accounting, no blended savings | holds | `est_tokens_saveable` uses `layer_kit.est_tokens` (3.5 characters per token, deliberately high), so it overstates. The event leaves `est_tokens_avoided` None because a shadow layer avoids nothing. |
| 10 | p95 added latency under 200 ms | holds on the fixture | `test_p95_added_latency_is_under_the_budget_on_large_blocks_and_on_many_blocks` (one block of about 170 KB and one request of 40 blocks, 15 scans each, `layer_kit.timed`, `layer_kit.p95`). Figures in section 5. |

**Hazards of the pointer when the model copies it** (inferred; no traffic read):
(a) as `old_string` it does not exist in the file, so the edit fails and the retry costs more than the 28 tokens
(`(151 - 54) / 3.5`) the copy saved; (b) as `new_string`, or in a file the model rewrites from what it was shown, it writes
`pass` over a real handler, and the exception is silently swallowed. Every valid-Python pointer has this problem, and an
invalid one cannot be validated by parsing. (c) With alpha-equivalence the replaced copy may use a different bound name from the
first (`as err` against `as e`); the pointer does not say which. `Scan.text_same_share` measures that share: `0.333` on the
fixture. These are why the extraction is not wired and why the survey's quote-back measurement has to come before any `on`.
`substring_hoist` (PR #54) reached the same hazard for a path and leaves `tool_result` off by default for it; its own
open item is a response-side expander that rewrites a pointer back inside a `tool_use` input. Any statement-level pointer
would need that expander first, and it is on the decide-path owner's ground (board hard rule 1), not this lane's.

## 4. Measurement: how often do identical `except` handlers repeat? (observed)

Corpus: this repository, `origin/dev` at `fdc5659a853ff0568215cc5ff1fb1390d568ea06` (575 commits), `*.py` only. It is the
repo's own source: no transcript, no prompt text. Command, which prints JSON and runs its own positive control first:

```bash
python3 scripts/except_extract_repeats.py --repo <PATH-TO-CHECKOUT> --ref <SHA> --min-body-chars 80
```

Two independent instruments, because one can be blind:

- **A, `ast`, per file version.** All 293 unique file versions of every `.py` path in history (309 path and blob pairs, all
  293 parse, 8,284,020 characters). Handlers come from `find_handlers`; identity is the `ast.dump` of exception type and
  body with the binding name normalized. This is what a file read shows the model.
- **B, lexical, per commit patch.** The post-image lines (context and added) of every `.py` hunk in the 157 commits that touch
  Python (2,625,063 characters), handlers found by indentation, binding name normalized, identical header and body counted
  across all hunks of one commit. This is what a diff shows the model. A body cut by a hunk edge can match another cut body, so
  B can over-count; it did not.
- **Controls.** `selfcheck()` runs before every measurement: three identical handlers with three different binding names
  must be found by both instruments, and a copy with one literal changed must break the group. A blind instrument aborts the
  run (`test_the_self_check_fails_loudly_when_an_instrument_goes_blind`). `test_except_extract_repeats.py` pins hand counts on a
  throwaway git repository (194 characters saved, 1 of 3 versions, 1 of 2 commits).

| Smallest body counted (chars) | File versions with 3+ identical | Paths | Chars saved if applied | Patch commits with 3+ identical | In one hunk |
|---|---|---|---|---|---|
| any size (1) | **39 of 293** | n/a | n/a | n/a | n/a |
| 20 | 0 | 0 | 0 | 1 (across files, saves 0) | 0 |
| 40, 60, 80 | 0 | 0 | 0 | 0 | 0 |

- The multi-line handler is common: 136 of 293 file versions have one, and the tip has 218 across 121 files. It is just
  never repeated at size. **The largest body that repeats three times in one file version is 12 characters.**
- At the tip, 9 identities repeat three or more times across the repository (4 within one file). The eight listed by the
  script (the most bytes a pointer would cut) have bodies of 4, 4, 11, 11, 11, 12, 14 and 16 characters; I did not look at
  what they say.
- **A falsifier I went looking for: is the zero just "no big handlers"?** No. At the same tip, 23 of the 218 handlers have a
  body of 80 or more characters (8 have 160 or more), and exactly two identities repeat at that size: `app.py:838` with
  `app.py:1919` (123 characters) and `features.py:242` with `template_select.py:679` (102). Both are pairs; no identity
  at 54 characters or more has three copies. So the instrument sees repeats, and the spec's "more than twice" threshold is what
  makes the count zero. Even at a threshold of two, the tip would save (123 - 54) + (102 - 54) = 117 characters, about 33
  tokens, in 121 Python files.
- Break-even: a copy saves anything only if its body is longer than the pointer, 54 characters, and the group has three
  copies. Every group found has a body of 16 characters or fewer, at least 3.4 times shorter than the pointer.
  **Realistic ceiling in this corpus:
  0 characters, 0 tokens.**

**What this does not say.** One repository (the Cheaper gateway: Python, one author style, idiomatic short handlers).
Python only, because the layer is `ast.Try` only: JavaScript `catch` blocks and Go's `if err != nil` are not parsed, and
are the shapes most likely to repeat (inferred). A file version or a hunk stands in for what a request shows; I read no
request. So the claim is "none here", not "none anywhere". `scan_request` in shadow mode answers it on the owner's own
traffic with counts only (`COUNTERS.snapshot()`: `with_repeat`, `chars_saveable`, `quote_back`), if the owner wants that.

## 5. What is built, and how it was checked

| File | What it is |
|---|---|
| `cli/assets/gateway/app/except_extract.py` | `find_handlers` (`ast.ExceptHandler`, identity by `ast.dump` with the binding name normalized, byte offsets), `plan` and `apply_plan` (exact-span edits, result re-parsed, None means send the original), `strip_line_numbers`, `blocks`, `scan` (request-wide counts), `scan_request` (the shadow entry point), `mode`, `COUNTERS`. Imports only `layer_kit`. |
| `cli/assets/gateway/tests/test_except_extract.py` | 31 test cases (30 functions, one parametrized over `shadow` and `on`). |
| `scripts/except_extract_repeats.py` | The history measurement of section 4, with its own positive and negative control. |
| `scripts/except_extract_mutations.py` | The mutation driver behind the 19 of 19 below, byte-identical to the file that ran. `python3 scripts/except_extract_mutations.py <REPO-ROOT> <EMPTY-TEMP-DIR>`, through `heavy-run.py --local`. |
| `cli/assets/gateway/tests/test_except_extract_repeats.py` | 3 known-answer tests on a throwaway git repository. |

**Switches** (spec section 8): `CHEAPER_LAYER_EXCEPT_EXTRACT=off|shadow|on` (default off, a typo is off),
`CHEAPER_LAYERS_DISABLE=1`, header `x-cheaper-layers-off: all|except_extract`. `mode()` equals `layer_kit.layer_mode` before and
after the name is registered (tested over 20 combinations), so registering it later changes nothing. `on` is `shadow` in v1.
The event (`LayerEvent`, `applied=False`, `est_tokens_avoided=None`) and the counters carry counts and sizes only; a test
asserts no line of the scanned text appears in either.

**Latency** (`layer_kit.timed`, 40 runs each, a Mac at load average 16.7, Python 3.11.0). The first version failed the spec's
200 ms bound on a 40-block request (p95 229 ms) because it hashed every handler, so it now hashes only handlers of 80 or more
characters, skips the parse when the request has fewer than three `except` words, stops starting blocks after 100 ms and
refuses a block over 200,000 characters. Now: one 170 KB block with 1,503 handlers p50 49.5, p95 55.0, max 56.6 ms; 40 blocks
of 283 KB in one request p50 88.0, p95 101.1, max 102.3 ms; a 402 KB block is not parsed, 1.1 ms. Ordinary code parses at
0.065 ms per KB (`reporting.py`, 75,754 characters, 4.9 ms). The fixtures are handler-dense on purpose.

**Tests and mutation check.** Run through `heavy-run.py --local` (other lanes record that the remote hosts have no pytest; I did not probe), explicit
paths, no whole suite: **34 passed in 14.07 s** for `test_except_extract.py` and `test_except_extract_repeats.py` together (Python 3.11.0). Before that run I hand-called the 29 fixture-free test functions as a pre-check; that is not the proof of record. Mutation check (`break the line an assertion reads, in a copy, see the named test go red`):
**19 of 19 mutants killed**: in a copy, one line changed at a time, and the named test went red every time (baseline 34 passed, restored copy 34 passed; the driver requires each anchor to occur exactly once and the file to change). The mutants: minimum copies 3 to 2; binding name left in the body; applier swallows a byte after a span; offsets as characters not bytes; `scan_request` returns a copy of the body; default mode `shadow`; header ignores the layer's own name; global kill ignored; `quote_back` always 0; event leaks body text; numbered views not stripped; assistant text scanned; scan not bounded; pointer applied to a body shorter than itself; no syntax guard; no-edit path parses; patch instrument needs 4 copies; measurement threshold off by 1000; self-check removed. The first full run of the new test file had 26 of 27 pass; the one failure was a real defect, not a flake:
`apply_plan` parsed even when it had no edits, so an unparseable original came back as None. Fixed, and pinned by
`test_a_unique_handler_is_sent_in_full`.

## 6. Recommendation and what is left

- **Leave `except_extract` off.** Do not register it, add a stage, or write the `app.py` call. The measured ceiling on this
  corpus is 0, the extraction is partly the siblings' job, and a copied pointer silently swallows an exception.
- **No wiring.** Nothing calls `scan_request`. A live shadow measurement needs one call in the request handler, which is
  board hard rule 1 ground (a `git apply` patch and a cover note); I wrote none, because the recommendation is not to run
  it. If the owner wants the traffic numbers anyway, the patch is a few lines and I will write it.
- **Skipped on purpose (lane step 5(d)).** No `layer_kit.LAYERS` name and no `features.py` row: registering edits three
  pinned tests (`test_layer_kit.py:30-31`, `test_features.py:53`, `test_layers_endpoint.py:61`) shared with five sibling lanes,
  for a layer with a zero ceiling, and the two sibling layers already on `dev` (`max_tokens_adapt`, `template_select`) were
  also left unregistered. `mode()` is registration-independent, so nothing changes if the owner asks for it later.
- **Not measured, and why.** Real traffic: no raw transcripts. The quote-back rate (survey section 5): needs real
  `tool_use` history; the counter exists and is tested on fixtures only. A real tokenizer: sizes are characters and
  `est_tokens` is the repo's 3.5 characters per token. Languages other than Python.
- **One thing worth a separate look** (not this lane): if repeated handlers matter, JavaScript `catch` and Go
  `if err != nil` are where they repeat, and they belong to `substring_hoist` or `boilerplate_extract`, not to an `ast.Try` layer.

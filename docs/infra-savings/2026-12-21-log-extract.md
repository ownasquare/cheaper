# log_extract: Repeated logging call extraction

Written 2026-12-21, checked against the owner text 2026-12-24. Spec: `2026-12-21-gen-set-spec.md` section 2.
First built for the `gen 2` set, section B (`docs/infra-savings/2026-12-21-owner-layer-specs-digest.md`).
Engine: `2026-12-21-repeat-hoist-engine.md`. Module: `cli/assets/gateway/app/log_extract.py`. Catalog row: `layer_catalog.py`.

## What it does

A logging call statement (`logger.info(...)`, receiver name containing `log`) repeated identically; only the arguments are shortened.

Wire form of a later copy: `logger.info(...)  # identical call to logger.info in load above`

## Guardrails as built

- Counted over the python-fenced blocks of the WHOLE request (system text, then USER text, in order), never a
  `tool_result`, an assistant turn or a thinking block. The first 3 occurrences stay byte-identical; only from the fourth identical copy on.
- A later copy is replaced only by a form the model can resolve from text it still sees in the same request (the
  spec's local cache has no wire path). The result must parse, be shorter, and the line must end in nothing but a comment.
- The pattern key is `ast.dump` of the whole call, receiver included, so `log.info(x)` and `logger.info(x)` are
  different patterns, and any differing argument is sent in full.
- The label a copy points at (`logger.info in load`) must fit exactly one call among those read so far. If the
  function holds two different `logger.info` calls, or two functions share a name, the copy is sent in full
  (`skipped.ambiguous_ref`): its dropped arguments could not otherwise be told apart.
- A copy with a comment inside its argument list is sent in full (`skipped.comment`), so the comment is not lost.
- A rewrite that saves less than the comment costs is skipped (`skipped.no_gain`). Blocks over 60,000 characters or
  that do not parse are left alone (`skipped.size`, `skipped.parse`).
- Pure and prefix-stable: a later copy depends only on earlier text, so earlier messages never change between turns.

## Kill switch and numbers

`CHEAPER_LAYER_LOG_EXTRACT` = off | shadow | on (default off), the `x-cheaper-layers-off` header, `CHEAPER_LAYERS_DISABLE`, and
`x-cheaper-literal` for full fidelity. Shadow records what `on` would remove. Savings are an ESTIMATE: characters removed
over 3.5, no tokenizer, no measured saving on real traffic yet; a separate category from routing savings.

## Spec conformance

"Owner" lines are from `2026-12-21-gen-set-spec.md`. `T:` names a test in `tests/test_log_extract_spec.py`. Rows that
name a test were run on 2026-12-24 (see "Tests"); the others are read from the code.

| Rule | State |
| --- | --- |
| §2.2 "patterns that appear more than twice" | **Narrower.** The third copy stays whole; the code follows §2.3. `T: exactly_three_copies` |
| §2.2 "extracted into a session-level reference" | **Narrower.** No separate reference is made: the first copy stays where it is and later ones point at it. "Session" is one request's system and user text. `T: copies_are_counted_across` |
| §2.2 "later occurrences use a short call to the shared logger" | **Narrower.** The call head stays, the arguments become `(...)` plus a comment. No shared logger is invented, since the model could not resolve it. |
| §2.2 "original statements remain in the local cache" | **Narrower.** The model cannot ask a proxy for anything. The first three copies stay in the request; the memo is in memory. |
| §2.3 "only after ... at least three times" | **Conforms**, read strictly. `repeat_hoist.py` `if n <= threshold: continue`. `T: exactly_three_copies` |
| §2.3 unit test: repeated shortened, unique sent in full | **Conforms.** `T: a_repeated_logging_statement`, `differ_in_one_argument` |
| §2.3 extractions logged with tokens saved | **Conforms** when `on` and the call succeeds: one `log_extract` row, estimated. `shadow` books nothing. `T: gateway_stage_books` |
| §2 "logging patterns" | **Gap outside this lane.** See below. `T: known_gap_any_receiver` |
| §7 logging extraction follows the first three layers | Met: built, off by default. |
| §7 distinct tokens and dollars in tagline and dashboard | **Gap outside this lane** (display). |
| §8 no routing, fingerprint or effort change | **Conforms**: the module imports only the two repeat engine files. |
| §8 kill switch | **Conforms.** `T: every_kill_switch` |
| §8 at most 200 ms added p95 | **Conforms**: 6.7 ms at 20,000 characters, 19.6 ms at 60,000. See "Latency". |
| §8 savings attributed separately | **Conforms**: its own ledger row. `T: gateway_stage_books` |
| §8 local only (expansion, collapsing, simplification) | N/A: this is extraction. The rewrite is local anyway. |

### Off by one, or deliberate?

Deliberate. §2.2 says "more than twice" and §2.3 says extraction applies "only after the same pattern has appeared at
least three times". The engine reads that as three copies seen and kept, then shortening: `THRESHOLD = 3  # occurrences
kept in full; the 4th and later may be shortened`, and its docstring says "ONLY after the pattern appeared at least
THREE times". §2.2 alone could mean the third copy; the code takes the stricter guardrail. The family test pins it.

## Gaps outside this lane

- `repeat_detect.logs` treats any receiver whose text contains `log` as a logger, so `dialog.info(...)` or
  `catalog.error(...)` is shortened too. The reference still resolves, but it is not logging.
- The ledger basis `chars_over_3.5_no_tokenizer` is missing from `LAYER_BASES` (`tagline.js`) and `LS_BASES`
  (`dashboard.html`), so by reading the tagline shows tokens with "basis not stated" and no dollars.
- The catalog row's `spec` field still says "gen 2 set, section B".
- The label check reads only what the layer reads (python fences in system and user text, blocks that parse). A call in
  an assistant turn, a `tool_result` or an unparseable block is not counted against a label.

## Tests and what it touches

`cli/assets/gateway/tests/test_log_extract_spec.py` (this check) and `test_repeat_hoist_layers.py` (the family). Touches
only this module, its spec test and this doc; the shared `repeat_hoist.py` and `repeat_detect.py`, routing, fingerprints
and the app are unedited.

Run 2026-12-24 at `cd504ad9` on `origin/dev`, through heavy-run on `fmp-2022-1` (Python 3.11.0):

- Both files: `113 passed in 0.45s`.
- Red proof, spec file only. With the module as it was before this check: `3 failed, 16 passed` (the two ambiguous-label
  tests and the comment test). With `repeat_hoist.py` changed to `if n < threshold:`: `10 failed, 9 passed`, the
  three-copies test among them. Both files were restored.

### Latency

`pre_forward` with the layer `on`, one python block of repeated log calls, memo cleared before each of 200 calls, FMP
(arm64, load average 19):

| Block | Rewrites | p50 | p95 | max |
| --- | --- | --- | --- | --- |
| 4,996 chars | 30 | 1.4 ms | 1.4 ms | 2.4 ms |
| 19,954 chars | 128 | 5.6 ms | 6.7 ms | 7.1 ms |
| 59,994 chars | 388 | 17.3 ms | 19.6 ms | 21.2 ms |

Not measured: a request with many blocks, and any real traffic.

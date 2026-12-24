# valid_extract: Repeated validation guard extraction

Written 2026-12-21. Spec: the owner's `class-hoist 2` set, section B (`docs/infra-savings/2026-12-21-owner-layer-specs-digest.md`).
Engine: `2026-12-21-repeat-hoist-engine.md`. Module: `cli/assets/gateway/app/valid_extract.py`. Catalog row: `layer_catalog.py`.

## What it does

A guard `if <test>: raise X(<args>)` with no else, repeated identically; the test stays, only the raise arguments are shortened.

Wire form of a later copy: `if not isinstance(x, int): raise TypeError(...)  # identical guard to "not isinstance(x, int)" in f above`

## Guardrails as built

- Counted over the python-fenced blocks of the WHOLE request (system text, then USER text, in order), never a
  `tool_result`, an assistant turn or a thinking block. The first 3 occurrences stay byte-identical; only from the fourth identical copy on.
- A later copy is replaced only by a form the model can resolve from text it still sees in the same request (the
  spec's local cache has no wire path). The result must parse, be shorter, and the line must end in nothing but a comment.
- The pattern key is `ast.dump` with the class name and the receiver masked, so equal definitions on different classes
  match; any difference (a name, a default, a decorator, one statement) is a different pattern and is sent in full.
- Stub bodies (`pass`, `...`, a lone docstring) are never counted. A rewrite that saves less than the comment costs is
  skipped (`skipped.no_gain`). Blocks over 60,000 characters or that do not parse are left alone.
- Pure and prefix-stable: a later copy depends only on earlier text, so earlier messages never change between turns.

## Kill switch and numbers

`CHEAPER_LAYER_VALID_EXTRACT` = off | shadow | on (default off), the `x-cheaper-layers-off` header, `CHEAPER_LAYERS_DISABLE`, and
`x-cheaper-literal` for full fidelity. Shadow records what `on` would remove. Savings are an ESTIMATE: characters removed
over 3.5, no tokenizer, no measured saving on real traffic yet; a separate category from routing savings.

## Tests and what it touches

`cli/assets/gateway/tests/test_repeat_hoist_layers.py` (shortened after the threshold, unique pattern in full, first
copies identical, pure and prefix-stable, shadow/on/off, session-level counting across messages). Touches only its own
module, `repeat_hoist.py`, `repeat_detect.py` and one catalog row; no routing, fingerprint or app edits.

## Audit, 2026-12-24 (lane 2 of the class-hoist set)

Gap closed: a later copy whose `raise(...)` arguments held a comment was rewritten to `(...)` and the comment was deleted
(observed on `21a9829d`: comments of copies 4 and 5 gone). Comments are invisible to the `ast.dump` pattern key, so such a
copy was not "identical". It is now counted and sent in full (`skipped.measured_repeat`); a `#` inside a string does not
count. New tests: `cli/assets/gateway/tests/test_valid_extract.py` (also books the estimate through `apply_more`).
Landed on `origin/dev` as `a832f173`.

Proof at `a832f173`. **The pytest suite did not run**: heavy-run gave up on this Mac after 30 minutes at memory pressure 2,
and the one remote attempt (`FMP-2022-1`) has no pytest. Instead a stub runner called the functions directly: the 6 tests in
`test_valid_extract.py` and the 6 engine tests parametrized for this layer passed (12 of 12). Control with the module from
before the fix: the two comment tests failed, the other four passed.

| Requirement | Verdict | Basis |
|---|---|---|
| Nothing shortened before 3 occurrences | met: copies 1 to 3 stay, 4th on is shortened | observed in `repeat_hoist._rewrite_block`; engine tests parametrized over this layer, not re-run |
| Unique validation sent in full | was not met for comments; fixed here | observed |
| Kill switch, env and header | met (`layer_mode`: env, `x-cheaper-layers-off`, `CHEAPER_LAYERS_DISABLE`, `x-cheaper-literal`) | observed in code |
| Tokens and dollars logged separately, apart from routing | met in the ledger (`layer_events`) | observed in `_Sink.flush_code`, `record_layer_event`; not run |
| ... and shown in tagline and dashboard | **tokens only**, patch note 1 | observed |
| Savings attributed separately | met: own `valid_extract` row | observed in code |
| p95 at most 200 ms | **at risk on large requests**, patch note 2 | measured below |
| No routing, fingerprint or effort change | met | observed: imports are `repeat_detect`, `repeat_hoist` |

"At least three times" is read as: three copies stay in full and later ones are shortened.

Latency probe of the unchanged module (this Mac, load average about 30, 5 cold passes, synthetic guard-only Python):
19 ms at 64 KB, 47 ms at 161 KB, 95 ms at 324 KB, 183 to 194 ms at 648 KB with about 4,000 guards. A 1 MB request of that
shape would exceed 200 ms (inferred, not measured). The memo is keyed on the whole block list, so a turn that adds a
block pays the cold cost again.

### Patch notes (files this lane may not edit)

1. `cli/src/peek/tagline.js` `LAYER_BASES` and `dashboard.html` `LS_BASES`: add `chars_over_3.5_no_tokenizer`
   (label "characters/3.5 estimate", `estimate: true`). Without it every code layer's dollars are withheld.
2. `repeat_hoist.RepeatLayer._plan`: memoize per block, keyed on the block plus the incoming counts, or cap the total
   characters read per request. Affects all fourteen repeat layers.

### Pytest, later on 2026-12-24

Real pytest ran on `fmp-2022-1` (`/usr/local/bin/python3`, 3.11) through heavy-run `--remote-only --at c2202424`: 12 test
files that reach this layer, **513 passed, 3 failed, 2 xfailed**. All of `test_valid_extract.py` and the engine tests passed.
The 3 failures are in `test_classprop_extract_spec.py` (2) and `test_inst_extract_spec.py` (1) and fail by the same names at
`6f58d84e`, before this lane's fix. The earlier "pytest did not run" note is superseded.

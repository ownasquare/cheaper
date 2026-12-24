# inst_extract: Repeated instance-method extraction

Written 2026-12-21. Spec: the owner's `lstrip 2` set, section B (`docs/infra-savings/2026-12-21-owner-layer-specs-digest.md`).
Engine: `2026-12-21-repeat-hoist-engine.md`. Module: `cli/assets/gateway/app/inst_extract.py`. Catalog row: `layer_catalog.py`.

## What it does

An instance method (a class-body function that is not a classmethod, staticmethod, property accessor, dunder or `cls`-receiver
method; other decorators are allowed and are part of the pattern) whose whole definition, with the receiver name masked
(the class name is not), repeats across classes.

Wire form of a later copy: `def area(self): ...  # identical to Square.area above`

## Guardrails as built

- Counted over the python-fenced blocks of the WHOLE request (system text, then USER text, in order), never a
  `tool_result`, an assistant turn or a thinking block. The first 3 occurrences stay byte-identical; only from the fourth identical copy on.
- A later copy is replaced only by a form the model can resolve from text it still sees in the same request (the
  spec's local cache has no wire path). The result must parse, be shorter, and the line must end in nothing but a comment.
- The pattern key is `ast.dump` with the receiver name masked, so equal definitions on different classes match, and a
  body that names its own class does not; any difference (a name, a default, a decorator, one statement) is a different pattern and is sent in full.
- Stub bodies (`pass`, `...`, a lone docstring) are never counted. A rewrite that saves less than the comment costs is
  skipped (`skipped.no_gain`). Blocks over 60,000 characters or that do not parse are left alone.
- Pure and prefix-stable: a later copy depends only on earlier text, so earlier messages never change between turns.

## Kill switch and numbers

`CHEAPER_LAYER_INST_EXTRACT` = off | shadow | on (default off), the `x-cheaper-layers-off` header, `CHEAPER_LAYERS_DISABLE`, and
`x-cheaper-literal` for full fidelity. Shadow records what `on` would remove. Savings are an ESTIMATE: characters removed
over 3.5, no tokenizer, no measured saving on real traffic yet; a separate category from routing savings.

## Tests and what it touches

`cli/assets/gateway/tests/test_repeat_hoist_layers.py` (shortened after the threshold, unique pattern in full, first
copies identical, pure and prefix-stable, shadow/on/off, session-level counting across messages). Touches only its own
module, `repeat_hoist.py`, `repeat_detect.py` and one catalog row; no routing, fingerprint or app edits.

## Spec conformance (2026-12-24)

Audit of spec sections 2 and 8 (`2026-12-21-lstrip-set-spec.md`) against the built layer. Probes ran on `origin/dev` with
Python 3.11.0; line numbers are in `cli/assets/gateway/`.

| Promise | Verdict | Evidence, or what was done |
|---|---|---|
| Identifies instance-method patterns | holds | `app/inst_extract.py` `_detect`, kind from `repeat_detect.method_kind` |
| Applied only after the pattern appeared at least three times | holds (reading) | threshold 3: three copies stay in full, the fourth on is shortened (probe: 3 copies unchanged, 4 give 1 edit). "More than twice" could also mean the third copy is shortened; the built, conservative reading is kept |
| Later occurrences use a short application | holds | `...  # identical to Class.method above` |
| A test shows a repeated method shortened and a unique one sent in full | holds | `tests/test_repeat_hoist_layers.py` |
| "The original methods remain in the local cache" | fails as written, open | the memos (`app/code_layer.py`, `app/repeat_hoist.py`) hold rewritten text and keys in memory only; no original is cached and the gateway has no wire path to serve one. The client still holds the originals |
| Session-level | holds with a narrow meaning | one request's ordered python blocks of system and user text; no state across requests, no session id |
| All extractions are logged with tokens saved | holds for applied, successful calls with provider usage | `app/more_layers.py` `flush_code`; a failed call or an unparsed usage books no row; shadow is counted, never booked |
| Tokens and dollars are separate fields, never in routing savings | holds, with one overstatement, open | `layer_events` columns, `app/metrics.py` `record_layer_event`. Dollars are valued at the fresh input rate on every turn, though re-sent history would mostly be a cache read |
| Peek tagline and dashboard show the category | unverified | both read the layer summary; not checked for this layer on screen |
| Kill switch | holds | `CHEAPER_LAYER_INST_EXTRACT`, `CHEAPER_LAYERS_DISABLE`, `x-cheaper-layers-off`, `x-cheaper-literal` |
| Under 200 ms p95 added | **failed, fixed** | before: median about 300 ms at 238k characters and about 800 ms at 596k (deep copy of every method for the key). Now the key masks in place and only `MAX_REQUEST_CHARS` (200,000) are read, in order: about 125 ms and 130 ms on a machine at load 43. Text past the cap is sent in full; the number of blocks is still not bounded, only their characters |
| Local only, no routing, fingerprint or effort code, no prompt text stored | holds | module imports; `tests/test_inst_extract_spec.py`; events and ledger rows carry counts only |

### Open gaps (not fixed here)

1. **A redefined anchor makes the reference ambiguous.** If `A.area` is defined again with another body between the first
   copy and a later one, `identical to A.area above` still names it. Probed. The label and counting live in the shared
   `repeat_hoist.py`, so every repeated-definition layer has this.
2. **Some class-specific bodies are still shortened.** Zero-argument `super()` or `self.__x` resolve per class but read
   the same, so they match across classes. The named dunder layers skip these (`repeat_detect._class_specific`); this
   layer does not. A body naming its own class (`A.scale`) no longer matches (see below).
3. **The original-in-cache promise** (above) needs an owner decision on whether prompt text may be kept at all.
4. **Spec 2.1 premise** (real duplication between classes) is unmeasured for this layer by this pass.

Also corrected: the catalog row and this doc said "no decorator"; decorated instance methods are matched.

Tests: `tests/test_inst_extract_spec.py`, mutants in `scripts/inst_extract_mutations.py`.

## Self-referencing bodies (2026-12-24)

The key no longer masks the enclosing class name (`return C3()` had become "identical to C0.make above"). `inst_extract`
has its own detector and was fixed too. See `2026-12-21-repeat-hoist-engine.md`; test `test_repeat_self_reference.py`.

## Test evidence (2026-12-24)

At `bc8fd374` on fmp-2022-1 through heavy-run, nine gateway test files (this layer's two, the repeated-definition and catalog
tests): 1573 passed, and `scripts/inst_extract_mutations.py` caught 9 of 9 mutants. Not run: the whole gateway suite, CI,
any live traffic. The latency figures above are probe timings on the owner's Mac; the test asserts p95 under 200 ms.

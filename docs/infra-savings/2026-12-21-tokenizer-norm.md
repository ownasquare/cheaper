# `tokenizer_norm`: provider-specific text normalization (step zero)

Layer 4 of the code-and-text set. Spec: `2026-12-21-code-text-set-spec.md` section 4. Survey: `2026-12-21-code-text-set-survey.md`
sections 2, 3 and 4 (items 2 and 6). Written 2026-12-21 against `origin/dev` `92e7d83`. **observed** means read in this session;
**inferred** means not checked; **unverified** means the thing cannot be known from here and is said so.

**Verdict in one paragraph.** The gateway cannot count tokens, so any before/after figure it logs is a chars-based estimate
that names its basis, and no rule in this layer may be claimed to lower a provider's real count until the owner runs the offline
measurement in section 1.5. The library is built to that limit: it is a pure, deterministic, memoized, meaning-checked
normalizer of the user's own prose; `shadow` records what it would remove and changes nothing; `on` applies only the rules
the owner has approved for the exact tokenizer in use, and that list ships empty. Section 6 holds the measured ceiling.

## 1. How token counts are known here

The first job of this doc. The spec says "known to reduce token count for that provider's tokenizer" and "logged with before and
after token counts". Neither is possible from inside the gateway. The five ways a count could be obtained, and what each is good for:

| Source | What it is | Usable for before/after of a rule? |
|---|---|---|
| A tokenizer in the gateway | **None.** `requirements.txt` lists fastapi, uvicorn, httpx, tzdata, pytest. My grep over the manifests for `tiktoken`, `tokenizers`, `transformers` and `sentencepiece` did not match (positive control, `fastapi`: 1). `python3 -c "import tiktoken"` fails here. | No. |
| `layer_kit.est_tokens(chars)` | `int(chars / 3.5) + 1`. Its own docstring: "deliberately high ... used only for size gates ... Never recorded as a measurement." | Only as a labelled estimate (1.1). |
| Provider-reported `usage.input_tokens` | The true billed count of the one request that was sent. | No. Only one arm exists: the original or the normalized text, never both, so there is no per-request counterfactual. A population comparison of `shadow` against `on` is confounded by what the prompts were. |
| Provider `count_tokens` (remote) | `POST /v1/messages/count_tokens`. Docs: free, rate limited, "an **estimate**", "might differ by a small amount". | Not inside the gateway: it is a network call on the hot path and the spec's v1 rule is local only. **Yes, offline, run by the owner**: that is `scripts/tokenizer_norm_measure.py` (1.5). |
| An open tokenizer offline | tiktoken is open source, OpenAI only, not installed. | Evidence about the `openai` family at most, and that family never reaches `apply_more`. Not built. |

### 1.1 What the estimate can and cannot say

`est_tokens` prices a removed character at 1/3.5 of a token. A real BPE tokenizer does not: it splits text into pre-tokens first, and a
whitespace run is a piece of its own. The only primary source for any provider's rule that is public is tiktoken's, read this session
from `tiktoken_ext/openai_public.py` (HTTP 200, 5,613 characters, quoted by the fetching agent):

```
r50k_base : '(?:[sdmt]|ll|ve|re)| ?\p{L}++| ?\p{N}++| ?[^\s\p{L}\p{N}]++|\s++$|\s+(?!\S)|\s
cl100k    : ... | ?[^\s\p{L}\p{N}]++[\r\n]*+|\s++$|\s*[\r\n]|\s+(?!\S)|\s
o200k     : ... | ?[^\s\p{L}\p{N}]+[\r\n/]*|\s*[\r\n]+|\s+(?!\S)|\s+
```

What that says, and no more: a run of k spaces before a word becomes a piece of k-1 spaces plus a piece `" word"`, so a run of two or
more adds one pre-token; and a whitespace run that contains a newline is **one** pre-token whatever its length. So for tiktoken-style
splitting only the inline-run rule has a mechanism for saving, while blank-line and trailing-space rules have none. It does not say how
many tokens a piece costs (that is the vocabulary) and it is not Anthropic's tokenizer. The chars estimate therefore **overstates**
blank-line and trailing-whitespace savings under this mechanism and has no known direction for Anthropic. It is recorded as
`est_chars_3.5`, never summed into the savings ledger, never shown as tokens saved.

### 1.2 What the Anthropic docs say (observed, read 2026-12-21)

* Token counting page: the count "is an **estimate**"; counts "might include tokens added automatically ... You are not billed for
  system-added tokens"; `count_tokens` is free, 5,000 to 20,000 requests per minute by tier; it does not use prompt caching.
* "Claude 4.7 and later models and Claude Mythos Preview use a newer tokenizer. The same input text produces approximately 30 percent
  more tokens than on earlier models ... Recount prompts against the model you plan to use." **So "the anthropic family" is not one
  tokenizer.** Anything measured on one generation does not transfer. This layer keys its approvals by tokenizer id
  (`anthropic:4.7+`, `anthropic:pre-4.7`, `anthropic:unknown`), not by vendor.
* Thinking page: "A block can also be dropped after a model switch or an edit to the history", and a dropped thinking block is a cache
  "Miss from that block on". Editing an earlier user turn is an edit to the history, so the layer stands down when the request
  or its history carries thinking (section 3.6).
* My search of the docs for `tokenizer whitespace` returned pages with no statement about whitespace handling. That is "my search did
  not match", not "the docs say nothing".

### 1.3 Decision

1. Before and after counts in events are `est_chars_3.5` estimates with the basis named in the event. No `layer_events` ledger row is
   written for this layer (`tokens_avoided` stays unknown), because the house rule is that a figure the gateway did not measure is stored as
   unknown (`layer_kit.py` header; `metrics.row_is_priceable`).
2. The measured quantities that are real are counts: blocks seen, blocks changed, per-rule substitutions, characters and UTF-8 bytes
   removed. Those are what `shadow` accumulates.
3. `on` applies only rules in an owner-approved allowlist, per tokenizer id. It ships empty, so `on` is a no-op with
   reason `no_approved_rules` until the owner has run the measurement.

### 1.4 The measured claim, if there ever is one

A rule is approved for a tokenizer id when `count_tokens` on that model says the normalized sample is shorter, over a corpus of the
owner's real prompts, with a stated margin. Nothing in this repo claims that today. Every sentence in this doc of the form "rule X lowers
the count" is **unverified**.

### 1.5 The offline measurement the owner runs

```
ANTHROPIC_API_KEY=... python3 scripts/tokenizer_norm_measure.py --counter anthropic --model <MODEL-ID> <SAMPLES-DIR>
```

It reads text samples, applies each rule alone and all rules together, asks `count_tokens` for the before and after of each, and prints one
table plus the allowlist entry it would suggest. It writes nothing and approves nothing. `--counter chars` (the default) needs no key and is
what section 6 used. Free per the docs; not run by this thread (no key was used).

## 2. Premise checks (survey section 4 items 2 and 6)

| Premise | Verdict |
|---|---|
| A different tokenizer per vendor makes a per-vendor rule table worth having | **Partly.** Different tokenizers exist and differ by generation inside one vendor (1.2). Whether a *whitespace* rule differs in effect is unmeasured. The table is per tokenizer id, with one shared candidate list and evidence notes (3.3). |
| "Rules known to reduce token count" | **False as stated** for every provider this gateway can reach: unverified (1.4). |
| Normalization never changes meaning | **Not provable for punctuation spacing**, which deletes a space (a ternary `a ? b`, an emoticon ` :)`, French spacing). It is provable for whitespace-only rules under the spec's own test (3.2). So punctuation spacing is implemented as an **observe-only** rule: counted in `shadow`, never applied. |
| The saving per request is worth the cache risk | **Open.** Provider caching is a prefix cache and the client re-sends its original history. A pure function applied the same way on every call keeps the prefix stable (3.5), but turning the layer on or off mid-session moves the prefix once. The median prompt in the survey's measurement is about 256,000 tokens, so one break costs far more than any whitespace saving on that request; the layer is only worth enabling at a session's start (section 7). |
| Original text stays "in the local cache" | **Not needed.** The layer never has to restore text: it is a pure function of the text it is given, and the client holds the original. Nothing is stored on disk. The memo (3.5) holds digests, and the changed output only in memory. |

## 3. Design

### 3.1 Scope: the user's own prose, and nothing else

Touched: `messages[*]` with `role: "user"`, either a bare `str` content or `type: "text"` blocks with a `str` `text`.
Never touched: `system`, `tools`, assistant turns (including their `thinking` blocks), `tool_result`, `tool_use`, images, documents,
`cache_control` (kept on the same block; block count and order never change), any text block that contains a harness marker
(`<system-reminder>`, command wrappers, hook and task notices, a compaction summary), and any block over `MAX_BLOCK_CHARS`.

Inside a touched block these lines and spans are left byte-for-byte: fenced code (an unclosed fence protects the rest of the block), 4-space
or tab indented lines, table rows, block quotes, diff regions (a blank context line in a diff is one space, so trailing-space stripping would
break a patch the model quotes), shell-prompt lines, JSON-looking lines, error and stack-trace lines, lines that start with a line number
(`cat -n`, `12|`), columnar lines (two or more internal gaps of 4+ spaces), lines starting with `-` or `+` (diff lines, bullets), lines over 1,200
characters, inline code, and double-quoted strings. A block that looks like code (3 or more code-looking lines and at least 20% of its non-blank lines) is skipped whole. A block
with a `\x00` in it is skipped. Whitespace-only blocks are skipped, and a rule can never turn a block into an empty one.

### 3.2 The rules, and the invariant that checks them

| Rule | Invariant | What it does | Tiktoken-style mechanism |
|---|---|---|---|
| `crlf` | I1 | `\r\n` becomes `\n` | none |
| `nbsp` | I1 | U+00A0, U+2002-2006, U+2008-200A, U+202F, U+205F become one ASCII space | possible (multi-byte space) |
| `inline_ws` | I1 | a run of 2+ spaces or tabs, or a lone tab, inside a line becomes one space; leading indentation is kept | yes: one fewer whitespace pre-token per run |
| `trailing_ws` | I1 | spaces and tabs at the end of a line are removed | none (absorbed by the newline piece) |
| `blank_lines` | I1 | 2 or more consecutive blank lines become one | none (one pre-token) |
| `edge_blank` | I1 | leading and trailing blank lines of the block are removed | none |
| `space_before_punct` | **I2, observe-only** | a space before `, ; . ! ?` that is followed by whitespace or the end of the line is deleted | unknown |

I1: `" ".join(a.split()) == " ".join(b.split())`, the spec's "whitespace-collapsed text is identical before and after". I2:
`"".join(a.split()) == "".join(b.split())`. The library checks the invariant on every block it changes and returns the original if it fails
(counted as `invariant_violation`). The applied path is I1 only; I2 is reachable only as shadow counting.

### 3.3 Families and tokenizer ids

`CANDIDATES` is the list of rules a family's shadow run counts; the `openai` family counts only `nbsp`, `inline_ws`, `space_before_punct`
(the rest have no mechanism, 1.1); every other family counts all seven. Evidence for each is a string in the table and says
"none" except where 1.1 gives a mechanism. `tokenizer_id(family, model)` returns `anthropic:4.7+`, `anthropic:pre-4.7` or
`anthropic:unknown` from the model id (the docs' own cut: 4.7 and later, the 5-series, Mythos), and the family name otherwise.
`ON_FAMILIES = ("anthropic",)`: other families are shadow only, as the spec's survey requires.

### 3.4 The allowlist

`tokenizer_norm_approved.json` next to the module (override: `CHEAPER_TOKENIZER_NORM_APPROVED`), same pattern as `output_budgets.json`:
read with an mtime cache, never raises, drops any entry that is not a known I1 rule or a known tokenizer id. It ships as
`{"version": 1, "approved": {}}`. `on` applies `approved[tokenizer_id]`; empty means the event says `skip:no_approved_rules`.

### 3.5 Determinism, memo, prefix stability

`normalize(text, rules)` is a pure function of its two arguments. Applied to every user prose block on every call, the same history
always produces the same bytes, so the cached prefix does not move between turns. The memo keys on
`(RULES_VERSION, rules, blake2b-16 of the text)`, bounded by entry count and by total stored characters, thread-safe, in memory only. A block with
nothing to change stores a digest and a flag, no text. A test pins that a memo hit equals a recompute, and that the fast path
(a cheap regex that rules out blocks no rule could change) equals the full path on a fuzz corpus. Bumping `RULES_VERSION` or approving a rule moves
the prefix of every session in flight once; both are deliberate acts.

### 3.6 Stand-down conditions

`off`; family not `anthropic` for `on`; not a messages-shaped body; thinking requested (`lk.has_thinking`) or any assistant `thinking` or
`redacted_thinking` block in the history (1.2); no tokenizer approval; no user prose. Each is a reason on the event. In `shadow`
the thinking skip is recorded too, so the owner learns how much traffic the guard excludes.

### 3.7 Entry point and wiring

`pre_forward(body, *, provider, headers, session, sink, env, model, approved, memo) -> (body, ctx)`, shaped like
`output_budget.pre_forward`: `ctx` is `None` when off, `body` is the caller's object when nothing changed, and a changed request copies
only the path to each changed message. The `apply_more` stage is **not** in this change (its own small PR, survey section 3): the stage
position is after `rewrite`, `partial_eval`, `dead_code`, `ast_diff`, `type_strip`, `docstring_compress` and before `var_elision`,
`toolsubset`, `prune`, `branch_prune`, hoist, delta, budget.

## 4. Boundaries with sibling layers (read, not copied)

* **`rewrite`** (`layer-rewrite-b184ad`, untracked `query_rewrite.py`, 747 lines, 0 commits ahead, read only): phrase-level compression of the same user blocks
  with a decision memo kept on disk. This layer has no phrase table and no paraphrase; it is whitespace only. The two compose in the
  survey's order, and this layer is a pure function of whatever `rewrite` emits. I copied nothing from that branch. Its protected-span list and this layer's
  overlap in intent; when `rewrite` lands, the two maskers should become one (a follow-up, not a second normalizer today).
* **`packing`** (`layer-packing-a44a1e`, nothing written yet): cache-breakpoint layout per family. It changes no text, so no overlap beyond
  stage order.
* **Fragment set `ws_norm`** (`2026-12-21-fragment-set-survey.md` section 4): declared a strict subset of this layer. Its stated gap, punctuation
  spacing, is here as the observe-only `space_before_punct`.
* **`multiline_collapse`** (multiline set): its whitespace half is this layer. **`dup_line`** (constprop set) owns runs of identical non-blank
  lines; both collapse blank lines. Whichever lands first wins; `blank_lines` is idempotent and composes.
* **`dict_norm`, `num_compress`, `path_norm`, `synonym_compress`**: other edits of the same blocks; none is a whitespace rule.

## 5. What this change touches

New: `cli/assets/gateway/app/tokenizer_norm.py`, `tokenizer_norm_approved.json` (empty), `scripts/tokenizer_norm_measure.py`,
`scripts/tokenizer_norm_mutants.py`, `tests/test_tokenizer_norm.py`, `tests/test_tokenizer_norm_measure.py`, this doc.
Last commit (registration): `layer_kit.LAYERS` (one name per line), one `features.py` row (`wired=False`), and the three tests that pinned the
layer count (`test_layer_kit.py`, `test_features.py`, `test_layers_endpoint.py`), which now derive it from `LAYERS`. No edit to `app.py`,
`router.py`, `fingerprints_*`, `more_layers.py`, the tagline or the dashboard. Importers of `layer_kit` and `features` are the 25 test files
listed in section 8.

## 6. Measured ceiling

**Instrument:** `scripts/tokenizer_norm_measure.py --counter chars`, which runs the library's own `normalize`. **Corpus:** the 99
`docs/**/*.md` files in the repo, 1,262,734 characters. Written by agents and by the owner (it includes the owner's pasted spec text),
**not prompts**. Run 2026-12-21 on the rebased branch.

| Rule | Changes outside protected regions |
|---|---|
| `crlf`, `nbsp`, `inline_ws`, `trailing_ws`, `blank_lines`, `space_before_punct` | **0** |
| `edge_blank` | 98 of 99 files: the final newline of the file, an artifact of reading files (a typed prompt has none) |

Controls, because a zero is a fact about the query until it is checked: before any protection the corpus holds 683 double-space runs, of which
678 sit on lines the layer protects (tables, bullets, indented lines, fences) and 5 inside inline code on 3 lines; 1 trailing-space line; 24 runs of
3+ newlines, all inside fences or protected lines; 0 tabs, 0 NBSP-family characters, 0 CRLF. A positive control through the same instrument
(`a   b  \n\n\n\nc`) reports `inline_ws` 2, `trailing_ws` 1, `blank_lines` 2.

**What this says:** on the only corpus available the ceiling of every rule is zero characters, so there is nothing to claim. **What it does not
say:** whether real prompts are as clean. Text pasted from a word processor, a PDF or a web page, and typed chat messages, may carry NBSPs, trailing
spaces and double spaces; that is **inferred, not measured**. I did not read raw session transcripts (the secret-safe rule forbids it without a named
sanitizer), and the event store holds no text. The number that can settle it is the `shadow` count from real traffic, which needs the `apply_more`
stage; that stage is the next small change and is **not built here** (spec rule: a near-zero ceiling ends at the doc and a shadow library).

**Overhead (observed, this Mac, 15 runs each, shadow mode, `claude-opus-5-5`):** a request with 151,950 characters of messy user prose in 400 turns plus
a 160 KB `tool_result`: cold p95 7.2 ms (empty memo), warm p95 2.1 ms; a 20-message body: 0.04 ms. The budget is 200 ms. The test pins cold p95 under
100 ms and warm under 50 ms.

## 7. Decisions for the owner

1. Run section 1.5 on real prompts for each model you use, then approve rules per tokenizer id. Until then `on` does nothing.
2. Enable this layer, if ever, at the start of a session: flipping it mid-session moves the cached prefix once (3.5).
3. Whether `space_before_punct` may ever leave observe-only: it deletes a character, so the whitespace-collapse test cannot vouch for it.
4. Whether to build the `apply_more` stage now, in `shadow` only (counts, no change to any request), to get the real-traffic number the doc cannot.

## 8. Verification record (2026-12-21)

* **Tests that fail without the change:** `test_tokenizer_norm.py` (80 tests: meaning on a 2,500-string seeded fuzz corpus, idempotence, fast path equals
  full path, each rule, protected spans, harness text, modes, thinking stand-down, prefix stability, memo, tokenizer ids, allowlist, latency, registration)
  and `test_tokenizer_norm_measure.py` (13, known answers by hand, fake counters of known shape).
* **Mutation check:** `scripts/tokenizer_norm_mutants.py`, **20 of 20 mutants killed**, control passed (heavy-run `--local`). Each mutant names the test that went red, e.g.
  the fence mutant by `test_protected_text_is_returned_byte_for_byte`, the dropped meaning check by `test_a_rule_that_breaks_the_invariant_is_refused`, the removed
  thinking guard by `test_it_stands_down_when_thinking_is_requested`. Red-green-red on one found defect: the call cap in the measurement script let a counted
  variant overshoot `--max-calls` (20 calls against a cap of 10); the test caught it and the fix was made.
* **Blast radius:** the 23 existing test files that import `layer_kit`, `features`, `layers` or `more_layers`, plus the two new files (25 in all), with
  `CHEAPER_FEATURES_FILE` pointed at a missing path: **1,011 passed, 17 failed**. The 17 are all in `test_max_tokens_adapt.py` (one cap test and 16
  `budget` mode-agreement cases) and fail **by the same names at `origin/dev` `e6050ca` without this change** (detached sparse worktree, same paths, same flags,
  marker count `tokenizer_norm` in `layer_kit.py` there: 0). They belong to the `max_tokens_adapt` thread, not to this one.
* **One regression of mine, found by that run and fixed:** `test_layer_kit.py::test_per_request_header_kills_only_the_named_layers` pinned the list of `on` layers, so the new name
  broke it; it now derives the list from `LAYERS`.
* **Environment on this Mac, not this change:** without the missing-path override, 3 more tests fail at the baseline as well
  (`test_layers_endpoint.py::test_the_body_shape_and_defaults`, two in `test_more_layers_seam.py`): `~/.cheaper/features.json` (86 bytes, written 2026-12-20 23:00,
  not by this thread) overrides `hoist` to `on`. Pointing `CHEAPER_FEATURES_FILE` at a missing path removes them.
* **Not run / unverified:** the provider `count_tokens` measurement (no key used); any real-traffic shadow count; CI; the Node suites (nothing in `cli/` changed);
  `reviewer`, `reviewer-qa`, UAT and the audit lanes as separate phases (recorded on the board).

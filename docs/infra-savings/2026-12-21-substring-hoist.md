# `substring_hoist`: repeated text becomes a pointer, defined once inline

Layer 5 of the AST-diff set (spec `2026-12-21-ast-diff-set-spec.md` section 5), phase one-b. Step zero, the go/no-go and
the premise checks are in `2026-12-21-substring-hoist-step-zero.md`; read it first. Code:
`cli/assets/gateway/app/substring_hoist.py`. Tests: `cli/assets/gateway/tests/test_substring_hoist.py`. Scripts:
`scripts/substring_hoist_ceiling.py`, `scripts/substring_hoist_mutations.py`.

**Status: a shadow-first library. Nothing in `app/` calls it, the `Feature` row says `wired=False`, and it is off by
default.** Verdict (step zero): GO as a shadow measurement library; NO-GO to rewrite tool results until a response-side
expander or an A/B shows a model handles pointers.

## 1. What it does

A session repeats itself: a long path prefix on every line of a `grep` result, a reminder block appended to many turns.
Those repeats are resent on every request. The layer replaces a repeated unit with a short pointer, and writes the unit
out ONCE, inline, at the first place it is replaced:

    ...§1=/Users/dev/.../the-project/src§/mod_7.py:8: def handler_7(request)...      <- first rewritten use defines
    ...§1§/mod_9.py:10: def handler_9(request)...                                    <- every later use is a pointer

One line of legend is written once per request, in the block holding the first definition, telling the model that `§n§`
is shorthand and that the full text, never the pointer, goes into any tool call.

## 2. How it stays cheap to the cache

Provider prompt caching is by prefix, and the client resends its whole history each turn. The spec's design (a reference
table "sent once or when it changes") loses either way: a table at the front moves the prefix whenever it grows, and a
table at the end is uncached input. So there is no table. **The rewrite of block `i` depends only on blocks `0..i`**
(an online dictionary), so a resent history rewrites to the same bytes for the part already sent. Every gate is causal
for the same reason:

| Gate | What it does | Why it is causal |
|---|---|---|
| message floor (`MIN_MESSAGES = 6`) | no definition before message index 6 | an index, not a property of the request |
| char budget (`CHAR_BUDGET = 400 000`) | the rewrite stops at the block where cumulative rewritable chars pass it; later blocks stay literal | cumulative chars up to a block are fixed once that block exists |
| delimiter stop | the rewrite stops at the first block whose text (or a `tool_use` input, the copied-pointer case) contains `§` | a block either contains it or not |
| activation index | a session first seen with more than 3 messages starts at its current length; blocks already sent stay literal forever | switching on mid-session cannot move a warm prefix |
| promotion test | a unit is defined when its prior sightings predict the definition (and the legend, once) is repaid | counts of earlier blocks only |

The cost of getting this wrong is large and silent: a whole-request gate (the spec's "skip when total savings are under
100 tokens") flips once, and the flip is a cache write of the entire history, 1.25x instead of 0.1x. On a 20 000-token
history that is about 75 turns of savings to recover (inferred from the multipliers `cache_prefix.py` uses; no provider
call was made). `test_a_resent_history_rewrites_to_the_same_bytes` and 40 random sessions pin the property, and the
mutation `whole_request_floor` (the spec's rule) turns it red.

## 3. What it rewrites, and what it never touches

Only USER messages, and only two kinds of text in them: the user's own text (zone `text`) and `tool_result` text (zone
`tool_result`). Never: `system`, `tools`, any assistant block (`text`, `tool_use`, `thinking`, `redacted_thinking`), images,
documents, text blocks that carry `citations`. `cache_control` keys are copied through. The caller's body is never
mutated; the layer returns a copy, or the very same object when nothing changed.

`tool_result` is the **quoted** zone: the model reads a path there and writes it into its next `Read`/`Edit`/`Bash`
input, and a pointer copied into a tool call is a broken path. `on` rewrites only the zones named in
`CHEAPER_SUBSTRING_HOIST_ZONES` (default `text`). `shadow` measures both. If a body carries a `context_management` edit
the quoted zone is dropped, because provider-side clearing of an old result would remove the definition that later
pointers rely on. A pointer the model copies into a `tool_use` input is detected from the next request alone (the
delimiter is in the client's history), and the rewrite stops there.

Units, a deliberately small set so the pass is linear: paragraphs (>= 160 chars), lines (>= 48) and directory prefixes of
path tokens (>= 32). A whole duplicate tool result is not claimed (tool-result reuse owns it); it is counted apart.
Credential-shaped and private units are never promoted: keys and tokens, JWTs, bearer headers, `.env` lines, emails,
phone numbers, SSNs, Luhn-valid card numbers, high-entropy tokens; a block with a PEM header is skipped whole. Skip
reasons are counted by class name, never by text.

## 4. Net accounting, and the ledger

There is no tokenizer in the gateway, so every figure is an ESTIMATE and says so (`BASIS = est_cpt4.5_ptr4_def5_legend60`).
Savings credit the literal at 4.5 chars per token (a high ratio: fewer tokens credited); costs are fixed token charges,
not char ratios: **4 per pointer, 5 per definition wrapper, 60 for the one-line legend**. A use must net 3 tokens, which
derives the 32-character floor; a definition must be repaid, with the legend on the first one, by what its prior
sightings predict. A 22-character prefix such as `cli/assets/gateway/app` therefore never pays and is never hoisted (a
test pins it). The per-request net counts what THIS request no longer carries, which is every use in the resent history,
valued at `token_class="cache_read"` (the lowest rate; most removed tokens would have been reads).

* `on`, a request that was rewritten: after the provider answers with `usage_source == "body"` and status 200, one row,
  `tokens_avoided = max(net, 0)`, `tokens_spent = max(-net, 0)`, `basis = BASIS`, `request_id` from the usage (the table
  is idempotent on `(request_id, layer)`, so a replayed callback is a no-op). The row's `detail` holds counts, token
  estimates and skip-reason names, never text, and stays under 1500 bytes (the ledger keeps 2000).
* `shadow`, a request that would have hoisted something: a row with `tokens_avoided = 0`, `tokens_spent = 0`,
  `basis = BASIS:shadow` and the same counts-only `detail`, plus `ceiling` per zone. This is how `terminate_shadow`
  records, and it can never add a dollar to the layer savings. `fold_shadow_details(details)` adds those rows up.
* Never blended into routing savings (`layer_summary()` is separate from `summary()`); tokens and dollars are separate
  columns.

## 5. Switches and the seam

`CHEAPER_LAYER_SUBSTRING_HOIST = off | shadow | on` (default `off`), `CHEAPER_LAYERS_DISABLE=1`, per request
`x-cheaper-layers-off: substring_hoist|all`, and `CHEAPER_SUBSTRING_HOIST_ZONES=text,tool_result` (default `text`).
`x-cheaper-literal` (named in the survey, **not on `origin/dev`, proposed here**) skips one request. Flipping any of these
in the middle of a session moves the prefix once; use the fleet switch, not the header, for anything but a test.

The layer registers as `substring_hoist` in `layer_kit.LAYERS` and one `Feature` row (`wired=False`: a switch for an
uncalled layer does nothing, and `features.py` refuses it with `not_wired`). The seam mirrors `output_budget`:

    new_body, ctx = substring_hoist.pre_forward(body, provider=..., headers=req_headers, session=..., sink=...,
                                                env=..., record_event=..., model=...)
    substring_hoist.post_usage(ctx, usage, sink=...)          # from on_complete

**Wiring is not in this change** (its own small PR, rebased right before it lands; `app.py` is not this thread's): in
`more_layers.apply_more`, read one more mode, call `pre_forward` on `cur` BEFORE the hoist+delta block (the cache layers
then digest the rewritten text, which is stable), and call `post_usage` from `on_complete`. The survey's order is
`dead_code`, `ast_diff`, `substring_hoist` last of the transforms; the first two have no code yet.

## 6. What it affects

* New: `substring_hoist.py`, its tests and two scripts. Edited: `layer_kit.LAYERS` (one name), `features.FEATURES` (one
  row), and the exact-set assertions in `test_layer_kit.py`, `test_features.py` and `test_layers_endpoint.py`. Importers
  of the new module: none. One visible effect: `GET /api/v1/layers` (`app.py:770`) now lists a seventh mode,
  `substring_hoist: off`, because it reads `layer_kit.LAYERS`.
* Memory: the session gate holds one integer per session, at most 512 sessions. No text is stored anywhere.
* Latency: one linear pass over at most 400 000 rewritable chars, no regex backtracking (the path pattern is anchored by
  a look-behind), no network. Measured in section 7.
* A restart of the gateway forgets the activation index: a session that was already being rewritten is then first seen
  mid-stream, its earlier blocks stay literal, and the cache misses once. Not avoidable without storing state.

## 7. Latency

On a 346 000-char request (48 tool results, all zones) the pass takes about 23 ms; the 154 KB grep fixture takes about
10 ms. `test_added_latency_stays_inside_the_budget_on_a_large_request` bounds the p95 of `pre_forward` in `shadow` (two
passes) under `layer_kit.LATENCY_BUDGET_MS` with the `layer_kit` timer. The cap is a deterministic char budget, not a
wall-clock abort, because an abort that depended on load would flip the prefix.

## 8. Other sets that propose the same mechanism

Later sets landed specs that propose "repeated text becomes a pointer" again: intern `string_intern`, fragment
`fragment_cache` and `boilerplate_extract`, dict-norm `const_table`, constprop `dup_line`, dead-branch `entity_coref`,
array-trunc `sig_cache`, dict-expand `assert_extract`, list-expand `url_short`. Their surveys already say "one
reference-table mechanism, not five" and ask the owner to decide. **This is the only one with code.** It also settles
what each of them would otherwise re-answer: prefix stability (the online dictionary), where a pointer may and may not
appear, credential exclusion, the delimiter, net accounting with fixed charges, and a ledger shape. Recommendation, for the
owner: those lanes import `plan_rewrite` (or its unit classes) and add only what it does not cover (identical string
literals inside one block, numeric literals, URLs), rather than build a second table.

## 9. What was measured

Every figure is an estimate on FIXTURES built from this repository's own text (`scripts/substring_hoist_ceiling.py`;
real `git grep`, `git log --stat`, `cat -n` and doc prose, plus two labelled synthetic fixtures). **It is not a traffic
measurement**, and no transcript or harness history was read.

| Fixture | request (est. tok) | `text` zone net | quoted zone adds | share of request |
|---|---|---|---|---|
| `git grep -n`, repo-relative paths (real) | 20 697 | 0 | 0 | 0 % |
| same, 111-char absolute root as the prefix (real text, prefix added) | 46 137 | 0 | 16 793 | 36.4 % |
| `git log --stat` (real) | 736 | 0 | 0 | 0 % |
| `cat -n` of 6 files, one read twice (real) | 22 151 | 0 | 0 (2 065 of whole-duplicate blocks, not claimed) | 0 % |
| design-doc prose, control (real) | 2 597 | 0 | 0 | 0 % |
| `pytest -v` shaped lines (**synthetic**) | 13 358 | 0 | 383 | 2.9 % |
| a reminder block on every 4th turn (**synthetic**) | 1 011 | 272 | 0 | 26.8 % |

* **The quoted zone holds almost all of it, and it is the zone that is not rewritten.** With short relative paths the
  prefix never reaches the 32-character floor and nothing is found; with a long absolute root it is a third of the
  request. Whether real tool results carry long absolute prefixes is unknown here: `shadow` rows answer it.
* **The safe zone has one synthetic data point.** How often boilerplate repeats in real user text is unmeasured.
* The savings are valued at the lowest rate (`cache_read`), so in dollars they are a fraction of the token share.

**Tests.** `test_substring_hoist.py` has 57 tests (the isolated mutation copy runs 55 and skips the 2 that read the
repository). They cover the round trip, a unique string left intact (same object), the length floor and the message
floor, a recount of the net from the rewritten text alone, ten credential and private classes with a benign control
(so the exclusions are not vacuous), prefix stability over growing histories, 40 random sessions, an activation index, a
delimiter, a copied pointer and a char budget, the zones and every block that is never touched, the kill switches, the
ledger rows (`cache_read`, a loss as `tokens_spent`, shadow as zero, a replay, a failing writer, the real `Metrics`
ledger) and a latency bound.

**Mutation check** (`scripts/substring_hoist_mutations.py`, under heavy-run): the unmutated copy is green (55 passed), each
selection is run unmutated first as a control, then **19 of 19 mutants are killed by their named test**: no message floor,
secrets not checked, collision ignored, assistant blocks rewritten, quoted zone on by default, valued as fresh input,
legend free, pointer free, shadow rewrites, **the spec's whole-request floor** (the prefix test goes red), activation
ignored, duplicates claimed, `cache_control` dropped, no char budget, copied pointer unseen, length floor removed, PEM
not skipped, trim ignored, `x-cheaper-literal` ignored. An earlier edit of mine pinned `len(modes) == 6` in
`test_layers_endpoint.py`; the blast-radius run caught it (`7 == 6`) and it now follows `LAYERS`.

## 10. Unverified, stated plainly

* **Whether a model reads and writes pointers correctly.** Nothing here calls a model. The legend is an instruction, not a
  proof, and a copied pointer is a broken path. This is why the quoted zone is off in `on`.
* True token counts: every figure is an estimate (no tokenizer in the gateway), and a Unicode `§` may cost more than the
  4 tokens charged. The estimate is deliberately pessimistic on savings; the direction of the error was not measured.
* Real-traffic repetition and path length (fixtures only), and how often boilerplate repeats in real user text.
* The cost of a gateway restart mid-session, and of a client that compacts its own history (both move the prefix once).
* Whether provider-side clearing (`trim`) already empties the same tool results, which would make the quoted-zone savings moot.
* Windows paths and URL prefixes are not units (v1).

## 11. Proposed follow-ups (not started)

1. **Wire `shadow` into `apply_more`** (its own small PR, rebased right before; the stage sits before hoist+delta). It is
   the only way to measure real traffic, as counts-only rows read through `fold_shadow_details`. Needs the decide-path
   owner's eyes on any `app.py` touch; `more_layers.py` itself is the shared seam.
2. **A response-side expander** at the handler seam: rewrite `§n§` back to its definition inside a `tool_use` input before
   the client runs the tool. This is what unlocks the quoted zone. Streaming makes it real work (the input arrives in
   `input_json_delta` pieces), and it is not this thread's ground (board hard rule 1).
3. **An A/B** using `shadow` as the control group: in `on`, count a `§` inside a `tool_use` input on the next request, which
   is a pointer the model copied. Zero copies over a meaningful sample is the evidence the zone needs.
4. **Cold-cache activation**: when the gap since the session's last call passes `TTL_SECONDS`, activation could reset to 0
   for free (the whole prefix is written anyway). Needs a per-session timestamp the gate does not keep.
5. **A repeated-text owner decision** (section 8): one mechanism for the nine proposals.

## 12. Blast radius, and what was not run

Derived by grep, not recalled: the files that import or pin `layer_kit.LAYERS`, `features.FEATURES` or `apply_more`
(`test_layer_kit`, `test_features`, `test_features_api`, `test_layers_endpoint`, `test_more_layers`,
`test_more_layers_order`, `test_more_layers_seam`, `test_more_layers_meta`, `test_layer_events`) plus this layer's own
file. **231 passed**, ten files, `heavy-run --local`, on the branch rebased onto `origin/dev` `05285b2`, with
`CHEAPER_FEATURES_FILE` pointed at an absent path because the real `~/.cheaper/features.json` on a developer Mac can hold
an override that the endpoint test reads (isolated, not re-baselined). The first run of this set found one failure that
was mine (`len(modes) == 6`, section 9); it is fixed and the set is green.

Not run: the rest of the gateway suite, a live gateway, and any wiring (there is none). `scripts/` tests that need `git`
history run only inside the repository. The mutation check ran once, on this commit.




# Layer `substring_hoist`: step zero (spec section 5, phase one-b)

Written 2026-12-21 (board time) on a branch cut from `origin/dev` `416573d`. **observed** = read or run in this thread;
**inferred** = reasoned, not checked; **unverified** = nothing here can check it. Spec:
`2026-12-21-ast-diff-set-spec.md` section 5. Survey: `2026-12-21-ast-diff-set-survey.md`. No transcript or harness
history was read (survey section 5).

## 1. Verdict

**GO, as a shadow-only measurement library. NO-GO to wire `on` for the zone where the money is.**

* The mechanism works and can be made prefix-stable by construction (4a). On a fixture whose tool results carry a long
  absolute path prefix it removes about a third of the request's tokens; on every fixture with short relative paths,
  with prose, or with whole-file re-reads it finds nothing above the floor (section 5).
* Almost all of that saving sits in **`tool_result` text, the text the model copies into its next `Read`/`Edit`/`Bash`
  input**. A pointer copied into a tool call is a broken path. Nothing in this thread can show the model resolves a
  pointer (no network, no model). So the quoted zone is **measured in shadow and not rewritten by default** until a
  response-side expander exists (a handler seam, board hard rule 1: not this thread's) or an A/B says it is safe.
* The zone that is safe to rewrite, non-quoted `text`, has **no measured ceiling on real traffic**: the only fixture
  that reaches it is synthetic (a repeated reminder). Shadow counters (counts and sizes only) are how it gets measured.
* Delivered: library `cli/assets/gateway/app/substring_hoist.py` with `shadow` and `on`, tests, a ceiling script, a
  `Feature` row (`wired=False`), a doc. Wiring into `apply_more` is a separate small change and, until the siblings
  `dead_code` and `ast_diff` land, has nothing to sit after (survey section 3).

## 2. Insertion point (observed)

| Fact | Where |
|---|---|
| The request seam: `layers.apply_request` then `more_layers.apply_more`, each returning `(body, headers, on_complete)`; `json.dumps(up_body)` follows | `app.py:1075`, `:1084`, `:1087` |
| `apply_more` acts only for `family == "anthropic"` and a dict body; one mode per stage; hoist+delta (`cache_prefix.run_cache_layers`), budget, prefetch, each stage in its own `try` | `more_layers.py:107-146` |
| `LAYERS` is one line; `layer_mode()` returns `off` for a name not in it | `layer_kit.py:43`, `:90-108` |
| Overhead timer and budget | `layer_kit.py:190` (`timed`), `:200` (`p95`), `:50` (`LATENCY_BUDGET_MS = 200.0`) |
| Ledger writer `record_layer_event(layer, tokens_avoided, tokens_spent, calls_avoided, model, token_class="cache_read", request_id, session, basis, detail)`; dollars valued only for `tokens_avoided > 0`; `tokens_spent` carries no dollar value | `metrics.py:744-830` |
| The cache layers write a ledger row only for a call they **applied**; shadow emits an event and a counter, never a saving | `cache_prefix.py:319-351` |
| Cache lifetime constant | `cache_prefix.py:45` (`TTL_SECONDS = 300`) |
| `Feature(...)` shape and the exact-set tests a new name must update | `features.py:62-75`, `:80`; `test_features.py:53`, `:58`; `test_layer_kit.py:30-31` |
| The shipped `hoist.py` is a **head breakpoint** (`cache_control` on tools/system), not text substitution, so `substring_hoist` does not duplicate it | `hoist.py:1-31` |
| `x-cheaper-literal` is not on `origin/dev` (grep over `cli` and `docs` finds only the survey lines that name it as proposed) | proposed here, section 6 |

Insertion: a body transform, last of the transform stages, before hoist+delta. The cache layers then digest the rewritten
text, which is fine only because the rewrite is prefix-stable (4a).

## 3. What the sibling threads hold (observed, read-only)

Run 2026-12-21: `git -C <worktree> log origin/dev..HEAD --stat` and `status` for every `layer-*` worktree and the six
others, plus `gh pr list --base dev`. The shared notes folder was empty.

| Thread | State seen | Overlap with `substring_hoist` |
|---|---|---|
| `ast_diff`, `dead_code`, `relevance_decay`, `multi_probe` | 0 commits, clean | `ast_diff` and `dead_code` run before this stage and shrink code blocks; this stage sees what they leave. |
| `external-memory`, `incremental-tools`, `tool-result-reuse`, `template-select`, `rewrite`, `quota`, `race`, `packing` | 0 commits | Whole **duplicate tool results** are theirs (`incremental-tools`, `tool-result-reuse`). Not claimed here: the ceiling table reports them apart. |
| `prune` | uncommitted `scripts/prune_ceiling.py` | Same premise as 4a: editing a warm prefix rewrites everything after it at 1.25x instead of 0.1x, so an edit must be repeated identically on every later request. |
| `toolsubset`, `request-collapse`, `skeleton-reuse` | uncommitted scripts over the event store | None. The event store holds no text, so it cannot see repeated substrings. |
| `reverent-kirch` (`cluster`) | uncommitted `cluster_reuse.py`, shadow only, text-free signatures | None: stores no text or text-derived string, replaces nothing. |
| `optimistic-dijkstra` (`elide`) | commit `5c7fb01` (docs), uncommitted `elision.py` | None: it watches tool-call fingerprints. |
| `affectionate-nash` (`validate`) | commit `81ec914` (docs) | None. |
| open PR against `dev` | #25 (patterns, docs only) | None. |

Nothing on `origin/dev` or in any worktree implements text substitution. No code was copied from an unmerged branch.

**Addendum, after a second `git fetch` (53 commits, docs only).** Six later sets landed specs and surveys that
propose "repeated text becomes a pointer" again: intern `string_intern`, fragment `fragment_cache` and
`boilerplate_extract`, dict-norm `const_table`, constprop `dup_line`, dead-branch `entity_coref`, array-trunc
`sig_cache`, dict-expand `assert_extract`, list-expand `url_short`. Their own surveys name `substring_hoist` as the
mechanism owner or ask for "one reference-table mechanism, not five" (the intern survey requests an owner decision on
the board). None has code. This layer is the only one with a library, so the recommendation in the doc
(`2026-12-21-substring-hoist.md`, section 8) is that they import `plan_rewrite` and bring only what it does not cover.

## 4. Premise checks

**(a) The table lives in the request, so it moves the cached prefix. Derived design.** Prefix caching is by prefix and the
client resends its whole history each turn (survey). A table at the front that grows invalidates everything after it; a
table at the end is uncached input. Both lose. The design that does not: **define each shorthand inline at its first
rewritten use, and make the rewrite of block `i` a function of blocks `0..i` only** (an online dictionary). The same
history then rewrites to the same bytes on every later request, with no memo and no table to move. Every gate must be
causal for the same reason (a message-index floor, a char budget, a stop at the first collision, an activation index),
never a property of the whole request: a whole-request gate flips once and costs a cache write of the entire history
(1.25x instead of 0.1x), about 75 turns of savings to recover on a 20k-token history. **Inferred**: the arithmetic uses
the multipliers `cache_prefix.py` already uses; no provider call was made.

**(b) Where a pointer may appear. Decided; model behaviour unverified.** Never touched: `system`, `tools`, `tool_use`
(model-written input), `thinking`/`redacted_thinking` (signed), images, documents, text blocks that carry `citations`;
`cache_control` keys are copied through. Two zones are rewritable, both inside USER messages only (the model's own words are never rewritten, so it has no
pointer to imitate): `text` (the user's own prose) and `tool_result`
text. `tool_result` is the **quoted** zone: the model reads a path in a result and writes it into its next tool call. It
is off by default in `on` and measured in `shadow`. A copy is detectable from the next request alone (a `§` inside a
`tool_use` input), which is why a collision stops the rewrite (4d). Whether the model expands a pointer when it writes a
tool call is **unverified**; the one-line legend at the first definition tells it to, which is an instruction, not proof.

**(c) Credential-shaped and private text. Decided.** A unit is never promoted if it matches a key or token shape (`sk-`,
`AKIA`, `ghp_`, `xox*-`, JWT, `Bearer`), a `.env` line (`NAME_KEY|TOKEN|SECRET|PASSWORD=`), an email, a phone number, a
Luhn-valid card number or a high-entropy token; a block with a PEM header is skipped whole. Counters name the reason,
never the text. One test per class.

**(d) Pointer syntax and collisions. Decided.** `§n§` uses, `§n=text§` defines. `§` (U+00A7) is one rare character and a
unit's text never contains it. If the client's own text contains `§` anywhere (a `tool_use` input included: the
copied-pointer case), rewriting **stops at that block**; later blocks stay literal and earlier ones keep their rewrite,
so the prefix stays stable. A decoder (`expand`) restores the original text exactly; a round-trip test pins losslessness
and that every definition precedes its uses.

**(e) `context_management` (provider-side clearing).** `layers.py:187` reads it. If the provider clears an old
`tool_result` that holds a definition, later pointers lose theirs. So a body carrying a `context_management` edit gets
the `text` zone only. **Inferred** from the trim layer's description.

**(f) Whole-duplicate tool results are not this layer's.** Reported apart, never claimed.

**(g) Net accounting. Decided.** Token counts are **estimates**: a grep of `cli/assets/gateway` finds no tokenizer.
Savings use a high 4.5 chars/token so fewer tokens count as saved; costs are fixed token charges, not char ratios: 4 per
pointer, 5 per definition wrapper, 60 for the one-line legend. The minimum unit length falls out: a use must net 3
tokens, so 32 chars. A promotion must pay back its definition (and the legend, once) from what its prior sightings
predict. The ledger row is valued at `token_class="cache_read"`, the lowest rate, because most removed tokens would have
been reads. A net loss goes in `tokens_spent`.

## 5. Ceiling (prototype, scratch script; the committed script reproduces it)

Fixtures are this repo's own command output (real) plus two labelled synthetic ones. **They show what the mechanism can do
on text shaped like an agent session. They are not a traffic measurement.**

| Fixture | Zone | Net tokens | Share of request |
|---|---|---|---|
| `git grep -n` output, 14 chunks, **relative** paths (real) | tool_result | nothing above the floor | 0 |
| same output with this worktree's **120-char absolute root** as the prefix (real text, prefix added) | tool_result | 15 814 | 36 % |
| `git log --stat` (real), relative or absolute | tool_result | nothing above the floor | 0 |
| `cat -n` of 7 files, 2 read twice (real) | tool_result | 0 claimed; 4 908 tokens of **whole-duplicate blocks** apart | 0 |
| prose from a design doc (real, control) | text | nothing above the floor | 0 |
| `pytest -v` lines (**synthetic**) | tool_result | 0 claimed; 9 056 tokens of whole-duplicate blocks apart | 0 |
| a 480-char reminder appended to every 4th turn (**synthetic**) | text | 324 | 26 % |

Reading: the 22-character prefix `cli/assets/gateway/app` costs more than it saves once a pointer is charged 4 tokens, and
vanishes. The saving lives in **long prefixes inside listing-type tool results** (the quoted zone) and in **repeated
boilerplate paragraphs** (the non-quoted zone, synthetic here). Whether real tool results carry long absolute prefixes,
and how often boilerplate repeats, is **unverified**: only shadow counters on live traffic can say. Pass time on the
largest fixture (154 KB) was 11.6 ms in the prototype; the library is measured with the `layer_kit` timer.

## 6. Decisions that follow

1. Library with `shadow` and `on`. `shadow` never changes the body and writes no ledger row (it is the control group); it
   records, per zone, the net it would have made. `on` rewrites only the zones in `CHEAPER_SUBSTRING_HOIST_ZONES`
   (default `text`).
2. Session gate in memory, bounded: a session first seen with more than 3 messages gets an **activation index** at its
   current length; blocks before it stay literal forever. A restart loses the index (one cache miss; documented).
3. The per-request opt-out `x-cheaper-literal` is proposed here (not on `origin/dev`). Using it mid-session flips the
   prefix; the doc says so.
4. Shared lines: the `LAYERS` name, one `Feature` row (`wired=False`) and the exact-set test edits go in **one** commit,
   rebased last. Until the name is in `LAYERS`, `layer_mode` returns `off` and shadow tests would pass over nothing.
5. Stage order once wired: `dead_code`, `ast_diff`, `substring_hoist` last of the transforms, before hoist, delta, budget.
6. Unlocking the quoted zone needs a response-side expander at the handler seam (rewrite `§n§` back in `tool_use` inputs
   before the client runs the tool; streaming makes it real work) or an A/B with `shadow` as control and the
   next-request copy detector. Both are phase two and not this thread's.

## 7. Unverified, stated now

Model behaviour with pointers; real-traffic repetition and path length; true token counts (estimates only); the cost of a
gateway restart mid-session; the interaction with a client that compacts its own history; whether `trim` already empties
the same tool results first.


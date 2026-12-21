# Layer `boilerplate_extract`: step zero, and the boundary it ends at (fragment set, layer 5)

Written 2026-12-21 on a branch cut from `origin/dev`. **observed** = read or run in this thread, with the command or file
named; **inferred** = reasoned, not checked; **unverified** = nothing here can check it. A grep that matched nothing is
written "my grep did not match". Spec: `2026-12-21-fragment-set-spec.md` section 5. Survey: `2026-12-21-fragment-set-survey.md`
(sections 2 to 5 binding). No transcript or harness history was read.

## 1. Verdict: NO-GO, no module. The deliverable is this boundary doc, a measurement script and its tests.

`substring_hoist` (PR #54, open, a shadow-first library with code and 57 tests) already is the mechanism spec section 5
describes, and it is the only wire-legal form of it. The survey's section 2 verdict, "strict duplicate", holds, and step
zero found no slice left over.

| Question (survey section 4, item 5) | Result |
|---|---|
| (a) Wire form | The API is stateless and no provider dereferences a pointer. The only form that shrinks a request is a label the model reads, defined earlier in the SAME request, with only later copies replaced. That is `substring_hoist`'s inline online dictionary, `§1=text§` once and `§1§` after (section 3). |
| (b) Boundary with `substring_hoist` and `skeleton-reuse` | `substring_hoist` covers it (section 4). `skeleton-reuse` ended N/A on the same wire fact. Nothing of mine would survive as a separate module. |
| (c) Honest ceiling: how often does a block of 80 or more estimated tokens repeat more than twice in one request | Near zero on every fixture I could build without traffic: **0 hits in 943 requests of 1 to 8 items**, and one hit, one 184-token block in three spec docs, only when all 66 spec docs are forced into a single 239k-token request (net 295 tokens, 0.12%). The real event store cannot answer: it holds no text and no block digest (section 5). |
| (d) The 80-token floor, net of the label | Consistent at 3 copies and sensitive to the label's real cost, which no tokenizer in the gateway can settle (section 6). |

Touched: `scripts/boilerplate_repeat_ceiling.py`, `cli/assets/gateway/tests/test_boilerplate_repeat_ceiling.py`, this file and
my board row. **Not touched:** `layer_kit.LAYERS` (no name added), `features.py` (no `Feature` row: a switch for a layer that
does not exist would be a control with no effect), `more_layers.py`, `app.py`, `router.py`, `fingerprints_*`, `tagline.js`,
`dashboard.html`, `store.py`, `metrics.py`. No `layer_events` row is written, no `tokens_avoided` is claimed: this layer's
contribution is zero.

## 2. What I read

Observed: the spec (all), the fragment-set survey (all), the AST-diff spec section 5 and survey sections 3 and 4
(`substring_hoist`'s own spec), on `origin/dev`. From branches, read-only and never copied: `substring_hoist`'s step-zero
doc and layer doc (branch `claude/layer-substring-hoist-850bc5`, PR #54, read at tip `2a6bfcf`), `fragment_cache`'s step-zero
doc (`origin/wt/fragment-cache` `970f9e8`), `skeleton-reuse`'s feasibility doc (`origin/wt/skeleton-reuse` `2a40e33`), and
the PR #54 description. From code on `origin/dev`: `layer_kit.est_tokens`, the `decisions` and `layer_events` table
definitions in `metrics.py` (lines 495 to 596), the header of `store.py`, and the comment at `cli/src/peek/derive.js` lines
76 to 88. **Not read:** the bodies of `substring_hoist.py` and its tests (I read its docs, not its code), the other docs on the
survey's read-first list beyond the sections the sibling docs cite, and any provider documentation (I rely on `skeleton-reuse`'s
reading of it and `cache_prefix.py`'s docstring; both are cited, not re-read). Nothing from an unmerged branch was copied.

## 3. The wire form (check a)

**observed** in `cache_prefix.py`'s docstring, as `fragment_cache`'s doc quotes it, and in `skeleton-reuse`'s doc: no provider
accepts a block by reference, prompt caching is a byte-identical PREFIX cache, and "Nothing here shrinks a request".
`skeleton-reuse` read the Anthropic Files API page: a file reference exists only in `document`, `image` and
`container_upload` blocks, and its content "is priced as input tokens". So spec 5.2's "the table is sent once per session"
has no wire form: the client resends its whole history every turn, and the gateway is stateless between requests.

What does shrink a request is text the model reads, and it must satisfy two constraints that decide the design:

1. **Define and use inside one request.** The pointer's meaning has to be on the page the model sees, so the first copy (or
   the first replaced copy) carries the text and later copies carry a short label.
2. **Append-only.** Provider caching is by prefix. Rewriting an earlier turn moves the cached prefix and turns reads at
   about 0.1x into writes at 1.25x or 2x. So the rewrite of block `i` may depend only on blocks `0..i`, a resent history must
   rewrite to the same bytes, and every gate must be causal. A whole-request floor (the spec's "skip when total expected
   savings is under 80 tokens") flips once as a request grows and costs a cache write of the whole history. PR #54 derives this
   and pins it with a mutant that applies the spec's floor.

That is exactly `substring_hoist`'s design. Nothing here differs, so there is no label scheme for me to own (section 4).

## 4. Boundary with `substring_hoist` and the others (check b)

Read from PR #54's docs (observed), against spec 5.2 and 5.3:

| Spec 5 asks | `substring_hoist` (PR #54) |
|---|---|
| Blocks that appear more than twice and exceed a minimum length | Units are paragraphs of 160 characters or more, lines of 48 or more and directory prefixes of 32 or more. A paragraph of 80 estimated tokens is 277 characters or more at 3.5 characters per token (script test), so it is inside the paragraph class. |
| A session-level reference table, pointers in the text | No table. A unit is defined inline at its first rewritten use (`§1=text§`), later copies are `§1§`, and one legend line per request tells the model the full text goes into any tool call. |
| The table is sent once per session or when it changes | There is nothing to send. Block `i` rewrites from blocks `0..i` only, so a resent history gives the same bytes, and an activation index keeps a mid-session switch-on from moving a warm prefix. |
| Skip when total expected savings are under 80 tokens | The spec's whole-request floor is one of its 19 mutants, killed by the prefix-stability test. Its gates are causal: message floor, character budget, delimiter stop, promotion test. |
| Test: repeated block hoisted, unique block left in place | Round trip, a unique string left intact (the same object), the length floor, ten credential and private classes, 40 random sessions. |
| Log tokens saved | One ledger row per request after the provider answers (`usage_source == "body"`, status 200), shadow rows at zero saving, counts only. |

It also covers what the spec leaves out: credential-shaped units, a `§` already in the client's text, the quoted `tool_result`
zone (off by default, because a model copies a pointer into a tool call and breaks a path), `context_management` clearing,
and the kill switches (`CHEAPER_LAYER_SUBSTRING_HOIST`, `CHEAPER_LAYERS_DISABLE`, `x-cheaper-layers-off`).

Slices a separate module could still own, each decided:

1. **A multi-paragraph block as one unit.** `substring_hoist` points each paragraph on its own. For a block of `k`
   paragraphs that costs `(k - 1) * 4` more tokens per replaced copy than one pointer would (inferred from its charge of 4
   per pointer). Five paragraphs repeated three times is 32 tokens on 1,000. That is a new unit class inside PR #54's
   `plan_rewrite`, if shadow rows ever show it matters, and not a layer.
2. **A different floor.** 80 tokens against its per-unit gates is a tuning choice on one mechanism.
3. **`system` and `tools`.** The harness already de-duplicates its own system prompt, and those blocks sit in the cached
   prefix on 99.40% of later calls (`fragment_cache`'s measurement, relayed). PR #54 never touches them, and I would not.
4. **Assistant blocks.** Signed `thinking` blocks and prefix stability rule them out; PR #54 never touches them.
5. **A whole duplicate `tool_result`.** `tool_result_reuse` and `session_tool_share` own it (`fragment_cache`'s doc, relayed).

Siblings, as seen 2026-12-21: `fragment_cache` ended NO-GO with no memo (`origin/wt/fragment-cache` `970f9e8`), and its section 5
gives four reasons a table or memo cannot promise prefix stability; this layer keeps no table, so none applies. `skeleton-reuse`
ended N/A because no provider takes a block by reference (`origin/wt/skeleton-reuse` `2a40e33`). **Layers 2 and 5:** neither
of us writes a module, so the survey's "neither writes the other's file" rule is met trivially; the label scheme belongs
to PR #54. PR #54's own section 8 lists nine proposals for "repeated text becomes a pointer" and asks the owner to pick one
mechanism; this doc votes for it because it is the only one with code.

## 5. The honest ceiling (check c)

**Question:** how often does a paragraph block of 80 or more estimated tokens appear 3 or more times in one request, net of
the label's own cost? **Instrument:** `scripts/boilerplate_repeat_ceiling.py`, run at `origin/dev` `92ac1d5` (it reads blobs at
a commit, never the working tree). It groups items of this repository's own text into pretend requests, `K` consecutive items
each (`K` = 1, 4, 8 and "all in one request", the upper bound for that text), and charges `substring_hoist`'s label costs
(pointer 4, definition 5, legend 60 once per request); a request is a hit only if its net is at least 80. It prints counts and
sizes, never a block's text. **These are fixtures. They are not a traffic measurement**, and the windows are consecutive
by path, so a small window cannot see two copies that live far apart; "all in one request" is the corrective upper bound.

| Population (est. tokens, 3.5 chars per token) | Requests of 1 to 8 items | Hits there | One request with every item | Net, share |
|---|---|---|---|---|
| `docs/infra-savings/*.md`, 66 files, 238,978 | 92 | **0** | hit: one 184-token block, 3 copies | 295 tokens, 0.123% |
| all `docs/**/*.md`, 139 files, 576,614 | 192 | **0** | hit: the same block | 295, 0.051% |
| gateway and CLI source, 79 files, 504,931 | 109 | **0** | no block repeats 3 times (2 repeat twice) | 0 |
| `git log -p` new side, 400 patches, 1,103,170 | 550 | **0** | hit: the same block (28 blocks repeat only twice) | 295, 0.027% |

On the pessimistic basis (4.5 chars per token, the one `substring_hoist` credits savings at) the hit counts are the same (none
in 943, one block in the all-in-one request) and the one hit is 213 tokens. **Reading.** 943 requests with nothing to hoist, and one block that explains all three hits (they are one
fact, not three): the dispatcher-brief paragraph "Rule: the earlier spec owns the mechanism", which sits in three spec docs.
I hand-checked it: a substring search finds it in exactly 3 files. Of 729 paragraph blocks of 80 or more tokens in
`docs/infra-savings`, 724 are distinct, 1 appears three times and 3 appear twice. **A near-zero ceiling is a valid result and it
is the result here.** My hypothesis that the twelve spec docs repeat the long scope paragraph of section 0 was wrong on
measurement: each spec lists a different set of earlier layers, so the paragraphs differ. Even the one hit is text a session
would read as a `tool_result` (a file read), the quoted zone `substring_hoist` leaves off by default, so under its defaults the
realized figure on this fixture is zero.

**The real event store cannot answer, and I did not dump a row to check.** From the schema, observed in code: `decisions`
holds token counts, model, tier, session and request ids and cache columns; `layer_events` holds counts and a short `detail`;
`derive.js` (lines 76 to 88) says "There is no prefix hash, no cache lineage, no per-block provenance". `skeleton-reuse`
measured the JSONL store at 645,014 raw lines folded to 180,903 rows and 137,755 provider-reported calls, all Claude Code, and
`fragment_cache` states the ledger holds no request text. So the store gives a denominator (calls, tokens) and no repeat rate.
**The one instrument that will:** `substring_hoist`'s `shadow` mode, which records per zone the net it would have made as counts
only. It needs PR #54's follow-up 1, wiring into `apply_more`, a change that is not mine.

**What size of repeat would matter** (arithmetic at the same label costs; the 339,466-token mean prompt is `fragment_cache`'s
measurement, relayed; no figure here is a saving):

| One block of T tokens | Copies | Net per request | Share of a mean prompt |
|---|---|---|---|
| 100 | 3 | 127 | 0.04% |
| 500 | 8 | 3,407 | 1.0% |
| 2,000 | 3 | 3,927 | 1.2% |

So only a large block repeated several times, or a very large one repeated three times, reaches 1%. Whether the harness
injects any such block into the rewritable text is **unmeasured**.

## 6. The 80-token floor, net of the label (check d)

At `substring_hoist`'s charges (pointer 4, definition 5, legend 60 once per request) one block of `T` tokens with `c` copies nets
`(c - 1) * (T - 4) - 5 - 60`. Worked by hand and pinned by the tests: `T=80, c=3` nets 87; `T=100, c=3` nets 127; `T=100, c=2`
nets 31. Two things follow.

1. **The spec's two floors collapse into one.** The smallest block the 80-token floor admits, at the smallest count the spec
   allows ("more than twice" is 3), already nets 87, above the spec's 80-token net floor. So the net floor never binds and the block
   floor does all the work. The mutation check shows it as a surviving mutant (section 8): lowering the net floor to 0 changes no
   answer, because no eligible request can net under 87. It is an equivalent mutant, not a missing test.
2. **The floor is only as true as the legend's cost.** The charges are estimates, and `§` is a character a tokenizer may split. If
   the legend and definition cost twice what `substring_hoist` charges, `T=80, c=3` nets `2 * 72 - 10 - 120 = 14`, and the layer
   would then be paying to label a block it cannot repay. No tokenizer exists in the gateway, so the real cost is **unverified**.
   A block with only two copies nets `T - 69`: it would need 149 tokens to clear 80. The spec's "more than twice" excludes it,
   and how many such blocks exist is **unmeasured** (the script counts them as `twice_only` and does not size them).

## 7. Shared lines, accounting, latency, privacy

- **Shared lines:** none touched. `boilerplate_extract` is not in `layer_kit.LAYERS`, so `layer_mode("boilerplate_extract")`
  stays `off`; there is no layer to switch, so no `Feature` row and no kill-switch test beyond the shipped layers' own.
- **Accounting:** no `layer_events` row, no `tokens_avoided`. The only figures here are estimates on fixtures, and none is a saving.
- **Latency:** no critical-path code. The script is offline and read-only.
- **Privacy:** the script prints counts and sizes and never a block's text; a test plants a marker in a repeated block and asserts
  it is absent from the output. It reads blobs at a commit and `git log -p` of this repository. No transcript, harness history or
  prompt was read, and nothing is written to disk.

## 8. Tests and mutation check

`cli/assets/gateway/tests/test_boilerplate_repeat_ceiling.py`, 11 tests, expected values worked by hand at one character per
token: the estimator against `layer_kit.est_tokens`, the 80-token floor at 277 and 276 characters, a three-copy block (net 127),
two copies (counted apart), the legend charged once for two blocks (net 380), a net under the floor reported as zero, a 79-token
block ignored, unique blocks left alone, paragraph splitting, reading the commit and not the working tree, and the new side of a
patch only. **Result:** all 11 pass when run as plain functions (the mutation driver's unmutated control, 11 run, none failed).
The `pytest` run through `heavy-run --local --reason ... -- python3 -m pytest -q <this file>` was queued behind other runs when
the PR opened (the remote hosts lack pytest); **its result is not recorded in this file** and goes on PR #64 when it lands.

**Mutation check** (stdlib, no pytest: the tests are plain functions, so a 45-line scratch driver loads each mutated copy of the
script and runs them; the unmutated control ran 11 tests and none failed first). **14 of 15 mutants killed** by a named test:
copies 3 to 2, floor 80 to 79, legend free, pointer free, definition free, every copy counted as saved, legend charged per
block, hit if net is positive, blank-line split made strict, "twice" counted wrongly, removed patch lines kept, the working tree
read instead of the commit, block text added to the output, the estimator off by one. The survivor is `net_floor_0`, the
equivalent mutant of section 6.

## 9. Unverified, stated now

- **Whether a model reads a label correctly.** Nothing here calls a model. Whether it follows an instruction it only sees by label
  (the survey's check 2c) is not shown, and `substring_hoist` says the same of its own legend.
- **Real-traffic repetition.** Every figure is on this repository's own text. How often the harness puts an 80-token block into one
  request three times or more is unmeasured; the event store cannot say and no transcript was read.
- **True token counts and label costs** (section 6). The gateway has no tokenizer; a chars-based estimate and fixed label charges
  are all there is.
- **The windows are arbitrary.** Consecutive-by-path groups of 1, 4 and 8 files stand in for "a request"; only the all-in-one
  window is an upper bound, and only for this text.
- **`substring_hoist`'s code.** I read its docs and PR description, not `substring_hoist.py` or its tests. The coverage claim in
  section 4 is the docs' claim, relayed, and PR #54 has not merged.
- **Whether `twice_only` blocks matter** (section 6): counted, not sized.

## 10. Owner decisions and follow-ups

- **Decision (already open on the board):** which thread owns the one "repeated text becomes a pointer" mechanism. This lane's
  answer is `substring_hoist`, so `boilerplate_extract` stays without a module and without a `LAYERS` name.
- **The measurement this lane could not make** is `substring_hoist`'s `shadow` rows over live traffic (PR #54 follow-up 1, wiring
  into `apply_more`). Until then the ceiling stays "near zero on fixtures, unknown on traffic". Not started here.
- **If shadow rows later show multi-paragraph blocks matter,** add them as a unit class to `plan_rewrite` in PR #54's module.
  This lane starts nothing.

## 11. Re-checked before the PR (origin/dev `d8cdd49`)

My grep of `cli/assets/gateway/app` on `origin/dev` for `boilerplate_extract` did not match; the positive control `layer_kit`
matched 12 files. The three sibling branches are at the tips I read (`claude/layer-substring-hoist-850bc5` `2a6bfcf`,
`wt/fragment-cache` `970f9e8`, `wt/skeleton-reuse` `2a40e33`), PR #54 is still open, and no open PR carries a `boilerplate_extract`
head branch. If `substring_hoist` lands, this doc stays correct; if the owner rejects it, this layer's wire form and ceiling
stand as written and the layer would be rebuilt on them.

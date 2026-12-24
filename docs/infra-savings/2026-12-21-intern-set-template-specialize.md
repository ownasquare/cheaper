# `template_specialize` (intern set, layer 4): boundary, premise and measured ceiling

Step zero for spec section 4 (`2026-12-21-intern-set-spec.md`), run against the survey (`2026-12-21-intern-set-survey.md`,
sections 2, 3, 4 and 5.4). Measured on `origin/dev` `d3ff3b7`. **observed** = I ran it or read it in git, with the command
or file named; **inferred** = reasoned, not checked; **unverified** = nothing here can check it. A grep that matched
nothing is written "my grep did not match". No session transcript or harness history was read: the corpus is this
repository's own text and its own `git log -p`. Repo text is not agent traffic (section 5).

## 1. Verdict

**No layer, no module. This lane ends at this boundary doc plus a reproducible measurement script, its tests and a
mutation runner.** Five findings, evidence in the sections named:

1. **There is no template on the wire** (observed, section 3a). The gateway sees finished text. "The same template filled
   with the same constants" is a block repeated byte for byte; "a new filling" is a block repeated with a few changed
   characters. Those are two different things, and the spec treats them differently (4.3: shorten the first, send the
   second in full).
2. **The exact case is `substring_hoist`'s rule to the number** (observed, section 2). The spec shortens a filled template
   "only after the same filled template has appeared at least twice". `substring_hoist` (PR #54) leaves copy 1 literal,
   defines the text inline at copy 2 (once one earlier sighting pays for the definition and the legend; a small block
   waits one copy longer) and writes a pointer from copy 3. The spec's threshold is no stricter. Nothing is left to build.
3. **"The full specialized text remains in the local cache" gives the model nothing to read** (section 3b). A proxy cannot be
   asked for text. The only wire-honest form is a pointer defined earlier in the SAME request, which is the form in 2.
4. **The measured ceiling on repo text is near zero for the exact case** (observed, section 4): 0.002% of request tokens
   over 122 doc turns, 0.001% over 149 patch turns, 0 over the gateway source, and 0.14% in the best population (29 spec
   docs, 4 per request). The positive control (identical reminder every turn) finds 11.7%, the negative control finds 0
   over 11 inspected blocks, so the zeros are not a dead tool.
5. **The one nonzero slice is the changed filling, and the spec excludes it** (observed, section 4). In this repo's own
   spec docs a growing 290 to 655 token paragraph repeats with 18 to 284 characters changed; every near block there,
   costed as a delta, is 1.8% to 6.6% of request tokens. When a model reads those files they arrive as `tool_result`s,
   which the survey forbids rewriting (section 3d), and the model-visible form is unverified. It is a candidate unit for `substring_hoist` or `error_template`
   if their live shadow counters show a changed-filling class in user `text`, not a layer of its own.

What is unmeasurable here, and says so: how often a real harness repeats a reminder in user `text`. The event store holds
no text (step-one traffic measurement, section 1), and transcripts are out of bounds. Section 5 gives the bound.

Nothing was registered: no `layer_kit.LAYERS` name, no `features.py` row (a switch for a layer nothing calls is refused
there), no `apply_more` stage, no `app.py` patch. So there is no cover note or patch to deliver.

## 2. Boundary with the neighbours (the earlier landed spec owns the mechanism)

| Neighbour | State (observed on `origin/dev` `d3ff3b7` unless marked) | What `template_specialize` would add | Decision |
|---|---|---|---|
| `substring_hoist` | PR #54 open, not on `origin/dev`: a shadow-first library read at branch `claude/layer-substring-hoist-850bc5`. Inline online dictionary, `§n=text§` then `§n§`. `_promote_ok` needs `seen * gain >= definition (+ legend)`, so copy 2 defines, copy 3 onward is a pointer. Units: paragraphs 160+ chars, lines 48+, path prefixes 32+. Rewrites only user messages, `text` zone by default. | Nothing for the exact case. The spec's "twice" is its threshold. | **Fold.** Same mechanism, same threshold. |
| `string_intern`, `boilerplate_extract`, `fragment_cache`, `num_compress` | Each ended at a boundary doc and a ceiling script (PRs #31, #64, a doc on `origin/dev`, PR #36). `boilerplate_extract` measured blocks repeated 3+ times: 0 hits in 943 requests. | A fifth measurement of the same class. Mine asks a different question: does the NEWEST turn repeat, and with how many prior copies. | Write no module. Reuse `boilerplate_repeat_ceiling.py`'s splitter and label costs (imported, not copied). |
| `template_select` | Landed (`app/template_select.py`, `docs/infra-savings/2026-12-21-template-select.md`). Chooses between approved variants of the harness-authored `system` and `tools` head. Measured: a head 1,000 tokens shorter is worth about 0.22% of spend, and only if pinned from the first call. | The head is the one place a stable template really lives, and it is `template_select`'s. | Not mine. The harness authors that text. |
| `hoist` | Shipped. Puts a `cache_control` breakpoint after the head once it has repeated. | A pointer in place of the head would move the cached prefix. | Not mine. |
| `skeleton-reuse` | Feasibility doc, verdict N/A on the wire fact: no provider accepts a block by reference. | The spec's "reference to the specialized form" is the same premise. | Same verdict, for the same reason. |
| `error_template` | PR #72 open (read at `origin/wt/error-template`). Error-shaped `tool_result`s: skeleton plus substitutions, one decision at first send. | It is the changed-filling class for errors. | Leave that class to it. |
| `tool_result_reuse`, `session_tool_share` | Whole duplicate tool results. | A whole duplicate is the exact case again. | Not mine. |

## 3. Premise checks (survey section 5.4 and spec section 4)

**(a) Define "template" first.** The Messages API has no template syntax: the client sends `system`, `tools` and a message
list, all finished text (observed in `layer_kit`, `more_layers` and the sibling docs). The harness authors `system` and
`tools`; Cheaper authors a few hundred tokens (`template_select` docstring, premise 1). So a template is only ever seen as
a block that repeats, and the two readings are the exact repeat and the changed filling (section 1, finding 1).

**(b) "Replaced with a short reference ... the full text remains in the local cache."** The model reads what it is sent. A
reference to text the proxy holds is unreadable: the model cannot ask the proxy for anything (survey rule 6). The spec's
"expanded before the provider call" form puts the same bytes back on the wire and saves no billed token
(`cache_prefix.py`, as the `fragment_cache` doc quotes it). The only form that shrinks a request is a pointer whose
definition sits earlier in the same request, which is `substring_hoist`'s.

**(c) The newest-copy form and the cached prefix.** Replacing only the newest copy looks append-only, but the client resends
its ORIGINAL history on every later call. The rewrite has to repeat byte for byte, so it must be a pure function of the
blocks before it, or the cached prefix moves (reads at 0.1x become writes at 1.25x). `substring_hoist` does this by
construction; `error_template` does it with a memo of its decision and says a rewrite that is not repeated after a restart
can invalidate a thinking block (a 400 on some models). Both are constraints on any layer here, and neither is new.

**(d) Where a pointer may stand.** User `text` only. A `tool_result` is copied by the model into its next `tool_use`
(`old_string`, a path), and a pointer inside what it copies breaks the call (survey section 5, `substring_hoist` step
zero 4b). Every hit on repo files below would reach a model as a `tool_result`. So they bound the mechanism, not a rewrite
anyone could ship.

## 4. Measurement (observed)

`scripts/template_repeat_newest.py`, stdlib only, no text printed. Items are consecutive pretend turns; for each turn
after the first, its paragraphs of 80+ estimated tokens (the spec's floor, shared with `boilerplate_extract`) are looked
up in the earlier items of the request. **exact1**: one earlier copy, nothing can be saved (the copy that would carry the
label is the one being sent). **exact2**: two or more earlier copies, a pointer is legal and saves `T - 4` tokens (the
definition and legend were paid at copy 2). **near**: not equal to any earlier block but at least 0.9 similar to one that
shares its first or last 64 characters; costed as pointer 4 + wrapper 6 (my estimate, unverified) + the changed text.
`k` is how many items the request holds. `share` is net tokens over the tokens of every request in the row. Basis
`est35` is `layer_kit.est_tokens` at 3.5 chars per token; `est45` is the pessimistic 4.5 `substring_hoist` credits.

| Population (est35, history = every earlier item unless k) | Turns | Blocks 80+ | exact1 | exact2 | share exact2 | near | share near |
|---|---|---|---|---|---|---|---|
| `docs/infra-savings` (123 files, by name) | 122 | 1,574 | 6 | 8 | 0.002% | 63 | 0.076% |
| spec docs (29, by date added), k=4 | 28 | 166 | 4 | 5 | **0.142%** | 39 | **6.6%** |
| spec docs, every earlier spec | 28 | 166 | 3 | 7 | 0.052% | 40 | 1.77% |
| all docs (197) | 196 | 2,722 | 6 | 8 | 0.001% | 64 | 0.025% |
| gateway and CLI source (95 files) | 94 | 2,064 | 2 | 0 | 0 | 12 | 0.006% |
| last 150 non-merge patches, new side, oldest first | 149 | 757 | 1 | 2 | 0.001% | 35 | 0.113% |
| SYNTHETIC: identical 300-token reminder, 12 turns | 11 | 11 | 1 | 10 | 11.7% | 0 | 0 |
| SYNTHETIC: one 8-character slot changed per turn | 11 | 11 | 0 | 0 | 0 | 11 | 12.5% |
| SYNTHETIC negative control: a different block per turn | 11 | 11 | 0 | 0 | 0 | 0 | 0 |

On `est45` the repo rows fall to 0 or 1 exact2 hits (`docs/infra-savings` 1, all docs 1, patches 0, source 0) and spec docs
keep 22 near blocks (6.1% at k=4). The three synthetic rows are labelled synthetic because I built them: the first is the
positive control (a dead script would print 0), the third the negative control (0 over 11 inspected blocks, not 0 over
nothing). Spot check by hand, run apart from the script (heads and sizes only): the spec-doc exact hits are one 84-token
paragraph that later specs repeat 1 to 8 times and one 121-token paragraph; the near hits are the 290 to 655 token
opening paragraph (18 to 284 characters changed from the closest earlier spec) and the same 84-token paragraph with a
few words changed.

**What the table does not say.** Repo files are not a session. The spec-doc rows are the closest thing here to "a
template filled with changing constants", and they are file reads. No real request was measured.

## 5. Real traffic: unmeasured, and bounded (inferred)

The real carrier of a repeated, nearly-unchanged block is most likely text a harness re-injects each turn (the token
catalog's item 49, "remove hook and reminder text that is re-injected every turn but rarely changes", is marked
**harness**; item 29 is its cache-side twin). I cannot measure how much of that there is: the event store holds no text
(step-one traffic measurement, section 1) and transcripts are out of bounds. What I can bound:

`ceiling(R, P) = R / P * 0.6884`, where R is repeated reminder tokens in the context, P the prompt, and 0.6884 the share
of TOTAL spend that is cache reads (step-one measurement, section 3.2: 98.19% of input tokens, 76.33% of input spend).
With the measured mean prompt of 339,466 tokens: R = 500 gives at most **0.10%** of total spend, R = 1,500 at most
**0.30%**, R = 3,000 at most **0.61%**. It is an upper bound: it assumes every repeated token is a cache read, the pointer
is free, the legend (60 tokens a request) is free, and the model resolves the pointer. For scale, `template_select` measured
about 0.22% of spend per 1,000 tokens of head.

If R really sits in that range, the cheaper owner is the harness: deleting the block saves all of it, with no pointer, no
legend and no question of whether a model resolves `§n§`, on every provider. A gateway pointer saves `T - 4` per copy and
pays a 60-token legend per request. A worktree named `harness-thrift` exists; I did not read it, and my grep of the board
for that name did not match, so I name no owner. The honest next measurement is not a new layer: it is the counters
`substring_hoist` already writes in shadow for the `text` zone (counts and sizes only), once it is wired.

## 6. What this lane touches

Added: `scripts/template_repeat_newest.py`, `cli/assets/gateway/tests/test_template_repeat_newest.py`,
`scripts/template_repeat_newest_mutations.py`, this doc, and my board row. **Not touched:** `layer_kit.LAYERS` (no name),
`features.py` (no row), `more_layers.py`, `app.py`, `router.py`, `fingerprints_*`, `decide` and effort code, `store.py`,
`metrics.py`, `tagline.js`, `dashboard.html`. No `layer_events` row is written and no `tokens_avoided` is claimed: this
layer's contribution is zero. The script imports `boilerplate_repeat_ceiling` (landed in PR #64) for the splitter, the token
estimate and the label costs, so the layers keep one arithmetic. Nothing from an unmerged branch was copied.

## 7. Unverified

- Whether a model reads `§n§` as the earlier text and writes the full text into a tool call (an open question for
  `substring_hoist` too; no network or model was available here).
- How often any real harness repeats a block in user `text`. Only the bound in section 5 exists.
- Token counts. The gateway has no tokenizer: every figure is `est35` or `est45`, and the 6-token wrapper is my estimate.
- The near test (0.9 similarity, first or last 64 characters shared) is mine and untuned. It is a lower bound on near
  blocks, since a change at both ends of a block hides it.
- That PR #54 and PR #72 still say what I read: both are open, so their code may move.
- Latency: nothing runs in the gateway, so there is no p95 to measure.

## 8. Reproduce

The first command reads blobs at a ref, so it needs a git checkout and takes about four and a half minutes of one core on
the full default populations (most of it is the spec docs with every earlier spec as history).

```bash
python3 scripts/template_repeat_newest.py --repo . --ref origin/dev --patches 150
python3 -m pytest -p no:cacheprovider -q cli/assets/gateway/tests/test_template_repeat_newest.py
python3 scripts/template_repeat_newest_mutations.py
```

## 9. Proof of record and task-support lock-step status

**Tests and mutation check (observed).** The proof of record is one `heavy-run --local` request that runs the mutation
runner: its baseline is a full pytest session of `test_template_repeat_newest.py` on a temporary copy, then ten single-line
mutants, each of which must turn a named test red. Result: RESULT_PENDING.

| Phase | Status |
|---|---|
| issue-reporter, backlog-groomer, sprint-planner | N/A as separate phases: the dispatcher's spec and survey are their output; section 1 is the step-zero decision. |
| dev-implementer | Ran: script, 16 tests, mutation runner, this doc. |
| reviewer | An advisor read the transcript before any code was written (it set the boundary-doc outcome and the measurement shape). A fresh read-only reviewer pass over the finished diff: REVIEW_PENDING. |
| qa-runner | Ran through heavy-run as above, never the whole suite; the blast radius is the new test file only because nothing under `app/` changed. |
| reviewer-qa, uat-releaser | N/A: no layer, no UI, nothing deployable. |
| auditor | Documentation audit only: every number in sections 1 and 4 was re-read against the script's own output file. |
| sprint-reporter | This doc, my board row and the last message of the thread. |
| both plan sub-agents, the account and notification teams | N/A: no product code to plan, no account or notification surface touched. |

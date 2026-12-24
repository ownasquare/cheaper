# The second-wave layers in the peek tagline and the dashboard

2026-12-21. Branch `claude/zealous-mirzakhani-989d13`. Follow-up to section 7 of the six-layer spec
(structured-output forcing, external memory, provider packing, incremental tool results, template
selection, tool-result reuse): "Every layer logs tokens avoided and dollars avoided as distinct
categories in the peek tagline and dashboard. No layer's savings are blended into routing savings."

It builds NO second display. PR #68 (merged as `1ceb95d`, 2026-12-21 11:26 UTC) already puts every layer
that writes `layer_events` rows in the closing tagline and in a "Token-saving layers" panel, each on its
own basis and apart from routing. This change adds only what that display could not yet say about the
second-wave layers. It touches no `decide`, no `router.py`, no `fingerprints_*` and no handler in `app.py`.

## What changed

| Where | Change | File |
|---|---|---|
| Ledger | `record_layer_event(token_class="out_tok")` values avoided tokens at the served model's OUTPUT rate. Every other class keeps its meaning (`cache_read`, else the fresh input rate) | `cli/assets/gateway/app/metrics.py` |
| Tagline | two basis rows, `est_chars_div4_cache_read` and `est_chars_div4_fresh` (both estimates); an optional `unit` on a basis, so output tokens read "output tokens" | `cli/src/peek/tagline.js` |
| Dashboard | the same two rows and the same `unit`, in the cell and on hover; one sentence in the info popover | `cli/assets/gateway/app/dashboard.html` |
| Guard | `layer_display_bases.test.js`: the two tables are identical; every ledger basis a second-wave layer module on the tree writes has a row and fits 40 characters | `cli/test/layer_display_bases.test.js` |
| Mutation check | 13 mutants and a `--node-only` flag (a remote heavy-run host has node and no pytest) | `scripts/layer_savings_mutation_check.py` |

## Why

**The gap, today, with one landed layer.** `template_select` is on `dev`. Its completion callback writes one
`layer_events` row per request with `basis` `est_chars_div4_cache_read` (a head) or `est_chars_div4_fresh`
(a tail), `template_select.py` lines 107, 108 and 933 to 937. PR #68's tables named two bases,
`gross_cache_read` and `net_cache_estimate`. A basis a table does not name is printed as an estimate with
"basis not stated" and **no dollars**, by design (`tagline.js`, the comment above `LAYER_BASES`). So this
layer's tokens would have shown and its dollars never would, and nothing would have failed. That is the
"dollars avoided" half of section 7. Observed: the code reading and the two mutants B1 and B2 (remove a
row from one table, and the guard goes red). Inferred: the printed sentence, which no test ran before this
change. (Not run on a real gateway; see Not verified.)

**Why a guard and not just two rows.** The five other layers are not on `dev`. Each will land with its own
basis, and each landing would repeat the gap. The guard turns "a layer lands unlabelled" from a silent
omission into a red test that names the layer and the basis.

**Why a unit.** A layer that shortens the answer saves OUTPUT tokens. They are billed at several times the
input rate (`claude-opus-4-8`: output 25, input 5 dollars per million). Printed as plain "tokens" next to an
input-token layer they read as one currency. And `record_layer_event` valued every avoided token at the
cache-read or the fresh input rate, so the dollars for such a layer would be understated five times over
on that model. `structured_output.py` says so in its own docstring and leaves the class to the ledger;
`max_tokens_adapt.py` wrote no dollars for the same reason. `out_tok` is that class.

**Why the dollars rule did not move.** PR #68's rule stands: dollars print only when the basis is one the
build knows, the layer spent no tokens, and every event with avoided tokens was priced. An estimate basis
prints "about $x". A layer that also spent tokens (a forced switch back to full costs cache-write tokens in
`template_select`) prints no dollars, because the ledger values avoided tokens only.

## Rules and procedures it implements

- Spec sections 7 and 8: tokens and dollars avoided as their own figures per layer, never blended into
  routing savings and never into each other. No total was added anywhere.
- Board hard rule 2: `cli/src/peek/tagline.js` was staged, so `.githooks/pre-commit` ran
  `cli/test/tagline.test.js` through heavy-run before the commit landed (30 of 30, record
  `20261221T033634-52027`).
- The board's earlier ruling on this follow-up (the row of `local_cdbf7311`): build no second display, read
  what the landed one covers and add only the missing categories. This is that, with one landed layer of six
  rather than the two that row asked for; the gap above is real for that one.
- App development mandate. Speed: no new request, no new render path, one table lookup. Reliability: an
  unknown basis still fails closed (an estimate, no dollars); the panel stays last in the tab, so the layout
  rule from K4 is untouched. Consistency: one vocabulary in two clients, held by a test. Redundancy: N/A, a
  display of a local ledger.

## What else it affects

- Importers of `tagline.js`: `tagline.test.js`, `tagline_layers.test.js`, `tagline_referral.test.js`,
  `inject_tagline.test.js` and the new file. Page: `html.test.js`, `layer_savings_panel.test.js`. Ledger:
  `record_layer_event` has callers in `layers.py`, `more_layers.py`, `loop_unroll.py`, `template_select.py`
  and `incremental_tools.py` (a draft); none passes `out_tok` today, so none changes meaning.
- `GET /api/v1/layers` and `POST /api/v1/layers/lookup` are unchanged: the unit is carried by the client
  table, not by a new column, so no schema change and no new field in any answer.
- A new layer now needs its row in both tables. The guard says which, when it lands.

## Evidence

Observed, through heavy-run on FMP-2022-1 unless stated:

- Node, 7 files (the new one, `tagline_layers`, `layer_savings_panel`, `tagline`, `tagline_referral`,
  `inject_tagline`, `html`): 294 tests, 294 pass, 0 fail, run on the final code of both clients. The 10 new
  tests are named in the output.
- Mutation check, `--node-only B`: control green, **11 of 11 node mutants caught**, each by the named test,
  record `20261221T033613-49850`. They are: a row missing from either table, an estimate marked as measured,
  the unit dropped in the sentence (gain and loss), the tagline normaliser, the dashboard cell, hover and
  normaliser, a layer writing an unlabelled basis, a layer writing a basis longer than 40.
- Tagline gate at commit: 30 of 30.
- A real gateway, by hand (a private root and ledger, four rows written through `record_layer_event`,
  `uvicorn` on 127.0.0.1:18795, stopped and removed afterwards; nothing under `~/.cheaper`). The Dashboard
  tab in the built-in browser (`innerWidth` 1024, document visible), dark and light, showed
  `template_select` as "about 160k", "about $0.08", "characters/4 estimate, cache-read rate". `trim` was
  unchanged ("250k", "about $0.13", "provider-reported, gross"). A layer with a basis no table names
  (`future_layer`) still printed "about 9k", a dash for its value with the reason on hover, and "basis not
  stated". No total anywhere, the panel last in the tab, and the info popover carries the new sentence. The
  real tagline POST (`fetchLayerSavings`, `layerSavingsFrom`, `layerSentence`) against the same gateway,
  with one id the ledger does not hold, printed: "Token-saving layers, each on its own basis and apart from
  routing (gateway calls only): trim 250.0K tokens (provider-reported, gross, about $0.13), template_select
  about 160.0K tokens (characters/4 estimate, cache-read rate, about $0.08) and future_layer about 9.0K
  tokens (basis not stated)."

Gateway pytest, through heavy-run `--local` (the remote hosts have no pytest), on the final test file:
`test_layer_events_out_tok.py`, `test_layer_events.py` and `test_template_select_ledger.py` (the new tests,
the ledger's own tests, and the one landed layer that calls `record_layer_event`): **36 passed in 7.42 s**,
exit 0. The test file's modification time (03:42:08) precedes the run's start (03:42:33), and the fixed
version's marker line is in it.

The first hand run of the new tests, before that, found one failure:
`test_the_output_class_cannot_reach_routing_savings` read two `summary()` results that differ in a wall-clock
field (`timeseries.now`, observed with no write between the two reads), so it failed for the instrument and
not for the code, and it had no routed call to leak into. It now strips the clock fields as
`test_layer_events.py` does and asserts the control first.

**The two pytest mutants reported afterwards (2026-12-21, heavy-run `--local`):** the control was green for
both runners, O1 (output tokens valued at the input rate) was caught by
`test_out_tok_is_valued_at_the_served_models_output_rate`, and O2 (the cache-read class lost) was caught by
`test_the_three_classes_give_three_different_prices_for_the_same_tokens`; 2 of 44 defined mutants ran (the
id filter) and none survived. So the six `out_tok` tests can fail, on the two faults the change could make.

## Handover: what each of the five other layers needs when it lands

Read-only reads of the other threads' working trees at about 03:40 PT on 2026-12-21. Their files were
uncommitted or marked work in progress, so each line is a lead to re-read, not a contract.

| Layer (ledger name) | Writes `layer_events` rows? | Basis it will write | What the display needs |
|---|---|---|---|
| `structured_output` | not yet: `LayerEvent` only | `BASIS = "population_mean_delta_forced_vs_control"` (39 characters) | a row with `unit: 'output'`, and `token_class="out_tok"` at the write (now supported) |
| `external_memory` | not yet: `LayerEvent` only; no ledger basis found | none found | nothing until it writes a row |
| `packing` | not yet: `LayerEvent` only | its `EST_BASIS` is a prose sentence, not a ledger key | nothing until it writes a row |
| `incremental_tools` | yes, through `record_event` | two ledger names: `incremental_tools` (`first_appearance_est`, fresh input rate) and `incremental_tools_resent` (`resent_est`, cache-read rate), and `shadow_estimate` | three rows; the guard fails until they exist. Two names print as two layers, which is correct: they are two rates |
| `tool_result_reuse` (module `tool_result_cache.py`) | not yet: `LayerEvent` only | `EST_BASIS = "duplicate_result_chars_div_4_minus_pointer"` is **42 characters** | the ledger keeps 40 (`metrics.py`, `str(basis or "")[:40]`), so that key would be stored cut and match no row; shorten it before it is written |

Note the ledger name is not always the module name (`tool_result_reuse`); the guard scans modules, the
table is keyed by basis, so this does not matter to it, but it matters to anyone reading the panel.

## Not verified

- The Playwright spec. `tests/e2e/layer-savings.spec.js` was not run by this change; the look at the
  real panel above was one run by hand in one viewport (1024 wide), not the spec's projects.
- A recorded row. The `template_select` rows in that check were written by hand through
  `record_layer_event`. The layer is not wired (its handover says "nothing wired, nothing deployed"), so no
  request on this machine writes one, and `template_select.py` `complete()`, the path from a request to a
  row, was not exercised end to end by this change.
- PR #68's own open item stands: that a gateway request id equals the transcript's `requestId` on a real
  chat.
- The five handover rows above are drafts read from other threads' files.
- Windows.

## Decisions

None for the owner. One suggestion, not started: serve the basis table from the gateway
(`/api/v1/layers`) so the two clients stop carrying copies. It is a larger change to both clients and to a
route a sibling owns, and the guard already holds the copies together.

## 2026-12-22: the two missing display rows

`structured_output` and `tool_result_cache` landed without rows in `LAYER_BASES` (`tagline.js`) and
`LS_BASES` (`dashboard.html`), which left `layer_display_bases.test.js` red on `dev`. Both tables now
have them, and `tool_result_cache.EST_BASIS` is shortened to `dup_result_chars_div4_less_pointer`
because `layer_events.basis` keeps 40 characters and the old name had 42. Neither module writes a
ledger row yet, so no stored row used the old name. `structured_output` must still write
`token_class="out_tok"` when it starts writing, so its output tokens are priced at the output rate.
Affected: the peek tagline, the dashboard layer panel. Proof: `cli/test/layer_display_bases.test.js`,
`cli/test/layer_savings_panel.test.js`, `tests/test_tool_result_cache.py`.

## Update, 2026-12-24: what happened after landing

PR #100 merged into `dev` as `a9e40af` on 2026-12-21 (12:00 UTC); its head `4e63b5e` is its second parent. The
lane branch and its worktree were removed afterwards.

- **At `dev` `0141de266`** (descendant of the landed commit), through heavy-run on FMP-2022-1: node 46 of 46 over
  `layer_display_bases.test.js`, `tagline_layers.test.js` and `layer_savings_panel.test.js`, run record
  `20261224T010156-2173`. Gateway pytest at `dev` `fda03392` (a detached worktree, heavy-run `--local`) was queued when this was written; its result is on this thread's board row, not in this document.
- **The guard did its job.** All six second-wave modules are now on `dev`. `structured_output` (with
  `unit: 'output'`) and `tool_result_cache` have their rows in both tables, added by their own threads, and the
  `tool_result_cache` basis that was 42 characters in the draft is `dup_result_chars_div4_less_pointer`, which
  fits the 40 the ledger keeps. Read at `dev` `a195781dd`.
- **`record_layer_event` moved on.** Another thread extended the branch this change added: `out_tok` is still
  valued at the output rate, `output` is accepted as an alias, and the stored row now carries its token class
  (`metrics.py`, read at `a195781dd`). The tests here still stand beside it.
- **Not seen.** `incremental_tools`, `external_memory` and `packing` show no `basis=` argument, no
  `record_layer_event` and no `record_event` call in a grep of their three modules at `a195781dd` (my grep did
  not match; that is not proof they write no ledger row, and the guard is a lower bound: it sees a basis only as
  a module constant named `*BASIS*` or a `basis="..."` argument). The handover table above is the draft read on
  2026-12-21 and is superseded by this list.
- **The independent review did not run.** A read-only reviewer was started on PR #100 and stopped on an API usage
  limit before it reported; nothing in it was read. `reviewer` and `reviewer-qa` are therefore not run for this
  change; the defects found were the ones my own hand run and the mutation runs found (one test that failed for
  the instrument, fixed before landing).

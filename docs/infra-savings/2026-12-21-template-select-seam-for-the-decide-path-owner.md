# The `template_select` seam and its registration: patches for the decide-path owner

Date: 2026-12-21. Board hard rule 1 gives the callers of `decide` one owner (`local_10d3b300`); this thread edits none of
them. Both patches below are **not applied**. They were made against `origin/dev` `55f3355`, and `app.py`,
`layer_kit.py`, `features.py` and the pinned tests had not moved on `origin/dev` `05285b2` when this was written.
The library and its design are in `2026-12-21-template-select.md`.

**Verified on clean scratch copies of `cli/assets/gateway` (observed, heavy-run `--local`, Python 3.11, importers computed by
grep, `CHEAPER_FEATURES_FILE` pointed at an absent file):**

| Copy | Applied | Ran | Result |
|---|---|---|---|
| A | the seam patch (`git apply`, clean) | the 21 test files that import `app`, plus the new seam test | **734 passed** |
| B | the registration patch (clean) | the 24 files that import `layer_kit`, `features`, `more_layers` or `layers`, plus this layer's six behaviour files | **649 passed** |
| C | both | the seam test, the apply and ledger tests, `test_layers_endpoint`, `test_features_api`, `test_more_layers_seam` | **104 passed** |

The first run of copy B failed two tests: one was my scratch copy lacking `cli/package.json`, and one was a fifth pin
(`test_layer_kit.py:89`) that the patch had not relaxed yet. Both were fixed and the copy was rebuilt. Not run: the whole
gateway suite, CI, and the JS tests.

## 1. The seam patch: `2026-12-21-template-select-seam.patch`

Four hunks in `cli/assets/gateway/app/app.py`, 12 added lines, all in or beside `messages()`, plus one new test file
(`test_template_select_seam.py`, 6 route-level tests):

1. `import template_select`.
2. After the trim seam and before `more_layers.apply_more`:
   `_ts = template_select.begin(request.headers, session=session, model=decision.model, record_event=METRICS.record_layer_event)`
   then `up_body = _ts.head(up_body)`.
3. After `more_layers.apply_more`: `up_body = _ts.tail(up_body)`.
4. In `_record`, after `_more_done(u)`: `_ts.complete(u)`.

`decide`, the fingerprints, effort selection, the `x-router-*` headers, the routing row, the bypass path, the non-JSON
path and `chat_completions()` are untouched. `body` is never rebound: the edit lives in `up_body`, so the Meta quota
fallback keeps the caller's own body (a test captures what the fallback builder is handed).

### What the seam has to get right

- **Original headers.** `_fwd_headers` strips every `x-cheaper-*`, so the call takes `request.headers`. A route test sends
  `x-cheaper-template: full` and `x-cheaper-layers-off: template_select` and asserts the head stays full and neither
  header reaches the upstream.
- **Order.** The head swap runs **before** `more_layers.apply_more` so `hoist` and `delta` digest the head that is actually
  sent: a head frozen for the session keeps their digests stable, and the one forced switch shows up to them as an ordinary
  `head_changed`. The tail swap runs **after**, because the budget layer appends the hint inside `apply_more`. The swap keeps
  every `cache_control` marker, so a breakpoint those layers placed stays on the same block.
- **Session.** A head slot needs `x-session-id` (`app.py:1035`). With none, a head is never changed. Whether the harnesses
  send it is unverified.

### What it records

One `layer_events` row per request under `template_select`, only from provider-reported usage, valued at the cache-read
rate for a head and the fresh rate for a tail, as an **estimate** (`basis` `est_chars_div4_*`). A forced switch is
`tokens_spent`. These are estimates in a table whose trim rows are the provider's own gross figure; a consumer that sums
`tokens_avoided` across layers without reading `basis` is adding two different things.

### Landing it changes no request

The state machine needs an outcome feed, and none exists (template-select doc, section 2 row 3). Without outcomes no cell
leaves `full`, so with the seam applied, the flag on and variants approved, every request still goes out as the caller
sent it. **Landing the seam now would put three call sites in `messages()` for no effect.** Hold it until an outcome feed
exists, or land it to get the `shadow` ledger (what would have been served, and the estimated tokens) on real traffic.

### Conflicts and rollback

The hunks sit beside the `more_layers` lines, so any thread editing `messages()` will conflict there. Revert the four
hunks, or leave `CHEAPER_LAYER_TEMPLATE_SELECT` unset: off hands back the very same body object and a no-op handle.

## 2. The registration patch: `2026-12-21-template-select-registration.patch`

Appending `template_select` to `layer_kit.LAYERS` is not a one-line edit. It touches five files (17 lines added, 8
removed) and **five pinned assertions**:

| File | Change | Why |
|---|---|---|
| `app/layer_kit.py` | the name is appended to `LAYERS` | the kill switch and `/api/v1/layers` know layers by this tuple |
| `tests/test_layer_kit.py` | `LAYERS == (six names)` and `len == 6` (line 30-31) become "the six come first" and "names are unique"; the exact list of layers left on after a kill header (line 89) becomes `set(LAYERS) - {"budget", "hoist"}` | two pins |
| `tests/test_layers_endpoint.py` | `len(modes) == 6` (line 61) becomes `== len(LAYERS)` | the pin |
| `app/features.py` | one `Feature` entry, `wired=False`, group "Context size" | `test_features.py:53` requires every mode layer to have one; the Features tab then shows it as not wired |
| `tests/test_features.py` | the set of unwired features (line 58) gains `template_select` | the pin |

`features.py` is the Features tab's file (PR #24 ground), so this stays a patch. `template_select.mode()` behaves the same
before and after it (a test runs one table of environments and headers through both). The first verification run
missed the fifth pin (`test_layer_kit.py:89`): a grep for `LAYERS` finds the others, and only running the importers found
it.

**The five sibling second-wave layers will each hit the same pins.** Suggestion, not a decision: one registration commit for
all of them, relaxing each pin once.

## 3. Decisions

1. **Land the seam, or hold it until an outcome feed exists?** (section 1: landing changes no request.)
2. **Registration:** one commit for the siblings, or this layer's alone.
3. **One head-edit policy.** `layer-toolsubset` and `prune` (the unique-layers and AST-diff sets) also rewrite `tools`.
   Any layer that edits `system` or `tools` mid-session pays the same rewrite as section 3 of the template-select doc.
   They should pin per session at the conversation start, as this one does, or share one pin.

## 4. Lock-step record (sprint-reporter)

| Phase | State | Evidence or reason |
|---|---|---|
| issue-reporter | done | the failed premises, template-select doc section 2 |
| backlog-groomer | done | board row; phase-two table, section 6 |
| sprint-planner | done | scope fixed to the library, with the seam and registration as patches |
| dev-implementer | done | module, 8 test files, the sign script, two patches |
| reviewer | **not run** | author and an advisor consult only; the decide-path owner's review is the open gate |
| qa-runner | done, scoped | tests, 43 of 43 mutants, latency; scope in the template-select doc, section 5 |
| reviewer-qa | **not run** | no independent review of the test selection or the mutants |
| uat-releaser | N/A | nothing wired, deployed or user-visible; off by default |
| auditor | partial | documentation lane only: sources and gaps named; no separate audit pass |
| sprint-reporter | this table | the only record that the lock-step ran, including what did not |

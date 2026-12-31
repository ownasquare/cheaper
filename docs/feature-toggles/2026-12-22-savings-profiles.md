# Savings profiles: Speed, Balanced, Quality

Written 2026-12-22. Owner request (2026-12-21): a radio group beside the individual feature toggles that applies a
mechanically derived collection of feature states as one action, Balanced by default, with every toggle still working.
Labels used below: **observed** (a command was run and read), **inferred** (reasoned, not run), **unverified**.

## What a person gets today, in one paragraph

**Every profile switches 0 layers today, and upgrading changes nothing.** The owner's constraint is that nothing is
turned on without evidence. The classifier found `measured_real_traffic` evidence for none of the 229 classified layers
(evidence counts across them: none 65, estimate_only 117, measured_synthetic 33, absent 14), and the shipped rule demands
real-traffic evidence, so the Speed, Balanced and Quality collections are all empty. What ships is the complete mechanism:
the store, the API, the dashboard control (which is also the desktop app's control), the web admin control, the
`cheaper profile` command, tests, and an "N changes ready to apply" path. The three radios differ only in what each is
*waiting for*: Speed waits for `budget` and `structured_output`, Balanced and Quality each wait for `hoist` and `delta`. The
day a layer's evidence is promoted, one reviewed data change makes it a member, an install that already chose a profile sees
"ready to apply", and nothing switches until a person clicks. **Balanced is the default selection** but applying it for an
install that never chose is a separate constant, `AUTO_APPLY_DEFAULT_BALANCED`, and it ships `False`. A chosen profile that
switches nothing says so ("Nothing is switched on: 2 features are waiting for evidence"); it never reads as a saving.

Count of layers whose state changes for an existing install under Balanced: **0**. List: empty.

**Every count in this document comes from an interim classification, not a final one.** `profiles/classification.json` did not
exist when the work started and still did not when it finished, so the facts are the orchestrator's merge of the per-chunk
classifier files: 229 of the 351 registry ids, 215 complete rows and 14 incomplete. 122 registry ids have no record at all.
Those layers are left alone and reported (`unclassified`), never switched, but an unclassified layer could turn out lossless, so
the waiting lists, the on-sets and the golden file must be re-derived the day the final file lands (regenerate, re-pin
`tests/golden/profile_on_sets.json`, read the diff). The mechanism does not change; the numbers may.

## What changed after the design review (19 findings)

An independent critic read the design against `origin/dev` and returned 1 blocker, 11 majors and 7 minors. Every one is listed
here with what was done, so none is silent. "Test" names the test that fails if the fix is removed (the mutation check
`scripts/profiles_mutation_check.py` removes each fix and requires that test, or fixture row, to go red).

| # | Finding | What was done | Pinned by |
| - | ------- | ------------- | --------- |
| 1 | **Blocker.** The rule raised on malformed data and ran at gateway import, so one bad hand edit of the facts could stop the gateway importing `features`. | `problems`, `derive` and `build` never raise: a layer whose data throws becomes `unclassified:exception:<Type>` and the rest of the table is unaffected. `features.py` imports the facts and builds the table inside `try`; on failure it uses an empty table and `profile.error` says why. `describe()` also guards the view. | T11 (fuzz, 3 import-failure tests), fixture x12 to x14 |
| 2 | The counts come from a 229-of-351 interim merge. | Said above and wherever a count appears; nothing quotes them as final; the golden file is re-pinned on regeneration. | doc, T8 |
| 3 | The executable spec failed open on the real facts file (it read the wrapper as one record and passed on three empty sets). | `gen_layer_class.py` exits 2 and writes nothing when no row is usable; T8 has non-empty companions (judged at least 100, observers at least 80, waiting lists named). | G2, T8 |
| 4 | The fixture left real gates untested (adds_call with 0 serial steps, the Speed step branch, type and enum checks, `recommended`, `no_off_state`). | 14 hand-derived rows added (33 in all) and 48 mutations defined, each naming the test or fixture row that must go red (the run's result is in Evidence). | T1, mutation check |
| 5 | Nothing bounded the per-request cost of members. | `MAX_MEMBERS = 12`: at most 12 layers per profile, lossless-risk-none layers first and then by id (so Quality stays inside Balanced however many lossy layers qualify); the rest are `off` with `why_not: member_cap` and counted in `capped_total`. A member the latency breaker (`layer_timing`) has switched off is listed in `skipped` and named in the status, never shown as running; **the breaker only wraps the catalog code layers that run through `layer_catalog.call_layer`**, so the directly invoked layers (`hoist`, `delta`, `budget`, `structured_output`, the only ones that can qualify today) are bounded by the cap and the measure-first rule alone. A measured p95 as a gate stays a follow-up because it is a facts field only the classifier can supply. | T3, T13 |
| 6 | Decide-path layers were not excluded. | A layer whose facts say `model_routing`, and every catalog seam row, is never a member (`unmanaged:routing`, 4 today: `cascade`, `constrain`, `decompose`, `success_bias`), whatever its data says. The popover says profiles do not cover routing. | T12, fixture x8, x9 |
| 7 | A member can be inert (non-Anthropic requests; `hoist`/`delta` need a session id; `structured_output` needs a request header). | The note says a switched-on feature acts only on requests it can act on. Facts fields for `acts_on`, `needs_header`, `needs_session` stay a follow-up for the classifier; until they exist no status line claims a saving. | test_the_note_carries... |
| 8 | No CLI surface; `--profile` collides with the `--rank-by` history. | `cheaper profile [show\|speed\|balanced\|quality\|clear]` prints the gateway's own status text. History: `--profile` on the attribution commands was the old name of `--rank-by value\|speed\|cost\|low_risk`, which only re-sorts a list and never changes a feature; `--rank-by speed` shares the word Speed but is unrelated. The command is a subcommand, not a flag, so the two meanings never meet. | CLI tests |
| 9 | The web admin dropped `source` and `profile_state`, had no reset action and no `bad_profile` message. | Delegated to the `cheaper-web` work; what shipped and what ran is recorded under Surfaces and Evidence. | web tests |
| 10 | The design's snapshot of `origin/dev` was stale. | This work merged `origin/dev` before each push and anchors on symbols, not line numbers. The brand-logos work edits `dashboard.html` too; the profile CSS and script sit between `PROFILES:BEGIN` and `PROFILES:END` and `#tab-features` was re-read at merge time. | merge |
| 11 | UI proof was only "recommended, not run". | See Evidence: rendered in the built-in browser in both themes at 375 px and desktop widths, keyboard and focus checked, computed contrast read. A Playwright journey was **not** run (see what was not verified). | Evidence |
| 12 | `custom` and `outside` were weaker than membership. | `conflicts()` is the membership rule minus evidence and ceiling: a Balanced layer of medium risk, a Speed layer that is not a time lever, or any blocking or high-risk layer switched on by hand now makes the profile Custom. An unclassified layer switched on by hand is outside Quality (it might change what the model sees) and a counted note for the other two. | T14 |
| 13 | Three parallel proof systems (classification `evidence`, verdict grades, registry `proof`). | One authority named: the classification `evidence` field decides membership, and promoting it is a reviewed edit that must cite an existing basis doc. Cross-checking it against the verdict grades is a follow-up. | doc |
| 14 | `quota`: the classifier says not an observer, its registry summary says it only observes. | The rule also reads the registry summary (`observer` flag) and leaves such a layer alone. The one disagreement today is pinned. | T12 |
| 15 | `x-cheaper-literal` was not mentioned. | It is read per layer by 22 gateway modules (counted); none of the modules behind the layers that can qualify (`cache_prefix`, `output_budget`, `structured_output`) names it. The universal per-request opt-out is `x-cheaper-layers-off`, and a test proves a member is skipped by it and by the kill switch. | S2 |
| 16 | Registry-derived tests: reserved env names, stale ids. | `CHEAPER_LAYER_BUDGET_MS` and `CHEAPER_LAYER_BREAKER` are rejected as feature envs; a classified id the registry no longer has is a warning, never a failure or a cell. | T5 |
| 17 | The A1 `tier` scan was ambiguous. | It covers the `profile` object only; listing rows keep `tier: null`, pinned. | A1 |
| 18 | Non-gateway levers (token thrift caps, tool diet) are out of scope but unsaid. | Said in the note: profiles control gateway features only. The harness-side Speed work stays a named follow-up. | note |
| 19 | The partition understated unmanaged ids. | The payload carries `registry` counts (total, wired, not wired, restart-only) apart from the classification partition. | test_default_view |

## The rule (`app/profiles.py`, pure)

A layer is a member of a profile only when every gate holds. The first failing gate is recorded (`why_not`):

1. `states_lack_on`: the registry state list intersected with the classifier's `states_allowed` must contain `on`.
2. `serial_steps`: it adds no serial step. 3. `adds_call`: it is not a blocking call. 4. `risk_high`: its quality risk is not high.
5. `kind`: Quality needs lossless and risk none; Balanced needs that or low risk; Speed needs a delay or step lever
   (`latency == reduces` or `can_save_steps`) and either lossless-risk-none or at most medium risk.
6. `evidence_below_floor`: evidence at least `E_LOSSLESS` (lossless, risk none) or `E_LOSSY` (anything else). **Both are
   `measured_real_traffic`; `FLOOR_EXCEPTIONS` is empty.** The schema's top value is spelt `measured_real_traffic`; `measured_real`
   is not a value and is rejected (test T9).
7. `reviewer_ceiling`: the classifier's reviewer `recommended[profile]` must be `on` (a veto only; absent means not admitted).
8. `member_cap`: after every gate, a profile keeps at most `MAX_MEMBERS = 12` layers (lossless-risk-none layers first, then by id, so
   a lossy layer can never displace a lossless one and Quality stays a subset of Balanced); the rest are `off` and
   counted in the option's `capped_total`. Layers run synchronously on the request path and 199 of the 215 complete records say
   only `adds_ms` with no magnitude, so until a measured p95 is part of the facts the cap bounds how many a click can add. Nothing
   reaches it today. The latency breaker in `layer_timing.py` wraps only the catalog code layers run through
   `layer_catalog.call_layer`; a member it has switched off is listed in `skipped` and named in the status line. The directly
   invoked layers are not covered by it.

Two exclusions run before any gate: **routing** (a layer whose facts say `saving_kind == "model_routing"` and every catalog seam
row is never a member: those wrap the router's decide path, which board hard rule 1 reserves to its owner) and **observer by
registry** (a layer whose registry summary says it only observes is treated as an observer even when the classifier disagrees,
because its `on` behaves as `shadow`; `quota` is the one disagreement today).

A profile writes only `on` (the store and API also carry `shadow`; no rule admits it, see owner decision 3). It never writes
`off`, so it cannot lower what an operator or the environment chose. A cell of "left alone" means no opinion: the layer is
unclassified (no record, missing fields, a self-contradicting row, or data that raised), unmanaged (not wired, read once at
gateway start, or routing), or an observer. Left-alone layers keep their own toggle, are never switched by a profile, and are
counted in the payload. **The rule never raises**: malformed data leaves that one layer alone (`unclassified:exception:<Type>`).

**Partition of the 351 registry rows (observed with `profiles.build` over the live registry and the interim facts, in this
worktree after merging `origin/dev`):** 119 judged (`ok`), 85 observers, 4 routing (`cascade`, `constrain`, `decompose`,
`success_bias`), 2 not wired (`local_test_gen`, `multi_probe`), 3 needs-restart (`grok_effort`, `meta_fallback`, `terminate_shadow`),
138 unclassified (122 no record, 14 incomplete, 2 inconsistent: `docstring_compress`, `tokenizer_norm`, 0 invalid). 119+85+4+2+3+138 =
351. **Registry level, counted apart from the classification** (`profile.registry` in the payload): 351 rows, 332 wired, 19 not wired,
4 restart-only. The design's own table (derived before the routing and observer exclusions) agreed on all 363 `off` cells; the
`-` cells are left-alone. A layer added later (the worked example is `tool_diet`) is `unclassified:no_record`: untouched, counted,
and no test fails.

**Waiting, not admitted (observed):** Speed `budget`, `structured_output`; Balanced and Quality `delta`, `hoist`. The other 53
low-risk Balanced candidates are lossy rewriters whose reviewer ceiling is below `on`; they need real-traffic evidence and a
reviewer upgrade.

## Precedence (`features.effective_env`)

Strongest first: the kill switch `CHEAPER_LAYERS_DISABLE` (read from the base environment, never in any overlay), then the
per-request header `x-cheaper-layers-off`, then an explicit per-feature override (the `overrides` map), then the process
environment `CHEAPER_LAYER_<ID>` (any value, including garbage or an empty string, which reads as `off`), then a profile member,
then the default `off`. The profile is the tail of a `ChainMap(explicit, base, profile)`, so it supplies only what nothing
above it said. With nothing stored, `effective_env` returns the base mapping itself (identity), so the request path is
byte-for-byte unchanged and every existing "all off" pin stays true. `layer_kit.py` and `more_layers.py` are not edited.

## Store (`~/.cheaper/features.json`, `STORE_VERSION` stays 1)

```json
{"version": 1, "updated_at": 1766400000, "overrides": {"hoist": "shadow"},
 "profile": {"id": "quality", "applied_at": 1766400000, "table_rev": "9f3a1c20", "members": {"hoist": "on"}}}
```

`profile` is optional and written only after an apply; with none chosen the file has exactly the old three keys. Unknown
top-level keys are now carried through every write (before this change they were dropped). Every writer (`set_state`,
`clear_state`, `apply_profile`) goes through one `_update`: one read-modify-write under the lock and one atomic write (mode
0600, directory 0700), so a single toggle can never erase the profile and an apply is one write, not one per layer. A profile
that is not an object, names an unknown id, or has no members object is ignored with `store.error` saying
`store profile ignored: <reason>`; overrides are still honoured and nothing raises. Members that are not valid today (not
wired, restart-only, unknown, or a state the registry does not list) are dropped on read.

**Snapshot.** Apply stores the member list. Effective members = stored members intersected with the current table (same state)
and with what is valid now. A profile can therefore only *lose* members silently (a layer reclassified lossy, unwired, or whose
evidence was withdrawn); a table that grows shows `pending.add > 0` and the status "N changes ready to apply" with an Apply
action, and nothing switches until a person applies. Choosing another profile replaces the snapshot; `{"profile": null}` removes the key
(selection returns to the default, nothing applied, overrides untouched). An older gateway sharing the same home rewrites the file
without `profile`: members vanish and behaviour falls back to the default (fail safe).

**Custom** is derived on read, never stored, and only for an explicitly applied profile. *Held*: a member whose effective state
differs because of an explicit override or an environment value (an override equal to what the profile asks is not held).
*Outside*: a classified, managed, non-observer layer that is not a member, is on, and that the profile's own membership rule would not
admit: the same kind gate (Quality: not lossless-risk-none; Balanced: neither lossless-risk-none nor low risk; Speed: not a delay or step
lever, or more than medium risk), or a blocking call, a serial step, or high risk. It is the membership rule minus the evidence floor
and the reviewer ceiling, so the status can never read "exact" while a layer the profile would refuse is on. An **unclassified** layer
switched on by hand is outside Quality (it might change what the model sees; the entry carries `unclassified: true`) and, for Speed
and Balanced, a counted note in the status ("1 feature not classified yet is switched on by hand"). Status `exact` when both
lists are empty, else `custom` with the count; with the kill switch on, status `paused` ("your choice is saved"). The default state is
never Custom. Nothing forces a conflict away: the per-row link resolves a held member.

**Breaker.** `layer_timing.py` switches a layer off for a few minutes after three over-budget calls, but only for the catalog
code layers that run through `layer_catalog.call_layer` (the layers invoked directly, such as `hoist` and `delta`, never reach
it; observed: `TIMING.record` has one caller). A member in that state is listed
in `skipped` (`{id, label, off_for_s}`) and the status line appends "1 feature is paused for a few minutes because it was too slow",
so a paused member never reads as running. The listing reads `layer_timing.TIMING.snapshot()` (the data behind
`GET /api/v1/layers/timing`) and fails open: a broken read shows nothing paused.

## API

`GET /api/v1/features` keeps `features`, `store`, `kill_switch` and gains `profile` (the object below). Each row gains `profile_state`
(`on`, `shadow` or `null`: what the profile asks of it) and `source` may now be `profile` (no override and no environment value decides
the row and it is an effective member). Older gateways have no `profile` key: every client hides the control, so that key is the
capability probe. The object's keys are pinned by `test_profiles_api.py`; a recursive scan asserts no key names a plan, price,
tier, entitlement or billing field (board hard rule 3: the gateway invents no tiers, `Feature.tier` stays `None` for all rows).

`profile`: `version`, `default`, `selected {id, source (default|chosen), applied_at}`, `status {kind (default|exact|custom|paused), text,
action}`, `applied {on, shadow}`, `pending {add, change, remove}`, `held`/`outside` (entries `{id, label, by (override|env), state}`,
plus `unclassified: true` on an unclassified entry; capped at 50, with `held_total`/`outside_total`), `skipped`/`skipped_total` (members
the latency breaker has paused: `{id, label, off_for_s}`), `options` (one per profile: `id, label, caption, detail, on, on_total, shadow,
shadow_total, waiting, waiting_total, capped_total`, lists capped at 200), `identical` (all three options hold the same members),
`unclassified {count, reasons {no_record, missing_fields, inconsistent, invalid_fields}, on}`, `registry {total, wired, not_wired,
restart_only}`, `note` (the server's one paragraph: what a profile never overrides, that routing and anything outside the gateway are
not part of it, and when a switched-on feature does nothing; at most 1400 characters, which the clients' clip allows), `kill_switch`,
`error` (null, or why the profile is unavailable: facts missing, table not built, store profile ignored). A client that finds
`profile` without `options` (the listing's guard fallback `{version, error}`) hides the control. Strings are server-owned
(`profiles.COPY`); clients print them and compute nothing.

`PUT /api/v1/features/profile` (token plus `x-cheaper-admin: 1`) with `{"profile": "speed"|"balanced"|"quality"}` applies, `{"profile":
null}` clears; `{"enabled": false|true}` pauses and brings back (see "Pause and bring back"). 200 answers `{profile, changed {on, shadow, released}, previous {id, source}, kill_switch}`. Errors: 403
`missing_admin_header`, 400 `bad_json` (not an object or no `profile` key; also what a gateway older than this change answers, writing
nothing), 400 `bad_profile`, 500 `store_unwritable`; nothing is written on any error. The branch sits before the existing `state` check in
`api_feature_set`, so a body for a real feature that lacks `state` is still a 400 `bad_json`. `profile` can never be a feature id (a
registry test pins it). Apply while the kill switch is set is accepted (as `set_state` already is) and reported as `paused`.

**CORS (owner decision 7).** `admin_cors.py` is unchanged. `PUT /api/v1/features/profile` matches its item-route pattern, so an
origin the operator lists in `CHEAPER_ADMIN_ORIGINS` can call it with the item route's allow-headers; `GET /api/v1/features/profile` is
not granted. **This makes a bulk switch reachable from a listed origin.** Today a bulk switch touches 0 features, and the residual
risk the admin-CORS review already records (script injection on a listed origin controls every switch) is the same one. Shipping the
web admin radio group accepts that decision; leaving profiles out of the web admin, or a separate route with its own review, are the
alternatives.

## Surfaces

- **Gateway dashboard, Features tab** (`dashboard.html`): the control. **The desktop app shows this page** (`main.js`
  `showWindow` loads `loadURLWithToken(win.webContents, dashUrl())`; `renderer/index.html` is not loaded by anything, observed
  at desktop `040dba3`), so there is no separate desktop control and no change to `cheaper-desktop` source.
  What was added to `dashboard.html` (kept minimal; other threads edit this file, so the CSS and the script each sit between
  `PROFILES:BEGIN` and `PROFILES:END` markers): a static `<fieldset id="savingsProfile">` between `#featuresAlert` and `#evSummary`,
  hidden until the gateway sends a `profile` (so an older gateway shows nothing); about 60 lines of script in the Features block;
  one call to `spRender` in `renderFeatures`; the source label "set by profile"; and the per-row reset link reading "Use profile setting"
  when the row has a `profile_state`. The radios are static markup and are never recreated, so keyboard focus survives a repaint. A
  change waits 350 ms of quiet (arrow keys select as they move), then sends ONE `PUT`; the fieldset is `aria-busy` while it is in
  flight; an Undo link lasts 10 s; the status line carries the gateway's own text and, when offered, one Apply link; the long text
  (what each profile does, the note, what is held or outside) sits behind the info icon in a fixed-height scrolling popover.
  The control prints server strings and computes nothing.
  **Two departures from the design spec, on purpose.** (1) *Focus ring.* The spec drew a ring in the accent colour inside the face; arrow
  keys move the selection and the focus together, so the focused radio is always the selected one, whose face is that same colour, and
  the ring would be invisible exactly when a keyboard user needs it. The ring is `2px solid var(--text)` with a positive offset
  (outside the face), and `test_dashboard_contrast.py` asserts it is at least 3:1 against the card in all four theme layers and differs from
  the selected face colour. (2) *The "identical" sentence.* The spec had each client print "none has been measured on real traffic"
  whenever `identical` is true; identical can also mean three identical non-empty groups, where that is false. The server now owns the
  sentence (it starts `note`, and carries the reason only when all three groups are empty), and clients print `note`.
  Tests: `cli/test/profile_dashboard.test.js` (a separate file because `html.test.js` is edited by several threads at once) runs the real
  Features block against stub elements and fake timers, fed by the committed payload fixture for five real states.
- **Web admin** (`cheaper-web` `web/admin.html`, `web/js/admin-features.js`): same data, same strings.
- **Terminal** (`cheaper profile [show|speed|balanced|quality|clear] [--json]`, `cli/src/profile.js`; its own doc is
  `2026-12-22-cheaper-profile-cli.md`). `cheaper features` reads the attribution evidence ledger, not this route, so a profile
  chosen in the dashboard was invisible from the terminal; this subcommand prints the gateway's own status text and sends the one PUT.
  Naming history so the two meanings of "profile" are not confused: `cheaper features --profile` was the old name of
  `--rank-by value|speed|cost|low_risk`, which only re-sorts a list and never changes a feature (`cli/src/attribution_args.js` still
  answers it with that message, and a CLI test pins it); `--rank-by speed` shares a word with the Speed profile and nothing else.

## Files (cheaper-app)

New: `app/profiles.py` (rule, copy, payload builder; pure), `app/layer_class.py` (generated facts), `scripts/gen_layer_class.py`
(generator), `scripts/profiles_mutation_check.py` (48 mutations, each must turn its named test red), `tests/test_profiles.py`,
`tests/test_profiles_store.py`, `tests/test_profiles_api.py`, `cli/test/profile_dashboard.test.js`,
`tests/fixtures/{layer_class_facts.json, profile_known_answer.json, features_payload_profile.json}`, `tests/golden/profile_on_sets.json`.
The payload fixture is regenerated, never hand-edited (`CHEAPER_WRITE_PROFILE_FIXTURE=1 python3 -m pytest
tests/test_profiles_api.py -k committed_payload_fixture`), and byte copies of it sit in `cli/test/fixtures/` (the CLI), `cheaper-web`
and `cheaper-desktop` so each surface is tested against the real payload.
Edited: `app/features.py` (store, cache, `effective_env`, `_write`, `_update`, `apply_profile`, `describe`), `app/app.py` (the
`profile` branch and `bad_profile`: 14 lines), `tests/test_features_api.py` (the key pin: one line), `tests/test_admin_cors_security.py`
(profile route cases). Not touched: `router.py` and the decide path (board rule 1), `cli/src/peek/*` (rule 2), `layer_catalog.py`,
`admin_cors.py`, `layer_kit.py`, `more_layers.py`.

## Promoting evidence and regenerating the facts

`layer_class.py` is generated and orchestrator-owned like the all-layers ledger; layer lanes do not edit it.

```bash
python3 scripts/gen_layer_class.py <classification.json> --out cli/assets/gateway/app/layer_class.py --registry <registry.json> --origin-sha <origin/dev sha>
```

The generator keeps only the nine mechanical fields (plus optional `saving_kind`), sorts by id, stamps the source digest, and writes nothing
(exit 2) on bad input; `--strict` also refuses any unusable row (exit 3), while without it an incomplete row is kept and the runtime
treats it as unclassified. When `classification.json` replaces the interim facts, replace `tests/fixtures/layer_class_facts.json` in the
same commit (a test regenerates the module from it and demands a byte-identical file). To promote a layer to `measured_real_traffic`:
change its row, name an existing basis doc, regenerate, and update `tests/golden/profile_on_sets.json`; the golden diff is what a
reviewer reads. **The classification used today is interim:** `profiles/classification.json` did not exist when the spec was written, so
the facts are the orchestrator's merge of the per-chunk classifier files (229 of 351 live ids; 215 complete, 14 incomplete). Regenerate
from the final file when it lands; layers absent from it stay `unclassified:no_record`.

## Owner decisions (what shipped, how to change it)

1. **Evidence floor**: shipped strict (real traffic only, 0 members). Variant A (estimate_only for lossless risk-none layers) would add
   `hoist` and `delta` to Balanced and Quality; variant C (estimate_only for everything) would also add `budget` and `structured_output` to
   Speed; B and D (measured_synthetic) add nothing today. `hoist` and `delta` say "Shadow first" in their own registry proof and may do
   nothing for traffic with no session id (a lead, not verified).
2. **Auto-apply Balanced for installs that never chose**: `AUTO_APPLY_DEFAULT_BALANCED = False` in `profiles.py`.
3. **Shadow in profiles**: not admitted. 14 context layers in shadow measured 870.79 ms through `apply_more` (a scratch measurement, not
   re-run here) against a 200 ms request-path budget with nothing bounding the total, so bulk shadow would be a stall risk.
4. **Profile below the environment**: shipped below, so an operator's `CHEAPER_LAYER_*` pin is never undone by a click.
5. **Apply immediately with a 10 s Undo**, no review step (the tables are empty).
6. **Name**: "Savings profile".
7. **Cross-origin bulk switch**: accepted (see CORS above).
8. **What Speed means**: features that cut delay or steps; none available today (`can_save_steps` is set only on `local_test_gen`, which is
   not wired). The payload says so from the data.
9. **Classification ownership**: the orchestrator owns `layer_class.py`; promoting evidence needs a doc path and a golden-file change.
10. **Kill switch during apply**: accepted and shown as paused.
11. **Left out of v1**: a bulk reset of overrides, a digest check on the PUT, a native desktop control (the dashboard is the desktop
    control), a measured-p95 gate (needs a facts field), `acts_on` / `needs_header` / `needs_session` facts fields (so "waiting" and
    the evidence ratchet could count only traffic where a layer can fire), cross-checking `evidence` against the verdict grades, and
    the harness-side Speed levers (token-thrift caps, tool diet). A CLI command is **in** v1 (`cheaper profile`).
12. **Member cap**: `MAX_MEMBERS = 12` per profile until a measured p95 is in the facts. Nothing reaches it today. Raise it only with
    that gate in place.
13. **Routing is outside profiles**: a layer that changes which model answers (a `model_routing` layer or a catalog seam) is never a
    member, whatever its data says; board hard rule 1 gives that path to its owner.
14. **Which proof authority decides membership**: the classification `evidence` field. Promoting it is a reviewed data edit that must
    cite an existing basis doc; agreement with the verdict grades is not checked yet (follow-up).

## Tests

(see the evidence section, filled in after the runs)

## Integration with the evidence log (2026-12-22)

`dev` added feature listeners (`features.add_listener`) while this branch was open. Both writers keep
this branch's single locked write and notify after it: a single toggle as `api`, and a profile switch
as `profile`, once per feature whose effective state moves. A feature with its own override does not
move, so it is not reported. Proof: `tests/test_profile_transitions.py`, `tests/test_attribution_capture.py`.

## Pause and bring back (spec 002, T073)

Written 2026-12-31. Contract:
[profile-and-build.md](../../specs/002-feature-evaluation/contracts/profile-and-build.md) "Profile switch". Requirements: FR-057 to FR-059.
The owner's decision (spec.md, clarifications): turning the profile off pauses it; on brings the last choice back.

`features.switch_profile(body)` owns the whole request table. `app.py` only passes the body to it (patch A7).

| Body | Effect |
|---|---|
| `{"profile": "speed"}` | Applies it. `last_profile` becomes `speed`, `profile_off` false |
| `{"enabled": false}` | The profile stops applying. `last_profile` stays (taken from the stored profile if the file is older) |
| `{"enabled": true}` | Applies `last_profile`, or Balanced. While already on it writes nothing: what newly qualifies still waits for Apply |
| `{"profile": null}` | Forgets the choice, `last_profile` and `profile_off` |
| Both keys, neither, or `enabled` not a boolean | 400 `bad_json`, nothing written |
| An unknown profile | 400 `bad_profile`, nothing written |

**Store.** `features.json` gains `profile_off` and `last_profile`. A pause also **removes the `profile` key**, so an older
build that does not know `profile_off` applies nothing. Older builds carry both new keys unchanged. If such a build applies a
profile while the mark is set, the file holds both, and the profile wins: it is the later choice. A value of the wrong kind in
either key is ignored.

**What `GET /api/v1/features` adds to `profile`** (also in the PUT answer). The fields that were there keep their meaning, so
while paused `selected.source` is `default`; show `last` instead.

| Field | Meaning |
|---|---|
| `enabled` | A profile is applied or chosen to apply: the switch's position |
| `last` | The id `on` brings back, or null (then it is Balanced) |
| `switched_on` | Features the profile switches on now. Ones you set yourself, a kill switch and a locked feature are not counted |
| `why_none` | null unless `switched_on` is 0: paused by `CHEAPER_LAYERS_DISABLE`, not enough evidence, all failed safety, the switch is off, not applied yet, or your own settings decide |
| `not_fitting` | Names of qualifying features beyond the 12 of the last choice (Balanced if none) |
| `by_hand` | Names of features that are on because of a switch you set or an environment variable |

While paused, `status` is `{"kind": "default", "text": "The savings profile is off.", "action": null}`, unless the kill switch
is on. A pause releases what Quality holds back, because no profile applies.

**Command.** `cheaper profile on|off|show`. `show` marks the last choice while paused, and prints the count or the reason, what
is still on by hand with `cheaper resources --level 3` (that command is not built yet, and the line says so), and what did not
fit.

**Not built here.**
- The dashboard switch was not part of T073; T074 built it (see "On/off switch (dashboard)" below).
- The free plan's empty `by_hand` (008 FR-098): the gateway does not know a plan.

**Patch A7** ([app-seams-a7.patch](../routing/app-seams-a7.patch), `app.py`, for its owner): the route takes `enabled`, and a
refused `on` for a feature that failed safety answers 409 with the sentence in `message`
([safety lock](2026-12-30-safety-lock.md)). Until it is applied, `{"enabled": ...}` answers 400 `bad_json` while the listing
already has the new fields, and `cheaper profile on|off` says the gateway cannot do it yet. A body with both keys is also
not refused until then: the route applies the `profile` one. The three `@a7` tests (six cases) in
`test_profiles_api.py` skip on a tree without it; `CHEAPER_REQUIRE_SEAMS=1` turns the skips off.

**Proof.** Tests: the T073 blocks in `test_profiles_store.py`, `test_profiles_api.py`, `test_profile_transitions.py` and
`cli/test/profile_cmd.test.js`. They **had not been run when this was committed** (another thread runs all suites), so seeing
them fail first was not observed. One-off scripts in a sandbox showed the request table with thirteen qualifying features and,
with A7 applied, the route's answers including the 409. The payload fixture was rewritten from the test's own `scenarios()`
and copied to `cli/test/fixtures/`; the copies in `cheaper-web` and `cheaper-desktop` are now older.

## On/off switch (dashboard)

Spec 002 T074 (FR-057, FR-059), contract
[profile-and-build.md](../../specs/002-feature-evaluation/contracts/profile-and-build.md) "Screens". The owner's decision:
turning the profile off pauses it, and on brings the last choice back. The desktop app gets the same control, because its
window loads this page. File: `cli/assets/gateway/app/dashboard.html` (the `PROFILES` CSS and script blocks and the
`#savingsProfile` fieldset).

**What the reader sees.** One switch, "Use a savings profile", above Speed, Balanced and Quality: a native checkbox with
`role="switch"`, so it has a name and an on or off state for screen readers and works with the keyboard. Its position is the
gateway's `enabled`.

- On: the profile in use is selected.
- Off: the three are dimmed by colour tokens (`--muted` on `--bg`, never opacity) and show `last`, or nothing if there is
  none. They still work: picking one switches the profile on with that choice.
- Under the three: "Switches on N features. Changes apply to new conversations." When N is 0 the gateway's `why_none` stands
  in place of the count, because it has several reasons (the "no evidence" sentence only when it gives none). With the kill
  switch on, the reason is already the status line and is not repeated.
- `by_hand` not empty: "Still on, because you switched them on yourself: ...", followed by `cheaper resources --level 3`,
  what it costs, and that the command is not built yet (the same words as `cheaper profile show`).
- `not_fitting` not empty: "Kept, but over the limit of 12: ...".

**What it sends.** `{"enabled": false}` and `{"enabled": true}`; it no longer sends `{"profile": null}` to turn off. A radio
choice still waiting when the switch is turned on is sent instead of the bare "on". The switch offers no Undo (flip it back).
Undo of a choice made while off sends `{"enabled": false}`; the new choice then stays as `last`, the previous one is not
restored as `last`. `{"profile": null}` is sent only as the Undo of a first choice on a gateway without `enabled`.

**Failures and older gateways.** A refused or unreachable save shows why and the switch and radios go back before the list is
re-read. Without patch A7 in `app.py` the listing has the new fields but the PUT refuses `enabled` with `bad_json`; the page
then says the gateway cannot turn the profile on or off yet. A gateway whose `profile` has no boolean `enabled` shows no
switch, no sentence, and the radios as before.

**Needs.** `tasks.md` lists T062 (machine and money on the dashboard) before this task. The switch does not depend on it and
was built without it.

**Affected and tests.** `cli/test/profile_dashboard.test.js` (the switch cases) and
`cli/assets/gateway/tests/test_dashboard_contrast.py` (off-state contrast). Also reading this page:
`cli/test/html.test.js`, `cli/test/ui_pattern.test.js`, `scripts/profiles_mutation_check.py`. No gateway code changed. The
tests had not been run when this was committed (another thread runs all suites). The light, dark, phone and desktop visual
check is not done yet.

While the profile is off and no choice was ever made (`last` is null), the dashboard shows Balanced as
selected, as the contract says. Found by a browser check on a sandbox gateway; the earlier build selected nothing.

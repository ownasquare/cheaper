# Implementation Plan: Savings in the menu bar, an honest desktop view, and evidence per feature

**Date**: 2026-12-24 | **Spec**: [spec.md](spec.md) | **Audit**: [audit.md](audit.md) | **Tasks**: [tasks.md](tasks.md)

## Summary

Four steps, in this order, because each shows the result of the one before: (1) record what was chosen and what was sent; (2) work out savings against the chosen model, in one
function; (3) rebuild the screens on that; (4) put the figure beside the icon. No new store, no new page in the desktop app, no chart library.

**Who, when, where, why**: as in the spec's brief. **Languages**: Python 3.11 (gateway), Node 18 or later (command line), Electron (desktop), plain HTML and JavaScript (dashboard).
**Tests**: pytest, `node --test`, Playwright for end to end, plain Node scripts in cheaper-desktop. Heavy runs go through heavy-run.

## Constitution check

| Principle | How this plan meets it |
|---|---|
| I. Never break the harness | Recording runs in guarded hooks; a fault is counted and never reaches the request (FR-014) |
| II. The machine comes first | At most 1 ms added; one small request a minute from the app, less on battery, none in sleep |
| III. Honest numbers | Basis on each figure, nothing summed across bases or features, missing shown as missing |
| IV. Evidence before promotion | "Measured" counts only 002's real steps. No feature is switched on by this work |
| V. The user is in control | The amount can be hidden; switches go through the existing route |
| VI. Bounded storage | Two columns in an existing table, under its existing limit. One small settings file in the app's own folder |
| VII. Content stays local | Levels from a closed list, model ids, counts. No text |
| VIII. Test and document with source | Each task names both |

## Contracts

### C1. Recording (`GW/app/attribution.py`, `attribution_schema.py`, `attribution_writer.py`)

New columns on `call_attr`, nullable, added like the existing ones: `effort_sent TEXT`, `effort_sent_src TEXT`. The row version `v` becomes 2. Existing columns keep their meaning.

| Value of `effort_raw` or `effort_sent` in a version 2 row | Meaning | On screen |
|---|---|---|
| `none`, `minimal`, `low`, `medium`, `high`, `xhigh`, `max`, `adaptive` | exactly that was in the body | the word |
| `other` | a level or a thinking budget Cheaper has no word for | "other" |
| `unset` | the body carried no level | "not set" |
| NULL, or a version 1 row | nothing was recorded | "not recorded" |

Two hooks, both guarded: `note_client(body)` after the body is parsed and before anything edits it, and `note_sent(body)` with the body that is about to leave. They read fields and keep no reference to the body.
`_effort_of` returns `unset` where it returns None today. `stage_begin` keeps its value only if `note_client` did not run.

Calls go into `messages()`, `chat_completions()`, the provider routes and the Meta forward and fallback in `app.py`. A fallback calls `note_sent` again and the last one counts. `_extract_effort` also learns
`output_config.effort`, so new ledger rows stop saying `none`. It is used for measuring only; the implementer proves that by comparing `decide` results before and after. **All of it is one patch
for the router's owner** (board rule 1), with its tests.

### C2. Chosen model (`cli/src/peek/counterfactual.js`)

`sessionFrame` returns `baseFor(record) -> {model, src} | null` in place of one model for the chat:

- helper call: model of the last main turn before it in the same chat, by time; `src = 'tx_main_turn'`;
- helper call with no earlier main turn, or a tool without helper marks: null, so no claim;
- main turn: itself; it is the user's choice and earns nothing.

`emit.js` writes `base` and `bsrc` per call. The rule that `base`, `bsrc` and `elig` are frozen stays, so old rows keep `tx_session_ceiling`. `tagline.js` uses the same function; that hunk goes to the
owner of the savings line. Gateway rows keep `gw_requested`.

### C3. One figure (`GW/app/reporting.py`, `GET /api/v1/savings`)

`GET /api/v1/savings?period=today|week|month|lifetime|custom&from=&to=&tz=` (same token rule as the other routes):

```json
{"schema": 1, "period": "today", "from": 0, "to": 0, "tz": "…", "generated_at": 0,
 "headline": {"basis": "billed", "saved": 0.89, "status": "ok", "reason": ""},
 "billed":    {"saved": 0.89, "spent": 0.53, "chosen_cost": 1.42, "tokens": 0, "calls": 0, "loss": 0.0},
 "estimated": {"saved": null, "spent": null, "chosen_cost": null, "tokens": 0, "calls": 0, "loss": null},
 "older_method": {"saved": 0.0, "calls": 0},
 "no_claim": {"chosen_unknown": 0, "price_unknown": 0, "failed": 0, "other": 0},
 "coverage": {"kind": "full"}}
```

- `headline.basis` is `billed` if there is at least one priced billed call, else `estimated` if there is one, else null. `status`: `ok`, `no_calls`, `withheld`, `not_covered`.
- *Billed* = priced gateway calls with usage from the provider. Gateway calls whose usage was guessed count as estimated. Nothing here is *proven*; that comes from 002.
- Periods are whole local days, weeks from Monday, calendar months: the windows `/api/v1/reports/periods` has today, built by the same function.
- `/metrics` `dollars` keeps its keys for one version. The Dashboard tab, Reports, `cheaper report`, `cheaper monitor` and the menu bar all read C3.

### C4. Chosen and used (`GET /api/v1/reports/chosen-used`)

Query: `from`, `to`, `tz`, `harness`, `chosen`, `used`, `level`, `changed=1`, `limit` (100, at most 500), `cursor`. Each group:

`harness, harness_basis, chosen_model, chosen_level, used_model, sent_level, model_changed, level_changed, calls, tokens{in,out,cache_read,cache_write}, spent, saved, basis, no_claim_calls`

`level_changed` is null when either side is not recorded. Two bases are never in one group. The answer has a `coverage` part: calls with a record out of all calls. `/api/v1/logs?include=usage` adds the same fields
per call through the existing `attribution_logs.attach`, and `gateway_row_to_event` gets its harness from it. Without the parameter, answers stay byte for byte as they are.

### C5. Feature rows (`/api/v1/attribution/features`)

Add per feature: `action.first_applied_ts`, `action.last_applied_ts` (seconds; null if never), `acts` (`changes` or `watches`), `record` (`can`, `counters_only`, `blocked`, `not_connected`, from
`attribution_classes`), `evidence_step` (`none`, `estimated`, `tried`, `compared`, from 002's record when it exists). Add on top: `summary {registered, connected, on, acted, estimated, measured, blocked}` and
`routes_without_features: ["/v1/chat/completions", …]`. The verdict code and policy do not change.

First job: decide with a real booking test, for each of the four `row_blocked` features, whether the class table or the code is right, and correct the wrong one.

### C6. Menu bar (cheaper-desktop, new `src/tray-savings.js`)

Pure functions, tested without Electron: `titleFor(answer, period)`, `tooltipFor(answer)`, `rowsFor(answers)`, `nextDelay(state)`. Take what fits from `src/savings.js` on `wt/tray-savings` (005 T004 saves
that branch): the port check, the token reading, the states. **Copy, do not merge**: the branch is 44 commits behind, and its popover would break a test that forbids `loadFile(`.

| Answer | Title | Tooltip |
|---|---|---|
| billed 4.2 | `$4.20` | `Saved today $4.20, billed · 2.9M tokens used · 73 calls` |
| estimated 4.2 | `~$4.20` | `Saved today about $4.20, estimated · …` |
| -0.35 | `-$0.35` | `Cheaper cost $0.35 more today · …` |
| 0.0017 / -0.0017 | `<$0.01` / `-<$0.01` | the amount in full |
| true zero with calls | `$0.00` | `Nothing saved yet today · …` |
| no calls, withheld, stopped, other program, old gateway | `$—` | the reason |
| 12,345 | `$12.3K` | the amount in full |
| month | `$42.10 / mo` | `Saved this month …` |

macOS: `tray.setTitle(text, {fontType: 'monospacedDigit'})`. Windows: tooltip only. Linux: title where it is supported. Period and hidden state are kept in the app's own settings file.

### C7. Screens (`GW/app/dashboard.html`)

- **Dashboard**: period choice; three tiles (Saved with basis, Spent, Tokens used); saved per day; saved by used model; one line "0 of 351 features have a measured saving". The rest moves to Reports or goes.
- **Reports**: Chosen and used first and open; Savings by period, Feature impact, By tool, Trend, Export as closed sections.
- **Logs**: columns When, Tool, Chosen (model, level), Used (model, level), Tokens, Spent, Saved, Basis; the reason and the rest in an opened row.
- **Features**: summary line, search, filter; "On or active" open; other groups closed with counts and drawn only when opened.
- **Monitor**: Active sessions, Chats, feed with the model that answered.

Use the existing tokens, chips, drawer, info icons and error style. Load the data-visualisation guidance before drawing charts.

## Who edits what

One writer at a time per file. Lanes may run together only where their files differ.

| Lane | Files | Order |
|---|---|---|
| A. Records | `attribution*.py`, patch for `app.py` | first |
| B. Calculation | `counterfactual.js`, `emit.js`, patch for `tagline.js`, `reporting.py`, `analytics.py`, `monitor.js`, `reports.js` | with A; `reporting.py` waits for A's columns |
| C. Feature rows | `attribution_features.py`, `attribution_fold.py`, `attribution_report.py`, `attribution_classes.py` | after A |
| D. Screens | `dashboard.html`, its tests, `tests/e2e/` | after A to C. The same file is edited by 002 (T058, T062, T074), 005 (T043), 006 (T051: it names `renderer/index.html`, which no window loads, so its line belongs in this dashboard) and 007 (T051): agree on turns on the board; do not work at the same time |
| E. Desktop | cheaper-desktop `src/tray-savings.js`, then `main.js` | the module any time; `main.js` in the turn that 005's tasks name for 008, at the earliest after 005 T029, T031, T033 and T034 |

Spec 007 also changes `app.py` (its `route_evidence` and `wire_exact` calls sit where C1's `note_sent` goes: record after them, on the body that leaves), `more_layers.py` and the switch route.
Whichever lands second adapts; C5 and D follow 007's refusal states.

## Risks and way back

| Risk | Answer |
|---|---|
| Lifetime savings drop when the old method leaves the headline | Shown as its own line; release notes say why (005 T050); owner question 1 |
| The amount stays `$—` or small because Claude is not connected | Honest; the tooltip says "Claude is not connected yet" once 002 can tell |
| A patch to `app.py` waits for its owner | Lanes B, C (except the new columns), E go on. Screens say "not recorded" |
| A new column on a large database | `ALTER TABLE ADD COLUMN` is guarded as today; if refused, the old insert is used |
| The desktop app cannot be started because macOS blocks Electron | Module and stand-in tests go on; real pictures wait for 005 T029 and T030. **Nobody launches Electron before the coordinator says so** |

Way back: each lane is its own set of commits and can be reverted alone. New columns and routes are additions. Nothing deletes or rewrites history.

## Not checked while planning

Time of C3 and C4 on a store of real size; whether any Linux desktop shows the title; battery events in the pinned Electron; whether a chat file always has the time of each main turn.

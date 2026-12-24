# Feature Specification: Savings in the menu bar, an honest desktop view, and evidence per feature

**Feature directory**: `specs/008-desktop-savings-and-feature-evidence`

**Created**: 2026-12-24

**Status**: Draft. It has not had the one review at maximum effort that the owner's rule asks for.

**Input**, the owner by voice, 2026-12-24, shortened:

> 1. "adding the actual menu bar on the desktop for cheaper, that actually shows how much someone saved... With a dollar amount"
> 2. "a really nice way of actually seeing the analytics, of being able to turn on, turn off features... understand exactly what harness, what model,
>    what reasoning level was actually used versus what was actually switched"
> 3. "a full understanding of how each features is pulling its own weight... not based off of what we claim it does, but what we can actually verify"
> 4. "if someone's model was Opus and... cheaper switched to Sonnet, then the... comparison is between Opus and Sonnet. Right, not from the highest
>    possible model"

What exists today is in [audit.md](audit.md). Build steps are in [plan.md](plan.md) and [tasks.md](tasks.md).

## The brief

- **Who**: the owner asked and decides the questions at the end. Affected: everyone who opens the desktop app or the dashboard. The router's owner applies
  each change to `app.py` (board rule 1). The owner of the savings line applies changes that alter it (board rule 2). A fresh reviewer checks this spec once.
- **What**: (1) the saved amount beside Cheaper's icon; (2) screens that show chosen against used; (3) for each feature, what it did, how many tokens it saved
  and when it last ran.
- **When**: the figure is there from the first launch and refreshes while the app runs. Order of work: correct records first, then the calculation, then
  screens, then the menu bar. It must land before spec 005 freezes the desktop candidate (005 FR-017).
- **Where**: cheaper-app (`cli/assets/gateway/app/`, `cli/src/peek/`, `tests/e2e/`) and cheaper-desktop (`main.js`, `src/`, `scripts/`). On the user's own computer. No hosted service, not the
  website.
- **How**: the gateway works out every number; the desktop app only shows them. The window keeps showing the gateway's dashboard, so nothing is built twice.
- **Why**: the owner believed this was done. The audit found the menu bar amount only on an unpushed branch, wrong reasoning levels for Claude, comparisons with a
  model the user did not choose, and no feature with a measured saving.

**In scope**: the menu bar figure and its menu rows; the savings calculation behind every Cheaper figure; the record of chosen and used model and level; the Dashboard, Reports,
Logs, Monitor and Features tabs; tests and pictures.

**Out of scope, owned elsewhere**:

| Spec | Owns | Used here |
|---|---|---|
| [002](../002-feature-evaluation/spec.md) | Connecting Claude; machine cost beside money (FR-030, FR-033); scorecard, trials and real evidence (FR-036 to FR-047, FR-072); profile switch (FR-057) | Its words *proven*, *billed*, *estimated* (FR-031) and its privacy rule (FR-074) |
| [005](../005-release-readiness/spec.md) | Icon picture (FR-013), click opens the window (FR-014), signing (FR-018), current Electron (FR-040), accounts, release | The click and the icon as it delivers them |
| [006](../006-live-model-catalog/spec.md) | Which models exist, their prices and levels | Prices and level names |
| [007](../007-zero-loss-compression/spec.md) | Whether a feature may act at all | "Watching: not proven yet" (007 FR-006) on a switch |

Also out: a second dashboard inside cheaper-desktop, a popover, new saving features, budgets, currencies.

**Must not be touched**: `router.decide` and its results; stored history rows; the verdict policy and its constants; specs 002 to 007; billing fields; the user's real data;
the installed app.

## Words

- **Chosen**: the model and reasoning level the user or their tool asked for.
- **Used**: the model that answered, and the level in the request that Cheaper sent on. A provider does not confirm the level, so screens say "sent".
- **Billed**, **estimated**, **proven**: as in 002 FR-031. *Billed*: priced from the usage the provider reported. *Estimated*: from chat files or from a feature's own guess.
  *Proven*: with a control. The three are never added.

## User Scenarios & Testing

### US1 (P1) I see what I saved without opening anything

**Independent test**: feed the menu bar fixed gateway answers and compare text and rows with a table.

1. **Given** billed calls today, **When** I look at the menu bar, **Then** Cheaper's icon has the saved amount beside it, such as `$4.20`.
2. **Given** only estimates today, **Then** it reads `~$4.20`.
3. **Given** Cheaper cost me more, **Then** it reads `-$0.35`.
4. **Given** the gateway is stopped, or nothing can be priced, **Then** it reads `$—`, never `$0.00`, and the tooltip says why.
5. **Given** I left-click, **Then** the Cheaper window opens. **Given** I right-click, **Then** the menu shows today, this week and this month, each with dollars, basis and tokens used.
6. **Given** I choose "This month" for the menu bar, **Then** the figure reads `$42 / mo`, after a restart too.

### US2 (P1) The saving is compared with what I chose

**Independent test**: known calls, worked out by hand.

1. **Given** I chose Opus and Sonnet answered, **Then** saved = the price of those tokens on Opus minus their price on Sonnet.
2. **Given** I chose Sonnet and Sonnet answered, **Then** saved is $0.00, however expensive other models are.
3. **Given** I started a chat on Opus and switched it to Sonnet myself, **Then** later helper calls are compared with Sonnet.
4. **Given** nobody knows which model I chose, **Then** the call shows its tokens and "no dollar claim: chosen model unknown".
5. **Given** a dearer model answered than I chose, **Then** the difference is negative, in red, and taken off the total.

### US3 (P1) I see what I asked for and what was used

**Independent test**: send requests in every request shape and level to a test gateway and read the screen.

1. **Given** Claude Code asked for Opus at `xhigh` and Cheaper sent Sonnet at `xhigh`, **Then** Reports has one row: Claude Code, Opus xhigh, Sonnet xhigh, calls, tokens, spent, saved.
2. **Given** Cheaper changed the level, **Then** both levels are shown and the row is marked "level changed".
3. **Given** a call from before this work, or from a chat file, **Then** the level reads "not recorded", never "none".
4. **Given** I click a row, **Then** Logs opens with those calls.

### US4 (P1) I see whether each feature pulls its weight

**Independent test**: seeded records for each verdict family; check the row, the opened view and the figures.

1. **Given** a feature that acted, **Then** its row says what it did, how many calls, tokens saved as an estimate, when it last acted, and its verdict.
2. **Given** a feature that is on and never acted, **Then** its row says so with the main reason.
3. **Given** a feature that only watches, **Then** it says "only watches, saves nothing".
4. **Given** no measured saving exists, **Then** the top of the page says "0 of 351 features have a measured saving".

### US5 (P2) The app is calm and quick to read

**Independent test**: the size, overflow, contrast and keyboard checks of SC-006 and SC-007.

1. **Given** the Features tab, **When** it opens, **Then** I see features that are on or did something. The rest are in closed groups with counts and a search field.
2. **Given** a switch, **When** I press it, **Then** it reacts at once; if the gateway refuses, it goes back and says why.

### Edge cases

- One period has both billed and estimated calls: the menu bar shows billed; the menu lists estimated on its own line.
- Zero calls in the period: `$—` and "no calls yet". Calls that saved exactly nothing: `$0.00`.
- A saving under one cent: `<$0.01`. A loss under one cent: `-<$0.01`.
- Part of the period cannot be priced: the existing withholding rule stays; the menu bar shows `$—` and the menu gives tokens.
- A model is not in the price list: tokens and "price unknown" (002 FR-034).
- The clock passes midnight, or the time zone changes: the next refresh uses the new day.
- Another program answers on the port: `$—` and "something else is using Cheaper's port". Nothing is stopped.
- An old gateway with a new app: rows it cannot fill say "update Cheaper".
- Recording is off (`CHEAPER_ATTRIBUTION=off`): harness and levels say "recording is off"; dollars still work.
- One request is retried or falls back to another provider: one row, with the model that answered.
- Subscription users pay no price per token: labels say "worth at list price" (002 FR-031).
- Text in the menu bar is hidden by the notch: the tooltip, the menu and the window carry the same figure.

## Requirements

### Savings calculation

- **FR-001** For each priced call: `saved = price(chosen model) - price(used model)`, on the same tokens, the same cache split and the price list of the call's own day. The sign is
  kept.
- **FR-002** Chosen model, first match wins: (a) the model named in the request the gateway received; (b) for a helper call read from a chat file, the model of the last main turn before
  it in that chat; (c) unknown. No other source may be used, least of all the most expensive model of a chat or of a price list.
- **FR-003** Chosen model unknown, or a price missing: **no dollar claim**. Calls and tokens are still counted, with the reason.
- **FR-004** In tools whose chat files do not mark helper calls, a cheaper model alone MUST NOT count as Cheaper's saving. Those calls make no dollar claim.
- **FR-005** Stored history rows MUST NOT be rewritten. Rows made with the old method (`bsrc = tx_session_ceiling`) are left out of every headline and shown on their own line, "older method". See owner
  question 1.
- **FR-006** A changed reasoning level has no price of its own. The dollar figure covers the model difference only. The screen says "effect of the level: not measured" until 002 has compared runs. The
  constants for tokens and seconds MUST NOT produce a figure on any screen.
- **FR-007** The comparisons "vs all-frontier" and "vs your history" MUST go from every Cheaper screen and command. API keys stay for one version, marked deprecated.
- **FR-008** Every dollar figure MUST have beside it, or in its row: tokens used, basis, period and number of calls. The menu bar title has no room, so its tooltip and menu carry them.
- **FR-009** Routing savings and each feature's savings stay separate and MUST NOT be summed (constitution III). The menu bar shows routing only.
- **FR-010** The same period MUST show the same figure on the menu bar, Dashboard, Reports and `cheaper report`, from one gateway function. A figure for another set of calls names that set.
- **FR-011** Display: `$—` unknown, `$0.00` only for a true zero, `<$0.01` for less than a cent, minus sign and red for a loss, `~` for an estimate. A loss is never hidden or
  clamped to zero.

### Record of chosen and used

- **FR-012** The gateway MUST record for each routed call, on every route: harness, chosen model, used model, **chosen level** exactly as sent (`xhigh` and `max` kept), and **sent level**: the level in the
  body that left the gateway after all edits.
- **FR-013** Chosen level MUST be read from `output_config.effort`, `reasoning_effort`, `reasoning.effort` and `thinking`. "No level in the request", "not recorded" and "a level Cheaper does not know" are
  three different values. None of them is `none`, unless the client sent `none`.
- **FR-014** Recording MUST NOT change a byte of the request, delay it by more than 1 ms (95th percentile), or fail it. No prompt text, header or raw client name is stored.
- **FR-015** `decide()`, its inputs and its results stay the same.
- **FR-016** Harness MUST reach history rows and reports. A guessed harness is marked as a guess, and an unknown one says "unknown".

### Screens

- **FR-017** Reports MUST open with **"Chosen and used"**: one row per harness, chosen model and level, used model and sent level, with calls, tokens used, spent, saved, basis and unpriced calls.
  Filters: period, harness, model, level, "changed only".
- **FR-018** Logs MUST show the same fields per call, with chosen level beside chosen model and sent level beside used model, visible at 1280 pixels without scrolling sideways.
- **FR-019** "Savings by level" and "Live decision feed" MUST use the corrected level and the model that answered.
- **FR-020** The Dashboard tab MUST show, before any scrolling at 1280 x 860: saved, spent and tokens for the chosen period, and at most two charts. Everything else is one click away.
- **FR-021** Long notes go behind an information icon with a tooltip of fixed height. No row has more than two text buttons. The "Measured" banner becomes one line.
- **FR-022** States on every panel: loading (same size as the content), empty (says what would fill it), partial, error with Retry, old data with its age, gateway stopped. None shows `$0.00` for missing
  data.
- **FR-023** Light and dark are both designed and checked. Colour is never the only sign of gain, loss, on or off.
- **FR-024** The desktop window MUST show this same dashboard and MUST NOT have a page of its own.

### Feature evidence

- **FR-025** Every registered feature MUST have a row that says in one sentence what it does and then, from records only: state, calls it acted on, calls it could have acted on, tokens saved or added,
  **first and last time it acted**, basis, verdict, and the main reason when it did not act.
- **FR-026** Tokens saved are shown net of tokens added. Below zero stays below zero.
- **FR-027** A feature that only watches, or is not connected, MUST say so and show no saving.
- **FR-028** The page MUST start with counts: connected, on, acted in the period, with an estimate, with a **measured** saving. "Measured" counts only 002's steps *tried* and *compared*. It is 0 today.
- **FR-029** A feature able to act but unable to write its record MUST show "cannot be judged: not recorded" and count as a fault.
- **FR-030** Tools for which features cannot act today (Codex, Grok and others on the chat route) MUST be named on the page.
- **FR-031** The opened view keeps its sections and adds by day, harness, model and level, with a link to those calls.
- **FR-032** Switches use the existing `PUT /api/v1/features/<id>`. The switch moves at once and goes back if refused. A feature locked by 007 says why.
- **FR-033** On opening, Features MUST list only features that are on or acted in the period. All others are in closed groups with counts, reached by search or by opening a group.

### Menu bar

- **FR-034** On macOS the saved amount MUST stand beside Cheaper's icon in digits of equal width. On Windows the tooltip carries it. On Linux it is shown where the desktop allows, else the tooltip.
- **FR-035** The figure MUST come from the gateway. The app only formats it. It never adds two amounts.
- **FR-036** Period: today by default; week and month by choice in the menu, kept over a restart, with `/ wk` and `/ mo`.
- **FR-037** Refresh every 60 seconds, every 5 minutes on battery, and at once when the gateway starts or stops. No request while the computer sleeps. One request at a time.
- **FR-038** The user can hide the amount; the icon stays.
- **FR-039** A left click opens the window (005 FR-014). There is no popover.

### Privacy

- **FR-040** No figure from the owner's use may be in a commit, picture or test (002 FR-074). Pictures use seeded data and show the words "test data" in the page.

## Acceptance criteria (success criteria)

- **SC-001** Twelve calls worked out by hand (cheaper, dearer, same, unknown choice, no price, user switch, helper call, sub-cent, level changed, cached, estimate, fallback) give the same figures in the gateway,
  the command line and the menu bar.
- **SC-002** For Claude, Codex and Grok request shapes and every level, 100% of new calls show the exact chosen and sent level. Today 0 of 40 Claude levels are right in the ledger.
- **SC-003** The same period gives one figure in all four places, tested on one seeded store.
- **SC-004** All 351 features (or the number that day) have a row that meets FR-025; a test fails if one is missing.
- **SC-005** Every state of US1 and FR-022 has a picture in light and dark, and somebody looked at each.
- **SC-006** Features opens under 3,000 pixels tall at 1280 wide with ten features on, and Reports under 4,000. No tab scrolls sideways at 1280, 768 or 375. LCP under 2.5 s, response to a click under 200 ms, layout
  shift under 0.1, on the seeded store.
- **SC-007** Text contrast is at least 4.5 to 1 in both themes; every control works by keyboard; axe reports no serious fault.
- **SC-008** Recording adds at most 1 ms at the 95th percentile over 2,000 calls.
- **SC-009** No Cheaper screen or command contains "all-frontier" or a figure made from the constants of FR-006.

## Which test proves what

| Requirements | Test, which must fail before the change |
|---|---|
| FR-001 to FR-006, SC-001 | `cli/test/chosen_model.test.js` and `GW/tests/test_chosen_model.py`, one shared table `cli/test/fixtures/chosen_model_cases.json` |
| FR-007, SC-009 | `cli/test/no_ceiling_claims.test.js`: searches every shipped screen and command, with a planted phrase that it must find |
| FR-010, SC-003 | `GW/tests/test_one_savings_figure.py` |
| FR-012 to FR-016, SC-002, SC-008 | `GW/tests/test_effort_capture.py`, `GW/tests/test_usage_match.py` |
| FR-017 to FR-023 | `cli/test/chosen_used_dashboard.test.js`, `tests/e2e/evidence-008.spec.js` |
| FR-024 | `cheaper-desktop/scripts/test-features.js` (the test exists) |
| FR-025 to FR-033, SC-004 | `GW/tests/test_feature_evidence_rows.py`, `cli/test/features_layout.test.js`, `tests/e2e/evidence-008.spec.js` |
| FR-034 to FR-039 | `cheaper-desktop/scripts/test-tray-savings.js` |
| FR-040 | a check in `tests/e2e/evidence-008.spec.js` that the words "test data" are on every pictured page |

`GW` = `cli/assets/gateway`.

## What it does for each pillar of the app mandate

- **Speed**: figures come from one cached gateway answer; long lists open closed; switches react at once.
- **Reliability**: every missing figure has its own state; a failed record never fails a request.
- **Convenience**: the figure is visible without opening anything; the period is remembered; rows lead to their calls.
- **Consistency**: one function, one set of words, one dashboard for browser and desktop.
- **Redundancy**: N/A, a local program with one store. When the gateway stops, the title turns to `$—` at once, and the menu rows keep the last amounts with their time.

## Definition of done

1. All requirements have a passing test that was seen to fail first. Tests run at the landed commit.
2. Pictures from the real desktop window and menu bar, light and dark, on seeded data, were looked at, by someone other than the author of the code. A browser picture does not replace them.
3. The documents named in the tasks are updated, and [audit.md](audit.md) has a dated "after" column.
4. Commits are read back on `origin/dev` in both repositories.
5. What was not verified is written down: at least Windows, Linux, a real provider and the owner's own data, unless done.

A desktop picture needs a signed app on a current Electron (005 T029, T030), and T030 needs the owner's Apple certificate. Until then point 2 stays open and is reported as open.

## Questions only the owner can decide

1. **Old estimates.** Amounts from chat files so far were compared with the priciest model of each chat. *Default*: they leave the headline and stay in Reports as "older method", so lifetime savings will drop.
   Alternative: work them out again from chat files that still exist.
2. **What the menu bar shows first.** *Default*: today. It will often be a small amount, or `$—`, until Claude is connected through Cheaper (002). "This month" would look fuller.
3. **Who chose a helper's model?** When Cheaper's own helper file names a small model, *default*: compare with the model of your main chat, marked as an estimate.

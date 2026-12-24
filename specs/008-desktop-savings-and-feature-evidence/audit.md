# Audit: what exists for the three asks (2026-12-24)

Code read and run at cheaper-app `origin/dev` `cb4bf79c`, cheaper-desktop `origin/dev` `6ce4aea`. Later commits up to `c1d29c0e` were only skimmed for
specs 005 to 007. "Observed" means a command was run and its output read. "Read" means the code says so.

## Answer

The owner believed all three were done and checked with screenshots. **None of the three is done and verified.**

| Ask | Verdict | Evidence |
|---|---|---|
| 1a. Menu bar icon | Present, unverified | `main.js` on `origin/dev` makes a tray item. The picture is a download arrow, not Cheaper's mark (spec 005). No real run was seen |
| 1b. Dollar saved in the menu bar | **Missing on `origin/dev`** | `setTitle` is not in that `main.js`. The feature exists only on the local, unpushed branch `wt/tray-savings` (3 commits, 2026-12-15) |
| 1c. Click opens the app | Present, unverified | A `click` listener calls `showWindow`, but the same item also has a context menu. The code note on `wt/tray-savings` says the menu swallows the left click on macOS. Not tested here |
| 2a. Analytics view | Partial | The gateway dashboard was run and looked at. Problems are listed below |
| 2b. Switches for features | Present, seen in a browser only | The Features tab changed switches on a test gateway. Never seen inside the desktop window |
| 2c. Requested against used: harness, model, reasoning level | **Partial, and wrong for Claude** | Models: shown. Harness and exact level: recorded, but no screen gets them per call. See "Reasoning level" |
| 3. Evidence per feature | Partial | The records, verdicts and screens exist and work on test data. No feature has a measured saving |

**Were screenshots used?** For the tray: no. Its document promises a "Validation" section that was never written, there is no picture on disk, and
its last recorded browser run (2026-12-16) failed 3 tests. For the Features tab: one person looked at pages fed with made-up answers. No picture was kept.
Committed pictures exist for Dashboard, Reports, Logs and Monitor, not for Features, and none of them shows a desktop window.

## How this was run

A gateway from `cb4bf79c` on this computer, with its own empty home folder, made-up history from `tests/e2e/seed.js`, a stand-in provider and 72 made-up
requests from four kinds of client. No owner data was read. Pictures were taken with a headless browser. They show **the gateway's dashboard, not the desktop
app**. That the desktop window loads the same page was read in `main.js`; it was not seen.

| Picture | What it is |
|---|---|
| [evidence/web-dashboard-dark.png](evidence/web-dashboard-dark.png) | Dashboard tab, in a browser |
| [evidence/web-logs-dark.png](evidence/web-logs-dark.png) | Logs tab. The Reasoning column is off the right edge at 1280 pixels |
| [evidence/web-features-light.png](evidence/web-features-light.png) | Features tab |
| [evidence/web-feature-drawer-dark.png](evidence/web-feature-drawer-dark.png) | One feature's evidence, opened |
| [evidence/popover-unmerged-light.png](evidence/popover-unmerged-light.png) | The popover of the **unmerged** `wt/tray-savings`, fed by the test gateway through a stand-in bridge |

**The desktop app could not be run.** Electron 31.7.7, the version cheaper-desktop pins, was started once from the local package cache. macOS killed it (exit
137) and removed it. The owner saw the malware message; this audit caused it. cheaper-desktop's own `scripts/fix-electron-signature.js` says Apple revokes the signature of
older Electron releases and that macOS then treats them as malware. This audit found no matching line in the system log; spec 005 records that the coordinator found one, a revoked signature.
A supported Electron and a signed app belong to spec 005 (FR-018, FR-040).

## Reasoning level (observed)

| Question | Result |
|---|---|
| Is the level Claude Code asks for shown? | **No.** Claude sends it as `output_config.effort`, and `_extract_effort` in `app.py` does not read that field. 40 of 40 such requests on the Claude route were stored as `none`. The dashboard's "Savings by requested effort" put every Claude call under `none` |
| Is the exact level kept? | For Claude requests yes, in `call_attr.effort_raw`. For `/v1/chat/completions` no: 26 of 26 rows were empty, and `xhigh` was stored as `high` |
| Is the level really used kept? | The column `call_attr.effort_applied` exists, so the board's "not persisted" is out of date. It was empty in 74 of 74 rows. Only the optional xAI route writes it (read) |
| Does a screen show harness and exact level per call? | No. `Metrics.logs(include_attr=True)` returns them, and nothing but tests calls it. By harness, the gateway's calls appear as "(unknown)" |

## Dollars (read, and observed where said)

- Gateway calls compare the model the client asked for with the one that answered. That is the owner's rule.
- **History read from chat files does not.** `counterfactual.js::sessionFrame` takes the *priciest* model of the session's main turns. If someone starts with Opus
  and then chooses Sonnet, later helper calls are still compared with Opus. In tools without a helper mark, every call on a cheaper model than that
  counts as Cheaper's saving, although the user may have switched. The end-of-chat line uses the same function.
- The dashboard offers **"vs all-frontier"**, a comparison with the most expensive model. `cheaper monitor` mentions it too. The owner ruled this out on 2026-12-24.
- "80k reasoning tokens you could save" and "1m 40s saved" are made from fixed constants (`_THINK_TOKENS`, `_LAT_TIER`, `_LAT_EFFORT` in `metrics.py`). Nothing was measured.
- Observed: a saving of $0.0017 is printed in green as `$0.00`.
- Observed: Today reads $0.78 on the Dashboard and $0.89 in Reports. The first counts only gateway calls; the second also had one seeded call that is only in the history store.
  Nothing on screen explains it.
- Good and to be kept: negative savings are shown in red, billed and estimated amounts are not added, unpriced calls withhold the dollar, tokens stay exact.

## Screens (observed)

- The Features tab is 59,545 pixels tall at 1280 wide, the Reports tab 20,170. Features lists all 351 rows open.
- The "Measured" banner takes the first 120 pixels of every tab, mostly empty.
- In "Live decision feed" the model column shows the model asked for, not the one that answered.
- `renderer/index.html` in cheaper-desktop, with its own analytics and switches, is not loaded by any window (read; a test there says the same).

## Features counted

By code, on `cb4bf79c`, with `features.FEATURES` and `attribution_classes.all_traits()`:

| | Count |
|---|---|
| Registered | **351** |
| Connected to the gateway | 332 (206 act, 126 only watch) |
| Not connected | 19 |
| Can write a saving to the ledger when they act | 189, plus 2 that also write a "would have saved" row |
| Write a ledger row that claims no saving | 6 |
| Only leave counters, no ledger row | 129 |
| Meant to write a row but may be unable to | 4: `loop_unroll`, `partial_eval`, `substring_hoist`, `pre_inject`. The capture document says the first three were repaired; the class table still calls them blocked |
| Switches of the router | 2 |
| On by default | 1 (`tool_diet`) |
| **With a measured saving** | **0.** No lab or real-traffic result ships with the product, and `attribution_features.py` always reports `lab: None` |

How many have recorded anything on the owner's computer was **not read**: that is private data. On the test traffic ten features were
switched to on or shadow, and two (`comment_strip`, `ws_norm`) booked an estimate. All ten read "collecting"; no feature reached a verdict on its value.

Features act only on the Claude route: `apply_more` is called in `messages()` and nowhere else. Codex and Grok calls get model routing but no feature.

## What CodeBurn shows

CodeBurn shows **money spent, not money saved**. Source: `docs/menubar.md` at
[getagentseal/codeburn `2dac5e8`](https://github.com/getagentseal/codeburn/blob/2dac5e8a1f37cf90dcdb1bdacf9441045bc7b03b/docs/menubar.md), read 2026-12-24.

- A flame icon with a figure beside it. The figure is the spend of the period chosen in Settings: today by default, or week, month, six months. Other periods add a suffix,
  such as `$42 / mo`.
- A click opens a popover with periods, trend, models and more. It does not open the full app.
- It refreshes every 30 seconds, less often on battery. A compact mode drops the cents.

We copy the place, the period choice, the suffix and calm refreshing. We differ in two ways the owner asked for: the figure is what was **saved**, and a click
opens the app. Earlier comparison: `docs/desktop/2026-12-15-codeburn-comparison.md`.

## Not verified

The desktop window, the icon and the click on a real Mac; Windows and Linux; any real provider; whether a provider ever confirms the reasoning level it
used; the owner's own ledger; a keyboard or screen-reader pass; phone width.

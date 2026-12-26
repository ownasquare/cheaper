# Cross-check: spec, plan and tasks

**Date**: 2026-12-26. **Checked**: [spec.md](spec.md), [plan.md](plan.md), [tasks.md](tasks.md) at cheaper-app `247da5bb`, cheaper-web `84a2c41`, cheaper-desktop `1a7211b`. Done by the author with a script and by reading. The independent review at maximum effort followed; it is the last section, and the numbers and tables here include its changes.

## Result

- 63 requirements, 17 success criteria, 39 tasks. Every requirement stands in the table "Which test proves what", in the task table and in the heading of at least one task: 0 missing, 0 unknown.
- Every task names files, a test and a done condition. T044 takes all three from 005 T029.
- 30 review IDs: 2 done (W1, W5), 1 landed (K1), 2 partial (W2, X1), 25 open. 28 further findings (N1 to N28); N13 is not a fault, N10 landed.
- Every open ID has a requirement or an owner step:

| IDs | Where | IDs | Where |
|---|---|---|---|
| D1 | FR-016 to 019 | W3, W4, W6 | FR-054 |
| D2 | FR-010 to 012 | W7, W8 | FR-055 |
| D3 | FR-020 | W9 | FR-056 |
| D4 | FR-021, FR-014 | W10, W11, W12, W15 | FR-057 |
| D5 | FR-022 | W13, W16 | FR-050, FR-052 |
| D6, D9 | FR-024 | W14 | FR-053 |
| D7 | FR-013, FR-014 | A1 | FR-058 |
| D8 | G1 (005 T043) | K1, K2 | FR-071, FR-072 |
| D10 | FR-023 | X1 | FR-005, FR-059 |
| W1 (six notes) | G5 | W2 | FR-054 |
| N1 | FR-030 to 043 | N7 | FR-056 |
| N2 | FR-011 | N8 | FR-054 |
| N3 | FR-015 | N9 | FR-051, G3 |
| N4 | FR-026 | N10 | FR-070 |
| N5 | FR-014 | N11 | FR-073, G4 |
| N6 | FR-050 | N12, N13 | FR-074; 005 T050 |
| N14 | FR-032 | N21 | FR-042 |
| N15, N16 | FR-082, FR-083 | N22 | FR-043 |
| N17, N23 | FR-084, FR-038 | N24 | FR-050, FR-051 |
| N18 | FR-085 | N25 | FR-090 |
| N19 | FR-034 | N26, N27 | FR-011, FR-010 |
| N20 | FR-086 | N28 | plan.md, "Rollout" |

## Found while checking, and corrected

| What | Correction |
|---|---|
| A request judged hard but passed on unchanged would have read "only strong models were considered" | Outcomes now stand above causes in FR-032 |
| "no risk/planning/repo-wide cue" would have matched the row for "repo-wide cue", and Qwen's provider comparison would have claimed "Same model" | Exact texts, row order, and the comparison only in the details |
| A hard request held at a small requested model would have read "only strong models" | Own row for the ceiling (row 11) |
| The list test and the table could contradict each other | T011 may add reviewed rows; the general sentence never counts |
| The footer's nine tracker links were to become one link, which left eight pages without one | Closed lists instead (FR-050) |
| A test text hidden in a panel would still satisfy `toHaveText` | T021 and T025 press first, then ask for visibility |
| `report.html` and the dashboard share one test file | Both pages are in lane A; T021 changes page and cases in one commit |
| Features' accordion by "change of heading" gives 53 parts | Grouped by name (FR-016) |
| `render-changelog.js` writes into the shared cheaper-web checkout by default | T034 always passes `--page` |

## Open points, on purpose

- **Turn in `dashboard.html`** (T001). Lane A waits for it; the other lanes do not.
- **Pixel baselines** are expected to be red between T021 and T060.
- **Mandate against rule**: the exceptions stand in the spec; each has a reason.
- **Two judgements for the reviewer**, answered below: hiding the Pricing link until its switch is on, and moving the consent notice below the fields.

## Not verified

No test was run and nothing was rendered. The cause of N4, the 1200 px limit of FR-013, W9 and W10 on a real screen, the current Electron and npm versions, the live website and the size of the page after the change are open. Line numbers belong to the commits named above and move with the next change.

## Max review 2026-12-26

The one independent pass at maximum effort (`spec-author-max`) over spec.md, plan.md and tasks.md. Read against cheaper-app `b03d83dc`, cheaper-web `84a2c41` and cheaper-desktop `1a7211b`, plus `99cd916` for what landed meanwhile. Done by reading and with scripts over a scratch copy. **No test, server or browser was run.** It is not repeated.

### What was checked

- **References**: 97 file-and-line references and every named file, function and test. All lines exist and all but one show what the spec says (R10). Wrong: 6 names and 7 statements, all listed below.
- **The sentence table (FR-032)** was run over reasons made by the real deciders (Claude, OpenRouter maps, Meta, Qwen, Gemini, Kimi), on the text as it is stored. The first table: 98 of 1,800 sentences named another size of model than the one that answered. The table now in the spec: 0 of 131,575, all 22 rows reached
  (four texts were typed from `app.py`, which cannot be imported without its server).
- **The five basis lines** were measured with Arial's own letter widths: at most 266 of about 303 px at 390 px. Not rendered.
- **`wt/tray-savings`** (T040): every added line was read, the 47 of the lock file by script (three test packages, all from the npm registry). Money appears only as made-up test values; there is no address, key or home folder. Its starting commit is already public, so exactly three commits would become public.
- Lanes, order, numbers and both requirement tables, by script.

### Findings and what was changed

| # | Severity | Finding | Fix |
|---|---|---|---|
| R1 | High | A stored reason is cut at 300 characters (`metrics.py:707`) and the outcome stands at its end. In at least 3,513 of 4,872 long reasons the cut removes it, so the sentence would have named the wrong model size | FR-030, FR-032: the outcome comes from the row's `tier`, never from the cause. Which part of a reason is emptied first is now one exact expression (plan C4) |
| R2 | High | "Raised by your settings", "one size down", "no dearer than asked" and "the model from your settings" stood in the details only, so the visible sentence contradicted the model used | FR-032: rows 9a to 9d, above the causes |
| R3 | High | Sentences that judge or are not true: "Hard or risky request" for a planning word, "a cheaper model was allowed" when the cheapest was asked for, "never goes above", "has retired" before the date, "the reasoning level was adjusted" where the gateway adjusts nothing | FR-032, FR-033: reports of what was looked for, in the past tense |
| R4 | High | "No price" was said of calls whose price is known and only the comparison is missing | FR-034: "No comparison" for three codes |
| R5 | High | Basis lines claimed too much: "'About' marks every estimate" is not so for the Estimated columns and Logs, and "Based on provider-reported usage" lost the limit to routed calls | FR-010 |
| R6 | High | FR-011 would have printed "Not measured. 3 of 4 calls carried usage" when the measured calls had no price | FR-011: one clause per basis |
| R7 | High | FR-006 and T026 could not fail: every block of the dashboard is a `panel`, and table cells were exempt | FR-006, FR-089, T066: exact words, a planted text, a count of what was read |
| R8 | High | Unreadable text that no requirement named: the Logs footer and headings, eight more kinds of period note, the price line, chart captions, `cheaper savings`, `cheaper reports`, autostart messages, a raw exception in a desktop dialog | N14 to N28; FR-082 to FR-090; T062 to T067 |
| R9 | High | Two instructions to the builders were wrong. `<branch>:dev` is refused here; and a running gateway serves its installed copy, so a restart alone shows nothing | tasks.md rule 1; plan.md, "Rollout" |
| R10 | Medium | `cheaper attribution` does not exist. The command is `cheaper features`; `attribution_render.js:147` prints five ranking codes, not stand-down codes | FR-036, FR-042, T013 |
| R11 | Medium | D9 changed a page people hardly meet. The one they do meet is inside `app.py:1203` | FR-024, G6 |
| R12 | Medium | With Pricing switched off, no page would have linked to it. Three do today | FR-050, FR-051: the footer keeps the link |
| R13 | Medium | Closed sections "print open" and "put no rows in the page" at once | FR-087 |
| R14 | Medium | Sort, Show, a link beyond row 25 and a feature that is on *and* in a group were not defined | FR-016 to FR-018 |
| R15 | Medium | Compact view: "not asked for". The mandate names it, and TV | the exception says so; G12 |
| R16 | Medium | Files and tests missing from tasks, so a change would have left a red test to somebody else: `regression.spec.js`, `pricing.spec.js:377`, `privacy-page.test.mjs`, `peek.test.js`, `gateway.test.js`, `test_dashboard_contrast.py`, `pages.mjs` (the sign-up page) | tasks.md |
| R17 | Medium | Two writers on one file: the board, this folder, `plain_reasons.js` after its copy is in the page, two files that lanes A and B both write; and 008 T015 shares four files | rules 10 and 11; the lane table; T001 |
| R18 | Medium | Forced colours, 200% zoom, 320 px, right-to-left text and long names were edge cases without a requirement | FR-088, T066 |
| R19 | Medium | The list of reasons came from Python only; `classify.js` writes reasons too. And a size or group value is shown as it is stored ("passthrough", "(unclassified)") | FR-037, FR-036; T010 to T012, T022, T023 |
| R20 | Medium | The first paint tells everybody "Update and restart Cheaper", before any answer has arrived | FR-010, last row |
| R21 | Medium | T044's landed code makes the release gate pass although nothing was built, and the planned dry run does not test what 005 T029 asks for | FR-073, T044, G10 |
| R22 | Low | `web/js/theme.js` is `web/theme.js`; `style.mjs` is `style-base.mjs`; `changelog_render.test.js` is `render_changelog.test.js`; there is no `docs/cli/` page on these commands and no `provenance-0.5.0.md`; eight info icons, not seven | corrected |
| R23 | Low | The commit hook does not block `tagline.js`; it only runs its test, and a sparse worktree does not even hold the hook | rule 6 |

### What landed in lane D during the review

Seen in the log, **not tested by this review**; the lane's board row reports its tests green: T041 (`39b5f66`, `5f02135`), T042 (`22be276`) and the code of T044 (`39e6096`, `14eb371`, `99cd916`). The boxes stay open until T090 checks them.

- **T040 is blocked**: this Mac's command guard refused the push twice. The coordinator or the owner pushes; nobody works around the guard.
- **No re-check needed**: FR-070 and C7 now quote the landed sentences; FR-071 is unchanged.
- **Still open in T044**: nothing has been built. The lane's next step, a dry run, would prove the installers but not what 005 T029 asks for: an app that starts, answers `/healthz` and draws its window on three systems. And the gate that stopped a release while 31 was pinned passes now, so only the rule in FR-073 stops an unproven one.
- **A consequence for users**: Electron 45 needs macOS 13 or newer. The download page still has a tip for Monterey; it changes with the installer, not before (G10).
- **New for lane D**: T067 (one dialog).

### The questions put to this review

1. **The owner's three sentences**: met by this plan for the screens he showed. The missed places are now named, planned or listed with an owner (G6, G11). Feature names and summaries stay technical until 008 T021.
2. **Honest figures**: one visible line on every tab, the whole explanation unchanged behind it, tests that ask for *visible*. No task adds a claim, price or figure.
3. **Pricing link**: safe with the footer link, which then stands on 23 pages instead of 3 (G13). **Consent notice below the fields**: right, as long as it stands before the button, is never folded away, and the button is described by it for screen readers (FR-058).
4. **Hard to undo**: T040 publishes three commits; checked above, and a full reading is now its condition. T041 is proven (no `loadFile` anywhere) and comes back with a revert. T044's "looked up that day" is checkable: the schedule is saved with its date; it can be undone by a revert as long as nothing is released.

### Not verified by this review

Everything a browser would show: line counts, cut cells, contrast, print. Whether the sentences read well to a person who does not know Cheaper; T011's and T061's readers decide that. The landed desktop code beyond its log, its error sentences, its Electron note and the change to `package.json` and the workflow.

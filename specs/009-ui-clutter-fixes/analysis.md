# Cross-check: spec, plan and tasks

**Date**: 2026-12-26. **Checked**: [spec.md](spec.md), [plan.md](plan.md), [tasks.md](tasks.md) at cheaper-app `247da5bb`, cheaper-web `84a2c41`, cheaper-desktop `1a7211b`. Done by the author with a script and by reading; this is not the independent review at maximum effort, which has not been run.

## Result

- 54 requirements, 13 success criteria, 33 tasks. Every requirement stands in the table "Which test proves what", in the task table and in the heading of at least one task: 0 missing, 0 unknown.
- Every task names files, a test and a done condition. T044 takes all three from 005 T029.
- 30 review IDs: 2 done (W1, W5), 2 partial (W2, X1), 26 open. 13 further findings (N1 to N13); N13 is not a fault.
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
- **Two judgements the reviewer should look at first**: hiding the Pricing link until its switch is on, and moving the consent notice below the fields.

## Not verified

No test was run and nothing was rendered. The cause of N4, the 1200 px limit of FR-013, W9 and W10 on a real screen, the current Electron and npm versions, the live website and the size of the page after the change are open. Line numbers belong to the commits named above and move with the next change.

# The shared info icon, the token values and the one-line basis (spec 009, T020 and T021)

Written 2026-12-26 by lane A (first part). Spec: `specs/009-ui-clutter-fixes/` (FR-001 to FR-003, FR-005, FR-010 to FR-012, FR-026; contracts C1, C3, C5). Later steps of lane A (T022 onward) build on this and are not part of it.

## What changed, and why

The owner's words (voice, 2026-12-26): "there's a lot of slop AI text that never supposed to be generated" and "make sure that we're following our application development guidelines". The guideline is the App Development Mandate's "AI SLOP Avoidance Rule": long text goes behind an info icon next to the label, in a panel of fixed height that scrolls. The screenshot that prompted it is the "Partly measured" paragraph of about 700 characters that topped every dashboard tab and filled the first phone screen.

### T020. Shared parts (`cli/assets/gateway/app/dashboard.html`)

| Part | Before | Now |
|---|---|---|
| Info icon box | 20 by 20 px | 24 by 24 px (`target_px` of `docs/design/ui-tokens.json`) |
| Info icon edge | `--line`, 1.27:1 on the light card, 1.15:1 on the dark card: could not be found by its edge | `--muted`, 6.2:1 and 6.6:1 (a pair of the token file) |
| Info panel | `max-height:8.5em`, cut a sentence off | `max-height:14rem`, scrolls |
| Panel for the keyboard | not a stop, no name | `tabindex="0"`, `role="group"`, `aria-label` equal to the icon's name, a visible focus ring |
| Esc | nothing | one document listener finds the open panel that holds the focus, or whose icon has it, presses its icon and focuses it |
| New icons | each had its own handler | `button[data-pop="<panel id>"]` has one shared click handler. The eight older icons keep their own handlers and their own remembered state: `#featuresInfoBtn`, `#spInfoBtn`, `#lsInfoBtn`, `data-info`, `data-ev-info`, `data-ev-sinfo`, `data-ev-iinfo`, `data-ev-cinfo` |
| Refresh | the Features list was rebuilt on every refresh, closing every open row panel | the list is written only when its markup changed (or when a switch was left disabled by a refused change), and the open row panels are remembered (`featInfoOpen`) |
| Colour tokens | `--on-green` dark `#052e1b`; no `--green-hover`; no `--hover` | `--on-green` dark `#04130b`; `--green-hover` and `--hover` in all four theme layers, used for the hover of switch buttons and of the icon. `cli/test/ui_tokens.test.js` has an empty list of differences |
| Spent bar | class `sp`, which is also the savings-profile box (`padding:8px 12px 12px; margin:10px 0 12px`), so the bar sat 12 px above its base line | class `spd`; both bars end on the same line (`tests/e2e/ui-pattern.spec.js` compares their bottoms) |

The cause of the bar fault was inferred from the stylesheet (the same class name for two things); the browser test reads the real bottoms of both bars, so it shows the fault on the parent commit and its absence after the rename.

### T021. The basis line (`dashboard.html`, `report.html`)

The banner is **one line** and is always visible on every tab. The explanation that used to be the banner is behind the icon beside it (`#basisInfo`, closed at first and left as the reader has it while data arrives). The six texts, word for word (FR-010):

| Basis | Visible line |
|---|---|
| `measured` | Measured. Covers calls routed by Cheaper. |
| `mixed` | Partly measured. Some figures are estimates. |
| `unmeasured` | Not measured. Routed figures are estimates. |
| an answer that states no basis | Basis unknown. Update and restart Cheaper. |
| `none` | No dollar figure is claimed. No priced calls. |
| no answer yet (first paint) | Basis unknown. Waiting for the gateway. |

The line says nothing about the word "about", because that word stands before some estimates only (not in the Estimated columns and not in Logs); the explanation says "Where the page shows such a figure it marks it about". The static page already holds the first-paint line, and `render({}, true)` keeps it until the first answer arrives, so the page never tells anyone to update and restart before the gateway has said anything (N27). `reserveBasisLine`, `WORST_ACK`, `WORST_BASIS` and the resize listener are gone: nothing is measured or reserved, and the line has its final height from the first paint (FR-012).

The explanation behind the icon keeps the meaning it had: why the figures are or are not measured, the note on `$0.00` rows (same sentences), and, **last**, the gateway's own acknowledgement word for word under "In the gateway's own words". Only the counts changed (N2, N26; FR-011), one clause per basis and only when every number the clause needs is present and, for priced calls, above zero:

- measured: "All N priced calls carried usage the provider reported." (`priced_calls`; "The 1 priced call ..." for one)
- mixed: "Of all M recorded calls, N carried usage the provider reported." (`measured_calls` of `examined_calls`; left out when N is larger than M)
- unmeasured: "None of the N priced calls carried usage the provider reported." (`priced_calls`, never `measured_calls`)

`report.html` (`measurementNarrative`) prints the same clauses. No new claim, price or figure was written: every sentence is an existing sentence, shortened, or the three clauses above.

## Procedures and policies this follows

App Development Mandate (AI SLOP Avoidance Rule, Speed, Reliability, Convenience, Consistency): Speed N/A, nothing measured on the request path; Reliability: a refresh that changes nothing touches nothing, and Esc/Tab/Enter/Space all work; Convenience: the first screen holds figures, not a paragraph; Consistency: one icon contract and the token file's values. Spec 009 rules 1 to 11 of `tasks.md`: landed first, then tested.

## What else it affects

- `cli/test/html.test.js` (the basis tests lift `renderBasisLine` and `basisCountClause` by name; the "over 40 characters" check became "exactly the text of its row"; the printed-report case "8 of 8 priced calls" became "All 8 priced calls carried usage the provider reported."; a new case for the Features list).
- `cli/test/layer_savings_panel.test.js` pins the panel markup of `#lsInfo`; it now includes the keyboard attributes.
- `tests/e2e/liveness.spec.js`, `visual.spec.js`, `perf.spec.js` read `#basisText` and press the icon before asking for the explanation. `visual.spec.js` pixel baselines will differ until T060 (first-screen layout, icon size, banner height).
- `cli/assets/gateway/app/brand_registry.json` and `cli/src/brand/registry.json` still name `#052e1b` as `onAccent`. They are locked by digest in three repositories and were not touched.
- Not touched: `router.py`, `app.py`, `cli/src/peek/tagline.js`, billing, `plain_reasons.js` (lane B writes it).

## Tests

`cli/test/ui_tokens.test.js`, `cli/test/ui_pattern.test.js` (new, source scan of every icon and panel, with planted faults), `cli/test/report_basis_counts.test.js` (new, both pages), `cli/test/html.test.js`, `cli/test/layer_savings_panel.test.js`, `cli/assets/gateway/tests/test_dashboard_contrast.py`; `tests/e2e/ui-pattern.spec.js` (new), `liveness.spec.js`, `visual.spec.js`, `perf.spec.js`.

## Validation (at 843d9b80, landed on origin/dev before any test ran)

- Unit, through heavy-run `--remote-only` on FMP, exit 0: 13 files (`ui_tokens`, `ui_pattern`, `report_basis_counts`, `html`, `layer_savings_panel`, `profile_dashboard`, `dashboard_brand`, `brand_drift`, `account-dashboard-gate`, `layer_display_bases`, `attribution_dashboard_chip`, `_gating`, `_surfaces`): 332 tests, 332 passed, 0 failed, 0 skipped. Red on the parent commit: **not shown** (the new tests were written after the source; the planted-fault cases inside `ui_pattern.test.js` and `ui_tokens.test.js` do fail when the fault is planted).
- `cli/assets/gateway/tests/test_dashboard_contrast.py`: 11 passed (FMP, exit 0).
- Browser (`tests/e2e/ui-pattern.spec.js`, `liveness.spec.js`, `perf.spec.js`): **not run**. The local slot of heavy-run stayed taken for about 60 minutes (this Mac at load 27 with five runs ahead), and Playwright is not on FMP. The specs are syntax-checked only. Run them on a free slot with the sandbox ports changed, for example `CHEAPER_E2E_PORT=8841 MOCK_ANTHROPIC_PORT=8842`. Unverified until then: the 24 px box in a browser, Tab into the panel, Esc and focus return, the zero-mutation refresh, the first-paint line, the one-line height at 390 px in both fonts, the equal bar bottoms.
- `visual.spec.js` pixel baselines: expected red until T060 (first screen, icon size and banner height changed); not renewed here.

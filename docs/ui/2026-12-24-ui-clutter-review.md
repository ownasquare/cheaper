# UI clutter review: website, desktop, gateway dashboard (2026-12-24)

Review only. No source was changed.

**Why:** the owner wants the UI clean and simple, with no walls of text. The rule used is the "AI SLOP Avoidance Rule" of the
App Development Mandate: long text goes behind an info icon beside the label; more than two buttons in a section or row become
icons with tooltips; long forms and crowded views become steps or accordions with only the first open; one set of design tokens,
in light and dark, at every breakpoint, with accessibility labels.

## What was looked at

| UI | Commit (`origin/dev`) | How it ran |
| --- | --- | --- |
| Gateway dashboard (`cli/assets/gateway/app/dashboard.html`) | cheaper-app `a82892ed` | the real gateway on the seeded e2e sandbox (`tests/e2e/seed.js`), local port, fake data |
| Website and account pages | cheaper-web `ae09fc9` | static server over `web/`; the real account Worker handler on in-memory SQL with a fake user |
| Desktop | cheaper-desktop `6ce4aea` | HTML opened in headless Chromium with a stubbed bridge. **Electron was not launched.** |

Captured in light and dark at 1440x900 and 390x844 (full page, capped at 9000 px). Screenshots are not in git. They are in

`/Volumes/Harness-Cache/workspaces/ownasquare.com/cheaper-app/ui-review-2026-12-24/screenshots/`

named `<view>-<desktop|mobile>-<light|dark>.png`; the four variants of each view are side by side in `../sheets/`. Below,
`<view>` means the four files of that view. All 52 views were inspected on the contact sheets, at reduced scale and only the
top 1050 px of each column. Figures such as screens and word counts come from an automated DOM audit
(`screenshots/audit.json`, `audit-partial.json`).

## Findings

Priority: P0 fix before the next release, P1 next, P2 soon, P3 when touching the file.

### Gateway dashboard (this is also the desktop app's main window)

| ID | P | Screenshot (`<view>`) | What is wrong (rule) | Fix |
| --- | --- | --- | --- | --- |
| D1 | P0 | `dash-features` | Features tab is one flat list of 332 wired features: about 66 desktop screens and 131 mobile screens, 13,000 words, with "Off. Turn on shadow to learn.", four "none" chips and "calls seen 0" repeated on every row (long views become accordions) | Group accordions with only the first open, as `web/admin.html` already does; a row is name, info icon, Off/Shadow/On; hint, chips and counts move into the evidence drawer; add search |
| D2 | P0 | `dash-dashboard`, `dash-logs`, `dash-monitor`, `dash-reports` | In the mixed measured/estimated state the seed creates, a 720-character "Partly measured" banner sits above the content on every tab; on mobile it fills most of the first screen (long text behind an info icon). Other basis states have their own text, not captured | Keep one always-visible line ("Partly measured. Figures marked *about* are estimates.") with the explanation behind an info icon. The code wants the line always rendered; keep that |
| D3 | P1 | `dash-reports`, `dash-evidence-features` | Reports is 18 desktop / 25 mobile screens: "Feature impact" lists every feature, almost all empty (6,400 words) | Show only features with data; the rest behind "Show all". Collapse every block after the first |
| D4 | P1 | `dash-reports`, `dash-monitor` | Explanations printed inline (the coverage lines appear when a window is partly covered, as in the seed): a repeated "Only part of this period is covered" line under rows, a 437-character coverage note, the Monitor "Active sessions" paragraph, heading side notes, footnotes on "What the figures above cover" and "Where routing moved a model" (long text behind info icon) | One marker plus info icon per table or heading |
| D5 | P1 | `dash-dashboard` | The same saved figure appears four times (stat card, breakdown Money, "Where the savings came from", effort chart); "Requests intercepted" and "Total routed" show the same count in two card rows (simplicity) | One KPI row, one breakdown; drop the duplicate counts |
| D6 | P2 | `dash-dashboard` (mobile) | Tabs wrap to two rows, then status, Theme, GitHub and Love pills take two more; KPI cards stack one per row (more than two buttons become icons) | Icons with tooltips for theme, GitHub, Love; tabs scroll in one row; two-column KPI cards |
| D7 | P2 | `dash-logs`, `dash-monitor`, `dash-reports` (mobile) | Table columns are cut off at 390 px; the Source cell wraps icon and name onto three lines (breakpoints) | Card rows on narrow screens, or show fewer columns with a row detail |
| D8 | P2 | `dash-account-free` | The same $19 estimate sentence appears as a top banner and again under the fee card; a free user sees "Plan fee $0.00" and "Net —" (simplicity) | Say it once; hide fee and net on Free |
| D9 | P2 | `dash-authwall` | Three paragraphs of security explanation around one command (long text behind info icon) | Title, the command, info icon |
| D10 | P3 | `dash-dashboard` | "Tier migration readiness" is a panel whose only content is that it is a paid feature (clutter) | Hide it until it has data |

Also captured, with no separate finding: `dash-account-paid`, `dash-features-info`, `dash-evidence-dashboard`,
`dash-evidence-drawer` (accordion with only the first section open, which is the pattern to copy) and `web-docs`.

### Website (`cheaper-web/web`)

| ID | P | Screenshot (`<view>`) | What is wrong (rule) | Fix |
| --- | --- | --- | --- | --- |
| W1 | P0 | `web-privacy` | The page at `origin/dev` `ae09fc9` (the deployed site was not checked) shows `<supplied by the owner>` for backup retention, legal entity and contact (`privacy.html` lines 60 and 63). Not clutter; it is unfinished public legal copy | The owner supplies the three values, or the lines are removed before publishing |
| W2 | P0 | `web-kimi-savings`, `web-mistral-savings`, `web-grok-savings`, `web-deepseek-savings`, `web-qwen-savings` | Internal language on public pages: "merged to cheaper-app's dev branch", "the Cheaper router spec", "On the owner's VulcanBench run" (`js/trackers.js`) | Plain public wording; one "Sources" info icon |
| W3 | P1 | `web-ai-tokens-savings-tracker`, `web-claude-code-savings-tracker`, `web-codex-savings`, `web-gemini-savings`, `web-qwen-savings` | 4.5 to 6.6 desktop screens (7 to 10 mobile): a 468-character intro, vendor disclaimers, calculator, chart, sample output all open; Qwen has two blocks with the same title "Coding Plan Pro vs per-token API" (accordions, long text) | Calculator first; intro one line plus info icon; vendor facts, chart and sample collapsed; merge the two Qwen blocks |
| W4 | P1 | `web-codex-savings` and the other calculator trackers | The chart's Settings panel is faded almost to invisible on the default view (contrast, clutter) | Hide it until "By model" or "By supported tool" is chosen |
| W5 | P1 | `web-compare-ccusage`, `web-love`, `web-post-download`, `web-thanks`, `web-index`, `web-codex-savings` | Contrast below 4.5:1: white on mint in dark ("Star it on GitHub", selected platform chip) 1.9; "STEP 2" 2.2; "Yes" cells in light 3.5; light green eyebrows and buttons 3.8. Seen again in a full-scale crop of the dark button and chip. `ddf4333` (an earlier contrast fix) is in the reviewed branch, so these are places it did not reach (design tokens) | Per-theme "text on accent" and accent-text tokens, fixed once in `style.css` |
| W6 | P1 | `web-codex-savings` (all calculator trackers) | Six inputs (spend box and sliders) have no accessible name (accessibility labels) | `<label for>` or `aria-label` |
| W7 | P1 | `web-changelog` | 8.5 desktop / 17 mobile screens of dense paragraphs, all open (accordions) | One section per version, latest open; one line per entry with details |
| W8 | P2 | `web-method` | 6 to 13 screens of prose with no way to jump (long view) | Accordions per heading, first open |
| W9 | P2 | `web-compare-ccusage`, `web-compare-graphify`, `web-compare-rtk` (mobile) | Columns are so narrow that words break: "Che/aper", "vari/es" (breakpoints) | Narrower first column or check/cross icons with labels |
| W10 | P2 | `web-supported-tools` (mobile) | The Copy button covers the long `export ...` command (breakpoints) | Copy button above the block, or wrap the code |
| W11 | P2 | `web-post-download` | Nine platform chips, then long prose on why the OS warns (more than two buttons; long text) | OS icons with tooltips plus an architecture select; reason behind info icon |
| W12 | P2 | `web-love` | "Star" and "Sponsor" buttons appear twice each (simplicity) | Remove the hero pair |
| W13 | P2 | `web-index`, `web-changelog` (mobile) | Header links are cut off at the right edge with no cue (breakpoints) | Menu icon on mobile |
| W14 | P3 | `web-index` | The theme button renders as a boxed default button, unlike other pages (consistency) | Use the shared theme button style |
| W15 | P3 | `web-admin-connected`, `web-admin`, `web-pricing`, `acct-signup` (see A1) | Feature descriptions, the token note and the empty "Your number" card print long text | Info icons; hide "Your number" when empty |
| W16 | P3 | `web-admin` (desktop footer) | About 20 footer links, many duplicating the Trackers menu (clutter) | Group trackers into one link |

### Account pages

| ID | P | Screenshot (`<view>`) | What is wrong (rule) | Fix |
| --- | --- | --- | --- | --- |
| A1 | P1 | `acct-signup` | An 8-line privacy paragraph sits above the form; on mobile it pushes the fields down | "Cheaper works without an account." plus info icon and Privacy link |

`acct-authorize` is a good model (one line plus info icon). `acct-login`, `acct-home`, `acct-forgot`, `acct-reset`,
`acct-verify` and `acct-account`: no finding.

### Desktop-only screens

| ID | P | Screenshot (`<view>`) | What is wrong | Fix |
| --- | --- | --- | --- | --- |
| K1 | P2 | `desk-renderer`, `desk-renderer-peek` | `renderer/index.html` is **not loaded by the app** (no `loadFile`/`index.html` in `main.js`; the repo's own brand and features docs say so), yet ships in the package with the old amber accent, no light theme, one long page and an unlabelled select | Delete it and its scripts and tests, or decide to load it and then fix those points. Do not restyle it while it is unreachable |
| K2 | P3 | `desk-welcome-info` | The info popup covers the title, text and buttons and cuts a line mid-way | Open it below the buttons or widen it |

`desk-splash`, `desk-welcome`, `desk-waiting`, `desk-signin-error`, `desk-gateway-error`: clean in both themes. `desk-welcome`
and `desk-waiting` have three text buttons; keeping the words is the better choice for a first-run decision, so this is a
deliberate exception to the two-button rule.

### Across all three

| ID | P | Evidence | What is wrong | Fix |
| --- | --- | --- | --- | --- |
| X1 | P2 | `dash-dashboard`, `web-admin-connected`, `acct-login` | Primary buttons and accents differ (green on dashboard and admin, black or cream on the site and account pages) | One documented token set with states, used by all three |

## Not a finding, but seen

The mandate asks for normal and compact views. A text search of the three UIs found no density mode; there is no screenshot
for something absent, so it is listed here. Decide whether it is wanted before adding tokens for it.

The tracker calculators compare against "all on the top model" (`web-claude-code-savings-tracker`: "vs. all-frontier"), while
the text above says routing is capped at the model you asked for. The dashboard defaults to "vs your model". If savings claims
should compare with the model the user actually chose, the calculators need that baseline.

## Not run or not verified

- Electron shell, tray menu, native menus, window sizing, updater states, printed PDF, and the gateway `/report` page.
- The frozen local branch `fix/desktop-paid-tier`; only `origin/dev` was reviewed.
- Tablet, TV and other widths; hover tooltips; keyboard and screen-reader use; reduced motion; theme flipping in place.
- Email templates, the 404 page, account pages reached by email links (reset and verify with a token), error states of
  account forms, Turnstile.
- Dashboard empty first-run, all-measured, all-estimated-only and nothing-priced states.
- Dashboard states with real traffic volume. Features evidence, Account and the desktop bridge used stubbed data.
- External requests were blocked, so anything loaded from another host was not seen.
- Content below the top 1050 px of each contact-sheet column was measured by the audit but not all of it was looked at.
- Contrast figures are computed from styles (solid backgrounds only) and were not checked with a second tool.

# Feature Specification: Plain words and calm screens in the dashboard, command line, website and desktop app

**Feature directory**: `specs/009-ui-clutter-fixes` | **Created**: 2026-12-26

**Status**: Reviewed once at maximum effort on 2026-12-26 and corrected (analysis.md, "Max review 2026-12-26"). Lanes A, B and C are not built. In lane D, T041, T042 and the code of T044 landed during the review. No test was run for this document.

**Read at** (`origin/dev`, 2026-12-26): cheaper-app `247da5bb`, cheaper-web `84a2c41`, cheaper-desktop `1a7211b`; the review: cheaper-app `b03d83dc` (same code), cheaper-desktop also `99cd916`. Line numbers belong to these commits.

**Input**, the owner by voice, 2026-12-26:

> - "Fix everything that still needs fixing."
> - "And make sure that we're following our application development guidelines."
> - "Because also on the cheaper app, I saw on the screenshot that was shown, there's a lot of slop AI text that never supposed to be generated, or any log files that show like slop that no
>   one's going to be able to understand. That's not supposed to be there."

The guidelines are the owner's App Development Mandate, above all its "AI SLOP Avoidance Rule". The screenshot is the Logs tab with the "Partly measured" banner. Build steps: [plan.md](plan.md), [tasks.md](tasks.md). Cross-check: [analysis.md](analysis.md).

## The brief

- **Who**: the owner asked and decides the owner steps below. Affected: everyone who opens the dashboard (browser or desktop window), runs `cheaper logs`, `monitor`, `features`, `savings` or `reports`, or visits the website.
  Builders: `spec-implementer`, one per lane; `test-runner` only runs. Reviewer: a fresh `spec-author-max` pass, once; done on 2026-12-26.
- **What**: (1) every routing reason and log line a person can see becomes one plain sentence; (2) long text moves behind one shared info icon; (3) long lists become accordions; (4) tables fit; (5) the open findings of the interface
  review and of the 2026-12-26 screenshots are fixed or handed to a named owner.
- **When**: now, before spec 005 freezes a candidate (005 FR-037 needs the review's findings closed). In the product: on every page load, in every state, in light and dark.
- **Where**: cheaper-app (`cli/assets/gateway/app/dashboard.html`, `report.html`, `cli/src/`, `scripts/render-changelog.js`), cheaper-web (`web/`, `workers/account/src/`), cheaper-desktop (`main.js`, `src/`, `renderer/`, `package.json`).
- **How**: display layer only. One contract for the info icon, the accordion and the colours, built on the parts the dashboard already has. Nothing the gateway records, decides, prices or exports changes.
- **Why**: the banner fills the first phone screen before any number; the "Why" column is cut off mid-word and, for real calls, contains search patterns such as `unambiguous risk term /\b.../`; Features is 59,545 px tall.

### Scope

**In**: the requirements below, their tests, the documents that describe the changed screens, pictures in light and dark.

**Out**: new figures or claims; the savings calculation; any change to what the gateway stores or sends; a compact view and a TV layout (the mandate names both; see the exceptions and G12).

**Must not be touched**: `router.py` and the decide path, `app.py`, `cli/src/peek/tagline.js` and its test, `cli/src/peek/classify.js`, `metrics.py`, `store.py`, `reporting.py`, `auth.py`, `features.py`, `feature_verdict.py`; the branches `fix/desktop-paid-tier`, `wt/gateway-optimizer`,
`wt/gw-safeguards`; the shared checkouts of cheaper-web and cheaper-desktop; billing fields and prices; the user's own data; legal wording.

### Who already owns part of this

No task of 005 or 008 on these files has started, by their task lists and the board on 2026-12-26. One writer per file stays the rule (task T001).

| Here | Owned by | What 009 does |
|---|---|---|
| Banner as one line; Features grouped, "On or active" open | 008 FR-021, FR-033, SC-006 | **Delivers them early**, display only. 008 T031 to T033 then build on the result and do not redo it |
| New columns, chosen and used level, plan rule (free plan sees no single switch) | 008 FR-017, FR-018, FR-098 | Nothing. The switches stay as they are until 008 T035 |
| Removal of "vs all-frontier" and "vs your history" | 008 FR-007 | Nothing. Those buttons stay until 008 T031 |
| Current Electron | 005 FR-040, T029 | **Runs T029 as written there**, with its file list and done-test (FR-073). The gate and the new version landed on 2026-12-26 (`39e6096`, `99cd916`) |
| `monitor.js`, `reports.js`, `report.js`, `report.html` | 008 T015, T017 (which figures) | Words only, booked in T001 with the dashboard |
| One plain sentence for each feature | 008 FR-025, T021 | Nothing. Names and summaries stay as they are (G11) |
| Rescue of `wt/tray-savings` | 005 FR-004, T004; 008 plan C6 ("copy, do not merge", no popover) | **Runs T004 as written there** (FR-074) |
| Header links "once live, and not before" | 005 FR-028, T061 | Builds the shared header and the switch file `web/js/site-config.js` that T061 names; the account link stays off (FR-051) |
| 0.5.0 changelog entry; tool and model claims | 005 T050, T060 | Nothing |
| Interface gate | 005 T063 | Supplies its evidence: the status table in the review document (T090) |

## Words

- **Reason**: the text the gateway stores with a call to say why it chose a model. Written for developers.
- **Plain reason**: the sentence a person sees instead.
- **Info icon**: the round "i" button that opens a small scrolling panel.
- **Basis**: whether a dollar figure rests on usage the provider reported.

## Current state

**Seen** = in a picture of 2026-12-26 or in the named line of code at the commits above. Anything else is marked.

### The review's findings, checked again

Source: `docs/ui/2026-12-24-ui-clutter-review.md`. Since then `dashboard.html` had three commits (`0bd3b481`, `915f9fa7`, `951c17f6`), none about these findings.

| ID | Status | Evidence at the heads above |
|---|---|---|
| D1 Features list | OPEN | `dashboard.html:4762` prints every row. 351 registered, 332 wired. The heading changes 53 times for 13 group names, because the list is not sorted by group. Seen: 59,545 px desktop, 333,042 px mobile |
| D2 banner | OPEN | `dashboard.html:1648`; `reserveBasisLine` (`:1766`) also reserves the tallest case |
| D3 Feature impact | OPEN | `attrImpactHtml` (`:5906`) lists every wired feature except "Not measurable" |
| D4 inline explanations | OPEN | `:883` to `:1003`, `:1133`, `:3014` to `:3065` |
| D5 same figure four times | OPEN | `:1833`, `:872`, `:3948`, `:3967`; "Requests intercepted" (`:1861`) and "Total routed" (`:1801`) are one number |
| D6 mobile header | OPEN | `:810` to `:832`; seen: four rows before the banner |
| D7 mobile tables | OPEN, wider than reported | also cut off at 1440 and 940 px; the source cell wraps to three lines |
| D8 free plan fee card | OPEN, cannot be reached | `:6264`; shows only when the desktop says an upgrade can be bought, which nothing does. Goes to 005 T043 |
| D9 access page | OPEN, in two places | `:839` to `:847` is shown only when access is lost later. The page a visitor meets first is inside `app.py:1203` (G6). Since 2026-12-15 a call from the same computer needs no token, so both are rare |
| D10 tier readiness | OPEN | `dashboard.html:3928` prints "included with paid plans" to everybody |
| W1 blanks on the privacy page | DONE | `cfab100`, `062f6b6`; 0 placeholders left. Six "a lawyer has not reviewed" notes remain (owner step G5) |
| W2 internal words | PARTIAL | `ddd2423`, `1a8b844` and `tests/unit/public-copy.test.mjs`; the basis lines are still inline text on each card (`tracker-widgets.js:62`) |
| W3 tracker pages | OPEN | seven calculator pages, all open; Qwen prints "Coding Plan Pro vs per-token API" twice (`trackers.js:160`, `tracker-widgets.js:122`) |
| W4 faded settings panel | OPEN | `#settings.dim{opacity:.45}` in the calculator pages (`codex-savings.html:59`) |
| W5 contrast | DONE | `ddd2423`; `style.css:8,15`, `theme-contrast.test.mjs`, `public-copy-contrast.spec.js` (tests read, not run) |
| W6 unnamed inputs | OPEN | six inputs without a name on each of seven pages (`spend`, `s0` to `s2`, `hz`, `ftext`) |
| W7 changelog | OPEN | 3,035 words, no accordion. The page is **generated** by `cheaper-app/scripts/render-changelog.js` |
| W8 method page | OPEN | 2,271 words, eight headings, no accordion |
| W9 comparison tables on a phone | OPEN | `style.css:64` unchanged; not rendered again |
| W10 copy button over the command | OPEN | `supported-tools.html:11`: 52 px reserved for a wider "Copy" button |
| W11 download page | OPEN | nine platform buttons (`post-download.html:196`), reason text open |
| W12 love page | OPEN | star and sponsor twice (`love.html:87,91` and `:102,:128`) |
| W13 mobile menu cut off | OPEN | `.navlinks` scrolls sideways with a hidden scrollbar (`style.css:37`, `index.html:42`) |
| W14 home page buttons | OPEN | `index.html` does not load `style.css` and has no `.themebtn` rule, but loads `theme.js`, which adds that button |
| W15 long notes | OPEN | `admin.html:89,98`; the empty "Your number" card in `pricing.html` |
| W16 footer | OPEN | 22 to 26 links, nine of them trackers |
| A1 sign-up notice | OPEN, remedy changed | the notice is the consent text, pinned word for word (`page-parts.mjs:10`, `pages-markup.test.mjs:75,88`). It stays visible; only its place changes (FR-058) |
| K1 `renderer/` | landed `39b5f66` | was shipped by `package.json:55` and loaded by nothing: no `loadFile` in `main.js`, `preload.js` or `src/` (searched again by the review) |
| K2 welcome popup | OPEN | `welcome.js:48`: it drops over the text and cuts a line |
| X1 one token set | PARTIAL | site and account pages share values by copy (`style-tokens.mjs:3`); the filled green is already the same colour in dashboard (`--green`) and site (`--accent2`); `index.html` has its own copy without the newer roles; the desktop welcome uses orange (`welcome.js:25`) |

Counts: D 10 open. W 2 done, 1 partial, 13 open. A 1 open. K 1 open, 1 landed. X 1 partial.

### Found since, or found while reading

| ID | What | Evidence |
|---|---|---|
| N1 | **Reasons are written for developers.** See the next table | `router.py:388,410,430,450,453,530` |
| N2 | "4 of 4 priced calls" next to "Only some of the calls" | `measured_calls` counts all examined calls, `priced_calls` only priced ones (`metrics.py:1728` to `1741`); the banner (`dashboard.html:1681`) and the printed report (`report.html:531`) divide one by the other. Seen in the pictures |
| N3 | Reports trend axis has no year | `dashboard.html:3338` cuts the year off; month view would print only `12`. Seen: "11/21 08/31 11/30", where the first is a year older |
| N4 | The spent bar in "Savings by requested effort" hangs from the top | seen; probable cause: class `sp` belongs both to the bar (`:360`, `:3976`) and to the savings-profile box with padding and margin (`:698`). **Inferred**, not tried |
| N5 | Reports "Savings by period" cut off at 940 px | seen; also reported at 1440 px |
| N6 | Four header variants; `method.html` has no header or footer | counted over 23 pages |
| N7 | "verify specifics … before publishing" on public pages | **three** pages: `compare/ccusage.html:34`, `graphify.html:34`, `rtk.html:34` |
| N8 | Slider track colours wrong in one theme | seen; `accent-color` leaves the unfilled part to the browser |
| N9 | No page links to an account | 0 of 23 pages. The account service is not deployed, so today a link would be dead |
| N10 | Desktop error page gives no reason | `main.js:454`; the cause is only in a log file. Landed: `22be276` |
| N11 | Pinned Electron cannot run on this Mac | `package-lock.json`: 31.7.7, `package.json:38`: `^31.0.0`. `spctl` said "notarization indicates this code has been revoked" (reported by the screenshot run). Now 45.8.2: `99cd916`, not built anywhere yet |
| N12 | `wt/tray-savings` exists on one disk | three commits, tip `1c32e1b`; absent from `git ls-remote origin`. The repository is **public**. The three commits start at `e85c5c2`, which is public already |
| N13 | Newest website changelog entry is 0.4.2 of 2026-08-19 | **not a fault**: npm serves 0.4.2 and the generator leaves "Unreleased" out on purpose |
| N14 | A stored reason ends after 300 characters, and its outcome stands last | `metrics.py:707`; search patterns are up to 151 characters long |
| N15 | The Logs tab talks about its own storage | footer `dashboard.html:4357` to `:4378` ("quarantined from the fold", "end in a partial line"); heading `:1047` ("Audit register", "billing SKU"); header tooltips `:1096` ("Non-hideable") |
| N16 | The same notices in the terminal | `logs.js:110` to `:136`, `:155`; `savings.js:163`, `:168`, `:173`, `:191` to `:221` |
| N17 | Nine kinds of period note, and only one was planned for | `reporting.py:814`, `:832`, `:853`, `:857` to `:903`, `:975` to `:1045`; the row "Legacy (pre-store)" `dashboard.html:3040` |
| N18 | The price line is two sentences on every tab | `dashboard.html:1617` to `:1636` |
| N19 | One "no price" code has two wordings | `dashboard.html:1878` to `:1896` against FR-034 |
| N20 | Small print: chart caption, by-model note, lock and switch-off notes, evidence rows | `dashboard.html:2659`, `:2037`, `:4732`, `:4775`, `:5477`, `:5598` |
| N21 | `cheaper features` prints verdict codes, blockers and 27 limits | `attribution_render.js:132`, `attribution_detail.js:19`, `:25`, `:97` |
| N22 | `cheaper autostart` names a log file without saying what to do | `autostart.js:885`, `:957`, `:1273`, `:1276` |
| N23 | The printed report shows codes as labels and in a tooltip | `report.html:798`, `:1217` |
| N24 | Pricing is linked from three pages; the shared header would have ended that | `admin.html:77`, `pricing.html:51`, `privacy.html:23` |
| N25 | A desktop dialog prints an exception | `main.js:672` |
| N26 | "Not measured" and measured calls can go together: calls without a price are counted too | `metrics.py:1607` to `:1614` |
| N27 | The page says "Update and restart Cheaper" before any answer has arrived | `dashboard.html:6409` calls `render({})` |
| N28 | A merge to `dev` does not reach a running gateway | it serves the copy under `~/.cheaper` (`docs/release/2026-12-26-local-install-from-dev.md`) |

Also different from the handoff: `git ls-remote` shows a `fix/desktop-paid-tier` branch on the server (`f958c0d`), the same commit as the local one. This spec does not touch it.

### Every place where a person reads a reason or a log line

| Place | Today | Where in code |
|---|---|---|
| Dashboard, Logs, "Why" and its tooltip | raw reason, or `classified opus (v3)`, or `no figure claimed: served not in catalog`; cut at 210 px | `dashboard.html:4240`, `:4334`, `:586` |
| Dashboard, Logs, "Source" | icon and name on two or three lines | `dashboard.html:1386`, `:4321` |
| Dashboard, Logs, dollar cells' tooltips | `No figure is claimed: baseline not in catalog` | `:4271` |
| Dashboard, Monitor, "Reason" | raw reason, first 70 characters | `:2732` |
| Dashboard, Reports, Peek | raw reason, first 90 characters | `:3692` |
| Dashboard, Features and Reports evidence | verdict codes ("never on"), stand-down codes ("provider or shape") | `:5280`, `:5593` |
| `cheaper logs --terminal` | `↳ no figure claimed: …`; **no reason at all** | `logs.js:235`. Line 83 builds `why`, which only `--json` prints |
| `cheaper monitor --terminal` | raw reason, first 60 characters; `not priced: 3 non 2xx` | `monitor.js:38,53` |
| `cheaper features` and `features explain` | verdict codes, stand-down codes, and five ranking codes ("overhead unmeasured") | `attribution_render.js:132`, `:147`, `attribution_detail.js:57` |
| `cheaper savings`, `cheaper reports` | period notes and store notices | N16, N17 |
| Start failures | a sentence, then the path of a log file | `gateway.js:797,890,902`, `launch.js:98` |
| Printed report | no reasons, but codes (N23). It repeats N2 | `report.html:522` |
| CSV, JSON, `--json` | raw text | stays raw (FR-025) |

`cheaper gateway logs` does not exist (`gateway.js:1569`: start, stop, restart, status, serve, prepare); none is added. `app.py` prints raw reasons too: its fallback page (`app.py:2855`), a refusal (`app.py:2099`) and a response header; it has another owner, so this is owner step G6.

Reasons are built from parts joined with `; `, and hold patterns, model names, numbers and, for Gemini, up to 40 characters of the user's own words. Writers: `router.py` (including its Meta and Qwen routes and `meta_fallback_route`), `app.py:1396`, `:2291` to `:2374`, `fingerprints_gemini.py` (including `retry_without_xhigh`),
`fingerprints_kimi.py`, `fingerprints_qwen.py`, an exception text (`app.py:2080`), and `classify.js` for Peek. A row also carries `tier`: `haiku`, `sonnet`, `opus`, `passthrough` when the model was kept (`app.py:1544`), and nothing for calls read from chat files. Two lists of "no price" codes exist: seven in `store.py:51`, repeated in
`derive.js:17`, and five in `metrics.py` (`estimated_usage`, `non_2xx`, `undatable`, `model_not_in_catalog`, `cache_state_indeterminate`). Features know 98 stand-down codes in
four classes (`skip_reasons.json`).

## User scenarios

### US1 (P1) I understand why a model was used

**Independent test**: feed one row per writer and code; read the table in the browser and in the terminal.

1. **Given** a routed call, **When** I open Logs, **Then** its Why cell holds one whole sentence, such as "Nothing hard was found in the request, so a low-cost model was chosen."
2. **Given** I press the info icon beside it, **Then** I see every rule that applied, each as a plain sentence, and nothing with slashes, version numbers or tier names.
3. **Given** a reason nobody has described, **Then** I read "Cheaper has no plain explanation for this call." and never the raw text.
4. **Given** I need the raw text, **When** I export CSV or JSON, **Then** it is there unchanged.

### US2 (P1) I see my numbers first

1. **Given** a phone, **When** the dashboard opens, **Then** the basis is one line and the first figures are on the first screen.
2. **Given** I press the info icon on that line, **Then** the full explanation opens, stays open while new data arrives, scrolls inside its panel, and closes with Esc.

### US3 (P1) Nothing is cut off

1. **Given** Logs or Reports at 390, 940, 1280 or 1440 px, **Then** no column and no word is cut off, and the page does not scroll sideways.

### US4 (P2) Features is a short page

1. **Given** the Features tab, **Then** I see a search field, features that are on or did something, and closed groups with counts.
2. **Given** I type a name, **Then** its group opens and shows it.
3. **Given** a link from another tab to one feature, **Then** its group and its evidence open.

### US5 (P2) The website reads like one site

1. **Given** any page, **Then** header and footer are the same; on a phone one menu button shows all links.
2. **Given** a tracker page, **Then** the calculator comes first and the rest is closed.

### US6 (P2) The desktop app says what went wrong

1. **Given** the gateway did not start, **Then** the page gives the reason in one sentence and what to do next.

### Edge cases

- New data every five seconds while a panel is open: it stays open, focus and scroll position stay (FR-002).
- A reason with several parts; an unknown part among known ones; an empty reason; 300 characters and more; text with HTML in it (always escaped).
- An old gateway that sends no basis, no features or no attribution: the page shows its present notes, not an empty panel.
- Zero features on; all on; a group with 177 rows; a search without a hit.
- Print: no section, warning or basis is dropped (FR-087).
- No script on the website: header, footer and all text stay readable.
- Two years in one trend; a trend with one bucket; undated calls.
- Forced colours, reduced motion, 200% zoom, 320 px, right-to-left text, a 60-character model name (FR-088).
- The desktop log file is missing or unreadable: the general sentence, never an empty page.

## Requirements

### A. One pattern (all surfaces)

- **FR-001 Info icon.** Every info icon MUST meet the contract C1 in plan.md: a real button beside the label, a name for screen readers, `aria-expanded`, and a panel at most 14rem high that scrolls and can be reached by keyboard. In the dashboard Esc closes the panel and the focus goes back to its
  icon. The button itself measures at least 24 by 24 px (its own box, not a wider area drawn around it), because the tests measure that box.
- **FR-002** A panel or accordion MUST stay as the user left it when data refreshes, and a refresh that changes nothing MUST NOT touch the page.
- **FR-003 Accordion.** A view with more than one screen of sections MUST use the contract C2 with only the first section open. What paper shows is FR-087. The state is not remembered between visits, apart from filters that are remembered today.
- **FR-004 Buttons.** A row or section with more than two buttons MUST show icons with tooltips and names. Tabs, on/off choices and the exceptions listed below are not counted.
- **FR-005 Tokens.** The roles in C3 MUST have one value per theme in one file, and a test per repository MUST fail when a surface differs. Text contrast is at least 4.5 to 1, edges and focus rings 3 to 1, in both themes.
- **FR-006** No visible text of one element may be longer than 160 characters. Free are only: an opened **info panel** (the class of C1; the dashboard's blocks also carry the class `panel`, and they are not free), a document page (C1 lists them), and a legal or privacy text. A sentence in a table cell or a table row counts.

### B. The dashboard

- **FR-010 Basis line.** The banner MUST show exactly one of these texts, always visible, on every tab. In the page's own fonts and in Arial it takes one line from 390 px up; at 320 px, or in a wider fallback font, at most two:

  | Basis | Visible line |
  |---|---|
  | `measured` | **Measured.** Covers calls routed by Cheaper. |
  | `mixed` | **Partly measured.** Some figures are estimates. |
  | `unmeasured` | **Not measured.** Routed figures are estimates. |
  | an answer that states no basis | **Basis unknown.** Update and restart Cheaper. |
  | `none` | **No dollar figure is claimed.** No priced calls. |
  | no answer yet (the first paint) | **Basis unknown.** Waiting for the gateway. |

  No line speaks of the word "about": it stands before some estimates only (not in the Estimated columns, not in Logs).

- **FR-011** Today's full explanation MUST stand behind the icon on that line, unchanged in meaning: the reason, the gateway's own acknowledgement word for word, and the note about $0.00 rows. The acknowledgement stands last, under "In the gateway's own words" (G11). Only the counts change (N2, N26). Each clause is left out
  when one of its numbers is missing or, for the priced calls, 0. The same goes into `report.html`:
  - `measured`: "All N priced calls carried usage the provider reported." (`priced_calls`)
  - `mixed`: "Of all M recorded calls, N carried usage the provider reported." (`measured_calls` of `examined_calls`)
  - `unmeasured`: "None of the N priced calls carried usage the provider reported." (`priced_calls`; never `measured_calls`, which also counts calls without a price)
- **FR-012** The line MUST NOT move the page when data arrives: layout shift stays under 0.1 in both font tests. The measured reservation of the tallest text goes away.
- **FR-013 Logs.** From 1300 px up (tried in T022 in a real browser: the table needs about 1,060 px of panel, which a 1,200 px window does not give; the first guess was 1200) every column MUST be fully visible without scrolling sideways; below that each call is a card with labelled values. Source is icon and name on one line. Why wraps and is never cut. Basis and Grain stay visible beside the figures at every width.
- **FR-014 Reports, savings by period.** Nothing is cut off at 390, 940, 1280 or 1440 px. The exact start and end of each window stay visible, under the period's name. A period with a note keeps **one** visible mark in its own row (FR-084), with the sentence behind the icon. The row of old chats says "$… across N older chats, kept apart from every period and total."; the rest of its text stands behind an icon, unchanged in meaning.
- **FR-015 Trend.** Each axis MUST show the year at its first label and at each change of year; months read "Dec 2026".
- **FR-016 Features, groups.** Rows with the same group name MUST be in one accordion, whatever their order in the data. "On or active" comes first and is the only one open: features that are on, watch, or applied at least once in the chosen period. The others show name and count. "Not wired yet" is last. Each feature stands in exactly one accordion, so the counts add up to the number of features; one that is on is listed under "On or active" with its group's name beside it, and not again in its group.
- **FR-017 Features, rows.** A row shows name, info icon, the switch it has today and one evidence button. Calls seen, risk, grades and hints appear in the row only when there is something to report; otherwise in the evidence drawer. A closed group puts no rows in the page. A group shows 25 rows, then "Show more". The info panel starts with the feature's summary; the proof follows; variable name and document path stand last, under "Technical".
- **FR-018 Features, search.** One search field filters by name and summary, opens the groups with hits, says how many were found, and works by keyboard. Of today's eight filters, "Show" stays visible and the others go into a closed "More filters" section. Sort orders the rows inside each accordion. "Show" and the other filters decide what is a hit: an accordion without a hit is not listed, one with hits opens. Links to one feature (`#features?f=<id>`) still open it, also when it is beyond the 25th row or hidden by a remembered filter (the filter is then lifted and says so).
- **FR-019 Height.** With at most ten features on: Features at most 3,000 px at 1280 px wide and 5,000 px at 390; Reports at most 4,000 px at 1280.
- **FR-020 Reports.** Every block is an accordion section, "Savings by period" open. "Feature impact" lists features with at least one call seen; the rest behind "Show all (N)".
- **FR-021 Inline explanations.** The texts in D4 go behind icons. In Monitor one line stays visible: "Only chats sent through this gateway appear here."; the reason and the command stand behind its icon.
- **FR-022 One set of figures.** "Requests intercepted", "Models changed" and "Reasoning-reduction opportunities" leave the top row. The number of changed models moves to the heading of "Where routing moved a model"; the third number stands behind that heading's icon. The cards in `#statCards` keep their order and labels. The panels under them become accordion sections, "Savings
  breakdown" open.
- **FR-023** "Tier migration readiness" MUST NOT be in the page unless it has scores to show. The words "paid plans" leave the page (005 FR-026).
- **FR-024 Header.** Theme, GitHub and Love are icons with tooltips. On a phone the tabs are one row that scrolls and shows a cue; the figure cards stand two in a row. The page's own notice for a lost access (`#authWall`) shows its title, the command and an info icon. The page a visitor without access meets first belongs to `app.py` (G6).
- **FR-025 Raw text stays available.** Files, `--json` and `/api/v1/*` MUST be byte for byte as before. The Logs search still searches the raw text on the server, so its hint says "model or chat" and no longer "reason".
- **FR-026** The spent bar in "Savings by requested effort" MUST stand on the same base line as the saved bar.
- **FR-027** The page MUST stay inside its present size limits (`perf.spec.js`: 340 KB code, 480 KB page). The limits are not raised.

### C. Plain reasons

- **FR-030** One function MUST turn a row into `{short, details}`: `short` is one sentence of at most 90 characters; `details` is a list of plain sentences. It never changes, stores or sends the raw text. It reads `reason`, `why`, `classifier_tier`, `tier` and `unpriced_reason`. `short` comes from the reason; without one, from the stored class (FR-033);
  without both, from the "no price" code (FR-034). What did not become `short` stands in `details`.
- **FR-031** No text it returns may hold: a slash-delimited pattern, a backslash, an underscore, a semicolon list, a version such as `v3`, the words haiku, sonnet, opus, tier, passthrough, triage, floor, SKU or cap, an environment variable, or an exception text.
- **FR-032** The mapping MUST follow this table, top to bottom; the first match gives `short`, all matches give `details`. Outcomes stand above causes on purpose: a hard request that was passed on unchanged reads "Kept", with the cause in the details. Before matching, search patterns and the user's own words are
  emptied, so that a text inside them cannot match: from a slash after `term `, `cue `, `: ` or `; ` up to the next slash that stands before `;`, ` next to`, `)`, ` (` or the end; if the cut took that slash, up to the end (expression in plan C4). Nothing else between slashes is touched: `risk/planning/repo-wide`, `simple/short` and model ids such as `x/y`
  stay.

  **Cause and outcome.** The text says what the router looked for; only the row's `tier` says what it chose. Stored reasons end after 300 characters (N14), so an outcome at the end may be missing. Therefore the second half of rows 12 to 14a (after the comma) is printed only in `short` and only when `tier` is the value in the last column. Otherwise the
  sentence ends at the comma. `details`, FR-033 and Peek (a what-if view, where nothing was chosen) always use the first half. For a reason of 300 characters `details` ends with "The end of this reason may be missing."

  | # | A part of the reason that contains | `short` | `tier` |
  |---|---|---|---|
  | 1 | `cross-vendor substitution refused`; `family, not Google` | Kept: Cheaper did not swap it for another company's model. | |
  | 2 | `is a Kimi K2-series model` (with status 410) | Not sent: the company is retiring this model. | |
  | 3 | `; refused: ` (not recorded today: `app.py:2097` answers first) | Not sent: your plan does not cover this request, or its limit is used up. | |
  | 4 | `is both cheaper` (after "no … model" or "no … route"); `is not provably cheaper`; `> requested` (after "costs $…") | Kept: no model was known to be both cheaper and strong enough. | |
  | 5 | `meta_fallback: quota exhausted on` | Your quota ran out, so another company's model answered, as your settings allow. | |
  | 6 | `pinned to the cheapest live provider` | Same model, sent to the company with the lowest listed price. | |
  | 7 | `falling back to sequential` | Google's Orchestrator was not available, so a Gemini model was used. | |
  | 8 | `passthrough`; `nothing to substitute`; `kept as requested`; `upgrades are disabled -- kept`; **or** the row's `tier` is `passthrough` | Kept: the model you asked for was used. | |
  | 9 | `request names the Orchestrator` | Kept: you asked for Google's Orchestrator. | |
  | 9a | `raised to min_tier` | Your settings do not allow a model smaller than this one. | |
  | 9b | `dollar ceiling: ` | A smaller model was used, so the call costs no more than the one you asked for. | |
  | 9c | `success_bias advice` | A Cheaper feature that is on moved this call one size down. | |
  | 9d | `operator-chosen low-stakes model` | Nothing hard was found, so the low-cost model from your settings answered. | |
  | 10 | `caller-supplied task class` | Your tool named the kind of task, and Cheaper chose a model for it. | |
  | 11 | `capped to requested` | Signs of harder work were found, but Cheaper stayed at the size you asked for. | |
  | 12 | `auto-escalate:`; `risk vocabulary` | Words in the request point to hard or risky work, so a strong model was chosen. | `opus` |
  | 12a | `planning cue /` | Words about planning were found in the request, so a strong model was chosen. | `opus` |
  | 13 | `no escalation signal matched`; `simple/short request`; `low-stakes request`; `no risk/planning/repo-wide cue` | Nothing hard was found in the request, so a low-cost model was chosen. | `haiku` |
  | 14 | `moderate task signals`; `moderate signals (` | Signs of a medium-size task were found, so a mid-range model was chosen. | `sonnet` |
  | 14a | `repo-wide cue /` | Words about the whole project were found, so a mid-range model was chosen. | `sonnet` |
  | 15 | `cheap-model triage verdict` | A quick check by a small model decided which size of model to use. | |
  | 16 | `kimi-k3` | Chosen by Cheaper's rules for Kimi models. | |

  T011 may add a row when the list of FR-037 finds a reason that none of these covers; a reviewer reads it beside the code that writes it, and the row is added here in the same commit. The general sentence of FR-035 never counts as cover. Every sentence reports what was looked for or done, in the past tense; none says what a task *is*, and none promises a
  policy ("never", "always").
  Only in `details`: `is cheapest of` → "Prices of several companies were compared for this model."; `input tokens exceed` → "The request is longer than your plan with this company allows."; every text about effort, `capped to used model`, `openrouter slug`, `served on`, `is never selected` → nothing. On the routes that write such a text the level is only named, never changed, and the compared company is not dialled
  (`app.py:2089` to `:2107`), so no sentence may say either.
- **FR-033** Rows without a reason but with a stored class (estimates from chat files), given as `classifier_tier` or as `why: "classified haiku"`: haiku → "From your chat history: nothing hard was found in the request."; sonnet → "From your chat history: signs of a medium-size task."; opus → "From your chat history: words that point to hard or risky
  work."
- **FR-034** "No price" codes: `non_2xx` → "No price: the call did not succeed."; `undated`, `undatable` → "No price: the call has no usable date."; `served_not_in_catalog` → "No price: the price list has none for this model on that day."; `model_not_in_catalog` → "No price: the price list has none for one of this call's models on that day."; `cost_unavailable` →
  "No price: the price list gave no figure for this call."; `estimated_usage` → "No price: the provider did not report the tokens."; any other → "No price for this call."
  Three codes leave the price known and only the comparison open, so they say that: `baseline_not_in_catalog` → "No comparison: the price list has none for the model you asked for."; `cache_state_indeterminate` → "No comparison: after the change of model, the cost of the cache cannot be known."; `no_baseline` → "No comparison: the model you asked for is not
  known." The block "Calls we could not price" uses the same sentences as its labels; its longer texts and the remedies stand behind its icon (N19).
- **FR-035** Nothing matches: "Cheaper has no plain explanation for this call.", details "The exact text is in the CSV and JSON export." No reason at all: "No reason was recorded." An exception text takes this way too, except the retired-model text of row 2.
- **FR-036** Stand-down codes are shown by class: plumbing → "Cheaper could not use it on this kind of request"; workload → "Nothing in the request for it to work on"; error → "It failed and was skipped"; any other → "Other reason". Counts of one class are added. The verdict chip shows its family only; the gateway's own
  sentence stands behind the icon. The five ranking codes: `not_ranked_state` → "no result to rank yet"; `overhead_unmeasured` → "its delay is not measured"; `overhead_too_high` → "it adds too much delay"; `quality_not_measured` → "its effect on answers is not measured"; `not_a_row` → "not readable".
  Size and group values (Monitor's column "Tier", Composition in Reports and on paper, `cheaper monitor`, `cheaper reports`): `passthrough` reads "kept", the word Logs uses for the same calls; `(unclassified)`, `(unknown)`, `(none)` and an empty value read "not recorded". haiku, sonnet and opus stay until 008 FR-017 replaces the column.
- **FR-037** Coverage: a list made from the writers themselves MUST hold at least one reason for every branch of every writer named above, `classify.js` included, and every "no price" code, class, ranking code and period label. Each entry carries the `tier` the call got, one long reason per outcome is stored cut. A test fails when an entry has no plain
  text of its own, when a sentence names another size than the entry's `tier`, or when a new branch or code is missing from the list.
- **FR-038** The dashboard and the command line MUST give the same words (one source file, a copy in the page between markers, a test that compares them byte for byte). The printed report takes its words from the same file, copied the same way.

### D. The command line

- **FR-040** `cheaper logs --terminal` prints the plain reason under each row, and the "no price" sentence instead of the code.
- **FR-041** `cheaper monitor --terminal` prints plain reasons and names the unpriced groups in words. Its line about calls without a top-model price (`monitor.js:47`) stays until 008 T015 removes that comparison.
- **FR-042** `cheaper features` prints the family's title instead of the verdict code, and the words of FR-036. `cheaper features explain <id>` adds the code once, in brackets, because `--verdict` takes it; action, confidence and blockers are written in words; the line with trait, risk class and books, and the list of limits, leave the text and stay in
  `--json`. Feature ids stay: they are what one types.
- **FR-043** Every message about a failure that names a log file (`gateway.js`, `launch.js`, `autostart.js`) MUST first say in one sentence what happened and what to do. No command prints the content of a log file.

### E. The website

- **FR-050 One header and footer.** All 23 pages MUST carry the same header and footer, made by one script from one source, present without JavaScript, `method.html` and `index.html` included. Links: Docs, Tools, Trackers, Compare, How we measure, Changelog. GitHub and Love stay icons. "Compare" goes to `compare/ccusage.html`, as today. In the footer the nine trackers and the comparisons each stand in one closed list; Privacy, Pricing and License stand open beside them, never inside a closed list. The other links of today's footer (GitHub, npm, X, Sponsor, Own a Square) stay. Every page of the site stays reachable by links.
- **FR-051 Switched links.** `web/js/site-config.js` holds `pricing` and `account`. Both start **off**: the header shows neither (005 FR-028). The footer's Pricing link does not depend on the switch: the page is part of the same site, so the link cannot be dead, and it is where a visitor reads that nothing is on sale yet. Switched on, Pricing is a link and Account an icon button with the tooltip "Account" and that name. `account` may be switched on only by the owner, once the account service answers (005 FR-028).
- **FR-052 Phone.** Below 821 px the links are behind one menu button that works with keyboard and touch; without JavaScript they stay visible.
- **FR-053 Home page.** The theme and Love buttons look the same as on every other page, and the page's own colour values equal the token file. It stays one file without `style.css`, as its comment says.
- **FR-054 Trackers.** One line under the title with an info icon; then the calculator; then vendor facts, chart and sample as closed sections. Each card's source line is behind an icon. The two Qwen blocks are one. The settings panel is shown only in the views it acts on, never faded. The filled and unfilled parts of a slider have 3 to 1 contrast against
  the card in both themes. Every input has a name.
- **FR-055 Long pages.** `method.html` and the changelog are accordions with the first section open. Links to a heading open its section. The changelog's come from `render-changelog.js`: one section per version, dates visible.
- **FR-056 Comparison pages.** The editor's sentence goes from all three. On a phone no word is broken inside; check and dash marks carry text for screen readers. `before publishing` joins the forbidden phrases.
- **FR-057 Other pages.** The Copy button never covers a command. Download: three systems as icon choices with names, then type and processor in one selection; the reason for the warning behind an icon. Love: one star and one sponsor button. Admin: lead and token note behind icons. Pricing: the "Your number" card is hidden when it has no number, and one line says
  how to see it.
- **FR-058 Sign-up.** The consent notice stays word for word and visible, and moves between the password field and the button, so the fields come first on a phone. It stands directly above the button (after the person check, if there is one), is never folded, shortened or put in a scrolling box, keeps its size and contrast, and the button names it in
  `aria-describedby`, so that a screen reader that jumps from field to field still reads it before "Create account". Nothing is sent before that button.
- **FR-059** The account pages and `admin.html` use the primary button role of C3. The marketing pages keep their black and cream call-to-action (named exception).

### F. The desktop app

- **FR-070 Error page.** It MUST name one of these causes, from what the app knows, never from the log's text: Python is missing; Cheaper's parts could not be installed; another program uses the port; the gateway stopped right after starting; it is still starting. Each has one next step. Retry stays. The path of the log file is behind an info icon. *Landed* (`22be276`); the sentences are those of `src/start-error.js`.
- **FR-071** `renderer/` is deleted with the tests that only test it. The tests that prove "the window shows the dashboard and never `loadFile`" stay and must still pass (008 FR-024). Dated documents keep their text and get one line on top. *Landed* (`39b5f66`).
- **FR-072** The welcome page's panel opens in the flow, below the text and above the buttons, covers nothing and shows whole lines. Its colours follow C3.
- **FR-073 Electron.** 005 T029, unchanged: a version its makers support on that day (the saved schedule carries its date), and a build tool that supports it. *Landed*: the gate, version 45.8.2 and its lock file (`39e6096`, `14eb371`, `99cd916`). *Open*: 005 T029's own test on GitHub's three systems, where the app starts, answers `/healthz` and draws its first window. A dry run of the release workflow proves only that the installers can be built (electron-builder 24 with Electron 45 is
  unverified). The gate passes now, so it holds nothing back any more: no release tag before that test is green. Its rule stays in force: **nobody installs with scripts, starts or builds Electron on this Mac**; GitHub's machines do.
- **FR-074** The branch `wt/tray-savings` is pushed as `rescue/tray-savings-2026-12-15` and **not** merged. The repository is public and a push cannot be taken back, so every added line and message is read first. Reason: 008 rebuilds the figure without a popover, the branch is 45 commits behind, and its popover page would break the `loadFile` test.

### G. Proof

- **FR-080** Every changed screen has pictures at 390, 940 (dashboard) and 1440 px, light and dark, that somebody other than the author looked at. Pictures use seeded data.
- **FR-081** The review document gets a status column with the commit for each ID.

### H. Added by the review of 2026-12-26

- **FR-082 Store notices.** The Logs footer, `cheaper logs` and `cheaper savings` MUST say what is missing in these words, made from the counts and never from the old text. They stay visible, because they say that something is missing:

  | Count | Sentence |
  |---|---|
  | quarantined | N records are left out: they are not certain enough to count. |
  | unreadable files | N files of records could not be opened, so calls are missing here. How many is not known. |
  | damaged files | N files of records are damaged, so calls are missing here. How many is not known. |
  | lines that do not parse | N lines could not be read and were left out. |
  | newer version | N records were written by a newer Cheaper and are not counted. Update it: `npm i -g cheaper` |
  | file still being written | The last line of N files was still being written. It is read next time. |
  | more than 20,000 hits | More than 20,000 calls match. The exact number is not counted. |
  | older gateway | This gateway is older and shows only its own calls. Restart it: `cheaper gateway restart` |

- **FR-083 Logs headings.** The heading reads "Every recorded call", its note "each at the price of its own day" (also the first line of `cheaper logs`). One info icon beside it explains the columns, one sentence each, Basis and Grain first. The header cells keep their texts, because three tests name them, and lose the tooltips that begin "Non-hideable". The tooltip of the
  token cell names its parts in words: new, answer, read from the cache, written to the cache.
- **FR-084 Period marks.** Each period note MUST be shown by its label, in the dashboard, as chips in the printed report, and as a line in `cheaper reports` and `cheaper savings`. With several labels the first in this table is the mark; the others stand behind the same icon (on paper and in the terminal: one line each). Behind the icon the sentence comes first
  and the gateway's own note, unchanged, after it under "Details" (G11). `suppressionNotes()` and its three equal copies stay as they are.

  | Label | Mark | Sentence |
  |---|---|---|
  | `store_newer_than_reader` | Cannot be read | These records were written by a newer Cheaper. Update it to see this period. |
  | `state_unreadable` | Cannot be read | Cheaper's record of what it watched could not be read, so no total is given. |
  | `not_covered` | Not covered | Cheaper was not watching then. That is not the same as saving $0. |
  | `dollars_suppressed` | Amount withheld | More than a fifth of the tokens could not be priced, so no amount is given. The numbers of calls and tokens are exact. |
  | `partial_coverage` | Partly covered | Cheaper watched only a part of this period. The figures are for that part. |
  | `incomplete` | Calls without a date | Some calls have no usable date and are left out of every period. |
  | `provisional` | Still changing | A chat in this period is still open. |
  | `tombstoned` | Chats left out | Chats you took out with `cheaper forget` are not counted. |
  | `dated_by_frozen_day` | Dated by day | Some calls have a day but no time. They are counted on that day. |
  | any other | See note | the gateway's note |

- **FR-085 Price line.** `#provenance` shows one sentence on every tab: "Prices: public list prices of <date>, without discounts or flat-rate plans." What follows today stands behind its icon. Two warnings stay visible as a second sentence: "This price list is more than 45 days old." and, without prices, "Prices could not be loaded: these figures are rough estimates,
  not dollars."
- **FR-086 Small print.** What is long or internal in these places goes behind the icon of its heading; the visible text is:

  | Place (lines of `dashboard.html`) | Visible |
  |---|---|
  | Chart "Savings over time" (`:2659`) | "Each point spans <time>." and the colour key; "No calls were recorded in the shaded part." when there is one |
  | "Where routing moved a model" (`:2037`) | "Calls that ended on another model, by that model." |
  | Heading note of "Savings by period" (`:937`, `:2987`) | "The periods do not overlap and add up to Lifetime."; with a withheld amount "The periods do not overlap. Calls add up to Lifetime; amounts do not, because some are withheld." |
  | A feature that cannot be switched (`:4732`) | "Fixed by an environment variable"; its name in the info panel |
  | All features switched off (`:4775`) | "All features are switched off on this computer by an environment variable." |
  | "Token-saving layers" on the Dashboard | the feature's name instead of its id, the id in the link |
  | Evidence drawer (`:5477`, `:5598`) | the words of FR-036 for the three stand-down rows; "Said nothing" for "Silent"; Lab record, Positive control, Policy and Calibration in a closed last part, "Technical details" |

- **FR-087 Paper.** Printing the dashboard MUST drop no figure, warning or basis. The panels of the basis line, the price line and the period marks print under their line. On Dashboard and Reports every section prints open; a section that is drawn on first opening is drawn before printing (`beforeprint`). Features prints its counts, the open rows, and for closed
  groups name and number. Icons, buttons and all other info panels do not print.
- **FR-088 Every display.** At 320 px, at 200% zoom (1280 px wide), with forced colours and with reduced motion, no control and no text is lost, icons and opened sections can be told from closed ones, and no state is shown by colour alone. A model or tool name of 60 characters without a space, and one in Hebrew or Chinese, wraps and does not widen the page.
- **FR-089 No internal words.** No text a person can see, opened panels included, may hold, as a whole word, an entry of the list in `cli/test/fixtures/internal_words.json`: any word with an underscore, any search pattern, and at least usage_source, SKU, fold, quarantined, segment, tombstone, plumbing, unclassified, passthrough, triage, floor, counterfactual, chat-grain, disjoint, instrumentation,
  positive control, non-2xx. Free are only: text in `<code>` and commands to type, the names of models, tools, chats and files (they are data), column heads that tests pin, feature names, summaries and verdict sentences, and the parts "Details", "Technical", "Technical details" and "In the gateway's own words" (all G11). The same list is used for the five tabs, the printed report and the terminal output of FR-040 to FR-043, FR-082
  and FR-084.
- **FR-090 Desktop dialogs.** No dialog of the desktop app shows the text of an exception. "Could not save the report" (`main.js:672`) says: "Choose another folder and try again. If the gateway is stopped, start it first."

## Where the mandate gives way

| Rule | Exception | Reason |
|---|---|---|
| Long text behind an icon | The basis line stays visible on every tab | An honest figure needs its basis beside it; a hidden warning teaches nothing |
| | The sign-up consent notice, the privacy page | Consent and legal text must be seen |
| | One mark per period with a note; the Monitor line; the price line and its two warnings; store notices | The figure would mislead without it |
| | The privacy sentences on the Account tab and the welcome page | They say what leaves the computer |
| | The printed report | Paper has no icons to press. Its method text stays |
| Icons instead of more than two buttons | Desktop welcome (Create account, Log in, Skip) and waiting page; Connect page | A first decision needs words |
| | Off, Shadow, On; Speed, Balanced, Quality; tabs | Choices of one value, not actions |
| Esc closes the panel | Account pages and desktop welcome | They run without scripts by design (`<details>`). Enter, Space and touch work; Esc does not. The rule about scripts is a security rule and wins |
| One primary button | Marketing call-to-action stays black or cream | Existing brand choice |
| Normal and compact view; TV | Not built | The mandate names both, so this is a gap and not a choice of this spec. The owner's three sentences are about words and clutter; a second density doubles the pictures and the tests of fit; the dashboard is opened on the computer that runs the gateway (assumption). The token file holds the sizes, so a compact view can follow without a new design. G12 |

## What it does for each pillar

- **Speed**: closed groups put no rows in the page; one line replaces a measured reservation; size limits stay. LCP, INP and CLS: only CLS is measured today; the others are `unverified` until T060.
- **Reliability**: unknown reasons, old gateways and missing files each have a text; an open panel survives refreshes.
- **Convenience**: search, deep links and remembered filters; the desktop error says what to do.
- **Consistency**: one icon, one accordion, one token file, one set of words for browser, terminal and printed report.
- **Redundancy**: N/A, no stored data or service changes. Backend pillars: N/A, no route, record or decision changes.

## Acceptance criteria (success criteria)

- **SC-001** 100% of the collected reasons, codes and labels give their own plain text; 0 hold a forbidden word (FR-031); 0 name another size of model than the row's `tier`, with reasons longer than 300 characters among them; a planted raw reason, a planted new branch and a planted wrong size are caught.
- **SC-002** In every row of the FR-010 table and on five tabs, the visible line is exactly that text, one line high at 390 px in both font tests; the whole explanation is visible after one press; 0 cases of "N of N" next to "Partly", and 0 of a measured number next to "Not measured".
- **SC-003** At 390, 940, 1280 and 1440 px, 0 cut-off cells in Logs and Reports, measured on the tables themselves (the present check skips scrolling boxes), with a planted wide cell that is caught.
- **SC-004** On a phone (390 by 844) the Saved card is fully on the first screen.
- **SC-005** The heights of FR-019 hold; a group with 177 rows opens in under 200 ms.
- **SC-006** Layout shift under 0.1 in both font tests; code under 340 KB and page under 480 KB.
- **SC-007** Every info icon opens and closes with Enter, Space and touch; in the dashboard Esc closes it and focus returns; axe finds no serious fault in light and dark.
- **SC-008** An open panel is still open, focused and at the same scroll position after three refreshes.
- **SC-009** 23 of 23 pages have the same header and footer; with JavaScript off all header links are visible and each closed list in the footer opens; every page can be reached by links from the home page; 0 links to an account while its switch is off.
- **SC-010** 0 unnamed inputs on the website; 0 visible texts over 160 characters outside the free places of FR-006.
- **SC-011** Five made-up start failures give five different sentences on the desktop error page; none shows text from the log.
- **SC-012** `git ls-remote` shows `1c32e1b` under the rescue name; the three-system run of 005 T029 is green.
- **SC-013** Exports and `--json` are byte for byte the same before and after on the seeded store.
- **SC-014** Outside the free places of FR-089, 0 words of its list in everything visible on five tabs (first as opened, then with every section and panel open), in the printed report and in the terminal output; the test reports how many texts it read, fails when the five tabs gave fewer than 200, and catches a planted word.
- **SC-015** The PDF of each tab holds the basis explanation, every period mark with its sentence, and as many figures as the open page.
- **SC-016** At 320 px, at 200% zoom and with forced colours: 0 cut-off texts, 0 lost controls, every icon and section header visible.
- **SC-017** On the sign-up page the order is password, notice, button; the button's description is the notice; the notice is in no folded or scrolling element.

## Which test proves what

Each is written first and seen to fail on `247da5bb`, `84a2c41` or `1a7211b`.

| Requirements | Test |
|---|---|
| FR-001, 002, 003 | new `tests/e2e/ui-pattern.spec.js`; new `cli/test/ui_pattern.test.js` |
| FR-005 | new `cli/test/ui_tokens.test.js`; `cli/assets/gateway/tests/test_dashboard_contrast.py`; cheaper-web new `tests/unit/ui-tokens.test.mjs`; cheaper-desktop `scripts/test-account-welcome.js` |
| FR-004, 006, 021, 022, 024 | `tests/e2e/ui-pattern.spec.js` |
| FR-010 to 012 | `cli/test/html.test.js` (basis tests), `tests/e2e/liveness.spec.js`, `tests/e2e/visual.spec.js`, `tests/e2e/perf.spec.js`; new `cli/test/report_basis_counts.test.js` |
| FR-013 to 015, 026 | new `tests/e2e/fit.spec.js`; `cli/test/html.test.js` (trend) |
| FR-016 to 020 | new `cli/test/features_groups.test.js`; `tests/e2e/attribution.spec.js`; new `tests/e2e/features-tab.spec.js` |
| FR-023 | `cli/test/html.test.js` (readiness), `tests/e2e/analytics.spec.js`, `analytics-real.spec.js` |
| FR-025 | new `cli/test/raw_reason_kept.test.js` |
| FR-027 | `tests/e2e/perf.spec.js` (exists) |
| FR-030 to 038 | new `cli/test/plain_reasons.test.js`; new `cli/assets/gateway/tests/test_reason_corpus.py` |
| FR-040 to 043 | new `cli/test/plain_cli_output.test.js`; `cli/test/monitor.test.js`, `peek.test.js`, `brand_cli_cells.test.js`, `attribution.test.js`, `attribution_cli.test.js`, `attribution_render.test.js`, `gateway.test.js`, `autostart.test.js` |
| FR-050 to 053 | new `tests/unit/chrome-sync.test.mjs`; new `tests/e2e/nav.spec.js`; `layout-contract.spec.js`, `pricing.spec.js`, `vendor-trackers.spec.js`, `responsive-overflow.spec.js`; `workers/account/tests/privacy-page.test.mjs` |
| FR-054 to 057 | new `tests/e2e/calm-pages.spec.js`; `vendor-trackers.spec.js`, `pricing.spec.js`, `public-copy.test.mjs`; cheaper-app `cli/test/render_changelog.test.js` |
| FR-058, 059 | `workers/account/tests/pages-markup.test.mjs`, `pages-design.test.mjs` |
| FR-070 | new `scripts/test-start-error.js`; `scripts/test-brand.js` |
| FR-071 | `scripts/test-features.js`, `test-analytics.js`, `test-brand.js` |
| FR-072 | `scripts/test-account-welcome.js` |
| FR-073 | 005 T029's own tests |
| FR-074 | `git ls-remote origin` |
| FR-080, 081 | the review document; the pictures' notes |
| FR-082, 083 | `cli/test/plain_reasons.test.js`, `html.test.js`, `peek.test.js`; `tests/e2e/fit.spec.js` |
| FR-084 | `cli/test/html.test.js`, `reports.test.js`, `savings.test.js`; `tests/e2e/compliance.spec.js`, `regression.spec.js` |
| FR-085, 086 | `cli/test/html.test.js`; `tests/e2e/visual.spec.js`, `liveness.spec.js`, `layer-savings.spec.js`, `attribution.spec.js` |
| FR-087 | new `tests/e2e/paper.spec.js`; `cli/test/html.test.js` (print) |
| FR-088 | `tests/e2e/fit.spec.js`, `ui-pattern.spec.js` |
| FR-089 | new `tests/e2e/words.spec.js`; `cli/test/plain_cli_output.test.js` |
| FR-090 | cheaper-desktop `scripts/test-start-error.js` |

## Definition of done

1. Every requirement has a passing test that was seen to fail first, or stands below as an owner step.
2. Each source commit carried its test and document, was on `origin/dev` before its tests ran, and was read back there. Fixes are new commits.
3. The pictures of FR-080 were looked at, and what was seen is written down.
4. `docs/ui/2026-12-24-ui-clutter-review.md` has a status and commit for every ID, N1 to N28 included.
5. The board rows are current, no worktree of this work is left, and the list of what was not verified is written: at least Safari and Firefox, a real phone, screen readers by ear, Windows and Linux, the live site, real traffic.
6. Nothing here is a release. Status after this spec is "on `dev`"; 005 decides the candidate.

## Owner steps and items that are not built here

| # | Item | Why | What unblocks it |
|---|---|---|---|
| G1 | Buying a plan, checkout, any billing field; the fee card (D8) | cheaper-web owns the billing contract and it is not ratified; pricing says "not on sale yet" | 005 T041, T042, then T043 |
| G2 | Plan and usage on the signed-in web page | Plan: as G1, and a test forbids plan words there. Usage: the contract for it is 008's, and its T060 removes today's stored history | 008 T060, T066, T073 |
| G3 | The account link in the header | The service is not deployed; a link would be dead | 005 T092, then `account` on in `site-config.js` |
| G4 | Signed Mac app | Needs an Apple Developer ID. The secrets exist by name in `SIGNING.md` and are read by `release.yml`, step "Build installer (macOS)": `CSC_LINK`, `CSC_KEY_PASSWORD`; and for notarizing either `APPLE_API_KEY_P8` (step "Write Apple API key"), `APPLE_API_KEY_ID`, `APPLE_API_ISSUER`, or `APPLE_ID`, `APPLE_APP_SPECIFIC_PASSWORD`, `APPLE_TEAM_ID` (`buildResources/notarize.js`). The published 0.4.1 file is ad-hoc signed without a ticket (reported by the coordinator, not checked here) | 005 T091, then T030 |
| G5 | Six "a lawyer has not reviewed" notes on the privacy page; any change to the consent text; an objection to its new place (FR-058) | Legal wording | a lawyer |
| G6 | In `app.py`: the fallback page with raw reasons (`:2855`), the page without access (`:1203`), "report.html is missing from this gateway build" (`:1186`), the reason in a refusal (`:2099`), the text in `auth.py:505` | `app.py` and `auth.py` have another owner | that owner applies the plain texts of this spec, or removes the page |
| G7 | `fix/desktop-paid-tier`, `wt/gateway-optimizer`, `wt/gw-safeguards` | frozen, or the owner's decision | board gates |
| G8 | Router decisions; the time features add in shadow (far over 200 ms) | decide-path owner; spec 002 | 002 |
| G9 | The first real Claude conversation through Cheaper | needs the owner's sign-in; the test request got a 403 | 002 T082 |
| G10 | Deploying the site, publishing an installer or the npm package | Public, cannot be undone. Electron 45 needs macOS 13 or newer: on the day such an installer is published the download page must say so and lose its tip for Monterey (`post-download.html:256`), not before | 005, Phase 7 |
| G11 | Texts the gateway writes itself: the acknowledgement (`metrics.py:328`), period notes (`reporting.py`), verdict sentences (`feature_verdict.py:422`), names, summaries and proofs of 351 features (`features.py`; 269 summaries are longer than 160 characters), the basis words of the layers card (tied to `tagline.js`) | Those files have other owners. Here they stand behind an icon, after a plain sentence, or are names | 008 T014 to T016 (`metrics.py`, `reporting.py`), 008 T021 (one sentence per feature), the owner of the savings line |
| G12 | A compact view and a TV layout | The mandate names both; default taken: not in this work | the owner says whether he wants them |
| G13 | Pricing in the header | 005 FR-028 says "once live, and not before". Default taken: off in the header, always in the footer | `pricing` on in `site-config.js`, by 005 T061 |

## Risks

| Risk | Answer |
|---|---|
| Two specs edit one 6,418-line file | T001 books the turn on the board; 009's part lands in small commits; 008 starts from the result |
| A plain sentence says more than is known | The table says what the router looked for, not that a task *is* simple (`router.py:455` warns of exactly that). Reviewer checks each sentence against its writer |
| Moving text behind an icon hides honesty | The visible lines of FR-010, "about" where it stands today, one mark per row, store notices and price warnings stay; tests require them to be **visible**, not only present |
| A test passes on hidden text | Playwright's `toHaveText` reads hidden text too. The changed tests press the icon first and then require visibility |
| New pictures hide a fault | Baselines are redone once, at the end, after each picture was looked at |
| The page grows past its size limit | FR-027; removing the reservation code and repeated chips gives room; measured in every task |

**Way back**: each task is its own commit and can be reverted alone; nothing stored changes; the website's old pages return with a revert before any deploy.

## Not verified

- No test, server or browser was run for this document. Pictures and page heights come from the 2026-12-26 screenshot run; W9, W10 and W16 were judged from code only. That the basis lines fit one line was worked out from Arial's letter widths, not seen.
- Whether the sentences of FR-032 to FR-036 and FR-082 to FR-086 read well to somebody who does not know Cheaper. They were checked against the code that writes the reasons; T011's reviewer and T061's reader judge the words.
- N4's cause; how old Electron versions behave; what is live on the website today.
- Whether every reason branch can be produced by a test without touching `router.py`; if one cannot, T011 lists it as text taken from the source.
- Whether `pricing: off` is what the owner wants once the site is deployed (G13).
- What landed in lane D was read in the log, in three files and in the change to `package.json` and the workflow, not tested.


---

## Addendum 2026-12-26: requirements from the first reading test (T061, round 1)

Source: `docs/ui/2026-12-26-picture-review.md`. A reader who had never seen Cheaper scored the screens 1 to 3 out of 5. Each requirement
below is testable, takes nothing away that a person needs, and adds no claim, price or figure. Same rules as above: display only,
`--json` and CSV byte for byte, original text kept word for word under "Technical details" where a sentence replaces it.

- **FR-091** (finding 1) In the Features tab, every information popup and the evidence drawer shows a plain sentence first. Environment
  variable names, request header names, file paths, document names and field names (`CHEAPER_*`, `x-cheaper-*`, `docs/...`, `basis
  net_cache_estimate`) appear only inside a collapsed "Technical details" part of the same popup, word for word. Test: with every
  popup and drawer open, the part outside "Technical details" has 0 words of `internal_words.json` and 0 underscore names; the
  collapsed part still holds the original text; a planted internal word outside it is caught.
- **FR-092** (finding 3) When a recorded reason has no plain sentence, the short text states the call's outcome, taken from the row's
  `decision` and tiers and true for every case: "Kept the model you asked for.", "Cheaper chose a smaller model.", "Cheaper chose a
  larger model."; only a row with no decision says "No plain reason is available for this call." and then once, not on every row. The
  sentence is added as a reviewed row of FR-032 (T011's rule), in `plain_reasons.js` and all its copies in one commit. Test: no list
  view repeats the generic sentence for rows that have a decision; the corpus still maps 100% of real reasons.
- **FR-093** (finding 9) "Printable report & PDF" opens the real report (`/api/v1/report.html`) and not the legacy page. In the real
  report timestamps read as dates and times a person writes ("22 Nov 2025, 01:47 UTC"), `pday`, "billing SKU", "2xx status" and
  similar are in plain words, and no sentence or table cell is cut at 390 or 1440 px. Test: link target; 0 ISO timestamps and 0
  internal words visible outside "Technical details"; no clipped cell (`scrollWidth <= clientWidth` per cell).
- **FR-094** (finding 7) Abbreviations are spelled out and "withheld" has a plain word: "M | E" reads "Measured | Estimated";
  "n=5 | 14" reads "5 measured, 14 estimated"; "withheld" reads "not shown"; "window(s)" and "call(s)" read as the right
  singular or plural. Test: 0 of these tokens visible; a planted one is caught.
- **FR-095** (findings 4, 6, 11, 12) Monitor and the headline cards say consistent things: a session that is listed is not described
  as "nothing is routing" (say how long ago the last call was); the status dot's colour matches its words; each figure that depends on
  a baseline says which baseline in one sentence; table headings name what the cells hold ("Tokens in / out", "Saved"); a decision
  that is not recorded says so instead of "Unknown"; a bar chart has a key; a date outside this year shows its year. Test: per item.
- **FR-096** (finding 8) At 390 px nothing is cut: the Feature impact table becomes stacked rows (or has a visible scroll cue), chart
  labels are at least 11 px, the Monitor feed uses the full width. Test: `scrollWidth <= clientWidth` and font-size reads in a browser.
- **FR-097** (finding 2) `cheaper features` prints a summary first (how many features, how many are on or active, which need
  attention, what to type for the rest) and only the features that are on or have something to say; the complete list needs
  `--all`. `--json` is unchanged. Test: default output under 80 lines on the demo data; `--all` holds every feature; `--json` byte for byte.
- **FR-098** (findings 5, 11) Every terminal output that shows a time names its time zone once in its header; the day boundary of
  "today" is the same on the dashboard, in `cheaper savings` and in `cheaper reports` or each says which it uses; the asterisk after
  a value has its footnote on screen; no "call(s)"; no backticked commands inside sentences; model names are not cut mid-word.
  Test: per output on the demo data.
- **FR-099** (findings 10, 13) A command printed inside a screen is led in with "Type this in a terminal:"; the feature counts on the
  Features tab and in the terminal use one set of numbers and one sentence that says how they relate (read from the code, not guessed).
  Test: per screen; the two counts agree on the demo data.

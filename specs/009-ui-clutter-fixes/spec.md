# Feature Specification: Plain words and calm screens in the dashboard, command line, website and desktop app

**Feature directory**: `specs/009-ui-clutter-fixes` | **Created**: 2026-12-26

**Status**: Draft, nothing built. The one review at maximum effort that the owner's rule asks for has **not** been run. No source was changed and no test was run for this document.

**Read at** (`origin/dev`, 2026-12-26): cheaper-app `247da5bb`, cheaper-web `84a2c41`, cheaper-desktop `1a7211b`.

**Input**, the owner by voice, 2026-12-26:

> - "Fix everything that still needs fixing."
> - "And make sure that we're following our application development guidelines."
> - "Because also on the cheaper app, I saw on the screenshot that was shown, there's a lot of slop AI text that never supposed to be generated, or any log files that show like slop that no
>   one's going to be able to understand. That's not supposed to be there."

The guidelines are the owner's App Development Mandate, above all its "AI SLOP Avoidance Rule". The screenshot is the Logs tab with the "Partly measured" banner. Build steps: [plan.md](plan.md), [tasks.md](tasks.md). Cross-check: [analysis.md](analysis.md).

## The brief

- **Who**: the owner asked and decides the owner steps below. Affected: everyone who opens the dashboard (browser or desktop window), runs `cheaper logs`, `cheaper monitor` or `cheaper attribution`, or visits the website.
  Builders: `spec-implementer`, one per lane; `test-runner` only runs. Reviewer: a fresh `spec-author-max` pass on this file, once.
- **What**: (1) every routing reason and log line a person can see becomes one plain sentence; (2) long text moves behind one shared info icon; (3) long lists become accordions; (4) tables fit; (5) the open findings of the interface
  review and of the 2026-12-26 screenshots are fixed or handed to a named owner.
- **When**: now, before spec 005 freezes a candidate (005 FR-037 needs the review's findings closed). In the product: on every page load, in every state, in light and dark.
- **Where**: cheaper-app (`cli/assets/gateway/app/dashboard.html`, `report.html`, `cli/src/`, `scripts/render-changelog.js`), cheaper-web (`web/`, `workers/account/src/`), cheaper-desktop (`main.js`, `src/`, `renderer/`, `package.json`).
- **How**: display layer only. One contract for the info icon, the accordion and the colours, built on the parts the dashboard already has. Nothing the gateway records, decides, prices or exports changes.
- **Why**: the banner fills the first phone screen before any number; the "Why" column is cut off mid-word and, for real calls, contains search patterns such as `unambiguous risk term /\b.../`; Features is 59,545 px tall.

### Scope

**In**: the requirements below, their tests, the documents that describe the changed screens, pictures in light and dark.

**Out**: new figures or claims; the savings calculation; any change to what the gateway stores or sends; density modes (seen in the review as absent, not asked for).

**Must not be touched**: `router.py` and the decide path, `app.py`, `cli/src/peek/tagline.js` and its test, `cli/src/peek/classify.js`, `metrics.py`, `store.py`, `reporting.py`; the branches `fix/desktop-paid-tier`, `wt/gateway-optimizer`,
`wt/gw-safeguards`; the shared checkouts of cheaper-web and cheaper-desktop; billing fields and prices; the user's own data; legal wording.

### Who already owns part of this

No task of 005 or 008 on these files has started, by their task lists and the board on 2026-12-26. One writer per file stays the rule (task T001).

| Here | Owned by | What 009 does |
|---|---|---|
| Banner as one line; Features grouped, "On or active" open | 008 FR-021, FR-033, SC-006 | **Delivers them early**, display only. 008 T031 to T033 then build on the result and do not redo it |
| New columns, chosen and used level, plan rule (free plan sees no single switch) | 008 FR-017, FR-018, FR-098 | Nothing. The switches stay as they are until 008 T035 |
| Removal of "vs all-frontier" and "vs your history" | 008 FR-007 | Nothing. Those buttons stay until 008 T031 |
| Current Electron | 005 FR-040, T029 | **Runs T029 as written there**, with its file list and done-test (FR-073) |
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
| D8 free plan fee card | OPEN, unreachable | `:6264`; shows only when the desktop says an upgrade can be bought, which nothing does. Goes to 005 T043 |
| D9 access page | OPEN | `:839` to `:847` |
| D10 tier readiness | OPEN | `:3928` prints "included with paid plans" to everybody |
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
| K1 `renderer/` | OPEN | shipped by `package.json:55`, loaded by nothing (`test-features.js:288` proves it) |
| K2 welcome popup | OPEN | `welcome.js:48`: it drops over the text and cuts a line |
| X1 one token set | PARTIAL | site and account pages share values by copy (`style-tokens.mjs:3`); the filled green is already the same colour in dashboard (`--green`) and site (`--accent2`); `index.html` has its own copy without the newer roles; the desktop welcome uses orange (`welcome.js:25`) |

Counts: D 10 open. W 2 done, 1 partial, 13 open. A 1 open. K 2 open. X 1 partial.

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
| N10 | Desktop error page gives no reason | `main.js:454`; the cause is only in a log file |
| N11 | Pinned Electron cannot run on this Mac | `package-lock.json`: 31.7.7, `package.json:38`: `^31.0.0`. `spctl` said "notarization indicates this code has been revoked" (reported by the screenshot run) |
| N12 | `wt/tray-savings` exists on one disk | three commits, tip `1c32e1b`; absent from `git ls-remote origin` |
| N13 | Newest website changelog entry is 0.4.2 of 2026-08-19 | **not a fault**: npm serves 0.4.2 and the generator leaves "Unreleased" out on purpose |

Also different from the handoff: `git ls-remote` shows a `fix/desktop-paid-tier` branch on the server (`f958c0d`). Whether it equals the local one was not checked; this spec does not touch it.

### Every place where a person reads a reason or a log line

| Place | Today | Where in code |
|---|---|---|
| Dashboard, Logs, "Why" and its tooltip | raw reason, or `classified opus (v3)`, or `no figure claimed: served not in catalog`; cut at 210 px | `dashboard.html:4240`, `:4334`, `:586` |
| Dashboard, Logs, "Source" | icon and name on two or three lines | `:1386`, `:4321` |
| Dashboard, Logs, dollar cells' tooltips | `No figure is claimed: baseline not in catalog` | `:4271` |
| Dashboard, Monitor, "Reason" | raw reason, first 70 characters | `:2732` |
| Dashboard, Reports, Peek | raw reason, first 90 characters | `:3692` |
| Dashboard, Features and Reports evidence | verdict codes ("never on"), stand-down codes ("provider or shape") | `:5280`, `:5593` |
| `cheaper logs --terminal` | `↳ no figure claimed: …`; **no reason at all** | `logs.js:235`. Line 83 builds `why`, which only `--json` prints |
| `cheaper monitor --terminal` | raw reason, first 60 characters; `not priced: 3 non 2xx` | `monitor.js:38,53` |
| `cheaper attribution` | stand-down codes | `attribution_detail.js:57`, `attribution_render.js:147` |
| Start failures | a sentence, then the path of a log file | `gateway.js:797,890,902`, `launch.js:98` |
| Printed report | no reasons. It repeats N2 | `report.html:522` |
| CSV, JSON, `--json` | raw text | stays raw (FR-025) |

`cheaper gateway logs` does not exist (`gateway.js:1569`: start, stop, restart, status, serve, prepare); none is added. The fallback page inside `app.py` (`:2855`) also prints raw reasons; `app.py` has another owner, so it is owner step G6.

Reasons are built from parts joined with `; `, and hold patterns, model names and numbers. Writers: `router.py` (including its Meta and Qwen routes), `app.py:1396`, `:2291` to `:2374`, `fingerprints_gemini.py`, `fingerprints_kimi.py`, an exception text
(`app.py:2080`), and `classify.js` for Peek. Two lists of "no price" codes exist: seven in `store.py:51` and five in `metrics.py` (`estimated_usage`, `non_2xx`, `undatable`, `model_not_in_catalog`, `cache_state_indeterminate`). Features know 98 stand-down codes in
four classes (`skip_reasons.json`).

## User scenarios

### US1 (P1) I understand why a model was used

**Independent test**: feed one row per writer and code; read the table in the browser and in the terminal.

1. **Given** a routed call, **When** I open Logs, **Then** its Why cell holds one whole sentence, such as "Nothing hard was found in the request, so a cheaper model was allowed."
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
- Print: a closed section prints open (the printed page must never drop a section).
- No script on the website: header, footer and all text stay readable.
- Two years in one trend; a trend with one bucket; undated calls.
- Forced colours, reduced motion, 200% zoom, 320 px.
- The desktop log file is missing or unreadable: the general sentence, never an empty page.

## Requirements

### A. One pattern (all surfaces)

- **FR-001 Info icon.** Every info icon MUST meet the contract C1 in plan.md: a real button beside the label, a name for screen readers, `aria-expanded`, and a panel at most 14rem high that scrolls and can be reached by keyboard. In the dashboard Esc closes the panel and the focus goes back to its
  icon. No icon is smaller than 24 by 24 px.
- **FR-002** A panel or accordion MUST stay as the user left it when data refreshes, and a refresh that changes nothing MUST NOT touch the page.
- **FR-003 Accordion.** A view with more than one screen of sections MUST use the contract C2 with only the first section open. Closed sections print open. The state is not remembered between visits, apart from filters that are remembered today.
- **FR-004 Buttons.** A row or section with more than two buttons MUST show icons with tooltips and names. Tabs, on/off choices and the exceptions listed below are not counted.
- **FR-005 Tokens.** The roles in C3 MUST have one value per theme in one file, and a test per repository MUST fail when a surface differs. Text contrast is at least 4.5 to 1, edges and focus rings 3 to 1, in both themes.
- **FR-006** No visible paragraph outside a panel, a table cell, a document page (C1 lists them) or a legal text may be longer than 160 characters.

### B. The dashboard

- **FR-010 Basis line.** The banner MUST show exactly one of these texts, always visible, on every tab, on one line from 390 px up and at most two lines at 320 px:

  | Basis | Visible line |
  |---|---|
  | `measured` | **Measured.** Based on provider-reported usage. |
  | `mixed` | **Partly measured.** "About" marks an estimate. |
  | `unmeasured` | **Not measured.** "About" marks every estimate. |
  | unknown | **Basis unknown.** Update and restart Cheaper. |
  | `none` | **No dollar figure is claimed.** No priced calls. |

- **FR-011** Today's full explanation MUST stand behind the icon on that line, unchanged in meaning: the reason, the gateway's own acknowledgement word for word, and the note about $0.00 rows. Only the counts change (N2): for `mixed` and `unmeasured` it says "N of M recorded calls carried usage the
  provider reported", with `measured_calls` of `examined_calls`; if either is missing, the clause is left out. The same correction goes into `report.html`.
- **FR-012** The line MUST NOT move the page when data arrives: layout shift stays under 0.1 in both font tests. The measured reservation of the tallest text goes away.
- **FR-013 Logs.** From 1200 px up (a first value, not tried: today the table is cut at 1440; T022 may raise it and writes the value here) every column MUST be fully visible without scrolling sideways; below that each call is a card with labelled values. Source is icon and name on one line. Why wraps and is never cut. Basis and Grain stay visible beside the figures at every width.
- **FR-014 Reports, savings by period.** Nothing is cut off at 390, 940, 1280 or 1440 px. The exact start and end of each window stay visible, under the period's name. A partly covered period keeps **one** visible mark in its own row ("Partly covered"), with the sentence behind the icon.
- **FR-015 Trend.** Each axis MUST show the year at its first label and at each change of year; months read "Dec 2026".
- **FR-016 Features, groups.** Rows with the same group name MUST be in one accordion, whatever their order in the data. "On or active" comes first and is the only one open: features that are on, watch, or applied at least once in the chosen period. The others show name and count. "Not wired yet" is last.
- **FR-017 Features, rows.** A row shows name, info icon, the switch it has today and one evidence button. Calls seen, risk, grades and hints appear in the row only when there is something to report; otherwise in the evidence drawer. A closed group puts no rows in the page. A group shows 25 rows, then "Show more".
- **FR-018 Features, search.** One search field filters by name and summary, opens the groups with hits, says how many were found, and works by keyboard. Of today's eight filters, "Show" stays visible and the others go into a closed "More filters" section. Links to one feature (`#features?f=<id>`) still open it.
- **FR-019 Height.** With at most ten features on: Features at most 3,000 px at 1280 px wide and 5,000 px at 390; Reports at most 4,000 px at 1280.
- **FR-020 Reports.** Every block is an accordion section, "Savings by period" open. "Feature impact" lists features with at least one call seen; the rest behind "Show all (N)".
- **FR-021 Inline explanations.** The texts in D4 go behind icons. In Monitor one line stays visible: "Only chats sent through this gateway appear here."; the reason and the command stand behind its icon.
- **FR-022 One set of figures.** "Requests intercepted", "Models changed" and "Reasoning-reduction opportunities" leave the top row. The number of changed models moves to the heading of "Where routing moved a model". The cards in `#statCards` keep their order and labels. The panels under them become accordion sections, "Savings
  breakdown" open.
- **FR-023** "Tier migration readiness" MUST NOT be in the page unless it has scores to show. The words "paid plans" leave the page (005 FR-026).
- **FR-024 Header.** Theme, GitHub and Love are icons with tooltips. On a phone the tabs are one row that scrolls and shows a cue; the figure cards stand two in a row. The access page shows its title, the command and an info icon.
- **FR-025 Raw text stays available.** Files, `--json` and `/api/v1/*` MUST be byte for byte as before. The Logs search still searches the raw text on the server, so its hint says "model or chat" and no longer "reason".
- **FR-026** The spent bar in "Savings by requested effort" MUST stand on the same base line as the saved bar.
- **FR-027** The page MUST stay inside its present size limits (`perf.spec.js`: 340 KB code, 480 KB page). The limits are not raised.

### C. Plain reasons

- **FR-030** One function MUST turn a row into `{short, details}`: `short` is one sentence of at most 90 characters; `details` is a list of plain sentences. It never changes, stores or sends the raw text.
- **FR-031** No text it returns may hold: a slash-delimited pattern, a backslash, an underscore, a semicolon list, a version such as `v3`, the words haiku, sonnet, opus, tier, passthrough, triage, floor, SKU or cap, an environment variable, or an exception text.
- **FR-032** The mapping MUST follow this table, top to bottom; the first match gives `short`, all matches give `details`. Outcomes stand above causes on purpose: a hard request that was passed on unchanged reads "Kept", with the cause in the details.

  | # | A part of the reason that contains | `short` |
  |---|---|---|
  | 1 | `cross-vendor substitution refused`; `family, not Google` | Kept: Cheaper does not swap one company's model for another's. |
  | 2 | `is a Kimi K2-series model` (with status 410) | Not sent: the company has retired this model. |
  | 3 | `; refused: ` | Not sent: your plan does not allow this request. |
  | 4 | `is both cheaper` (after "no … model" or "no … route"); `is not provably cheaper`; `costs $… > requested` | Kept: no cheaper model was strong enough for this request. |
  | 5 | `meta_fallback: quota exhausted on` | Your quota ran out, so another company's model answered, as your settings allow. |
  | 6 | `pinned to the cheapest live provider` | Same model, sent to the cheapest company that offers it. |
  | 7 | `falling back to sequential` | Google's Orchestrator was not available, so a Gemini model was used. |
  | 8 | `passthrough`; `nothing to substitute`; `kept as requested`; `upgrades are disabled -- kept` | Kept: sent to the model you asked for, unchanged. |
  | 9 | `request names the Orchestrator` | Kept: you asked for Google's Orchestrator. |
  | 10 | `caller-supplied task class` | Your tool named the kind of task, and Cheaper chose a model for it. |
  | 11 | `capped to requested` | The request looked bigger, but Cheaper never goes above the model you asked for. |
  | 12 | `auto-escalate:`; `risk vocabulary`; `planning cue /` | Hard or risky request, so only strong models were considered. |
  | 13 | `no escalation signal matched`; `simple/short request`; `low-stakes request`; `no risk/planning/repo-wide cue` | Nothing hard was found in the request, so a cheaper model was allowed. |
  | 14 | `moderate task signals`; `moderate signals (`; `repo-wide cue /` | Medium-size task, so a mid-range model was allowed. |
  | 15 | `cheap-model triage verdict` | A quick check by a small model decided which size of model to use. |
  | 16 | `kimi-k3` | Chosen by Cheaper's rules for Kimi models. |

  T011 may add a row when the list of FR-037 finds a reason that none of these covers; a reviewer reads it beside the code that writes it, and the row is added here in the same commit. The general sentence of FR-035 never counts as cover.
  Only in `details`: `is cheapest of` → "Sent to the cheapest company that offers the model."; `raised to min_tier` → "Raised to the lowest size your settings allow."; `dollar ceiling` → "Lowered so that it costs no more than the model you asked for."; `success_bias advice` → "Moved one step down on the advice of a Cheaper
  feature."; `effort` … → "The reasoning level was adjusted for this model."; `input tokens exceed` → "The request is too long for the cheaper model."; `openrouter slug`, `served on`, `is never selected` → nothing.
- **FR-033** Rows without a reason but with a stored class (estimates from chat files): haiku → "From your chat history: nothing hard was found in the request."; sonnet → "From your chat history: a medium-size task."; opus → "From your chat history: a hard or risky request."
- **FR-034** "No price" codes: `non_2xx` → "No price: the call did not succeed."; `undated`, `undatable` → "No price: the call has no usable date."; `served_not_in_catalog`, `model_not_in_catalog` → "No price: this model is not in the price list."; `baseline_not_in_catalog` → "No price: the model you asked for is not in
  the price list."; `no_baseline` → "No comparison: the model you asked for is not known."; `cost_unavailable` → "No price: the price list gave no figure for this call."; `cache_state_indeterminate` → "No price: the model change makes the cache cost unknowable."; `estimated_usage` → "No price: the provider did not report the
  tokens."; any other → "No price for this call."
- **FR-035** Nothing matches: "Cheaper has no plain explanation for this call.", details "The exact text is in the CSV and JSON export." No reason at all: "No reason was recorded." An exception text takes this way too, except the retired-model text of row 2.
- **FR-036** Stand-down codes are shown by class: plumbing → "Cheaper could not use it on this kind of request"; workload → "Nothing in the request for it to work on"; error → "It failed and was skipped"; any other → "Other reason". Counts of one class are added. The verdict chip shows its family only; the gateway's own
  sentence stands behind the icon.
- **FR-037** Coverage: a list made from the writers themselves MUST hold at least one reason for every branch of every writer named above, and every "no price" code and class. A test fails when an entry has no plain text of its own, or when a new branch or code is missing from the list.
- **FR-038** The dashboard and the command line MUST give the same words (one source file, a copy in the page between markers, a test that compares them byte for byte).

### D. The command line

- **FR-040** `cheaper logs --terminal` prints the plain reason under each row, and the "no price" sentence instead of the code.
- **FR-041** `cheaper monitor --terminal` prints plain reasons and names the unpriced groups in words.
- **FR-042** `cheaper attribution` prints the classes of FR-036.
- **FR-043** Every message that names a log file MUST first say in one sentence what happened and what to do. No command prints the content of a log file.

### E. The website

- **FR-050 One header and footer.** All 23 pages MUST carry the same header and footer, made by one script from one source, present without JavaScript, `method.html` and `index.html` included. Links: Docs, Tools, Trackers, Compare, How we measure, Changelog. GitHub and Love stay icons. "Compare" goes to `compare/ccusage.html`, as today. In the footer the nine trackers and the comparisons each stand in one closed list, so every page stays reachable.
- **FR-051 Switched links.** `web/js/site-config.js` holds `pricing` and `account`. Both start **off**: nothing is shown. Switched on, Pricing is a link and Account an icon button with the tooltip "Account" and that name. `account` may be switched on only by the owner, once the account service answers (005 FR-028). Pages that link to Pricing in their text
  keep that link.
- **FR-052 Phone.** Below 821 px the links are behind one menu button that works with keyboard and touch; without JavaScript they stay visible.
- **FR-053 Home page.** The theme and Love buttons look the same as on every other page, and the page's own colour values equal the token file. It stays one file without `style.css`, as its comment says.
- **FR-054 Trackers.** One line under the title with an info icon; then the calculator; then vendor facts, chart and sample as closed sections. Each card's source line is behind an icon. The two Qwen blocks are one. The settings panel is shown only in the views it acts on, never faded. The filled and unfilled parts of a slider have 3 to 1 contrast against
  the card in both themes. Every input has a name.
- **FR-055 Long pages.** `method.html` and the changelog are accordions with the first section open. Links to a heading open its section. The changelog's come from `render-changelog.js`: one section per version, dates visible.
- **FR-056 Comparison pages.** The editor's sentence goes from all three. On a phone no word is broken inside; check and dash marks carry text for screen readers. `before publishing` joins the forbidden phrases.
- **FR-057 Other pages.** The Copy button never covers a command. Download: three systems as icon choices with names, then type and processor in one selection; the reason for the warning behind an icon. Love: one star and one sponsor button. Admin: lead and token note behind icons. Pricing: the "Your number" card is hidden when it has no number, and one line says
  how to see it.
- **FR-058 Sign-up.** The consent notice stays word for word and visible, and moves between the password field and the button, so the fields come first on a phone.
- **FR-059** The account pages and `admin.html` use the primary button role of C3. The marketing pages keep their black and cream call-to-action (named exception).

### F. The desktop app

- **FR-070 Error page.** It MUST name one of these causes, from what the app knows, never from the log's text: Python is missing; Cheaper's parts could not be installed; another program uses the port; the gateway stopped right after starting; it is still starting. Each has one next step. Retry stays. The path of the log file is behind an info icon.
- **FR-071** `renderer/` is deleted with the tests that only test it. The tests that prove "the window shows the dashboard and never `loadFile`" stay and must still pass (008 FR-024).
- **FR-072** The welcome page's panel opens in the flow, below the text and above the buttons, covers nothing and shows whole lines. Its colours follow C3.
- **FR-073 Electron.** 005 T029, unchanged: a version its makers support on that day, and a build tool that supports it. Its rule stays in force: **nobody installs with scripts, starts or builds Electron on this Mac**; GitHub's machines do.
- **FR-074** The branch `wt/tray-savings` is pushed as `rescue/tray-savings-2026-12-15` and **not** merged. Reason: 008 rebuilds the figure without a popover, the branch is 45 commits behind, and its popover page would break the `loadFile` test.

### G. Proof

- **FR-080** Every changed screen has pictures at 390, 940 (dashboard) and 1440 px, light and dark, that somebody other than the author looked at. Pictures use seeded data.
- **FR-081** The review document gets a status column with the commit for each ID.

## Where the mandate gives way

| Rule | Exception | Reason |
|---|---|---|
| Long text behind an icon | The basis line stays visible on every tab | An honest figure needs its basis beside it; a hidden warning teaches nothing |
| | The sign-up consent notice, the privacy page | Consent and legal text must be seen |
| | One mark per partly covered period; the Monitor line | The figure would mislead without it |
| | The printed report | Paper has no icons to press. Its method text stays |
| Icons instead of more than two buttons | Desktop welcome (Create account, Log in, Skip) and waiting page; Connect page | A first decision needs words |
| | Off, Shadow, On; Speed, Balanced, Quality; tabs | Choices of one value, not actions |
| Esc closes the panel | Account pages and desktop welcome | They run without scripts by design (`<details>`). Enter, Space and touch work; Esc does not. The rule about scripts is a security rule and wins |
| One primary button | Marketing call-to-action stays black or cream | Existing brand choice |
| Normal and compact view | Not built | Not asked for; nothing in the product has it |

## What it does for each pillar

- **Speed**: closed groups put no rows in the page; one line replaces a measured reservation; size limits stay. LCP, INP and CLS: only CLS is measured today; the others are `unverified` until T060.
- **Reliability**: unknown reasons, old gateways and missing files each have a text; an open panel survives refreshes.
- **Convenience**: search, deep links and remembered filters; the desktop error says what to do.
- **Consistency**: one icon, one accordion, one token file, one set of words for browser and terminal.
- **Redundancy**: N/A, no stored data or service changes. Backend pillars: N/A, no route, record or decision changes.

## Acceptance criteria (success criteria)

- **SC-001** 100% of the collected reasons and codes give their own plain text; 0 hold a forbidden word (FR-031); a planted raw reason and a planted new branch are caught.
- **SC-002** On all five basis states and five tabs, the visible line is one of the five texts, one line high at 390 px; the whole explanation is visible after one press; 0 cases of "N of N" next to "Partly".
- **SC-003** At 390, 940, 1280 and 1440 px, 0 cut-off cells in Logs and Reports, measured on the tables themselves (the present check skips scrolling boxes), with a planted wide cell that is caught.
- **SC-004** On a phone (390 by 844) the Saved card is fully on the first screen.
- **SC-005** The heights of FR-019 hold; a group with 177 rows opens in under 200 ms.
- **SC-006** Layout shift under 0.1 in both font tests; code under 340 KB and page under 480 KB.
- **SC-007** Every info icon opens and closes with Enter, Space and touch; in the dashboard Esc closes it and focus returns; axe finds no serious fault in light and dark.
- **SC-008** An open panel is still open, focused and at the same scroll position after three refreshes.
- **SC-009** 23 of 23 pages have the same header and footer; with JavaScript off all links are visible; 0 links to an account while its switch is off.
- **SC-010** 0 unnamed inputs on the website; 0 visible paragraphs over 160 characters outside the exceptions.
- **SC-011** Five made-up start failures give five different sentences on the desktop error page; none shows text from the log.
- **SC-012** `git ls-remote` shows `1c32e1b` under the rescue name; the three-system run of 005 T029 is green.
- **SC-013** Exports and `--json` are byte for byte the same before and after on the seeded store.

## Which test proves what

Each is written first and seen to fail on `247da5bb`, `84a2c41` or `1a7211b`.

| Requirements | Test |
|---|---|
| FR-001, 002, 003 | new `tests/e2e/ui-pattern.spec.js`; new `cli/test/ui_pattern.test.js` |
| FR-005 | new `cli/test/ui_tokens.test.js`; cheaper-web new `tests/unit/ui-tokens.test.mjs`; cheaper-desktop `scripts/test-account-welcome.js` |
| FR-004, 006, 021, 022, 024 | `tests/e2e/ui-pattern.spec.js` |
| FR-010 to 012 | `cli/test/html.test.js` (basis tests), `tests/e2e/liveness.spec.js`, `tests/e2e/visual.spec.js`, `tests/e2e/perf.spec.js`; new `cli/test/report_basis_counts.test.js` |
| FR-013 to 015, 026 | new `tests/e2e/fit.spec.js`; `cli/test/html.test.js` (trend) |
| FR-016 to 020 | new `cli/test/features_groups.test.js`; `tests/e2e/attribution.spec.js`; new `tests/e2e/features-tab.spec.js` |
| FR-023 | `cli/test/html.test.js` (readiness), `tests/e2e/analytics.spec.js`, `analytics-real.spec.js` |
| FR-025 | new `cli/test/raw_reason_kept.test.js` |
| FR-027 | `tests/e2e/perf.spec.js` (exists) |
| FR-030 to 038 | new `cli/test/plain_reasons.test.js`; new `cli/assets/gateway/tests/test_reason_corpus.py` |
| FR-040 to 043 | new `cli/test/plain_cli_output.test.js`; `cli/test/monitor.test.js`, `peek.test.js`, `brand_cli_cells.test.js` |
| FR-050 to 053 | new `tests/unit/chrome-sync.test.mjs`; new `tests/e2e/nav.spec.js`; `layout-contract.spec.js` |
| FR-054 to 057 | new `tests/e2e/calm-pages.spec.js`; `vendor-trackers.spec.js`, `pricing.spec.js`, `public-copy.test.mjs`; cheaper-app `cli/test/changelog_render.test.js` or the test that covers the renderer today |
| FR-058, 059 | `workers/account/tests/pages-markup.test.mjs`, `pages-design.test.mjs` |
| FR-070 | new `scripts/test-start-error.js`; `scripts/test-brand.js` |
| FR-071 | `scripts/test-features.js`, `test-analytics.js`, `test-brand.js` |
| FR-072 | `scripts/test-account-welcome.js` |
| FR-073 | 005 T029's own tests |
| FR-074 | `git ls-remote origin` |
| FR-080, 081 | the review document; the pictures' notes |

## Definition of done

1. Every requirement has a passing test that was seen to fail first, or stands below as an owner step.
2. Each source commit carried its test and document, was on `origin/dev` before its tests ran, and was read back there. Fixes are new commits.
3. The pictures of FR-080 were looked at, and what was seen is written down.
4. `docs/ui/2026-12-24-ui-clutter-review.md` has a status and commit for every ID, N1 to N13 included.
5. The board rows are current, no worktree of this work is left, and the list of what was not verified is written: at least Safari and Firefox, a real phone, screen readers by ear, Windows and Linux, the live site, real traffic.
6. Nothing here is a release. Status after this spec is "on `dev`"; 005 decides the candidate.

## Owner steps and items that are not built here

| # | Item | Why | What unblocks it |
|---|---|---|---|
| G1 | Buying a plan, checkout, any billing field; the fee card (D8) | cheaper-web owns the billing contract and it is not ratified; pricing says "not on sale yet" | 005 T041, T042, then T043 |
| G2 | Plan and usage on the signed-in web page | Plan: as G1, and a test forbids plan words there. Usage: the contract for it is 008's, and its T060 removes today's stored history | 008 T060, T066, T073 |
| G3 | The account link in the header | The service is not deployed; a link would be dead | 005 T092, then `account` on in `site-config.js` |
| G4 | Signed Mac app | Needs an Apple Developer ID. The secrets exist by name in `SIGNING.md` and are read by `release.yml`, step "Build installer (macOS)": `CSC_LINK`, `CSC_KEY_PASSWORD`; and for notarizing either `APPLE_API_KEY_P8` (step "Write Apple API key"), `APPLE_API_KEY_ID`, `APPLE_API_ISSUER`, or
  `APPLE_ID`, `APPLE_APP_SPECIFIC_PASSWORD`, `APPLE_TEAM_ID` (`buildResources/notarize.js`). The published 0.4.1 file is ad-hoc signed without a ticket (reported by the coordinator, not checked here) | 005 T091, then T030 |
| G5 | Six "a lawyer has not reviewed" notes on the privacy page; any change to the consent text | Legal wording | a lawyer |
| G6 | The fallback page in `app.py` that prints raw reasons | `app.py` has another owner | that owner applies the plain text, or removes the page |
| G7 | `fix/desktop-paid-tier`, `wt/gateway-optimizer`, `wt/gw-safeguards` | frozen, or the owner's decision | board gates |
| G8 | Router decisions; the time features add in shadow (far over 200 ms) | decide-path owner; spec 002 | 002 |
| G9 | The first real Claude conversation through Cheaper | needs the owner's sign-in; the test request got a 403 | 002 T082 |
| G10 | Deploying the site, publishing an installer or the npm package | public, cannot be undone | 005, Phase 7 |

## Risks

| Risk | Answer |
|---|---|
| Two specs edit one 6,418-line file | T001 books the turn on the board; 009's part lands in small commits; 008 starts from the result |
| A plain sentence says more than is known | The table says what the router looked for, not that a task *is* simple (`router.py:455` warns of exactly that). Reviewer checks each sentence against its writer |
| Moving text behind an icon hides honesty | Five visible lines, "about" before each figure and one mark per row stay; tests require them to be **visible**, not only present |
| A test passes on hidden text | Playwright's `toHaveText` reads hidden text too. The changed tests press the icon first and then require visibility |
| New pictures hide a fault | Baselines are redone once, at the end, after each picture was looked at |
| The page grows past its size limit | FR-027; removing the reservation code and repeated chips gives room; measured in every task |

**Way back**: each task is its own commit and can be reverted alone; nothing stored changes; the website's old pages return with a revert before any deploy.

## Not verified

- No test, server or browser was run for this document. Pictures and page heights come from the 2026-12-26 screenshot run; W9, W10 and W16 were judged from code only.
- N4's cause; how old Electron versions behave; what is live on the website today.
- Whether every reason branch can be produced by a test without touching `router.py`; if one cannot, T011 lists it as text taken from the source.
- Whether `pricing: off` is what the owner wants once the site is deployed; it follows 005 FR-028.

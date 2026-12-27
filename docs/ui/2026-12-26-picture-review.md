# Reading test, round 1: what a first-time reader could not understand (2026-12-26)

Spec 009, task T061 (FR-080). A reader who had never seen Cheaper, given no code, no spec and no explanation, looked at the demo
gateway (made-up data, closed-port upstream, no real data) at cheaper-app `origin/dev` `4f3b8120`: the five dashboard tabs at 1440x900 and
390x844 in light and dark, the printable report, and the plain text of five terminal commands (`cheaper logs --terminal`,
`reports --terminal`, `savings`, `features`, `gateway status`). The reader's own words are quoted; where this page adds a
reading of its own it says so.

Not covered: the website and the desktop screens (their reading test follows when lane C part 2 is landed); Account and Upgrade
(hidden); hover text; phone dark mode beyond the tops of the tabs; the 177-row, 42-row and other Features groups, which were
not opened.

## Scores (1 to 5: "a normal person could understand this")

| Screen or file | Score | Worst problem, in the reader's words |
|---|---|---|
| Dashboard tab | 3 | Headline says saved, one toggle says overspent |
| Reports tab | 2 | "withheld", "Partly covered", "M \| E", "n=5 \| 14" |
| Logs tab | 2 | One sentence repeated on every row |
| Monitor tab | 3 | Says nothing is routing, yet shows a live session |
| Features tab | 2 | "i" popups are file paths and variable names |
| Printable report (`/report`) | 3 | Calls itself "Legacy view"; "3 of 6" vs "4" |
| Full report (`/api/v1/report.html`) | 2 | ISO timestamps; a table and a sentence cut off |
| `logs --terminal` | 3 | Same sentence under every row; no time zone |
| `reports --terminal` | 2 | "withheld", "call(s)", a backticked command |
| `savings` | 3 | The same "Partly covered" block four times |
| `features` | 1 | 351 near-identical entries (718 lines) |
| `gateway status` | 2 | "stopped" while the dashboard says connected |

What reads well, quoted by the reader: "This is not an invoice, only an estimate at list prices." / "Each call is priced twice ... The
difference is the saving." / "More than a fifth of the tokens could not be priced, so no amount is given." The savings-profile
cards are clear, dark-mode contrast measured fine, and the phone dashboard cards are readable.

## Findings and what is done about each

| # | Finding (reader) | Disposition |
|---|---|---|
| 1 | Features "i" popups show `CHEAPER_LAYERS_DISABLE`, `x-cheaper-layers-off`, a docs path, "basis net_cache_estimate" | **Fix: T068** (FR-091). This is the "Technical details" regrouping that FR-086 left undone in lane A part 3. |
| 2 | `cheaper features`: 718 lines, "Off. Turn on shadow to learn." 329 times | **Fix: T074** (FR-097): a summary first; the long list only on request; `--json` unchanged. |
| 3 | "Cheaper has no plain explanation for this call." on 5 Logs rows and all 6 Monitor rows | **Fix: T069** (FR-092): when the cause is unknown, say what the call's outcome was (kept, a smaller model, a larger one), which is true for every case. Reading of this page: the demo rows carry made-up reasons ("simple lookup") that the router never writes; the 116 real router reasons all map to a plain sentence (lane B), so real rows are better than the demo. The repeated generic sentence is still wrong: it says nothing. |
| 4 | Monitor: "Nothing is routing through the gateway right now" above a session with 6 calls; red dot beside "connected" | **Fix: T072** (FR-095). The `gateway: stopped` of `gateway status` is NOT a product finding: this page's capture ran the command with the demo gateway's home folder, where no process record exists. |
| 5 | "Today" shows different numbers on three surfaces; the terminal shows 02:37, the Logs tab "Dec 26, 18:37"; the terminal never names a time zone | **Fix: T075** (FR-098): the zone is named in every terminal output; if the terminal's day boundary differs from the dashboard's, align it or say which one it uses (to be decided from the code, not assumed). |
| 6 | "vs all-frontier": "you spent $0.75 MORE ..." right below "SAVED about $0.75" | **Fix: T072**: say in one sentence which baseline each figure uses. Not a number error: the two baselines differ. |
| 7 | "withheld", "Partly covered", "Legacy (pre-store) $4.92", "1 window(s) above withhold their dollars", "EVENTS M \| E", "n=5 \| 14" | **Fix: T071** (FR-094): spell out the abbreviations; plain words for "withheld". |
| 8 | Cut off: Feature impact table (491 px in a 332 px box on a phone), full report clips "SPENT (ES..." and "a route that cost mo", trend labels 8.8 px | **Fix: T073** (FR-096) and T070. Known leftover of lane A part 2. |
| 9 | "Printable report & PDF" says "print-ready page with the full method"; it opens a "Legacy view" that points elsewhere. The real report shows "backfilled 2025-11-22T01:47:37.564000Z", "pday", "billing SKU", "2xx status" | **Fix: T070** (FR-093): link straight to the real report; readable dates; plain words for the rest (original text stays under "Technical details"). |
| 10 | Commands inside screens ("Run `cheaper peek`", `cheaper update`, `export ANTHROPIC_BASE_URL=...`): "I'd not know where to type them" | **Fix: T076** (FR-099): lead in with "Type this in a terminal:". |
| 11 | Unlabelled symbols: lock icons, "none*" with no footnote, "Δ $", "40k / 3k" with no heading, "Unknown" on a row that shows a model, eye and bar-chart buttons, bars in "Savings by tool" with no key | **Fix: T072, T075**: headings, a footnote, a key. The icon buttons keep their names and tooltips (the mandate prefers icons for more than two buttons). |
| 12 | Older Logs dates have no year | **Fix: T072**: show the year when it is not this year. |
| 13 | Counts disagree: "351 features, 350 off or not wired, 19 not connected" (terminal) vs "332 wired", "Not wired yet 13" (tab) | **Fix: T076**: one set of numbers with one sentence saying how they relate (to be read from the code, not guessed). |

## Not verified by this round

The reader ran one script that hung because the browser pane was hidden; it navigated away and did not verify the script changed
nothing (it only opened collapsed headers, no switch was pressed). It opened `/api/v1/report.html` only because `/report` sent it
there. A second reading test follows the fixes (T077) and is the check that this table's scores moved.

## Rounds 2 and 3 (2026-12-26 to 2026-12-27)

Same brief each time: a reader who had never seen Cheaper, the demo gateway with made-up data and a closed-port upstream, the five tabs,
the printable report and the plain text of the terminal commands. The scores below are the readers' (1 to 5), copied from the lane
reports and the notes in `docs/ui/2026-12-26-dashboard-calm-screens.md`; the readers' sessions themselves are not kept in the repository.
A dash means that round did not score it.

| Screen or file | Round 1 | Round 2 | Round 3 |
|---|---|---|---|
| Dashboard tab | 3 | 3 | 3 |
| Reports tab | 2 | 2 | 2 |
| Logs tab | 2 | 3 | 4 |
| Monitor tab | 3 | 2 | 3 |
| Features tab | 2 | 1 | 2 |
| Printable report | 3 | 2 | 2 |
| `logs --terminal` | 3 | 3 | 3 |
| `reports --terminal` | 2 | 2 | 2 |
| `savings` | 3 | 2 | 2 |
| `features` | 1 | 3 | 3 |
| `gateway status` | 2 | - | 2 |

**What is not measured.** Round 3 was read before the last two fix waves: the figure and terminal wording that came with it were in
the build the reader saw, but the 12 browser fixes of `c125eab1` and the `gateway status` health probe (`1f45732c`) came after it. No
reader has scored the build that is now installed. Only Logs scores 4; nothing scores 5. The website pages and the desktop screens were
never given to a reader (no pictures were taken of them for this review).

**Round 2 findings and what was done** (fixes T079 to T081, `fd027191`, `a8760f1d`, `4643d9b1`): the savings-profile explanation box cut its
last lines, a feature in Shadow read as "on", the `none*` cell had no footnote, the register was cut at 1440 px, the trend axis had no
year, the trend with too few points reserved an empty box, the Monitor list contradicted the chat list, the zero-price sentence said
"register". All fixed and read in a real browser (the note lists each). Not a fix: the Features names, which stay developer-style
(owner item, spec 008 T021).

**Round 3 findings and what was done** (T082 to T084, `fe423a19`, `8d6770ee`, `548aeac1`):

| Reader's worst finding | Disposition |
|---|---|
| The money and count figures (saved, estimated, lifetime) differ across screens and do not say why | A read-only audit found each difference to be a different scope or time zone (this gateway's calls against all sources; the browser's zone against UTC; the day the gateway noted). Labels added on every screen (T082). Two real defects came out of it: the all-frontier baseline priced cache tokens differently (fixed in `0a3c28b6`, T093), and the printable report's total against Lifetime on the Reports tab (labelled, not changed: the report adds only the periods that show dollars). |
| Features names read like source code | Not fixed here: spec 008 T021 (owner). |
| "No plain reason is available for this call." | Kept on purpose: it appears only when a call has neither a reason nor a decision, it is pinned in three copies and a test, and a different sentence is the owner's choice. |
| The lock beside Basis and Grain has its sentence in a `title` only | Not changed: no room in the page's size budget (about 220 bytes needed; 0.05 KB of code left under its 340 KB limit). |
| No profile card looks selected while the savings-profile switch is off | By design (the default applies nothing until the switch is on); the status line says "Balanced (default)". |
| Feature impact empty, phone tab row cut, dark native controls in light, black square, report not following the theme | Fixed (T083). |
| `gateway status` said "stopped" for a healthy gateway | Fixed after round 3 (`1f45732c`, T094); not read by a reader. |

The full record, with every open item and its owner, is `docs/ui/2026-12-26-spec-009-close-out.md`.

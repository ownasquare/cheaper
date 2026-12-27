# Spec 009 close-out: what is done, what is not, what was checked where (2026-12-27)

Spec 009, "Plain words and calm screens" (`specs/009-ui-clutter-fixes/`). This page is the record the owner reads to learn what is really
done. It was written from the git history of cheaper-app, cheaper-web and cheaper-desktop, the notes the lanes wrote, and GitHub's run
logs, each re-read at the close-out. Where a statement is a lane's report that I did not re-run, it says "reported by the writer".

The owner's words (voice, 2026-12-26): fix everything that still needs fixing; follow the application development guidelines; there is
slop AI text, and log lines no one can understand, that were never meant to be there.

**The rule used for every tick in `specs/009-ui-clutter-fixes/tasks.md`:** a row is ticked only with a commit that is on origin/dev
(checked with `git merge-base --is-ancestor`, and for the other two repositories with GitHub's compare API), a test result that covers it,
and, where the row asks for a real-browser picture, the note that holds it. Everything else stays open with its reason written under it.
No file of the product, no test and no page was changed by this close-out.

## (a) What is done, with evidence

**Counts.** Of the 49 rows in the first part of the list, 35 are ticked and 14 are open (T063 was closed after this page was first written). 13 rows were added at the end for work that was
done under note numbers without a row (T078 to T084, T092 to T097); all 13 are done. 48 rows ticked in all.

**The one run that carries the browser evidence.** GitHub's Linux run 52070275753 on `f1379787` finished `completed success` with every
step green: the CLI node suite with the parity gates, the gateway pytest (15926 passed, 2 skipped, 6 xfailed), and the Playwright suite
(1084 passed, 0 failed, 62 skipped, 23.3 minutes; projects `desktop-dark`, `desktop-light`, `tablet`, `mobile`, `a11y`, `mutating`; passes
per spec file read from the log, for example `ui-pattern` 100, `journey` 95, `liveness` 75, `fit` 75, `words` 45, `features-tab` 30). It
is the first full green of the Playwright suite. The runs before it: `fcf6e98f` (42 failures in 10 tests), `1416f2ee` (50 failures in 12
tests). All the page files of the tip `4f76fbbf` are identical to `f1379787`; the tip changed `cli/src/gateway.js` and docs only.

**The tip's own run, 52071201464 on `4f76fbbf`.** Read at 07:31 UTC on 2026-12-27: `in_progress`. The CLI step, the three parity gates
and the gateway pytest were green; the Playwright step was still running. Its final conclusion is therefore not known to this page; read it
with `gh run view 52071201464 --repo ownasquare/cheaper --json status,conclusion`.

By part of the work (the evidence per row is under each row of the list):

| Part | Done | Where the evidence is |
|---|---|---|
| Plain reasons, the list of real reasons (T010, T011) | 116 real or typed reasons each with its own plain sentence; 9 of 9 corpus tests, 64 of 64 JS tests | `docs/ui/2026-12-26-plain-reasons.md` |
| Terminal commands in words (T012 to T015, T074, T075, T084, T094) | logs, monitor, features, reports, savings, start messages, changelog sections, `gateway status` probe | `docs/cli/plain-words.md`; node runs on the FMP; CLI step of the Linux run |
| The dashboard (T020 to T027, T062, T064 to T066, T068 to T076, T079 to T083, T095) | one info icon pattern, the basis line, accordion Reports and Features, period marks, price line, plain Logs and Monitor, no internal word on any display, the figure labels, phone fit | `docs/ui/2026-12-26-dashboard-calm-screens.md` and its five part notes; Linux Playwright run |
| The printable report (T070, T071, part 6) | real-report link, plain stamps, spelled-out abbreviations, Method and provenance in plain words with the gateway's text under "Technical details" | same note; screen cases of `paper.spec.js` |
| Website (T030 to T032, T036, T097) | one header and footer on all 23 pages, calmer tracker, method and comparison pages, switches page | cheaper-web commits; writer's report (unit 121 of 121, browser 370 passed with one red identical at control) |
| Desktop (T041) | the never-loaded `renderer/` folder deleted | cheaper-desktop `39b5f66`, `5f02135`; writer's report |
| Accounting (T093) | the all-frontier baseline prices cache tokens like the other two baselines | `0a3c28b6`; gateway pytest of the Linux run |
| Local install (T096) | origin/dev `4f76fbbf` installed on the owner's Mac, `code_sha` `9391c938ec8bf718`, `doctor` 0 failing 4 warnings | `docs/release/2026-12-26-local-install-from-dev.md`, "Second install" |

## (b) The reading tests (a reader who had never seen the product, 1 to 5)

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
| `gateway status` | 2 | not scored | 2 |

**Round 3 was read before the last two fix waves.** The wording of the figures and the terminal text were in the build the reader saw; the
12 browser fixes (`c125eab1`) and the `gateway status` health probe (`1f45732c`) came after. **No reader has scored the build that is now
installed.** Only Logs reaches 4, nothing reaches 5, so the spec's success measure (every screen at least 4) is not met. The findings
and what became of each are in `docs/ui/2026-12-26-picture-review.md`, "Rounds 2 and 3". The website pages and the desktop screens were never
read by a reader.

## (c) What is NOT done, and why

**Owner items first.** Each has the command or the decision.

1. **Rescue branch (cheaper-desktop, T040, 005 T004).** The push was refused by this Mac's command guard (exit 77), so the three commits of
   `wt/tray-savings` are not on GitHub. The commits were read (no secret, address or real figure). In cheaper-desktop run
   `git push origin refs/heads/wt/tray-savings:refs/heads/rescue/tray-savings-2026-12-15` (no merge), then check `git ls-remote origin` for `1c32e1b`.
2. **Apple Developer enrollment and the signing secrets.** Their names are in cheaper-desktop `SIGNING.md`; a release cannot be signed or
   notarized without them. The published v0.4.1 Mac build was unsigned on purpose (cheaper-app `1b090fa5` is the note).
3. **Release workflow dry run.** GitHub Actions, Release, Run workflow on cheaper-desktop with `dry_run` checked. It proves three installers
   can be built. It does NOT prove the app starts. 005 T029 (the built app starts on three systems, answers `/healthz`, draws a window, with
   pictures) has no run yet and stays open. Until it has, nobody makes a release tag: the support gate no longer stops one.
4. **`cheaper install --all`** (the plugin warnings in `doctor`) was not run.
5. **The all-frontier baseline.** After `0a3c28b6` the baseline uses `claude-opus-5-5` ($4 in, $20 out per million tokens), which is cheaper than
   the model the owner asked for, `claude-opus-5` ($5, $25). The arithmetic is now consistent; the definition is a decision: keep the
   representative of the top tier, or price against the requested model.
6. **Website sentences "only ever matches it or goes cheaper" and "never spends more".** By default the router never goes up for models it has a
   price for, but an unknown model id can be sent to a larger one, and upgrades are opt-in. Decide whether the wording stays or is narrowed.
7. **Pixel baselines (T060)** were not renewed and the LCP, INP and CLS figures on the seeded store were not written down.
8. **The Features names** are developer-style (spec 008 T021). The reader scored Features 2 for this.
9. **Page size.** `dashboard.html` is 479.62 of 480 KB and its code 339.95 of 340 KB. There is no room: the next sentence added to the page
   needs a deletion first, or a split of the CSS and the script into their own files (which changes the size tests).
10. **cheaper-web's Playwright suite cannot run on this Mac** (the installed Playwright has no matching browser), so lane C's browser rows
    were never run. cheaper-web's own GitHub E2E workflow was red on its six latest runs when read (heads `a4172ea`, `b21fea0`, `39be7df`,
    `91c7a9b`, `72dd942`; none is a lane C commit I can name); I did not read why.
11. **Specs 005 and 008 lack the one maximum-effort review** the working rules ask for before implementation.

**Not done in the spec's own list** (reason under each row of `tasks.md`):

- T033, T034, T035 (website pages, changelog page, sign-up notice): landed; only unit tests ran; their browser specs were written and never run.
- T037 (lane C's final test run and pictures): not done.
- T042, T043 (desktop error page, welcome panel): landed with their script tests; never seen in a real window. T043's 22nd case needs a
  cheaper-app checkout and has not run anywhere I can read. T067 (the save-report dialog): landed `2ce9295`; I found no pass count for it.
- T044 (current Electron): the code is on cheaper-desktop dev; items 2 and 3 above are what is open.
- T063 (period marks and paper): **closed after this page was first written (2026-12-27).** The two PDF cases of `paper.spec.js` were skipped everywhere because the Linux workflow had no `pdftotext`; `723234c4` installs it, and the first real run showed that each red was the test (a page that had loaded one tab; an exact screen string for a header the paper stacks), not a figure missing from the paper. Run 52087665233 on `355d3b61`: every step green, 1094 passed, the PDF and screen cases pass in all five projects. See `docs/ui/2026-12-26-period-marks-and-paper.md`.
- T060, T061, T077 (the whole-dashboard baselines, pictures, the reading test's pass mark): see (b) and item 7.
- T090 (the status table of the 30 review IDs and N1 to N28 in `docs/ui/2026-12-24-ui-clutter-review.md`, with a commit each) was not
  produced by this close-out, and the spec.md status line is unchanged. T091: see "Leftovers".

## (d) What was verified where, and what was not

| Layer | Verified | Not verified |
|---|---|---|
| Unit and node tests on the FMP (heavy-run, named files) | every lane's node and pytest files at its landed commit; counts are in the rows | the full suite never runs locally by rule |
| GitHub Linux CI | the whole CLI suite, the three parity gates, the gateway pytest and the Playwright suite at `f1379787` (all green); the tip's run is still going | cheaper-web and cheaper-desktop test suites on their own CI at the lane commits (not read) |
| Real browser on a sandbox gateway | each lane read its changed screens on the real gateway with made-up data and a closed-port upstream, with `innerWidth` and `document.hidden` read first (the notes list the readings: 1573, 909 and 934 texts, no internal word, none over 160 characters) | anything with real user data |
| The owner's own gateway after install | install of `4f76fbbf`, `doctor` 0 failing 4 warnings; `gateway status` answered after the probe fix | the clean-install acceptance proof was not re-run; no reader looked at it |
| A real Claude conversation through the gateway | not verified (needs the owner's sign-in; 002 T082) | |
| Windows, Linux desktop, the desktop app (the built Electron app) | not verified | |
| Safari and Firefox | not verified; the Playwright projects are viewport profiles, and I did not read which engine each uses (their names suggest Chromium) | |
| Pixel baselines | not renewed | |
| The PDF of each printed tab | the two PDF cases and the screen case of `paper.spec.js` pass in all five projects (run 52087665233, `355d3b61`) | a print from a page whose tabs were never opened holds only what was loaded (a product question, section "The second run" of the paper doc) |

## (e) Known limits

- The size budget above: 0.38 KB of page and 0.05 KB of code are left.
- The sandbox data are made up: every figure on a picture or in a reading test is from the demo store, never from real use. The reasons in the
  demo store are partly invented ("simple lookup" is not a reason the router writes); the 116 real router reasons all map to a plain sentence.
- The Playwright suite skipped 62 tests in run 52070275753 and 52 in the last run (52087665233): the budgets of `perf.spec.js` (by their own rule they run on `desktop-dark` only) and `visual.spec.js:425` (touch targets; why not read). The other 10 were the two PDF cases in five projects, which now run.
- The printable report's total can differ from "Lifetime" on the Reports tab, because it adds only the periods that show dollars. This is
  labelled, not changed.
- The generic sentence "No plain reason is available for this call." stays for a call with neither reason nor decision.
- Browser engine, and whether Windows paths and fonts change a line break, are unread.

## Leftovers (T091)

Read at the close-out with `git worktree list` and `git branch -a` in cheaper-app, `git worktree list` in cheaper-web and cheaper-desktop.

- **None of spec 009's lane worktrees or branches** (names like `lane-*`, `ui-d`, `w2k`, `w3k`, `w4a`, `w5`, `w6`, `k2`, `g1`, `m1`, `c3`,
  `reader-site`) exists in any of the three repositories, and none was pushed as a remote branch of cheaper-app.
- cheaper-app has three detached worktrees under its own `.claude/worktrees` (`laughing-sutherland-30b9ce`, `sharp-stonebraker-1dc1ba`,
  `zen-lumiere-76c5fd`) and local branches `wt/analytics-basis-header-proposal`, `wt/dashboard-proof`, `wt/gateway-optimizer`,
  `wt/gw-safeguards`, `wt/t003-machine`: none is spec 009's; not touched. Folders under `/Volumes/General-Cache/worktrees/ownasquare/cheaper-app`
  other than the close-out's own: `_snapshots-2026-12-22`, `constrain-seam`, `harness-thrift`: not spec 009's; not touched.
- cheaper-desktop keeps the local branch `wt/tray-savings` and a folder `/Volumes/General-Cache/worktrees/ownasquare/cheaper-desktop/tray-savings`
  whose git admin folder is gone. They hold the only copy of the three rescue commits until owner item 1 is done. Keep them until then.
- cheaper-web: the shared checkout is on `feat/vendor-expansion` and the cheaper-desktop one on the frozen `fix/desktop-paid-tier`; neither was used or touched.
- The close-out's own worktree and branch (`wt/c1`) are removed after this page is on origin/dev.
- Not verified: other machines' folders (the FMP's staging folders are removed by heavy-run itself).

## Where to read more

`specs/009-ui-clutter-fixes/{spec,plan,tasks,analysis}.md`; `docs/ui/2026-12-26-dashboard-calm-screens.md`; `docs/ui/2026-12-26-picture-review.md`;
`docs/ui/2026-12-26-plain-reasons.md`; `docs/cli/plain-words.md`; `docs/release/2026-12-26-local-install-from-dev.md`; the board rows "Spec 009 lane A, B, C, D"
and "Spec 009 coordinator close-out" in `docs/alignment/2026-12-20-thread-alignment-board.md`.

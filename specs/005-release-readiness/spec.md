# Feature Specification: Cheaper release readiness

**Feature directory**: `specs/005-release-readiness` | **Created**: 2026-12-24 | **Branch**: `wt/release-spec`

**Status**: Draft. The one maximum-effort review the owner's rule asks for has **not** been run, and clarify, checklist and analyze were not run as separate steps. Highest status this work can reach without
the owner is `CANDIDATE_READY`.

**Corrected 2026-12-24**, later the same day, because the owner decided again: FR-022 (what the free plan has), FR-006 and question 5 (`tool_diet` only watches), question 2 (what the
paid plan adds), user story 2 and the facts about `tool_diet`. The decisions came through the coordinator's brief and are not quoted.

**Code read at**: cheaper-app `origin/dev` `cb4bf79c`, cheaper-desktop `6ce4aea`, cheaper-web `ae09fc9`, all on 2026-12-24. Commit ids may
change: `dev` was rewritten on 2026-12-24 and a second rewrite is approved but not done.

**Input**: the owner, by voice, 2026-12-24 (speech-to-text, paraphrased):

> Test all the token-saving features we added, on a real Claude session, and make sure they work cleanly. Build the Cheaper app and get it
> deployed. Bring the npm package up to date. Bring the website up to date with everything we agreed, including the models and AI harnesses we
> missed. Let people create an account and subscribe to a paid plan that unlocks more features and more savings. Offer the free Cheaper internal
> AI, and reduce token spend for people who use other AI services. The desktop app needs its own icon in the menu bar; I have never seen it.
> Installing should need nothing more than a first window to log in or create an account, as with Claude, ChatGPT or Cursor; the free tier works
> right after that, with a way to upgrade. Clicking the menu bar icon opens the app. Make a fresh build people can use on macOS, Windows and
> Linux, and publish the next command line version to npm so that people get it at once. Check that the screens are clean and not full of text.

## The brief

- **Who**: Owner: decides and does the steps under "Only the owner". Not a hands-on reviewer; wants work to go on without questions unless a step cannot be undone. Users: developers who use Claude or another AI coding tool and want to spend fewer tokens. Builders: one Sonnet implementer (medium effort) per task. Reviewer: a fresh `spec-author-max` pass on this file, once.
- **What**: One release of the command line tool, desktop app and website that is tested, says only true things, and can be installed by someone who has nothing set up.
- **When**: Phase order below. First green `dev` CI, then the candidates, then the owner's steps. The menu bar icon and first window matter from the first launch; the account matters when the user chooses it.
- **Where**: `ownasquare/cheaper` (public; folder `cheaper-app`), `ownasquare/cheaper-desktop` (public), `ownasquare/cheaper-web` (private; no GitHub Actions). Live: npm `cheaper`, `cheaper.app`, `dl.cheaper.app`, GitHub Releases.
- **How**: [plan.md](plan.md). Uses the release scripts that already exist.
- **Why**: What people can get today is from August (npm 0.4.2, desktop 0.4.1). The work since then is only on `dev`.

**In scope**: green CI; the npm candidate; the desktop build, icon, first window and first run; the account service and billing up to the owner's
steps; the website's content and candidate; promotion and release checks; the release gates that point to other specs.

**Out of scope, owned elsewhere** (one line each; this spec only waits for them):

| Spec | Owns | What this release needs from it |
|---|---|---|
| `specs/002-feature-evaluation` | Connecting Claude to Cheaper safely, machine limits, the scorecard, trials | Tasks up to and including T082, the first real Claude conversation (FR-005) |
| `specs/006-live-model-catalog` | The current list of models per company, and keeping it current without a release | Its refreshed catalog, in Phase 2, before the npm candidate is frozen (FR-010) |
| `specs/007-zero-loss-compression` | Proof that nothing Cheaper does makes the model's result worse, a cheaper model or a lower effort included; the lock that keeps the rest off | Its lock, and a valid proof for everything that acts by default (FR-006) |
| `specs/008-desktop-savings-and-feature-evidence` | The savings figure in the menu bar, desktop analytics, switches, reports, per-feature evidence | Its desktop work, in Phase 3, before the desktop candidate is frozen (FR-017) |
| `docs/ui/2026-12-24-ui-clutter-review.md` | Whether the desktop app and website follow the owner's interface rules | Its must-fix findings fixed (FR-037) |

When this was written, `origin/dev` held 007's specification (read, without its plan and tasks) and 006's research file (not read). 008 and the interface review were not there.

**Must not be touched**: the router's decide path (board rule 1); billing fields or prices outside cheaper-web (board rule 3); the frozen
branch `fix/desktop-paid-tier`; branches cut before the 2026-12-24 rewrite; the user's usage history; the live marketing Worker, except by the
owner's deploy.

## Current state

**Observed** means a command or file showed it on 2026-12-24. **Inferred** and **unverified** are marked.

### The token-saving features

Counted by loading the feature registry (`features.describe({})`) with an empty home folder.

| Question | Number |
|---|---|
| Features that exist | **351** (not 500) |
| Connected to the gateway | **332**; 19 are not connected to anything |
| Can be switched to `on` | 344; of those, 325 are connected |
| On by default | **0** since `4d9df89b` (2026-12-24): `tool_diet` only watches, under every profile and none; the other 350 are off. At the commit read for this table it was 1, `tool_diet` |
| Switched on by a savings profile | **0** in each of the three profiles |
| Reached by at least one test file | 351: 328 by name, 23 through the registry in `test_b4_dunders.py`. This says a test touches it, not how well |
| With a test file of its own (`test_<id>*`) | 124 |
| With a saving measured on real traffic | **0** |
| With a saving measured on made-up data | 33. Another 117 have only an estimate, 65 have none, 14 records are incomplete, 122 have no evidence record |
| Marked "loses nothing" in their record | 88 yes, 127 no, 136 unknown |

Plainly: **the features are built and unit-tested, and there is no proof that any of them saves anything for a real user.** The gateway suite
passed over 15,100 tests on `dev` in CI on 2026-12-24, with the one failure below.

- **Nothing sends Claude's requests to Cheaper.** The tool only prints the address to use (`cli/src/gateway.js:690`, `install.js:661`). The connect
  command and safe front door of spec 002 are not built: there is no `connect.js` or `front_door.js`. So any feature acts only for a user
  who set the address by hand.
- `tool_diet`, switched on, removes tool descriptions from a request, without a measured saving on real traffic. Being on by default conflicted with
  constitution principle IV and with the owner's 2026-12-24 rule that nothing the model reads may be lost. Corrected by `4d9df89b`: by default it counts
  what it would remove and sends every tool, and install asks before it switches a helper server off.
- Spec 002's task list shows no task ticked, but commits for T003 to T006, T008, T010, T048, T088 and T090 are on `dev`. The boxes are stale.

### CI on `dev`

- Four of the last eight Linux runs failed: `9cbb0c22`, `f3af098d`, `1451e5a3`, `d2e554a4`. Each time the only failing test was
  `test_freq_reorder_spec.py::test_overhead_stays_under_200ms_p95`, at 214 to 235 ms against a limit of 200. All eight Windows runs passed.
- It is a wall-clock limit on a shared runner. That the runner's speed is the cause is **inferred**; the feature may really be near its limit. A
  search found 18 assertions of this kind, so other tests can fail the same way.
- When the gateway step fails, the Playwright step is **skipped**, so the red runs say nothing about the browser tests.
- The two newest commits carry `[skip ci]`: the tip has no run.
- `publish-cli.yml` runs the same suite first, so this test also blocks an npm release from a tag.

### npm

- `cheaper` on npm is **ours**: maintainer `ownasquare`, and the published commit `ebe63f1b` is in our repository. Latest is 0.4.2, 2026-08-19.
- Same version number, different content: `cli/package.json` on `dev` also says 0.4.2, but packs **550 files** against 69 published. The version
  must go up.
- The published 0.4.2 has no `catalog.js`, so installed copies cannot refresh their model list. Users get that only by upgrading once.
- The tag workflow cannot publish: the repository has no `NPM_TOKEN` secret, and the workflow is written to fail without it. What works is the
  `cli` step of `scripts/cheaper-deploy.sh`, which needs the owner in a real terminal to approve in a browser.
- There is no `v0.4.2` tag. The npm page has no repository or homepage link. `CHANGELOG.md` starts with `## Unreleased`, which the release check
  refuses on purpose.

### Branches

`main` is an ancestor of `dev` in all three repositories, so promotion needs no force. `dev` is ahead by 2,388 (app), 44 (desktop) and 46 (web)
commits. In cheaper-app the count is real work since 2026-12-20 plus merges, not a side effect of the rewrite. The shared folders of desktop and
web are on feature branches, one of them the frozen one.

### Desktop app

- **Release blocker: macOS treats the app's engine as malware.** On 2026-12-24 macOS moved a stock copy of Electron 31.7.7 to the Trash on the build Mac, after its
  security service logged a revoked signature (reported by the coordinator; not repeated here, because it means starting the app). `package-lock.json` on `dev` pins
  exactly that version. It is from January 2025; the current one is 45.8.2, and Electron supports only its newest three main versions. The packaging tool is also old
  (electron-builder 24.13.3, now 26.18.0).
- Until this is fixed (FR-040), **nobody starts or builds an Electron app on this Mac**: not `npm start`, not the smoke scripts.
- **Why the owner never saw the icon.** Observed today on the build Mac: Cheaper is not in `/Applications` or `~/Applications`, and no Cheaper process runs. A note
  of 2026-12-15 on the branch `wt/tray-savings` records that macOS moved the installed 0.1.0 to the Trash because its signature was revoked. That
  the unsigned build kept Electron's own revoked signature is that note's **inference**.
- The icon code exists (`main.js`, `new Tray`). The picture is a 22-pixel download arrow, not Cheaper's mark. If the picture is missing, the app
  shows an empty, invisible item and says nothing.
- `wt/tray-savings` holds the repair for local builds (`buildResources/adhoc-sign.js`) and a savings display. It is **on this Mac only**, never
  pushed: 3 commits, with conflicts against `dev` in `main.js` and `package.json`.
- Clicking: the code opens the window on `click` and also attaches a menu. On macOS an attached menu may take the click. **Unverified**; it needs a
  built app.
- Published: 0.4.1 of 2026-08-10. All nine download links on the site answer. Whether the 0.4.1 Mac file is also revoked is **unverified**.
- **No signing is set up**: no signing secret exists in either public repository and there is no Developer ID certificate on this Mac. macOS will
  block a downloaded build.
- **First run is not self-contained.** The gateway needs the user's own Python 3 and installs its packages from the internet at first start, falling
  back to `--break-system-packages`. On a computer without Python it does not start. The versions are not pinned, and the list includes `pytest`.
- The first window (Create account, Log in, Skip for now) and browser sign-in are built and tested, but hidden: the account address in the app
  is empty until the service is live.

### Installers: what exists and what each system needs

The desktop repository's `release.yml` already builds for every system on GitHub's own machines. A `v*` tag builds, makes the GitHub Release and uploads to
`dl.cheaper.app`. Started by hand it only builds, unsigned, and publishes nothing. Its last good run was v0.4.1.

| System | Today, public (0.4.1, 2026-08-10) | Built on | Still needed |
|---|---|---|---|
| macOS, Apple silicon and Intel | `.dmg` each, unsigned | `macos-latest` | Current Electron, Developer ID, notarization, and a clean check on a Mac that never saw the app |
| Windows x64 | `.exe` installer, unsigned | `windows-latest` | Current Electron. Azure Trusted Signing for an install without warnings; it is wired and does nothing until its secrets exist |
| Linux x86_64 and arm64 | `.deb`, `.rpm`, `.AppImage` each | `ubuntu-latest`, `ubuntu-24.04-arm` | Current Electron. No signing needed. The arm64 self-update file was missing from 0.4.1; the workflow now refuses to release without it |
| All | - | - | Version 0.5.0, the bundled runtime (FR-015), and a check on a real computer: the repositories record no run of the Windows or Linux app |

- **A trial build would contain the wrong command line tool.** Without a tag, the workflow takes cheaper-app's default branch, `main`, which stopped on 2026-12-20. It
  needs a way to name the commit.
- **Tag order matters.** The desktop workflow takes cheaper-app at the *same tag*, so cheaper-app must be tagged first. That tag also starts
  `publish-cli.yml`, which goes red by design while there is no `NPM_TOKEN`.
- The Mac build makes only a `.dmg`. Electron's Mac updater needs a `.zip` and a signed app, so self-update on the Mac probably never worked (**inferred**).

### Accounts and paid plan

- The account service (sign-up, log-in, devices, optional history; email and password; its own Worker and database) is code with local tests on
  cheaper-web `dev`. **Nothing is deployed.** Its runbook lists 11 steps; those that write to Cloudflare each need the owner's yes.
- **No one can subscribe.** There is no billing contract, checkout, payment webhook or plan check on `dev` in any of the three
  repositories. The board's gate 1 (billing
  contract ratified by cheaper-web) still holds. The owner has chosen tier names and prices; they live only in cheaper-web.
- **There is nothing to unlock** in the code: no feature has a paid tier, and no feature has a proven saving to sell. Later on 2026-12-24 the owner
  decided what the paid plan unlocks first: the choice of single features (FR-022). It is not built.

### Internal AI

No code or document in the three repositories describes a "Cheaper internal AI". The nearest thing is `/local/v1`, which passes requests to a model
server the user runs. It routes nothing and claims no saving. An unconfirmed earlier note describes a small local optimizer as a *paid* feature; the
owner now says *free*.

### Website

- Live is exactly `main` from August, by page size on five pages. Pricing, privacy and the DeepSeek, Kimi, Grok, Qwen, Mistral and Gemini pages exist
  only on `dev`. The home and tools pages there do not link to pricing.
- **The new tools page says things our own matrix denies.** It lists Codex and Cursor as working through the gateway. `cli/src/harnesses.js` says
  Codex speaks a protocol the gateway does not serve, and Cursor's servers cannot reach a local address. Only Claude Code has ever been run through
  the gateway from end to end.
- Tools the page names and the CLI does not know: Kilo Code, Roo Code, Kiro, Crush, Droid, OpenClaw, OMP, Antigravity, Mistral Vibe, Kimi Code CLI. They have no
  detection, no route entry and no test.
- Tools the CLI knows and the page does not mention: Windsurf, Continue, Aider, Zed as a tool, Warp, Amazon Q, Tabnine, Cody, Replit, Bolt, v0.

## User scenarios

### US1 (P1) What ships is tested and true

As a user I get features that work, and Cheaper never claims a saving it cannot show.

1. **Given** `dev`, **When** CI runs three times on one commit, **Then** all three are green and none skipped the browser tests.
2. **Given** the release build and a real Claude Code session, **When** the user connects it and works normally, **Then** every request finishes, and the
   record names which features ran and what each did.
3. **Given** any feature without real evidence, **When** a new user installs, **Then** it is off or only watches, and the screen says it is not proven.

### US2 (P1) `npx cheaper` gives today's product

1. **Given** a clean computer with Node, **When** the user installs the new version, **Then** install, start, dashboard and uninstall work.
2. **Given** 0.4.2 is installed with settings and history, **When** the user upgrades, **Then** nothing is lost, nothing is
   switched on by itself, and a single feature that I had switched off stays off (008 FR-098).

### US3 (P1) I install the desktop app and see it in my menu bar

1. **Given** a Mac without Python or Node, **When** I open the app, **Then** Cheaper's icon is in the menu bar and one window offers Create account, Log in
   and Skip.
2. **Given** I signed up or skipped, **When** that window closes, **Then** the free tier works at once with no other step.
3. **Given** the app runs, **When** I click the icon, **Then** the Cheaper window opens in front; a right click shows the menu.

### US4 (P2) I create an account and can upgrade

1. **Given** the account service is live, **When** I create an account from the app, **Then** the browser opens, I finish there and return signed in.
2. **Given** I am signed in and billing is live, **When** I choose Upgrade, **Then** I see what the plan adds and its price, pay on the payment
   provider's page, and the app shows the plan within a minute.
3. **Given** I cancel or a payment fails, **When** the paid period ends, **Then** I am back on the free tier and keep my data.

### US5 (P2) The website tells me the truth about today's version

1. **Given** I use a tool or model, **When** I look it up, **Then** the site says whether Cheaper can route it, only read its usage, or not support it.

### US6 (P3) Cheaper's own free AI

[NEEDS CLARIFICATION: owner question 1.] Until answered, only discovery is in this release.

### Edge cases

- CI fails for a second reason once the first is fixed: every step reports, so both are seen in one run.
- The tag, npm version, desktop version and changelog disagree: the release stops before anything is published.
- npm publish succeeds and a later step fails: an npm version cannot be reused. Publish last; recover with a new patch version.
- No network at first launch: the app starts; only sign-in says it needs a connection.
- Port 8787 is taken, or a gateway already runs: the app uses the running Cheaper gateway or names the conflict.
- The menu bar is full or hidden by the notch: opening the app from Applications always shows the window.
- The user closes the first window: same as Skip.
- The account service is down: everything free still works.
- A payment message arrives twice, late or out of order: the plan ends up right and nobody is charged twice.
- Signed in on two computers, then the account is deleted: both return to the free tier.

## Requirements

### Release base

- **FR-001** `dev` CI MUST pass three times in a row on one commit, with every step run. No commit in a candidate may carry `[skip ci]` as its last one.
- **FR-002** No blocking test may depend on how fast the runner is. The 200 ms limit itself MUST NOT be raised. It is checked on a named reference
  machine, and `freq_reorder` is made faster if it is over 100 ms there.
- **FR-003** A failed CI step MUST NOT hide the result of a later one.
- **FR-004** Work that exists on one disk only and is wanted MUST be on `origin` before a candidate is frozen.

### Features

- **FR-005** Before the release, a real Claude Code conversation MUST have gone through the exact candidate by spec 002's connect command in observe
  mode (002 T082), and the record MUST be read back. "Judged on real use" (002 T100) is not needed to release; until it is reached, no saving may be
  called proven.
- **FR-006** No feature that compacts, compresses, removes, reorders, restructures or shows only part of what the model reads, and no change of model or effort, may act by default unless spec 007 has a valid proof for it; 007 holds the definitions and the lock.
  `tool_diet` falls under this: it only watches (`shadow`) by default, the owner's decision of 2026-12-24, landed as `4d9df89b`. Letting it act by default needs a proof from 007
  **and** a new decision of the owner.
- **FR-007** Every feature MUST be in one of three groups in the release: on with evidence, off or only watching and labelled "not proven yet", or not connected and
  not offered ("only watching" added 2026-12-24, because `tool_diet` does so by default). The release check MUST count them and fail on any other.
- **FR-008** Each of the 332 connected features MUST pass one common run through the real gateway: off changes no byte; shadow changes no byte; on
  gives a request the strict stand-in provider accepts, or stands down with a reason.

### npm

- **FR-009** The next version MUST be 0.5.0 in the CLI, the desktop app and the changelog.
- **FR-010** The packed catalog MUST be the one spec 006 has refreshed.
- **FR-011** The packed file, not the source folder, MUST pass install, start, dashboard, upgrade from 0.4.2 and uninstall, on macOS, Linux and
  Windows, with Node 16 (the declared minimum) and a current Node. If Node 16 fails, the declared minimum changes to what passed.
- **FR-012** The package MUST name its repository and homepage, describe today's product, and contain no test data, secret or personal figure.

### Desktop

- **FR-013** The app MUST show Cheaper's own mark in the menu bar on macOS (light and dark) and in the tray on Windows and Linux. If the picture
  cannot be loaded, the build MUST fail; at run time the app shows a text title instead of an empty item.
- **FR-014** A left click on the icon MUST open or bring forward the Cheaper window. A right click MUST show the menu. The menu keeps "Open Cheaper".
- **FR-015** The app MUST NOT need Python, Node, a terminal or a download at first start. It carries its own runtime with pinned packages.
- **FR-016** The first window MUST offer Create account, Log in and Skip for now. After any of them the free tier MUST work with no other step. No
  password is typed in the app. The window is shown once. Until the account service is live (FR-026) it shows one choice, Start free.
- **FR-017** The desktop candidate MUST include spec 008's landed work. If 008 changes the left click, FR-014 wins: the click opens the app.
- **FR-018** Every Mac app that anyone is asked to start MUST be signed with a Developer ID, notarized and stapled, the owner's own copy included. A Windows installer
  offered as the normal download SHOULD be signed; without the owner's certificate it may replace today's unsigned 0.4.1 with a plain note beside the button that says the
  system will warn and what to do. No unsigned or only locally signed Mac app may be published.
- **FR-019** The app MUST NOT point Claude's traffic at Cheaper by itself. It offers spec 002's connect step with a plain explanation (see 002, open
  question 8).

- **FR-038** One commit of each repository MUST give nine working installers: macOS arm64 and x64 `.dmg`, Windows x64 `.exe`, and Linux x86_64 and arm64 as `.deb`, `.rpm`
  and `.AppImage`. Each MUST contain the candidate's command line tool, checked inside the installer, and MUST start on its system.
- **FR-040** *Release blocker.* The app MUST use an Electron version that its makers support on the release day, and a packaging tool that supports it. A check MUST fail
  the build when the version is no longer supported. The finished Mac app MUST pass Gatekeeper on a fresh Mac, downloaded through a browser. The security service's log on
  that Mac MUST show no revoked signature.

### Account and paid plan

- **FR-020** cheaper-web MUST write and ratify the billing contract: plan states, what a plan allows, where the app reads it, how it fails. Until then
  no other repository may add a billing field or price. The contract extends the account contract without breaking it: no plan means free.
- **FR-021** A plan MUST be granted only from a verified message of the payment provider, safely repeatable, and never from anything the app sends.
- **FR-022** *(changed 2026-12-24)* The free plan MUST work without an account. On it the user chooses Speed, Balanced or Quality, or turns the profile off, and nothing finer:
  switches for single features are hidden on every screen, refused by the gateway, and belong to the paid plan. The switch that turns everything off stays for everyone. What
  a computer does with choices it has already stored is spec 008 FR-098. While no paid plan can be bought, the switches are hidden and no screen mentions a plan (FR-026).
  *Reason*: this said that the free tier keeps everything it has today; the owner's newer decision of 2026-12-24 is that free users choose a profile only.
- **FR-023** Paid copy MUST name only things that work in the release. It MUST NOT promise extra savings until spec 002 has at least one feature proven.
- **FR-024** The user MUST be able to see the plan, cancel it and delete the account without writing to anyone.
- **FR-025** Card data MUST NOT touch Cheaper's servers, app or logs.
- **FR-026** Until the owner has done the hosted steps, the account address stays empty and nothing about accounts shows. Accounts may be released
  before billing.

### Website

- **FR-027** Tool and model claims MUST come from the CLI's own data (`cli/src/harnesses.js` and the catalog), with three states: routes, reads usage only,
  not supported. A test MUST fail when they differ. "Tested" may be said only of a tool that was run.
- **FR-039** Every tool the site names MUST have a row in `cli/src/harnesses.js` with a true state, added there and not deleted from the site. "Not checked yet" is a
  state.
- **FR-028** Pricing, Log in and Download MUST be reachable from every page's header once each is live, and not before.
- **FR-029** Every figure and claim MUST have a source. No invented counters.
- **FR-030** The changelog page MUST describe the version that npm serves.

### Other AI services and the internal AI

- **FR-031** For each tool the site calls "routes", one real client of that tool MUST have been run against the gateway with a stand-in provider.
  Protocol support for Codex (Responses API) and native Gemini is a later spec; until then they are "reads usage only".
- **FR-032** The internal AI MUST NOT be advertised until the owner has said what it is and a spec exists.

### Release

- **FR-033** The candidate MUST be frozen as three commits plus the packed file's and installers' digests. Any change makes a new candidate.
- **FR-034** Promotion MUST use the existing scripts from clean, separate clones, never the shared folders.
- **FR-035** After each owner step, what is live MUST be read back and compared with the candidate before the next step.
- **FR-037** The must-fix findings of `docs/ui/2026-12-24-ui-clutter-review.md` MUST be fixed on every screen that ships, in the desktop app, dashboard and website, and shown by
  pictures in light and dark. A finding left open needs the owner's word.
- **FR-036** Public files MUST hold no spend figure, account id, email address or secret.

## Success criteria

- **SC-001** Three green CI runs in a row on the candidate commit; 0 skipped steps.
- **SC-002** 332 of 332 connected features pass the common run, or are off and listed with the reason; 0 compressing features on without a 007 pass.
- **SC-003** One real Claude Code conversation of at least 20 requests: 20 of 20 finish, 0 refused because of Cheaper, record read back.
- **SC-004** On a clean Mac with no Python or Node: from opening the app to a working dashboard in at most 60 seconds, with at most one click.
- **SC-005** A screenshot of the owner's menu bar shows the icon, and one left click opens the window.
- **SC-006** Every tool and model claim on the site equals the CLI's data; the comparison test passes.
- **SC-007** In the payment provider's test mode: subscribe, see the plan within 60 seconds, cancel, return to free.
- **SC-008** After release: npm, website and downloads all report 0.5.0 and match the candidate's digests.
- **SC-009** Nine of nine installers are built from one candidate and start; the interface review has 0 must-fix findings open.
- **SC-010** On a fresh Mac the downloaded app opens with no malware or "unidentified developer" message.

## Acceptance criteria and proof

Each test is written first and seen to fail.

| Req. | Proof |
|---|---|
| FR-001 to 003 | Three run ids; a branch run with one gateway test broken on purpose still shows the browser result |
| FR-004 | `git ls-remote` shows the branch at the local commit |
| FR-005 | 002's T082 record, naming this candidate |
| FR-006, 007 | new `cli/assets/gateway/tests/test_release_feature_gate.py`; fails when a feature is planted as on without evidence |
| FR-008 | new `cli/assets/gateway/tests/test_every_feature_conformance.py`; reports 332 checked, fails on 0 |
| FR-009, 012 | new `cli/test/release_package.test.js` on the packed file list |
| FR-011 | new `scripts/release/packed-smoke.mjs` on three systems |
| FR-013, 014 | new `scripts/test-tray.js` in cheaper-desktop, plus screenshots of a built app |
| FR-015, 016 | new `scripts/test-first-run.js`, plus one run on a clean macOS user or virtual machine |
| FR-018, 040 | new `scripts/check-electron-support.js`; `codesign --verify`, `spctl` and `stapler validate` on the built app, in CI; then one browser download on a fresh Mac |
| FR-037 | the review document, each finding closed with a commit and a picture |
| FR-038 | one trial run of `release.yml` at the candidate, then `scripts/release-smoke.js` on each system |
| FR-020 to 026 | `workers/account/tests/billing-*.test.mjs`; contract drift tests in each consumer; a run in the provider's test mode. For FR-022 also 008's `test_plan_rule.py` and `plan_rule_dashboard.test.js` |
| FR-027 to 030, 039 | `tests/unit/claims.test.mjs`, `tests/e2e/nav.spec.js` in cheaper-web |
| FR-031 | one recorded client run per tool in `docs/harnesses/` |
| FR-033 to 036 | the candidate record, `scripts/verify-live.js`, a scan of the public diff |

## Definition of done

**Ready for the owner** (`CANDIDATE_READY`): Phases 0 to 6 of the plan are done; every requirement above has its proof or is listed as not done with
the reason; each source change shipped with its test and document; the candidate is frozen and its record is on `origin/dev`; the owner has one page with
the steps only the owner can do, each with its check and its way back.

**Released** (`PRODUCTION_ACCEPTED`): the owner did those steps, and each live surface was read back and matches the candidate.

Always reported as not verified until someone does it: signed downloads, a real payment, real mail delivery, Windows and Linux on real computers, and
savings on real traffic.

**Order of the freeze**: the real conversation (FR-005) runs at the commit that is meant to be frozen. If that commit changes afterwards, it is run again.

## Only the owner

None of these is done by an agent under this spec.

| Step | Why | Undo |
|---|---|---|
| npm publish 0.5.0: `scripts/cheaper-deploy.sh cli`, in a real terminal. **Confirmed with the owner right before** | Needs the owner's browser approval; a version number can never be reused | Only a newer version, and a deprecation note on the old one |
| Move `main` and tag | Public; production source | A new commit, never a force |
| Deploy cheaper.app | Live site; the first deploy also creates the waitlist store | `wrangler rollback` |
| Tag cheaper-desktop `v0.5.0`: the workflow then publishes the installers by itself. **Confirmed right before** | Public downloads and self-update, at once and without another question | Put the previous files back |
| **Blocks the Mac app**: Apple Developer Program, Developer ID, notarization secrets | Costs money, proves identity | Remove the secrets |
| Windows signing account | Costs money, proves identity | Remove the secrets |
| Account service: databases, secrets, mail domain, `account.cheaper.app` DNS, staging, production | Shared Cloudflare account; people's data | Per runbook; deleting data cannot be undone |
| Blanks on the privacy page (legal entity, contact, retention) | Legal statements | New text |
| Payment provider: live products, keys, webhook | Money | Deactivate; refunds are the owner's |

## Owner questions

Work does not wait for these; the default applies.

1. **What is the "Cheaper internal AI"?** A small model on the user's computer, one we host, or the free tier itself? *Default*: discovery only, not
   advertised.
2. **What does the paid plan add?** *Partly answered 2026-12-24*: the choice of single features (FR-022). Spec 007's lock still decides whether a feature may act, so today that choice can
   hold a feature back but switch almost nothing on. No feature has a proven saving, so "more savings" cannot be sold honestly yet. *Default for the rest*: release accounts first,
   keep the waitlist, open payments when at least one paid benefit works.
3. **Must people have an account?** *Default*: no. Cheaper promises in several places that it works without one, so Skip stays.
4. **Will you join the Apple Developer Program (a yearly fee) now?** No Mac app can be released, or safely started on your own Mac, without it. *Default*: everything else goes on.
   npm, website, Windows and Linux do not wait for the Mac app, and the site then says the Mac app is coming and points to `npx cheaper`. Windows signing is the same kind
   of question but does not block.
5. **`tool_diet`.** *Answered 2026-12-24*: it only watches by default. Done in `4d9df89b`; it replaces the choice of 2026-12-23. No answer is awaited.

## Assumptions

- 0.5.0 is the right number, because features were added. It can change until the tag.
- The gateway suite's result in CI stands for the features' unit tests; no suite was run for this spec.
- The live site's text was compared by size and by word search on two pages, not read in full.
- Prices and tier names already chosen by the owner stay as they are in cheaper-web.

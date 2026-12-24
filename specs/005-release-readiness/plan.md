# Implementation Plan: Cheaper release readiness

**Spec**: [spec.md](spec.md) | **Tasks**: [tasks.md](tasks.md) | **Date**: 2026-12-24

**Corrected 2026-12-24** for newer decisions of the owner: `tool_diet` only watches by default, and the free plan has no switches for single features (spec.md, FR-006 and FR-022).

## The brief in short

- **Who**: one Sonnet implementer (medium effort) per task; the coordinator dispatches and freezes the candidate; the owner does Phase 7.
- **What** and **why**: one tested, truthful release of the command line tool, desktop app and website. Reasons: spec.md, "The brief".
- **When**: the phases below.
- **Where**: `cheaper-app`, `cheaper-desktop`, `cheaper-web`; the files are named in tasks.md.
- **How**: this file.
- **Current state**, **requirements**, **acceptance criteria**, **definition of done**: spec.md, in the sections of those names.

## Phases

| Phase | Result | Needs | Runs beside |
|---|---|---|---|
| **0. Green base** | `dev` CI green three times in a row; work that is on one disk is pushed | nothing | nothing: it goes first |
| **1. Honest features** | Common run through the gateway for all 332; the release gate; the first real Claude conversation | 0; 002 up to T082; 007 for features that are on | 2, 3, 4, 5 |
| **2. npm candidate** | A 0.5.0 package that passes on three systems | 0; 006's refreshed catalog; Phase 1's gate | 3, 4, 5 |
| **3. Desktop** | **Current Electron first.** Then own runtime, icon and first window; installers for all systems; a signed Mac app | 0; the owner's Apple certificate for anything started on a Mac; 008's desktop work before the freeze | 1, 2, 4, 5 |
| **4. Account and billing** | Account service ready for staging; billing contract ratified; test-mode checkout | 0 | 1, 2, 3, 5 |
| **5. Website** | Truthful content from the CLI's data; candidate build | 0; 4's page addresses | 1, 2, 3, 4 |
| **6. Candidate** | Frozen record, `CANDIDATE_READY`, one page of steps for the owner | 1, 2, 3, 5 (4 may follow in a later release) | nothing |
| **7. Owner** | Published, deployed, read back | 6 and the owner | in the order given below |

Accounts and billing do not hold up the rest. If Phase 4 is not done when the others are, 0.5.0 ships with the account address empty, exactly as `dev` works
today, and accounts come in the next release.

**Second history rewrite.** One more rewrite of cheaper-app `dev` is approved. Freeze the candidate only after it is done or dropped. A rewrite later changes the
candidate's commit id and makes the record false, and if it reaches back past `main`, promotion is no longer a plain fast-forward.

## Approach

### Phase 0: CI

1. **Find out first whether the feature is slow.** Time the failing case on the owner's Mac through heavy-run, 5 runs of 40. Over 100 ms at the 95th percentile means
   the feature gets faster; under it, only the test changes. Record both numbers. Do not raise the limit.
2. **Then take wall-clock limits out of the blocking run as a class.** Mark each with `@pytest.mark.wallclock`. CI runs `-m "not wallclock"` as the blocking step and
   `-m wallclock` as a step that reports and does not block. In the blocking run each marked test keeps a partner that cannot depend on the runner: work counted, or
   time at twice the size at most three times the time at one size, measured in the same process.
3. A small check lists every assertion on elapsed time in the tests by reading the syntax tree, and fails when one is not marked. A text search found 18; it may have
   missed some.
4. In `ci.yml`, the steps after a failed one run with `if: ${{ !cancelled() }}` once the install steps passed. The job still fails.

### Phase 1: features

- The common run uses what 002 built: `scripts/scorecard/strict_provider.py`. One parametrised test over `features.describe()`: for each connected id, send the same
  three-turn conversation through the real app with the feature off, in shadow and on. The conversation holds Python code, repeated tool results, a system prompt and
  tools, so most features have something to act on. Record "acted", "stood down: reason" or "nothing to do". "Nothing to do" is listed, never counted as a pass of
  behaviour.
- The gate reads the registry and `layer_class.py`. It fails when a feature is on by default without `measured_real_traffic` evidence or an entry in
  `docs/release/feature-exceptions.json` (id, reason, owner's words, date), when a feature that changes what the model reads has no pass from 007, or when an
  unconnected feature is offered as a switch.
- `tool_diet`: its default is `shadow` since `4d9df89b` (the owner's decision of 2026-12-24, which replaces "on" of 2026-12-23). Nothing is left to change; the gate checks that it
  stays so.
- The real conversation is 002's task, done on this candidate. This plan does not build another way to connect.

### Phase 2: npm

- Clean first, then test the packed file: remove `pytest` from the runtime requirements (keep a separate `requirements-dev.txt` for CI). Readers of that file: `ci.yml`, the gateway's `Dockerfile`, `cli/src/gateway.js`, the desktop app, and
  `test_periods_tzdb.py`. For a user's own Python the ranges stay, with an upper bound; exact versions with digests go in a new `requirements-lock.txt` for the desktop's
  runtime and the Dockerfile. Add `repository`
  and `homepage`, rewrite the description, correct "cheaperapp" in the workflow.
- `scripts/release/packed-smoke.mjs`: `npm pack`, install the file into an empty prefix with an empty home, then install, start, `/healthz`, dashboard, stop,
  uninstall. A second run starts from the published 0.4.2 with settings and history.
- It runs on GitHub's Linux, Windows and macOS runners when a branch named `candidate/*` is pushed. A new workflow that is only started by hand would not work: GitHub offers
  that button only for workflows that are already on `main`, and `main` moves last. It publishes nothing.
- Leave the tag workflow failing without its secret. That refusal is right. Publishing stays with the `cli` step of `scripts/cheaper-deploy.sh`.

### Phase 3: desktop

- **Electron before anything else** (FR-040). Move from 31 to the newest supported version with at least two months left by Electron's own schedule, and to the matching
  electron-builder. That is 14 main versions, so read the breaking-changes page for each and list what `main.js`, `preload.js`, `safeStorage`, tray and `printToPDF`
  use. The plain-Node tests prove the logic without starting Electron. Windows are opened only on GitHub's machines (macOS, Windows, Linux) until a signed and notarized build
  exists. Re-signing locally (the repair in `wt/tray-savings`, and `scripts/fix-electron-signature.js`) makes a new fingerprint and so avoids the revoked one. It is
  not a release answer: it hides the outdated version and does not pass Gatekeeper for others.
- **Rescue.** Push `wt/tray-savings` to `origin` under a new name, unchanged. Bring over its explanation in `SIGNING.md`, not its signing step. The savings display
  belongs to 008.
- **Own runtime.** Bundle a relocatable CPython (python-build-standalone) and the pinned wheels, one per platform and processor, as an extra resource, with sizes and
  digests recorded. `src/gateway-deps.js` uses it in a packaged app and never calls pip there. A developer run keeps today's behaviour. Every binary inside must be
  signed with the app, so the signing and notarization steps have to cover it. *Rejected*: a frozen single file (harder to sign and update);
  rewriting the gateway in Node (weeks of work). The added download size is `unverified`; record it.
- **Icon.** A one-colour template picture from the brand registry's Cheaper mark, 16 and 32 pixels, for the Mac; a colour one for Windows and Linux. The build check
  fails if either is missing or empty.
- **Installers for all systems.** `release.yml` gets one new input for a run by hand: the cheaper-app commit to bundle (default: `dev`, never `main` in silence). The trial run is
  the build of record before the tag. Add a `.zip` beside the Mac `.dmg` for self-update; it works only once the app is signed. The smoke test runs on the same four kinds of
  machine: install, start without a visible window where there is no desktop, `/healthz` answers, the bundled version is the candidate's, uninstall leaves no process.
- **Click.** On macOS and Windows do not attach the menu to the icon: open the window on `click`, show the menu with `popUpContextMenu` on `right-click`. On Linux
  keep the attached menu, because many desktops send no click. Prove it on a built app; the documentation does not settle it.
- **First window.** The pages exist in `src/account/welcome.js`. Two changes: when the account address is empty the window still appears once, with Start free as its
  only choice and no mention of accounts; and after any choice the dashboard opens without another step. The Start-free window lives **outside** the account layer, in a new
  `src/first-run.js`. So "an empty address means nothing account-related" stays true and the account folder can still be removed. What changes on purpose: the tests that pin
  *exactly two page loads* with an empty address (`test-account-skip.js`, and the "empty base" case of `test-account-removal.js`) now expect the first-run page before them, once.
- **Install on the owner's Mac** only a signed and notarized build. Local installs need no approval, but this one needs the certificate first. Then start, read back
  version and commit, and take the menu bar screenshot. Until then the pictures come from GitHub's macOS machine.

### Phase 4: account and billing

- **Account**: the code and an 11-step runbook exist. The agent part is what runs on this computer: tests, both dry runs (they show whether the configuration file is
  valid, which nobody has checked), a boot of the Worker with a local database, and one full sign-in from the desktop app against it. Everything hosted is the owner's.
- **Billing contract first**, in cheaper-web, as `docs/billing/billing-contract-v1.md` and `.json`, beside the account contract and in its style. It decides, at
  least: the plan states and their changes; the one answer the app reads (what is allowed, until when); how long the app may trust its last answer offline; what a
  failed payment does and after how many days; cancel, refund, account deletion with a running plan; repeated and out-of-order messages; that a missing field means
  free. "Ratified" means: merged on cheaper-web `dev`, reviewed by a fresh reviewer, and gate 1 on the board changed to cleared with the commit.
- **Then the code**, in test mode only: checkout and customer page hosted by the payment provider, a webhook that checks the signature and stores each message id
  once, and the answer to the app. Desktop and dashboard already hide all billing until `upgradeAvailable` is exactly `true`; they keep that rule.
- The frozen desktop branch is not merged. If something in it is still useful after ratification, it is written again against the contract.

### Phase 5: website

- First the tools the page names and the CLI does not know get a row in `harnesses.js`, with what their own documents say, or "not checked yet". Nothing is dropped from the site.
- `web/data/support.json` is generated in cheaper-app from `harnesses.js` and the catalog, copied over with its digest like the brand registry is today. Pages read
  it; a test compares every tool and model name on the pages with it.
- Must-fix findings of the interface review are done together with these page edits, so each page is changed once.
- Correct first what is wrong now: Codex and Cursor are not routed. Tools never run show "documented by the vendor, not tested by us".
- Header links to Pricing, Log in and Download are switched by one setting, so that a page goes live before the link to it.
- The privacy page's blanks stay blank; the build for production fails while they are.

### Phase 6 and 7: candidate, then the owner's order

1. Clean clones of the three repositories under `/Volumes/General-Cache/worktrees/ownasquare/release-0.5.0/`, side by side as the scripts expect.
2. `docs/release/0.5.0-candidate.md`: three commits, package digest, installer digests, CI run ids, each requirement with its proof, what is not verified.
3. The owner's order. It differs from the existing script in one point: the desktop workflow needs cheaper-app's tag, so that tag comes before the installers.

| # | Step | What to expect |
|---|---|---|
| 1 | Accounts, only if they ship: the account runbook | before the website, because pages link to it |
| 2 | Promote the branches with the existing script | plain fast-forwards |
| 3 | Tag cheaper-app `v0.5.0` | its tests run; the publish job then goes **red on purpose**, because there is no `NPM_TOKEN`. With that secret this tag would publish to npm right here, which is not wanted, so leave it out |
| 4 | Deploy the website | the site is ahead of npm for a short time |
| 5 | Tag cheaper-desktop `v0.5.0` | builds, GitHub Release and `dl.cheaper.app`, all without another question |
| 6 | npm, last: `scripts/cheaper-deploy.sh cli` in a real terminal | asked again right before, then a browser approval |
| 7 | `scripts/verify-live.js` | every surface says 0.5.0 |

If the Mac app is not signed by then: the release workflow must leave the Mac out on purpose (T036), and the site's Mac buttons point to `npx cheaper`. The npm release does not
wait.

After each step: read it back, compare, and only then go on.

## Who edits which shared file

| File | One writer at a time, in this order |
|---|---|
| `.github/workflows/ci.yml` | T001, T003, T020 |
| `cli/package.json`, `CHANGELOG.md` | T020, T050 |
| `cli/assets/gateway/requirements.txt` | T020 before T032 |
| cheaper-desktop `.github/workflows/release.yml` | T029, T032, T036 |
| `cli/src/harnesses.js` | T052, T014 |
| cheaper-desktop `main.js`, `package.json` | T029, T031, T032, T033, T034, T036; 008's tasks take turns with these through the coordinator |
| cheaper-web `web/*.html` headers | T061 only |
| `features.py`, `layer_catalog.py` | No task here since 2026-12-24 (T012 only checks). `features.py` belongs to 007, 002 and 008 in turn |

`cli/assets/gateway/app/app.py` and `router.py` are not edited by any task here.

## Constitution Check

| Principle | How this plan meets it |
|---|---|
| I. Never break the harness | FR-019: nothing connects Claude by itself; the real conversation starts in observe mode |
| II. The user's machine comes first | The latency limit is not raised; the runtime's size and start time are measured and shown |
| III. Honest numbers | FR-007, FR-023, FR-027, FR-029; "nothing to do" is not a pass |
| IV. Evidence before promotion | The gate. No feature acts by default: `tool_diet`, the one departure, only watches since 2026-12-24 (`4d9df89b`) |
| V. The user is in control | Skip stays; stored `off` choices survive the upgrade (tested); plan can be cancelled without contact. **Departure that follows from the owner's decision of 2026-12-24**: the principle gives each feature an off switch, and the free plan has none for single features (FR-022). The profile switch and the switch for everything stay on every plan |
| VI. Everything started is stopped | Smoke tests count processes and files after uninstall |
| VII. Content stays on the machine | Billing and account carry no prompt text; the public diff is scanned |
| VIII. Source ships with test and document | Every task names both |

## Mandate pillars

- **Speed**: first window at once, dashboard within 60 seconds on a clean Mac (SC-004); no download at first start. **Reliability**: no Python needed; the app works
  when the account service is down. **Convenience**: one window, one choice, free tier ready. **Consistency**: brand registry marks and the existing dashboard styles; light
  and dark checked separately. Desktop start time and page speed are `unverified` until measured.
- **Backend** (account and billing). **Speed**: the app reads its plan from a stored answer, never on a request to a model. **Reliability**: last good answer
  offline, time limits on calls. **Consistency**: one record per payment message id; plan changes in one transaction. **Redundancy**: the payment provider is the source
  that a daily comparison repairs from; the database restore is tried in staging, by the owner.

## Risks and rollback

| Risk | Answer | Way back |
|---|---|---|
| 002 up to T082 is long | It is the owner's main question, so the release waits for it. The coordinator may ship 0.5.0 without it only if the owner says so; then the release notes say "not yet run on real Claude" | - |
| 006, 007 or 008 is late | 006: freeze with the last checked catalog and say its date. 007: compressing features ship off. 008: ship the icon without the figure | A later release |
| Bundled runtime breaks signing or is too large | Tried on day one of Phase 3 with an empty app | Keep the user's Python, and say so on the download page |
| No Apple certificate in time | 0.5.0 ships on npm, website, Windows and Linux without a Mac app | The Mac app follows as 0.5.1 |
| The jump to a current Electron breaks something | First task of the phase, on GitHub's machines, one main version step at a time if needed | Stay unreleased; never go back to 31 |
| The public 0.4.1 Mac file has the same engine and may be called malware | The coordinator asks the owner whether to take the Mac buttons down now | Put them back |
| npm 0.5.0 is faulty | Publish last, after the packed-file tests | Point `latest` back to 0.4.2, publish 0.5.1, mark 0.5.0 deprecated |
| A website deploy breaks a live page | List the live addresses before, and check each after | `wrangler rollback` |
| Several specs edit the desktop app at once | The order in the table above, kept by the coordinator | - |

## Not decided here

The spec's five owner questions. Each has a default, and no task waits for an answer.

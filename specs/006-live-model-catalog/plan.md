# Implementation Plan: live model catalog

**Spec**: [spec.md](./spec.md) | **Research**: [research.md](./research.md) | **Contract**: [data-model.md](./data-model.md) | **Tasks**: [tasks.md](./tasks.md) | **Review**: [review.md](./review.md) | **Date**: 2026-12-24

## The brief in short

- **Who**: one Sonnet implementer (medium effort) per task; the coordinator keeps the file order below; the decide-path owner applies router patches; the owner does O1 to O6.
- **What** and **why**: installed copies learn new, retiring and retired models by themselves. Reasons: spec.md, "The brief".
- **When**: the phases below. **Where**: three repositories; the files are named in tasks.md. **How**: this file.
- **Current state, requirements, acceptance criteria, definition of done**: spec.md, in the sections of those names.

## The writer and the reader

```text
vendors' public pages
   │  twice a day, fixed parsers                         WRITER (GitHub Actions + reviewers)
   ▼
collect.js ──► change classes ──► safe ───────────────────┐
                             └──► needs review:           │
                                  branch + issue ─────────┤
                                                          ▼
              cli/catalog/sources/<vendor>.json on dev      one authored source
                                                          │  build.js (checks, evidence, holds, revision)
                                                          ▼
              app/model_prices.json on dev ── same bytes ──► sign, in a run of main only ──► branch "catalog"
                     │ packed into npm and desktop                              v2/catalog.signed.json
                     ▼                                                                   │ daily, or on request
              bundled list                                                               ▼
                     └──────────────► newest valid revision wins ◄──────── ~/.cheaper/catalog/current.json
                                              │                        READER (gateway in Python, CLI in Node)
                                              ▼
                       prices, lifecycle, targets, capabilities, `cheaper models`
```

- **The published payload is byte for byte `app/model_prices.json` of a commit on `dev`.** So the list inside a release is always a published one (FR-027), and there is one file to test.
- The `catalog` branch holds the signed file, the readable copy and the watch job's own memory (`state/`). Nobody edits it by hand.
- **Signing happens in runs of `main` only** (FR-020a). `dev` gets pushes from many agents all day, and whoever can change a workflow that runs with the key can take the key. So the key lives in the environment `catalog-publish`, whose branch
  rule allows `main` alone; GitHub checks that rule against the branch of the run (*read*, GitHub documentation). A run of `main` takes the scripts from `main` and only three things from `dev`, as data: the list, the sources, the approvals.
- **What starts it**: `catalog-publish.yml` looks at `dev` every hour, and the watch job starts it at once through `workflow_dispatch`. A push made with GitHub's own token starts no other workflow, **except** through `workflow_dispatch` and
  `repository_dispatch` (*read*, GitHub documentation). A push to `dev` by a person or agent starts nothing by itself.
- **Three kinds of job, each with the least it needs**: `read` opens the vendors' pages and has no secret and no write access; its parsers come from `dev`, so a broken parser is repaired without moving `main`. `propose` may write to `dev` and to issues.
  `sign` holds the key, gets the finished bytes, checks them again with the code of `main`, and never opens a vendor's page.
- **A proposal is a branch and an issue, not a pull request.** This repository does not let workflows open pull requests (`can_approve_pull_request_reviews` is false, *run*; the default for personal accounts), and none is needed: the reviewer
  takes the commit onto `dev` with an approval file.
- `publish.js` is the gate, not the collector: it sorts the difference from the last published revision (FR-023a), so a direct push to `dev` cannot skip the review.
- **One open question must not stop everybody.** The list goes out as one file, so a single unreviewed change on `dev` would hold back every vendor's retirements. `build.js` therefore keeps a vendor's last built rows while that vendor's
  source holds an unapproved change, prints `held: <vendor>, <ids>`, and builds the rest.

## Technical context

- **Languages**: Node 16 or later without dependencies (CLI), Python 3.10 or later (gateway). No new runtime package in either.
- **What the gateway holds**: one finished object with rows, index, targets and revision, replaced in one assignment. Today `_activate_catalog` sets six globals one after the other, and a changed file is parsed and checked **inside** a
  request (`_current_model_defaults` calls `reload_catalog_if_changed`).
- **New modules, one per job, the same in both runtimes**:

| Job | Node | Python |
|---|---|---|
| Check a document; lifecycle state; the price for a call; who stands in for a target | `cli/src/catalog_doc.js` | `app/catalog_doc.py` |
| Verify the envelope; the public keys | `cli/src/catalog_sig.js` | `app/catalog_sig.py` |
| Choose, install, lock, pin, settings, seen ids | `cli/src/catalog_store.js` | `app/catalog_store.py` |

- `models.js` and `pricing.py` keep their exported names and call these. `models.js` loses its inline list and loads `app/model_prices.json`. The knowledge in its comments moves to a `note` on each row in
  `cli/catalog/sources/`; `build.js` leaves notes out of the shipped file.
- **Gateway file list**: the CLI (`GATEWAY_CODE` in `cli/src/freshness.js`) and the gateway (`_code_sha` in `app.py`) both hash every `.py`, `.json` and `.html` file in `app/`, so new modules need no
  registration (*read*).
- **Limits** (`proposed`, measure before relying on them): document under 512 KB (today 29 KB); check plus install under 200 ms; RSA check in Python under 10 ms; request path unchanged, one `stat`.

## Phases

| Phase | Result | Needs | Runs beside |
|---|---|---|---|
| **0. Refresh now** | Today's facts on today's schema; no retired model allowed as a target | nothing | 1 |
| **1. The document** | Schema 2, one source per vendor, one set of checks in two runtimes, lifecycle, full refresh | 0 for the data file | 2, except the shared files below |
| **2. Reader and channel** | Signed fetch, install, last-good, pin, rollback, automatic in CLI and gateway; publish job | 1; T040 from Phase 4; O1 and O3 to go live | 4 |
| **3. Using it** | Stand-ins for unusable targets (**T030 belongs to 0.5.0**), provider lifecycle, unknown ids, facts out of code | 1; T022; the decide-path owner | 4 |
| **4. The watcher** | Collector per vendor, change classes, schedule, alarms | 1; 2 to publish; O2 for the schedule | 3, 5 |
| **5. Seeing it** | `cheaper models`, status, docs, desktop, web | 1, 2 | 4 |
| **6. Proof** | The published package learns a model without an upgrade; 7 days live | 2, 3, 5; spec 005's release (O5) | nothing |

**Release 0.5.0 needs Phases 0, 1 and 2 and T030 with its router patch, with O1 and O3 done.** The channel can bring data later, never code. Without T030, a slot cannot be left out, and xAI's cheap slot probably has to be (tasks.md, D12);
and a copy whose target retires goes on using it.

**When T030 may wait.** Spec 007's rule "no other model without a record" (its T040 and T042) is on its list for the same release, and no record exists yet. With both of them in 0.5.0 no request is answered by another model than the one it names. So until the
first swap record ships, which takes a release anyway, a retired target reaches only requests that name no model. So 0.5.0 may go without T030 only if all three hold: those two tasks are in it; every slot has a priced, usable target (D12 solved without leaving the slot out);
and it ships no swap record. T030 then goes into the release that brings the first one.

**For the coordinator, to settle with spec 005** (this spec does not edit it):

1. Its FR-010 and T021 ask only for a refreshed list, and its risk table freezes without 006 if 006 is late. If 0.5.0 is frozen with today's reader, its users keep an address on `main` that moves only with a release, and the owner's request is not
   met until a second release. If the release cannot wait, the fallback is task T027: today's reader pointed at `v1/` on the `catalog` branch, unsigned, which this plan does not recommend because that address then has to be kept alive.
2. Its owner's table lacks O1 and O3. Both come **before** the freeze (its T071), because the public keys are part of the candidate and the live file is tried first.
3. A commit by the watch job has no CI run of its own. The candidate must be a commit that has one (its FR-001).
4. Its FR-034 promotes with the existing scripts, so O4 must not ask for pull requests on `main`.

**And with spec 007** (both settled by its author the same day, `88c79379`; whoever builds either side keeps them):

5. Its proof record holds a digest of the values a feature reads from the live price and model list (`live_digest`), and it covers only the models that the record names. Over the whole list, each new row that the watch job adds would switch every
   such feature back to watching on every computer until the next release.
6. Its first swap record (its T054) ships only after T030 here.

## Approach by phase

### Phase 0

Correct what schema 1 can say: long-context price of `gpt-5.5-pro`, the dated Gemini 3.6 Flash price from the first day it was read, real Mistral ids as aliases, `routingEligible: false` on 27 retired rows. What it cannot
say waits for Phase 1: redirects, off-peak prices, models without a price, per-vendor dates. Every page is read again on the day of the change.

### Official prices (FR-036 to FR-039)

1. **The rule sits in the build, not in a promise.** `cli/catalog/official-hosts.json` lists each vendor's own hosts. `build.js` ships a price block only with an evidence entry whose address is on that list. No entry: the block is left out, the
   build prints the row, and readers show "price unknown". **For the real sources this starts with the last commit of T015, not earlier**: after the move (T013) no row has evidence yet, so the rule would take every price away, those of the
   route targets included, and the list would fail its own check. `publish.js` applies it always, so nothing unproven can go out in between.
2. **Moving the rows proves nothing about them.** The script of T013 carries the numbers over and writes **no** evidence. Only a person or agent who opened the page adds it (T015). A script that stamps "read on 2026-12-15" on every row would turn
   guesses into facts: Kimi's prices came from other sites, and the comment above the Gemini 4 rows says that nobody read them on Google's page.
3. **Open rows are data.** `cli/catalog/due.json` holds the lines of "Rows due now" in tasks.md. Once the rule is on, an open line keeps its price out of the build (one exception, D12, is explained in T015), and
   `publish.js` publishes nothing before the lines are closed.
4. **Factors go.** Readers stop multiplying by 0.5 and 1.8 and stop working out cache prices by ratio. `build.js` writes the vendor's numbers for each kind of call. *Why*: on 2026-12-24 the factor 1.8 was right for Gemini's priority price and wrong
   for `gpt-5.5` (2.5) and `gpt-4.1` (1.75); 0.5 was wrong for cached input of Gemini 3.1 Pro in a batch, which costs the same as outside one.
5. **The past stays.** `publish.js` compares, for every id, the price on each boundary day of a window in either list, the day before and after it, and the day before the new revision. A difference that `corrects` does not name is a stop. This matters
   because reports hold tokens and days, not dollars, and price every past call again from the list in use.
6. **The savings total will drop**, for calls with no official price and for swaps between models that count tokens differently. The owner accepted that. Release notes say so.

### Phase 1

1. Write the shared cases first: `cli/test/fixtures/catalog/cases/`, one file per case, plus `expect.json` with the verdict and code. Both test suites read the same folder and fail if it holds fewer than 40.
2. Write `catalog_doc` in both runtimes until all cases agree. data-model.md, section 5, lists where the two JSON readers differ or are both too lenient. Python must refuse duplicate keys and `NaN`, which its JSON reader accepts by default. Node must scan
   the text for duplicate keys, because `JSON.parse` keeps the last one and offers no hook.
3. Move the rows to `cli/catalog/sources/<vendor>.json` by a script, then compare: for every id and 5 dates, the price before and after the move is equal. Delete the script afterwards.
4. Keep the meaning of `resolveModel` and `resolve_model`: a row comes back only when it has a price. Then the callers that ask `!= null` stay right, and only those that want facts change to `catalogRow`.
5. Build the evidence rule and try it on planted rows (T016). Then read the pages, vendor by vendor, one commit each (T015). The last of these commits switches the rule on for the real sources. So the list on `dev` loads after every commit.

### Phase 2

- **Signature in Python**: `pow(sig, 65537, n)`, turned into 384 bytes, compared in full with the expected block (`00 01 FF… 00`, the fixed SHA-256 prefix, the hash). About 25 lines. Cases: good, one bit changed in payload,
  signature or key id, short padding, extra bytes after the hash, wrong algorithm name, empty list of signatures, **the signature number plus the modulus** (Node refuses it, `pow` accepts it, *run*), 5 signatures, base64 with a line break, a stray
  character, the URL form or no padding, and an envelope nested 100,000 deep. Both runtimes run all of them. A second reviewer reads this file.
- **Gateway**: an HTTP client of its own; stream the response with a byte count and one time limit over the whole; wait times per FR-010 kept in `refresh-state.json`, shared with the CLI so that the two do not both fetch. The loop wakes at least every
  15 minutes and compares calendar time: `asyncio.sleep` runs on a clock that stands still while a Mac sleeps (*run*: `mach_absolute_time`), so one 24-hour sleep can last days on a laptop. The same loop, once a minute, looks at the dates of
  `current.json` and `settings.json`, and does the loading in a thread.
- **CLI**: `bin/cheaper.js` starts a detached child after the command's own work, only if the check is due. Never for the Stop-hook command when a gateway is running. `tagline.js` is not edited. The child writes its own process record: `record()` asks the
  system for the start time, which on Windows means starting PowerShell, and that must not happen in the user's command.
- **Install rule** lives in one function per runtime. `install_catalog_document` and `installDocument` become thin callers.
- **Tests stay offline.** The browser suite starts a real gateway with the refresh on, and about 15 CLI test files start the real CLI with a fresh home. Both would fetch and use the list of the day, and results would change from day to day.
  The switch is set in `playwright.config.js` and in the CLI's test script, and a test asserts that it is.
- **Publish job** (`.github/workflows/catalog-publish.yml`, on `main`: every hour and by `workflow_dispatch`). Job `check`, without the key: take the data from `dev`, run `sync-prices.js --check`, both validators, the change rules with the approval files,
  the price of earlier days, and the published-version check. Job `sign`, in the environment `catalog-publish`: check the bytes again, sign, commit to `catalog`, wait for the raw address to show the revision, then install it with a clean reader. Nothing new
  on `dev`: it ends after one comparison. Before O2 it can be tried by a push to a branch named `catalog-dry-run/*`: test key, no commit. The first publication (O3) is made by the owner with the same script.

### Phase 3

- **Stand-ins** (FR-015): `usableTargets(family, day, available)` of data-model.md, section 4, replaces every direct read of `route_targets`: `_current_model_defaults`, `_env_model_map`, `representative_for`, the reseller route,
  `fingerprints_mistral.py`, `fingerprints_openai.py`, and in JavaScript `ROUTE_TARGET_BY_TIER`, `routeTargetsFor` and `defaultModels`. `select_model_map` cannot stay as it is: when the account's list is unknown, empty, or holds none of the
  candidates, it returns the listed target, retired or not (*run*). Spec 002's patch A3 makes "unknown" the normal case for subscription logins.
- **A slot left out is dangerous until the router knows it** (*run*, `decide` on `4d9df89b`). With `None` in the slot the answer's model is `None`. With the slot missing, `KeyError`, which is a failed request. In both cases `_map_family` returns nothing, so
  the rule against other vendors' models is **off for the whole route**: `grok-4.3` is answered by `claude-haiku-5-5`. `_triage_tier` reads `["haiku"]` outside its `try`. So the patch for `router.py`, its twin `classify.js`, and `app.py`
  goes into the **same commit** as the change that can leave a slot out.
- **Same price** (FR-015b): `cand_cost > req_cost` lets an equal price through, so each new Claude generation at the old price is answered by the previous one. Equal and another model: the caller's model, with no step down.
- **Order with spec 007**: its rule (FR-018 there, checked by `route_evidence.permit` after `decide`) comes first and allows no other model without a record, stand-ins included. The rules here decide what `decide` proposes. They show in what Cheaper
  notes as "would have used", and in answers from the first swap record on. `decide` itself must not fail before that check: a missing slot that raises an error is a fault on every request of that vendor.
- **Unknown ids** (FR-017): a patch with its tests for the decide-path owner, for `router.py` and its twin in `cli/src/peek/classify.js`. It changes only requests for a model without a price or without a tier. *Why also with a price*: a row that the watch job
  adds by itself has a price and no tier. With that row, easy requests for the new model go to Haiku; without it they went out unchanged (*run*). A listing must not change who answers.
- **Facts out of code** (FR-018): `effort_downgrade`, `cache_prefix` and `model_switch` ask `catalog_doc.capability(id, name)` first and their present table second. A test compares the two for every listed model. The tables
  then shrink. `hoist` and `delta` read `cache_prefix`, and they are the first features that spec 007 will prove, so their records are renewed in the same commit, and point 5 above is settled first. `check-model-literals.js` lists every model id in gateway code and compares it with the exceptions file.

### Phase 4

- One parser per vendor in `cli/scripts/catalog/vendors/`. Each names its page, the heading and the column titles it expects, the smallest number of rows, and the ids that must be present. Anything else is a **stop for that vendor**, and so is a
  state word it does not know, a redirect to a host outside `official-hosts.json`, and a price that is not a plain number.
- Parse tables by heading and column name, never by position. For Google, read cells without removing tags first, because of the bare `<=`.
- Output: a proposed source file plus evidence (address, day, hash of the page, the values read). Pages themselves are not stored in the repository.
- `classify-change.js` returns `safe`, `review` or `stop` with the rule's name, from FR-022 to FR-024. Pure function, table-tested. What no rule names is `review`.
- **"Seen twice" needs a memory.** `state/sightings.json` on the `catalog` branch holds, per id and field: the value, when it was first seen, and the hash of the page. The `propose` job writes it, only when it changed. A lost file means one more wait, never
  an early publication. The 2-times limit counts from the last reviewed price or the price of 30 days ago: counted from the last run, four small steps in a day would make 16 times.
- **Text from pages goes into issues as data**: inside code marks, cut to 200 characters, with `@` and links made harmless, so that a page can neither call people nor speak to the agent that reads the issue.
- **When `dev` has moved**, which happens many times a day: fetch, build again from the sources on the new tip, check again, push; at most 5 times, never by force. Two builds can pick the same `revision` for different content; `build.js` then
  takes the next number, and `sync-prices.js --check` fails on a file that the sources do not build.
- Order of vendors: Anthropic, OpenAI, Google, xAI, Mistral, DeepSeek (all with a plain-text page), then Moonshot, Microsoft, Meta, Qwen. Moonshot and Qwen stay `tracked: false` for prices until a readable price source exists.
- Fetch politely: one request per page per run, an honest user agent, obey `robots.txt`. Read each site's terms before its parser is switched on, and record the answer.
- **Alarms**: one GitHub issue per vendor problem, updated rather than repeated; an issue when no revision appeared for 8 days. Clients show "out of date" at 14 days, so a dead job cannot stay hidden.

### Phase 5

`cheaper models` and a fuller `catalog status`. The desktop window shows the gateway's dashboard and has no page of its own (`renderer/index.html` is loaded by no window, and two of its tests keep it so), so the status line goes into `dashboard.html`, in the
turn that spec 008's T030 sets. The website's `trackers.js` figures are generated from the list; spec 005 owns the page layout and its `support.json`, so the generator writes the data and 005's tasks read it.

## Who edits which shared file

| File | Order, one writer at a time |
|---|---|
| `cli/src/peek/models.js` | T001, T013, T014 |
| `app/pricing.py`, `cli/src/peek/pricing.js` | T013, T014, T022, T030 |
| `app/model_discovery.py` | T002, T030, T031 |
| `cli/catalog/sources/` | T013, T015, T033, then the collector |
| `cli/scripts/catalog/build.js` | T013, T016, T015 (one constant), T025 |
| `app/metrics.py`, `app/store.py`, `app/reporting.py`, `cli/src/peek/derive.js`, `emit.js`, `adapters.js` | T017, before spec 008's T012, T014 and T015 |
| `app/dashboard.html` | T051, in the turn that spec 008's T030 sets |
| `playwright.config.js` | T022 |
| `app/model_prices.json` | Generated: whoever changes sources, through the coordinator |
| `cli/src/catalog.js`, `cli/bin/cheaper.js` | T023, T024, T050 |
| `app/app.py` | Decide-path owner applies the patches in this order: 007's T043 and T042, 008's T011, then T022, T017, T030, T031, T032. Each is made on top of those that have landed |
| `app/router.py`, `cli/src/peek/classify.js` | Decide-path owner applies T030, T032, T034 |
| `app/effort_downgrade.py`, `cache_prefix.py`, `model_switch.py`, `context_advice.py` | T033 |
| `app/fingerprints_gemini.py`, `_kimi.py`, `_qwen.py`, `_meta.py`, `_deepseek.py`, `_mistral.py`, `_openai.py` | T035 |
| `.github/workflows/ci.yml` | After spec 005's T001, T003 and T020 |
| `CHANGELOG.md`, `README.md` | T052, after spec 005's T020 and before its T050 |

## Constitution Check

| Principle | How this plan meets it |
|---|---|
| I. Never break the harness | FR-012, FR-019: every failure leaves the list in use. No stand-in means the caller's own model, and the router learns that before any slot can be left out (FR-015a) |
| II. The user's machine comes first | One small download a day, no new package, limits in FR-011 to FR-013, measured in T026 |
| III. Honest numbers | Official price or none (FR-036); "price unknown" is never zero and in no total; the past does not change (FR-038) |
| IV. Evidence before promotion | Approval needs a review and, for a target, spec 007's record; the watcher can only take approval away |
| V. The user is in control | `auto off`, `pin`, `rollback`, all kept across updates |
| VI. Everything started is stopped | The background check lives 15 s at most; the folder has 6 named files with limits; the lock expires |
| VII. Content stays on the machine | FR-029, FR-030 |
| VIII. Source ships with test and document | Every task names both |

## Mandate pillars

- **Speed**: requests never wait for the list. **Reliability**: three lists to fall back on. **Consistency**: one source, one checker per runtime, one case folder. **Redundancy**: installed, last-good and bundled copies; the list itself
  can name further addresses, which need no trust, because the signature travels with the file. **Convenience**: nothing to do; one command to see or undo. No target is measured yet: `unverified`.

## Risks and rollback

| Risk | Answer | Way back |
|---|---|---|
| Signing key stolen | The key is within reach of `main` only (FR-020a). A thief also needs write access to the branch, and every revision is a public commit | Remove the secret, sign with the second key a list that ends the first (FR-040). Copies follow at their next check. A release then brings a new second key |
| Whoever can move `main` can sign | A real limit of keeping the key in GitHub, stated in the docs. Every agent on this Mac pushes with the owner's account, so this is a rule and a second step, not a wall | Move signing to the owner's machine |
| A mistaken or forged list with a far-off revision number | Readers refuse a day more than 2 days ahead, the publisher any later than today (FR-008). Without this no later list would ever be "newer" | - |
| The repository is renamed, moved or made private | Every installed copy would stop updating. `addresses` in the signed list points to a new place first (FR-042); clients show "out of date" after 14 days | Bring the address back |
| One bad row on `dev` stops all publishing | Held per vendor (FR-023a); an issue names the row | Approve or undo that change |
| A wrong but valid price is published | Two readings, narrow change classes, the vendor's host list, a hand check of 20 rows | New revision; `rollback` on the client |
| A vendor redesigns a page | Stop for that vendor and an issue; its `checked_at` stands still | Fix the parser |
| Moving rows out of `models.js` breaks prices | Before-and-after comparison for every id | Revert one commit; nothing published yet |
| A new list ends proofs of spec 007, and features that work today stop on every computer at once | The publish job runs that spec's gate on the new list; a record that would end makes the change `review` (FR-023) | A corrected list; else the next release with a new record |
| Too much becomes "price unknown" | T016 prints every row and kind of call without a price; the pages of Anthropic, OpenAI and Google are read first | Add the evidence, not the guess |
| `dev` CI is red for other reasons | The publish job runs its own checks and does not wait for CI | - |
| The approved second rewrite of `dev` | It changes commit ids, not the `catalog` branch. Pause the publish job during it | Run the job again |
| GitHub stops the schedule after 60 quiet days, or `main` lacks the file | The 8-day issue cannot fire if the job is dead, so the client's 14-day notice is the backstop | Run by hand |

## Complexity tracking

| Extra | Why needed | Simpler way rejected because |
|---|---|---|
| A signature | The list decides which model gets a user's prompt and what we say it cost | HTTPS alone trusts everyone who can write a branch with no protection |
| Two implementations of the reader | The gateway runs without Node in Docker; the CLI runs without Python | One runtime would leave the other stale. The shared cases keep them equal |
| A second key that can end the first | Losing the only key, or having it stolen, would need a release to repair | One key, or two of equal weight: a thief could then end the good one |
| `addresses`, `priceNeeds`, unknown words ignored | The reader in 0.5.0 cannot be changed for people who do not upgrade, so what it must survive has to be in it from the start | Adding them later reaches only those who upgrade |
| An approval file and holds per vendor | Someone other than the author has to look at a change that moves money, and nobody waits for another vendor's question | A pull request cannot be opened by a workflow here, and one list for all would stop as a whole |

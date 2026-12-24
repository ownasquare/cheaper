# Implementation Plan: live model catalog

**Spec**: [spec.md](./spec.md) | **Research**: [research.md](./research.md) | **Contract**: [data-model.md](./data-model.md) | **Tasks**: [tasks.md](./tasks.md) | **Date**: 2026-12-24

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
collect.js ──► change classes ──► safe ──────────────┐
                             └──► needs review: PR ──┤
                                                     ▼
              cli/catalog/sources/<vendor>.json on dev      one authored source
                                                     │  build.js (checks, revision)
                                                     ▼
              app/model_prices.json on dev  ── same bytes ──► sign ──► branch "catalog"
                     │ packed into npm and desktop                     v2/catalog.signed.json
                     ▼                                                          │ daily, or on request
              bundled list                                                      ▼
                     └──────────────► newest valid revision wins ◄──── ~/.cheaper/catalog/current.json
                                              │                        READER (gateway in Python, CLI in Node)
                                              ▼
                       prices, lifecycle, targets, capabilities, `cheaper models`
```

- **The published payload is byte for byte `app/model_prices.json` of a commit on `dev`.** So the list inside a release is always a published one (FR-027), and there is one file to test.
- The `catalog` branch holds outputs only: the signed file and the readable copy. Nobody edits it by hand.
- A push to `dev` by a person or an agent that changes that file starts the publish job. That trigger works from `dev`. Only the **scheduled** collector needs its file on `main` (O2).
- A push made by a workflow with GitHub's own token does **not** start another workflow (*read*, GitHub documentation). So the collector's job runs the same publish script itself, after its commit. Checks on proposals it opens wait
  for someone to press "Approve workflows to run".
- `publish.js` is the gate, not the collector: it sorts the difference from the last published revision (FR-023a), so a direct push to `dev` cannot skip the review.

## Technical context

- **Languages**: Node 16 or later without dependencies (CLI), Python 3.10 or later (gateway). No new runtime package in either.
- **New modules, one per job, the same in both runtimes**:

| Job | Node | Python |
|---|---|---|
| Check a document; lifecycle state; the price entry for a day and hour | `cli/src/catalog_doc.js` | `app/catalog_doc.py` |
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
| **3. Using it** | Price-aware replacement, provider lifecycle, unknown ids, facts out of code | 1; T022; the decide-path owner | 4 |
| **4. The watcher** | Collector per vendor, change classes, schedule, alarms | 1; 2 to publish; O2 for the schedule | 3, 5 |
| **5. Seeing it** | `cheaper models`, status, docs, desktop, web | 1, 2 | 4 |
| **6. Proof** | The published package learns a model without an upgrade; 7 days live | 2, 3, 5; spec 005's release (O5) | nothing |

**Release 0.5.0 needs Phases 0, 1 and 2, with O1 and O3 done.** Spec 005 differs: its FR-010 and T021 ask only for a refreshed list, and its risk table freezes without 006 if 006 is late. **The coordinator must
reconcile the two**; this spec does not edit 005. If 0.5.0 is frozen with today's reader, its users keep an address on `main` that
moves only with a release, and the owner's request is not met until a second release. If the release cannot wait, the fallback is task T027: today's reader pointed at `v1/` on the `catalog`
branch, unsigned, which this plan does not recommend because that address then has to be kept alive.

## Approach by phase

### Phase 0

Correct what schema 1 can say: long-context price of `gpt-5.5-pro`, the dated Gemini 3.6 Flash price from the first day it was read, real Mistral ids as aliases, `routingEligible: false` on 27 retired rows. What it cannot
say waits for Phase 1: redirects, off-peak prices, models without a price, per-vendor dates. Every page is read again on the day of the change.

### Phase 1

1. Write the shared cases first: `cli/test/fixtures/catalog/cases/`, one file per case, plus `expect.json` with the verdict and code. Both test suites read the same folder and fail if it holds fewer than 40.
2. Write `catalog_doc` in both runtimes until all cases agree. Python must refuse duplicate keys and `NaN`, which its JSON reader accepts by default.
3. Move the rows to `cli/catalog/sources/<vendor>.json` by a script, then compare: for every id and 5 dates, the price before and after the move is equal. Delete the script afterwards.
4. Apply the rest of the refresh.

### Phase 2

- **Signature in Python**: `pow(sig, 65537, n)`, turned into 384 bytes, compared in full with the expected block (`00 01 FF… 00`, the fixed SHA-256 prefix, the hash). About 25 lines. Cases: good, one bit changed in payload,
  signature or key id, short padding, extra bytes after the hash, wrong algorithm name, empty list of signatures. Both runtimes run all of them. A second reviewer reads this file.
- **Gateway**: stream the response with a byte count; wait times per FR-010 kept in `refresh-state.json`, shared with the CLI so that the two do not both fetch.
- **CLI**: `bin/cheaper.js` starts a detached child after the command's own work, only if the check is due. Never for the Stop-hook command when a gateway is running. `tagline.js` is not edited.
- **Install rule** lives in one function per runtime. `install_catalog_document` and `installDocument` become thin callers.
- **Publish job** (`.github/workflows/catalog-publish.yml`, on push to `dev` for `model_prices.json`): check out the commit, run `sync-prices.js --check`, both validators, the change rules with the approval file, and the published-version check, sign with the
  key from the protected environment `catalog-publish`, commit to `catalog`, wait for the raw address to show the revision, then install it with a clean reader. Until O1 is done it runs with a test key and stops before the commit.

### Phase 3

- **Replacement** (FR-015): `route_candidates_for(family, tier, day)` returns only usable rows, sorted with the target first, then by price, and none dearer than the target. `select_model_map` stays as it is. If the list
  is empty, the slot holds nothing and the caller's model is used. How `decide()` treats an empty slot is the decide-path owner's patch.
- **Unknown ids** (FR-017): a patch with its tests for the decide-path owner, for `router.py` and its twin in `cli/src/peek/classify.js`. It changes only the case "no tier and no price".
- **Facts out of code** (FR-018): `effort_downgrade`, `cache_prefix` and `model_switch` ask `catalog_doc.capability(id, name)` first and their present table second. A test compares the two for every listed model. The tables
  then shrink. `check-model-literals.js` lists every model id in gateway code and compares it with the exceptions file.

### Phase 4

- One parser per vendor in `cli/scripts/catalog/vendors/`. Each names its page, the heading and the column titles it expects, the smallest number of rows, and the ids that must be present. Anything else is a **stop for that vendor**.
- Parse tables by heading and column name, never by position. For Google, read cells without removing tags first, because of the bare `<=`.
- Output: a proposed source file plus evidence (address, day, hash of the page, the values read). Pages themselves are not stored in the repository.
- `classify-change.js` returns `safe`, `review` or `stop` with the rule's name, from FR-022 to FR-024. Pure function, table-tested.
- Order of vendors: Anthropic, OpenAI, Google, xAI, Mistral, DeepSeek (all with a plain-text page), then Moonshot, Microsoft, Meta, Qwen. Moonshot and Qwen stay `tracked: false` for prices until a readable price source exists.
- Fetch politely: one request per page per run, an honest user agent, obey `robots.txt`. Read each site's terms before its parser is switched on, and record the answer.
- **Alarms**: one GitHub issue per vendor problem, updated rather than repeated; an issue when no revision appeared for 8 days. Clients show "out of date" at 14 days, so a dead job cannot stay hidden.

### Phase 5

`cheaper models` and a fuller `catalog status`. Desktop shows the same status from `/healthz` and adds no second list. The website's `trackers.js` figures are generated from the list; spec 005 owns the page layout and its `support.json`,
so the generator writes the data and 005's tasks read it.

## Who edits which shared file

| File | Order, one writer at a time |
|---|---|
| `cli/src/peek/models.js` | T001, T013, T014 |
| `app/pricing.py`, `cli/src/peek/pricing.js` | T013, T014, T022, T030 |
| `app/model_discovery.py` | T002, T031 |
| `cli/catalog/sources/` | T013, T015, T033, then the collector |
| `app/model_prices.json` | Generated: whoever changes sources, through the coordinator |
| `cli/src/catalog.js`, `cli/bin/cheaper.js` | T023, T024, T050 |
| `app/app.py` | Decide-path owner applies the patches in this order: T022, T030, T031, T032 |
| `app/router.py`, `cli/src/peek/classify.js` | Decide-path owner applies T032, T034 |
| `app/effort_downgrade.py`, `cache_prefix.py`, `model_switch.py` | T033 |
| `.github/workflows/ci.yml` | After spec 005's T001, T003 and T020 |
| `CHANGELOG.md`, `README.md` | T052, after spec 005's T020 and before its T050 |

## Constitution Check

| Principle | How this plan meets it |
|---|---|
| I. Never break the harness | FR-012, FR-019: every failure leaves the list in use. A replacement that does not exist means the caller's own model |
| II. The user's machine comes first | One small download a day, no new package, limits in FR-011 to FR-013, measured in T026 |
| III. Honest numbers | "No price" is never zero; unverified prices are labelled and never a target; redirects priced from their day |
| IV. Evidence before promotion | Approval needs a review; the watcher can only take approval away |
| V. The user is in control | `auto off`, `pin`, `rollback`, all kept across updates |
| VI. Everything started is stopped | The background check lives 15 s at most; the folder has 6 named files with limits; the lock expires |
| VII. Content stays on the machine | FR-029, FR-030 |
| VIII. Source ships with test and document | Every task names both |

## Mandate pillars

- **Speed**: requests never wait for the list. **Reliability**: three lists to fall back on. **Consistency**: one source, one checker per runtime, one case folder. **Redundancy**: installed, last-good and bundled copies; a mirror
  address can be added later without trust, because the signature travels with the file. **Convenience**: nothing to do; one command to see or undo. No target is measured yet: `unverified`.

## Risks and rollback

| Risk | Answer | Way back |
|---|---|---|
| Signing key stolen | The thief also needs write access to the branch, and every revision is a public commit. Limit both (O4) | Remove the secret, sign with the second key. Both keys can sign until a release drops the first |
| Whoever can edit workflows on this repository can sign | A real limit of keeping the key in GitHub. Accepted for now and stated in the docs | Move signing to the owner's machine |
| A wrong but valid price is published | Two readings, change classes, a hand check of 20 rows | New revision; `rollback` on the client |
| A vendor redesigns a page | Stop for that vendor and an issue; its `checked_at` stands still | Fix the parser |
| Moving rows out of `models.js` breaks prices | Before-and-after comparison for every id | Revert one commit; nothing published yet |
| `dev` CI is red for other reasons | The publish job runs its own checks and does not wait for CI | - |
| The approved second rewrite of `dev` | It changes commit ids, not the `catalog` branch. Pause the publish job during it | Run the job again |
| GitHub stops the schedule after 60 quiet days, or `main` lacks the file | The 8-day issue cannot fire if the job is dead, so the client's 14-day notice is the backstop | Run by hand |

## Complexity tracking

| Extra | Why needed | Simpler way rejected because |
|---|---|---|
| A signature | The list decides which model gets a user's prompt and what we say it cost | HTTPS alone trusts everyone who can write a branch with no protection |
| Two implementations of the reader | The gateway runs without Node in Docker; the CLI runs without Python | One runtime would leave the other stale. The shared cases keep them equal |
| A second key | Losing the only key would need a release to repair | - |

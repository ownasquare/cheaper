# Feature Specification: live model catalog

**Feature directory**: `specs/006-live-model-catalog` | **Created**: 2026-12-24 | **Branch**: `wt/model-catalog-spec`

**Status**: Draft. The one maximum-effort review the owner's rule asks for has **not** been run, and it applies here.

**Code read at**: cheaper-app `cb4bf79c`, cheaper-desktop `6ce4aea`, cheaper-web `ae09fc9` (each `origin/dev`, 2026-12-24).

**Input**: the owner, by voice, 2026-12-24 (speech-to-text, paraphrased):

> Cheaper went stale because it could not recognise newer models as they came out. For each AI company it should know which models there are, what they
> do, and which are current, retired, being decommissioned or upcoming. Do a full refresh of that, and also have a way to manage it
> automatically, so that Cheaper does not need a new software update every time new models come up. This is one of the most important things: being up to
> date and current.

## The brief

- **Who**: Owner: decides, and does the steps under "Only the owner". Users: developers who run Claude or another AI coding tool through Cheaper's CLI, gateway,
  desktop app or website. Builders: one Sonnet implementer (medium effort) per task. Reviewers: a fresh `spec-author-max` pass on this file, once; the decide-path owner for anything in
  the router; a second agent for every catalog change that needs review.
- **What**: a correct list of models now, a signed list that installed copies fetch by themselves, and a daily job that keeps that list right.
- **When**: the refresh first, then the reader, then the channel, then the daily job. The reader and channel must be in release 0.5.0 (spec 005). A user's copy checks once a day and
  whenever the user asks.
- **Where**: `ownasquare/cheaper` (public; folder `cheaper-app`), `ownasquare/cheaper-desktop`, `ownasquare/cheaper-web`. The live list sits on a data-only branch, `catalog`, of
  `ownasquare/cheaper`.
- **How**: [plan.md](./plan.md) and [data-model.md](./data-model.md). It extends the runtime catalog built on 2026-09-09 and replaces its channel, version order and schema.
- **Why**: a model Cheaper does not know has no price and no limit on upgrades, so users get wrong savings and possibly dearer answers. Evidence: [research.md](./research.md).

**In scope**: text models that a coding tool can call, for Anthropic, OpenAI, Google, xAI, DeepSeek, Mistral, Moonshot, Meta, Alibaba (Qwen) and Microsoft.

**Out of scope**: image, audio, video, embedding, moderation and robotics models; sending a vendor's request in a new protocol; subscription plan limits; resellers' prices; judging a model's
quality by running it.

**Must not be touched by this work without its owner**: `router.py` and its callers in `app.py` (decide-path owner), `cli/src/peek/tagline.js` (board rule 2), billing in cheaper-web,
`specs/005-release-readiness`.

## Current state in seven lines

1. The idea is built but not working for anyone. No published Cheaper contains the fetcher: npm 0.4.2 carries a fixed list from 2026-08-09.
2. The address it would fetch is the release branch, last updated 2026-09-09. Builds from `dev` refuse it as too old. A gateway running on a real machine reports a failed refresh and uses its bundled list.
3. Nobody and nothing checks the vendors' pages on a schedule.
4. The list has no idea of "retired" or "upcoming". 27 retired models are still marked as allowed targets.
5. A same-day document can silently remove models. The backup copy is written and never read. The two validators disagree.
6. A model nobody has listed can be sent to a dearer model although upgrades are off.
7. One more release is needed before "no release per model" is true. After it, a new model needs none. A new **vendor protocol** or a new **shape of price** still does.

## User stories

### US1. A new model works the day it is listed (P1)

A developer switches to a model released after they installed Cheaper. **Test**: install the packed CLI, publish a signed test list with a new model on a local server, do not
upgrade, and price a call.

1. **Given** an installed Cheaper and a newer signed list, **when** its daily check runs, **then** the model has its price, state and purpose, with no upgrade and no restart.
2. **Given** a new model nobody has approved for automatic choice, **when** requests are routed, **then** Cheaper never sends anyone to it, and a caller who names it gets correct prices.
3. **Given** a person who uses the CLI and no gateway, **when** a day has passed, **then** the list refreshes too, and the command they typed is not slowed.

### US2. Nobody is sent to a model that is gone (P1)

1. **Given** a target whose retirement day is today, **when** a request is routed, **then** another approved model of the same vendor and tier that costs no more is used, even on a machine that
   has been offline for weeks.
2. **Given** no such model, **then** the caller's own model is used.
3. **Given** a caller who names a retired model, **then** the request goes out as written, the vendor's error reaches them, and Cheaper shows the date and the vendor's suggested successor.
4. **Given** a call made before a model was retired or redirected, **then** its price in reports does not change.

### US3. A bad list cannot hurt me (P1)

1. **Given** a list that is broken, too large, forged, older, or missing models, **then** it is refused, the list in use stays, and the reason is visible.
2. **Given** a damaged installed file, **then** the previous good one is used, then the bundled one.
3. **Given** a valid list with wrong content, **then** the publisher's correction reaches users at their next check, and a user can go back at once with one command.
4. **Given** no network, a blocked address or a full disk, **then** requests to the model provider work as before.

### US4. The list is right today (P1)

**Given** the differences in research.md, section 4, **when** the refresh lands, **then** every row there is corrected, or marked `unverified` with a reason, and every approved model is one the vendor
still offers.

### US5. The vendors are watched (P2)

1. **Given** a new model, retirement notice or price on a vendor's page, **when** the job runs, **then** a safe change is published by itself and any other becomes a proposal with its evidence.
2. **Given** a page that changed shape, **then** nothing from that vendor is changed, the vendor's date does not advance, and an issue is opened.

### US6. I can see what each model is for (P2)

**Given** `cheaper models`, **then** I see each vendor's models with state, purpose, price and dates, and which one Cheaper would choose per tier. `--json` gives the same data.

### US7. Cheaper meets a model before the list has it (P2)

**Given** an id in no list, **then** Cheaper sends the request unchanged when it has neither a price nor a tier for it, shows "no price" and never zero, and tells me the id was seen.

### US8. The same answer everywhere (P3)

The CLI, gateway, desktop app and website show the same revision's facts, or say how old theirs are.

## Requirements

### The list

- **FR-001** The document MUST follow data-model.md, schema 2: revision, vendors, lifecycle, purpose, capabilities, evidence.
- **FR-002** Every price, date and id MUST name the official page it came from and the day it was read, or be listed in `unverified`. Nothing may be filled in from memory, from a reseller, or from a
  similar model.
- **FR-003** Lifecycle state MUST be worked out from dates when read, by one function per runtime with the same answers.
- **FR-004** Only a model that is approved, priced, reviewed for tier and in state `current`, `preview` or `deprecated` before its retirement day may be chosen automatically.
- **FR-005** The refresh in research.md, section 4, MUST be applied first, on today's schema where it can be expressed, so that spec 005 is not held up.
- **FR-006** There MUST be one authored source per vendor, as data. The bundled list, the live list and both runtimes' tables come from it.

### Reading and installing

- **FR-007** A reader MUST verify the signature before it parses the document, then apply every check in data-model.md, section 5, then install in one atomic step under a lock.
- **FR-008** The newer document is the one with the higher `revision`. A document that drops an id MUST be refused.
- **FR-009** `last-good.json` MUST be used when `current.json` fails, and the bundled list when both fail.
- **FR-010** The gateway MUST check at start and every 24 hours, plus or minus 10% at random. After a failure it retries after 1 hour, doubling to 24.
- **FR-011** The CLI MUST start the same check in the background after a command, when no gateway did it and a day has passed. The command's exit does not wait. The background process lives at
  most 15 seconds and there is never more than one.
- **FR-012** The request path MUST never wait for a download, a signature check or a full parse. It may look at a file's date, as today.
- **FR-013** Size and time limits MUST apply while the response is read.
- **FR-014** Both runtimes MUST give the same verdict and the same prices for every file in one shared folder of good and bad documents.

### Using it

- **FR-015** When a target cannot be used, the replacement MUST be of the same vendor and tier, approved, and cost no more per million tokens in plus out than the target. Otherwise the caller's
  model is used. This holds for account discovery too.
- **FR-016** When a provider's own model list says a model is deprecated or retired, that MUST count for that account at once, even if the catalog does not know yet. No extra request is made for this.
- **FR-017** *(needs the decide-path owner's agreement)* A request that names a model with neither tier nor price MUST go out unchanged. An id whose name gives a clear tier keeps today's behaviour.
- **FR-018** Model facts in `effort_downgrade.py`, `cache_prefix.py`, `model_switch.py`, `router.py::_FALLBACK_MODELS` and the plugin skill MUST come from the list, or be named in a file of known
  exceptions that can only shrink. A feature that lacks a fact does nothing for that model.
- **FR-019** A failed, missing or old list MUST NOT block, delay or change a request beyond what the list in use says.

### Publishing

- **FR-020** The live address MUST change without moving `main` or `dev`.
- **FR-021** A job MUST read every tracked vendor at least twice a day with fixed parsers. It MUST NOT use a language model to read ids, prices or dates.
- **FR-022** These changes are **safe** and publish without a person: a new unapproved row; a retirement, deprecation or redirect, or a changed date for one; removing approval from a row that is no target; a price change of at most two times
  either way, seen the same in two runs at least 6 hours apart; a capability or a new API id for an existing row.
- **FR-023** Every other change MUST wait for a review by someone other than its author: approving a model, a tier, a target, a larger price change, undoing a retirement, a new vendor, more than 10
  rows of one vendor in one run, a target left with no replacement.
- **FR-023a** The publish step itself MUST sort the difference from the last published revision by the same rules, whoever made the change, and refuse one that needs review and has no recorded
  approval: who reviewed, what evidence, and the digest of exactly that difference.
- **FR-023b** A target that is deprecated, redirected, or within 60 days of its retirement day MUST open an issue and a proposal naming the replacement, and again at 14 days. The job never moves a target
  by itself and never takes approval from one: until a person or reviewer acts, readers replace it under FR-015.
- **FR-024** A model that vanishes from a page MUST NOT be treated as retired. It opens an issue.
- **FR-025** Before signing, the job MUST run both validators, the price comparison between runtimes, and the validator of every published Cheaper that reads this channel.
- **FR-026** A correction or a return to older content MUST be a new, higher revision that names the bad one.
- **FR-027** The bundled list of a release MUST equal a published revision. Otherwise a new install could hold ids the channel lacks and refuse every update.
- **FR-028** If nothing changed, a new revision is still published every 7 days, so that "checked" and "forgotten" look different.

### Privacy, control and honesty

- **FR-029** The download MUST carry nothing about the user: data-model.md, section 9, "Request". The website's privacy text says that the list is fetched from GitHub, which sees the IP address.
- **FR-030** Ids seen with no row stay on the machine. Cheaper offers to open a pre-filled issue; it never sends one.
- **FR-031** One command MUST turn automatic checks off for the CLI and the gateway and survive restarts and updates: `cheaper catalog auto off`. The existing environment switches keep working.
- **FR-032** `cheaper catalog rollback` MUST return to the previous revision and hold it for 7 days; `cheaper catalog pin` and `unpin` hold any installed revision or release it.
- **FR-033** `cheaper catalog status`, `/healthz` and the desktop app MUST show revision, day checked, source, last failure in words, and "out of date" after 14 days without a new revision (`proposed`).
- **FR-034** A model with no price shows "no price", never zero. An unverified price is labelled.
- **FR-035** The repository is public: no vendor page copies, no user data, no spend figures. Test inputs are small tables written for the test.

## Edge cases

| Case | Expected |
|---|---|
| The computer's clock is wrong | Use the later of the clock and `as_of` for lifecycle; never for prices of past calls |
| Gateway and CLI install at the same moment | The lock; the loser re-reads and finds nothing to do |
| Read-only or missing home folder, container | Bundled list, one warning, no retry storm |
| A company proxy that re-signs HTTPS | Works if the machine trusts it; the signature still protects the content |
| `CHEAPER_CATALOG_URL` points elsewhere | Must carry a valid signature from a known key. Own content goes through `CHEAPER_CATALOG_FILE` |
| Vendor changes a price without a date | A window that starts on the first day we read it; earlier calls keep the earlier price |
| Vendor's pages disagree | The lifecycle page wins for dates, the price page for prices; the row is marked and an issue opened |
| The signing key is lost or stolen | Section "Risks" in plan.md: switch to the second key, already in every package |
| The new list has a wrong but valid price | `withdraws`, a new revision, and `cheaper catalog diff` shows what changed |
| GitHub is down for days | List in use stays; "out of date" after 14 days |
| A model id is reused for a different model | Refused for automatic publishing (price or context jump); a person decides |

## Success criteria

- **SC-001** On a machine with the released CLI and no upgrade, a model added to the channel is priced within 24 hours plus the random 10%, and at once after `cheaper catalog refresh`.
- **SC-002** A model that appears on a tracked vendor's page is in the channel within 24 hours in at least 95% of cases, measured by comparing the vendor's announced date with the revision's time for 60 days.
  `proposed`.
- **SC-003** No model on or past its retirement day is ever chosen automatically, checked with the clock moved forward 1, 30, 180 and 400 days.
- **SC-004** All bad documents in the shared folder (at least 30) are refused by both runtimes with the same code, and at least 10 good ones are accepted.
- **SC-005** Adding the check to a CLI command costs under 20 ms at the 95th percentile, and a gateway request pays nothing measurable (under 1 ms). `proposed`.
- **SC-006** After a bad revision, a corrected one reaches a test client in one check, and `rollback` works offline in under a second.
- **SC-007** 100% of prices have an official page and date, or are labelled unverified.
- **SC-008** A network capture of a refresh shows one address, three request headers beyond the client library's defaults at most, and no identifier.

## Acceptance criteria and the tests that prove them

Each test fails on `cb4bf79c`. "Seen" means the failure was already observed on 2026-12-24.

| # | Test | Fails today because |
|---|---|---|
| A1 | A document with fewer ids and the same day is refused | Accepted (seen, F4) |
| A2 | Broken `current.json`, good `last-good.json`: last-good is used, both runtimes | Bundled is used (seen, F5) |
| A3 | Every shared case gets the same verdict in JS and Python, `cacheRead: null` included | They differ (seen, F6) |
| A4 | No row that is retired on `as_of` is among the automatic candidates | 27 are (seen, F8) |
| A5 | Account without the opus target gets a model that costs no more, or its own | Gets `claude-fable-5`; `gpt-5.5-pro` for OpenAI (seen, F9) |
| A6 | `global.anthropic.claude-opus-5-5` matches in discovery | Does not (seen, F7) |
| A7 | `mistral-large-2512` and `deepseek-flash` have a price | None (seen, F11) |
| A8 | One changed byte in the payload is refused; the same file untouched is accepted | No signature exists |
| A9 | A target that retires tomorrow is used today and replaced the day after, offline | No lifecycle |
| A10 | A `gemini-2.5-pro` call on 2026-11-30 costs the old price, on 2026-12-01 the `gemini-3.8-flash` price | Always the old price (seen) |
| A11 | A gateway that sends an endless response is cut off at 2 MB | Whole body is read first |
| A12 | An unknown id with hard text goes out unchanged (after FR-017 is agreed) | `claude-sonnet-6` is sent to `claude-opus-5-5` (seen, F10) |
| A13 | The packed CLI with a local signed channel learns a model with no upgrade | Published CLI has no fetcher (seen, F1) |
| A14 | A model id written in a gateway module and in neither the list nor the exceptions file fails the check | No such check |
| A15 | A changed vendor table shape yields no change and an issue | No collector |

## Definition of done

1. US1 to US6 pass at a commit on `origin/dev`, with their fail-first proof recorded; US7 as far as the decide-path owner agreed; US8 in all three repositories.
2. The channel has been live for 7 days with at least 14 job runs, no wrong price found by a hand check of 20 random rows, and one practised correction.
3. A copy of the **published** CLI, not a build from source, learned a real new row without an upgrade, and the output is in the document.
4. README, CHANGELOG, `docs/model-catalog/` and the website's privacy text describe what is true.
5. The report names what was not verified. Expected: prices for Moonshot and Qwen, partner-cloud dates, long-term timing (SC-002).

## Only the owner

| Step | Why only the owner | Undo |
|---|---|---|
| **O1** Create two signing keys; store the first as a GitHub secret, keep the second offline | Creates a credential | Replaceable, but the public halves ship in every package: losing both needs a new release |
| **O2** Put the workflow file on `main` | GitHub runs schedules only from the default branch, and moving `main` is the owner's step | Remove the file. **Cheapest moment**: with the 0.5.0 promotion |
| **O3** Approve the first publication on the `catalog` branch | Public, and copies cannot be recalled | A corrected revision |
| **O4** Turn on branch rules for `catalog` and `main` | Repository setting; neither has any today | Reversible |
| **O5** Publish npm 0.5.0 and the desktop release | Spec 005. **Irreversible**: the address and keys in that package are fixed for everyone who does not upgrade | A later release |
| **O6** Deploy cheaper-web with the new privacy sentence | Production | Roll back the deploy |

### Questions, each with the default used until answered

- **D1** Move the automatic targets to newer models now? Vendors recommend `claude-opus-5-6` and `claude-sonnet-5-6` (same price as today's targets) and OpenAI's GPT-6 line (cheaper).
  *Default*: not in this work; each move is a reviewed change with evidence. The one forced move is DeepSeek, where the vendor already answers both `deepseek-v4-flash` slots with `deepseek-flash`. Opus 5.6 has a data-retention condition that some organisations cannot meet, so it must not replace 5.5 unseen.
- **D2** May the job publish the safe changes in FR-022 with nobody looking? *Default*: yes.
- **D3** Who approves the others? *Default*: a second agent with the evidence, plus the decide-path owner for targets. Not the owner.
- **D4** Google publishes cached prices for the four Gemini 4 models. On 2026-12-21 you chose to keep them out. Add them? *Default*: keep your choice; until then cached Gemini 4 input is shown
  at the full input price, which overstates it.
- **D5** Hold 0.5.0 until the reader and channel are in it? *Default*: yes. Without them 0.5.0 users would again need an upgrade for every new model.

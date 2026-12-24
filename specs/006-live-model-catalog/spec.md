# Feature Specification: live model catalog

**Feature directory**: `specs/006-live-model-catalog` | **Created**: 2026-12-24 | **Branch**: `wt/model-catalog-spec`

**Status**: Draft, reviewed. The one maximum-effort review the owner's rule asks for was run on 2026-12-24 ([review.md](./review.md)). It changed requirements, contracts and tasks. Nothing is built yet.

**Code read at**: cheaper-app `cb4bf79c` (the review: `4d9df89b`, and specs 002, 005, 007 and 008 again at `04823a49`), cheaper-desktop `6ce4aea`, cheaper-web `ae09fc9` (each `origin/dev`, 2026-12-24).

**Input**: the owner, by voice, 2026-12-24 (speech-to-text, paraphrased):

> Cheaper went stale because it could not recognise newer models as they came out. For each AI company it should know which models there are, what they
> do, and which are current, retired, being decommissioned or upcoming. Do a full refresh of that, and also have a way to manage it
> automatically, so that Cheaper does not need a new software update every time new models come up. This is one of the most important things: being up to
> date and current.
>
> *Later the same day*: every dollar figure has to be based on what each company actually charges for that model, not on something reasoned. It is fine if the
> savings total drops, as long as it is accurate.

## The brief

- **Who**: Owner: decides, and does the steps under "Only the owner". Users: developers who run Claude or another AI coding tool through Cheaper's CLI, gateway,
  desktop app or website. Builders: one Sonnet implementer (medium effort) per task. Reviewers: a fresh `spec-author-max` pass on this file, once; the decide-path owner for anything in
  the router; a second agent for every catalog change that needs review.
- **What**: a correct list of models now, a signed list that installed copies fetch by themselves, a daily job that keeps that list right, and no dollar figure without the vendor's own
  price behind it.
- **When**: the refresh first, then the reader, then the channel, then the daily job. Release 0.5.0 (spec 005) must hold the reader, the channel and everything that only code can do:
  T001 to T026, T028, T030 and T040; tasks.md, "Order", says when T030 may wait. What the list can carry may follow later. A user's copy checks once a day and whenever the user asks.
- **Where**: `ownasquare/cheaper` (public; folder `cheaper-app`), `ownasquare/cheaper-desktop`, `ownasquare/cheaper-web`. The live list sits on a data-only branch, `catalog`, of
  `ownasquare/cheaper`.
- **How**: [plan.md](./plan.md) and [data-model.md](./data-model.md). It extends the runtime catalog built on 2026-09-09 and replaces its channel, version order and schema.
- **Why**: a model Cheaper does not know has no price and no limit on upgrades, so users get wrong savings and possibly dearer answers. A figure without an official price is a guess
  that looks like a fact. Evidence: [research.md](./research.md).

**In scope**: text models that a coding tool can call, for Anthropic, OpenAI, Google, xAI, DeepSeek, Mistral, Moonshot, Meta, Alibaba (Qwen) and Microsoft.

**Out of scope**: image, audio, video, embedding, moderation and robotics models; sending a vendor's request in a new protocol; subscription plan limits; collecting more resellers' or partner clouds' prices (the two reseller sheets that exist are used as they are); judging a model's
quality by running it.

**Must not be touched by this work without its owner**: `router.py` and its callers in `app.py` (decide-path owner), `cli/src/peek/tagline.js` (board rule 2), billing in cheaper-web,
`specs/005-release-readiness`, the lock of spec 007.

## Current state in nine lines

1. The idea is built but not working for anyone. No published Cheaper contains the fetcher: npm 0.4.2 carries a fixed list from 2026-08-09.
2. The address it would fetch is the release branch, last updated 2026-09-09. Builds from `dev` refuse it as too old. A gateway running on a real machine reports a failed refresh and uses its bundled list.
3. Nobody and nothing checks the vendors' pages on a schedule.
4. The list has no idea of "retired" or "upcoming". 27 retired models are still marked as allowed targets.
5. A same-day document can silently remove models. The backup copy is written and never read. The two validators disagree.
6. A model nobody has listed can be sent to a dearer model although upgrades are off. A newer model that is listed is answered by an older one at the same price: `claude-opus-5-6` by
   `claude-opus-5-5`.
7. One more release is needed before "no release per model" is true. After it, a new model needs none. A new **vendor protocol** or a new **shape of price** still does.
8. Some dollar figures have no official price behind them. Fixed factors stand in for the priority, batch and flex prices, Kimi's prices came from other sites, and a fast-mode call
   through the gateway is shown at the normal price.
9. Reports work out every past call again from the list in use, so a careless price change rewrites history.

## User stories

### US1. A new model works the day it is listed (P1)

A developer switches to a model released after they installed Cheaper. **Test**: install the packed CLI, publish a signed test list with a new model on a local server, do not
upgrade, and price a call.

1. **Given** an installed Cheaper and a newer signed list, **when** its daily check runs, **then** the model has its price, state and purpose, with no upgrade and no restart.
2. **Given** a new model nobody has approved for automatic choice, **when** requests are routed, **then** Cheaper never sends anyone to it, and a caller who names it gets correct prices.
3. **Given** a person who uses the CLI and no gateway, **when** a day has passed, **then** the list refreshes too, and the command they typed is not slowed.
4. **Given** a caller who names a listed model, **when** the usual target does not cost less, **then** the caller's own model answers.

### US2. Nobody is sent to a model that is gone (P1)

1. **Given** a target whose retirement day is today and a swap that spec 007 allows, **when** a request is routed, **then** another approved model of the same vendor and tier is used, the cheapest first, and only if it costs less
   than the model the caller named. This also holds when Cheaper cannot learn which models the account has, and on a machine that has been offline for weeks.
2. **Given** no such model, **then** the caller's own model is used, and every other protection of the router stays on.
3. **Given** a caller who names a retired model, **then** the request goes out as written and the vendor's own error reaches them. Cheaper's log and screens, never the answer itself (007 FR-018), show the date and the vendor's
   suggested successor.
4. **Given** a call made before a model was retired or redirected, **then** its price in reports does not change.

### US3. A bad list cannot hurt me (P1)

1. **Given** a list that is broken, too large, forged, older, dated in the future, or missing models, **then** it is refused, the list in use stays, and the reason is visible.
2. **Given** a damaged installed file, **then** the previous good one is used, then the bundled one.
3. **Given** a valid list with wrong content, **then** the publisher's correction reaches users at their next check, those who went back included, and a user can go back at once with one command.
4. **Given** no network, a blocked address or a full disk, **then** requests to the model provider work as before.
5. **Given** a stolen signing key, **then** a list signed with the second key ends the first one on every copy that fetches it, with no new release.

### US4. The list is right today (P1)

**Given** the differences in research.md, section 4, **when** the refresh lands, **then** every row there is corrected from the vendor's page, a price without such a page is left out, anything else without
one is marked `unverified` with a reason, and every approved model is one the vendor still offers. No list is published while a row there is open.

### US9. Every dollar can be traced (P1)

1. **Given** any dollar figure, **when** I ask where it comes from, **then** I see the vendor's page and the day it was read.
2. **Given** a model, a kind of call or a seller with no official price, **then** I see "price unknown", its tokens count, no total includes it, and the total says how many calls are left out.
3. **Given** a call in fast mode, in a batch, with a long prompt, for US-only use, or at DeepSeek's cheap hours, **then** its price is the vendor's price for exactly that, or "price unknown".

### US5. The vendors are watched (P2)

1. **Given** a new model, retirement notice or price on a vendor's page, **when** the job runs, **then** a safe change is published by itself and any other becomes a proposal with its evidence.
2. **Given** a page that changed shape, **then** nothing from that vendor is changed, the vendor's date does not advance, and an issue is opened.

### US6. I can see what each model is for (P2)

**Given** `cheaper models`, **then** I see each vendor's models with state, purpose, price and dates, and which one Cheaper would choose per tier. `--json` gives the same data.

### US7. Cheaper meets a model before the list has it (P2)

**Given** an id in no list, **then** Cheaper sends the request unchanged, shows "price unknown" and never zero, and tells me the id was seen.

### US8. The same answer everywhere (P3)

The CLI, gateway, desktop app and website show the same revision's facts, or say how old theirs are.

## Requirements

### The list

- **FR-001** The document MUST follow data-model.md, schema 2: revision, vendors, lifecycle, purpose, capabilities, evidence.
- **FR-002** Every date, id, purpose and capability MUST name the official page it came from and the day it was read, or be listed in `unverified`. A price without that is not shipped at all (FR-036).
  Nothing may be filled in from memory, from a reseller, or from a similar model.
- **FR-003** Lifecycle state MUST be worked out from dates when read, by one function per runtime with the same answers.
- **FR-004** Only a model that is approved, priced, reviewed for tier and in state `current`, `preview` or `deprecated` before its retirement day may be chosen automatically. This binds every part of Cheaper
  that chooses: `decide`, the default targets, the reseller route, and the vendors' own deciders (`decide_gemini`, `decide_kimi`, `decide_qwen`, `decide_meta` and its fallback). Those keep their own
  model lists, and skip a model that this list calls unusable or unpriced. Spec 007 comes first: without its record nobody gets another model than the one they named, stand-ins included.
- **FR-005** The refresh in research.md, section 4, MUST be applied first, on today's schema where it can be expressed, so that spec 005 is not held up.
- **FR-006** There MUST be one authored source per vendor, as data. The bundled list, the live list and both runtimes' tables come from it. No other file may hold a price or a retirement date; today
  `fingerprints_meta.py`, `fingerprints_qwen.py`, `fingerprints_deepseek.py` and `fingerprints_mistral.py` do.

### Reading and installing

- **FR-007** A reader MUST verify the signature before it parses the document, then apply every check in data-model.md, section 5, then install in one atomic step under a lock.
- **FR-008** The newer document is the one with the higher `revision`. A document that drops an id MUST be refused. So MUST one whose revision day lies more than 2 days ahead of the computer's clock:
  otherwise one mistyped or forged number could never be replaced.
- **FR-009** `last-good.json` MUST be used when `current.json` fails, and the bundled list when both fail.
- **FR-010** The gateway MUST check at start if a check is due, and then every 24 hours, plus or minus 10% at random, by the calendar clock, which it looks at every 15 minutes or less. One long timer is
  not enough: it stands still while a laptop sleeps. After a failure it retries after 1 hour, doubling to 24. A stored next check more than 48 hours ahead counts as due.
- **FR-011** The CLI MUST start the same check in the background after a command, when no gateway did it and a day has passed. The command's exit does not wait. The background process lives at
  most 15 seconds and there is never more than one. It never starts when `CI` is set, in the test suites, or without a writable home folder.
- **FR-012** The request path MUST never wait for a download, a signature check or a full parse. It may look at a file's date, as today. A changed list is loaded beside the requests and swapped in as one
  piece, so that no request sees the targets of one list with the prices of another.
- **FR-013** Size and time limits MUST apply while the response is read, to the bytes after any decompression, and to the whole download, not to each step.
- **FR-014** Both runtimes MUST give the same verdict and the same prices for every file in one shared folder of good and bad documents.

### Using it

- **FR-015** When a target cannot be used, the stand-in MUST be an approved, usable model of the same vendor and tier, the cheapest first. This holds with and without the account's model list: a retired
  target is never kept because that list could not be read. (The first draft asked for a stand-in no dearer than the *target*. In 9 of 18 slots there is none, Claude's cheap and top slots among them.)
- **FR-015a** *(decide-path owner)* When nobody can stand in, the slot is **left out**, and a request that would have used it goes out with the caller's own model. With a slot left out, the rule against
  answering with another vendor's model, the triage call and `/healthz` MUST work as with a full map. No slot may be left out before this is in place.
- **FR-015b** *(decide-path owner)* Another model than the caller's may be used only if it costs **less** on the router's own basket, counted in the same tokens (FR-039). The same price is no reason to swap.
- **FR-016** When a provider's own model list calls a model deprecated or retired, that MUST count for that account at once, even if the catalog does not know yet. A model that a complete list leaves out counts
  as not available: Anthropic lists retired models only when asked. No extra request is made for this, and none at all with a subscription login (spec 002, patch A3).
- **FR-017** *(needs the decide-path owner's agreement)* A request that names a model without a price, or without a tier from its row or its name, MUST go out unchanged: nobody can show that another
  model would cost less. An id that the operator has set as a target keeps its tier.
- **FR-018** Model facts in `effort_downgrade.py`, `cache_prefix.py`, `model_switch.py`, `context_advice.py` (it opens the bundled file by itself), `router.py::_FALLBACK_MODELS` and the plugin skill MUST
  come from the list in use, or be named in a file of known exceptions that can only shrink. A feature that lacks a fact does nothing for that model.
  A fact that a proven feature reads belongs to its proof (007 FR-003): when a new list changes it, that feature only watches, on every computer, until a release brings a new record.
- **FR-019** A failed, missing or old list MUST NOT block, delay or change a request beyond what the list in use says.

### Publishing

- **FR-020** The live address MUST change without moving `main` or `dev`.
- **FR-020a** The signing key MUST be within reach of workflow runs of `main` only. For such a run, `dev` supplies data and never code. The job that reads vendors' pages holds no secret.
- **FR-021** A job MUST read every tracked vendor at least twice a day with fixed parsers. It MUST NOT use a language model to read ids, prices or dates. It reads only hosts on a reviewed list per vendor;
  a redirect to any other host stops that vendor.
- **FR-022** These changes are **safe** and publish without a person, because they cannot make a request dearer or weaker, change what is sent to a provider, or change the past (FR-038):
  - a new row without approval whose id is in no other row, and without a tier unless the vendor's own name for the line gives one;
  - on a row that is **neither approved nor a target**: lifecycle dates; a redirect from today on; an API id added at the end; a capability that was missing; a price change of at most two times either
    way, counted from the last price a reviewer approved or else from the price 30 days ago, seen the same in two runs at least 6 hours apart;
  - on an **approved row or a target**: a deprecation, or a retirement day at least 14 days ahead; a price that goes **up** by at most two times, counted and seen as above;
  - removing approval from a row that is no target.
- **FR-023** Every other change MUST wait for a review by someone other than its author. Above all: approving a model, a tier, a target; a larger price change; undoing a retirement; a new vendor or host; more
  than 10 rows of one vendor in one run; a target left with no stand-in; and on an approved row or a target a **lower** price, a retirement or redirect sooner than 14 days or in the past, and any change of
  API ids or capabilities; and any change that ends a proof record of spec 007. A kind of change that no rule names needs a review.
- **FR-023a** The publish step itself MUST sort the difference from the last published revision by the same rules, whoever made the change, and refuse one that needs review and has no recorded
  approval (data-model.md, section 10). One vendor's open question MUST NOT stop the others: the build keeps that vendor's last built rows, names it as held, and goes on.
- **FR-023b** A target that is deprecated, redirected, or within 60 days of its retirement day MUST open an issue and a proposal naming the replacement, and again at 14 days. The job never moves a target
  by itself and never takes approval from one: until a person or reviewer acts, readers replace it under FR-015.
- **FR-024** A model that vanishes from a page MUST NOT be treated as retired. It opens an issue.
- **FR-025** Before signing, the job MUST run both validators, the price comparison between runtimes, and the validator of every published Cheaper that reads this channel.
- **FR-026** A correction or a return to older content MUST be a new, higher revision that names the bad one.
- **FR-027** The bundled list of a release MUST equal a published revision. Otherwise a new install could hold ids the channel lacks and refuse every update. A release check compares the packed file with the
  `catalog` branch and fails on a difference.
- **FR-028** If nothing changed, a new revision is still published every 7 days, so that "checked" and "forgotten" look different. A later `checked_at` alone makes no revision before that.

### Privacy, control and honesty

- **FR-029** The download MUST carry nothing about the user: data-model.md, section 9, "Request". The website's privacy text says that the list is fetched from GitHub, which sees the IP address, or from an
  address that the signed list names. Text that promises "100% local" (the help of `cheaper peek`) is corrected.
- **FR-030** Ids seen with no row stay on the machine and never appear in `/healthz`, which needs no token. Cheaper offers to open a pre-filled issue; it never sends one. The offer shows the full text first and
  leaves out every id that is not in the form of a vendor's public id, because names of private fine-tunes carry company names.
- **FR-031** One command MUST turn automatic checks off for the CLI and the gateway and survive restarts and updates: `cheaper catalog auto off`. The existing environment switches keep working.
- **FR-032** `cheaper catalog rollback` MUST return to the previous revision and hold it for 7 days, in a running gateway too, within a minute and without a restart. The hold ends early when a newer list names the
  revision the user left as bad (`withdraws`). `cheaper catalog pin` and `unpin` hold any installed revision or release it.
- **FR-033** `cheaper catalog status`, `/healthz` and the desktop app MUST show revision, day checked, source, last failure in words, and "out of date" after 14 days without a new revision (`proposed`).
- **FR-034** A model with no price shows "price unknown", never zero, and is in no total. Every function that answers "is this model priced?" or "what did it cost?" MUST say no or nothing for such a row. Today both
  runtimes would answer yes, and then fail (Python) or give `NaN` (JavaScript).
- **FR-035** The repository is public: no vendor page copies, no user data, no spend figures. Test inputs are small tables written for the test.

### Official prices, and what a release cannot repair later

- **FR-036** Every dollar figure MUST rest on the price that the company which bills the call publishes for that model.
  - **a.** Each price block in the list names the official page and the day it was read. The page's host is on the vendor's reviewed host list. For a price that the vendor no longer shows, an archived
    copy of its own page counts.
  - **b.** Without such a source the price is **not shipped**. The model then shows "price unknown", its tokens count, and it is left out of every total, with the number of calls left out.
  - **c.** Nothing stands in for a published price: no fixed factor, no other model, no other seller, no average. A factor counts only when the vendor's page states it, as Anthropic's does for batches.
  - **d.** Calls that the vendor prices differently (fast, priority, batch, flex, long prompt, cache write, US-only, cheap hours) use the vendor's price for that kind, or have none.
  - **e.** A call through a reseller has the reseller's own price of that day, or none. A call through a partner cloud (Bedrock, Google Cloud) has none until that seller's prices are in the list.
  - **f.** A figure covers tokens only, and says so where the call also used something billed in another way, such as web searches.
  - **g.** The rows of research.md, section 4, are listed one by one in tasks.md, "Rows due now". Once the rule is switched on (T015), a row that is still open is
    built without its price; and nothing is published before all are closed.
- **FR-037** The gateway and the chat readers MUST record for each call what its price depends on: speed, service tier, region and time. A call recorded before that is priced as standard, and the report
  says from which version on the kind is known.
- **FR-038** A new revision MUST NOT change what a call on an earlier day cost, except for a reviewed change marked as a correction, with its reason. A price change gets a dated window from the first day it was
  read. A future price that the vendor has announced goes in at once, with its date.
- **FR-039** Where a vendor says that two of its models count the same text as a different number of tokens (Anthropic: about 30% more from Claude 4.7 on), prices MUST be compared after that factor, and a swap
  between them carries no dollar claim (spec 008, FR-041).
- **FR-040** The second key MUST be able to end the first (data-model.md, section 9). A copy that has read such a list refuses the first key from then on.
- **FR-041** A list may hold words and price rules that an installed reader does not know. The reader MUST ignore an unknown word, and show "price unknown" for a row whose price needs a rule it does not
  know. Neither makes it refuse the list.
- **FR-042** The signed list may name up to three further addresses. A reader tries them when the built-in one fails. So the channel can move without a release, for example if the repository is renamed or made
  private.

## Edge cases

| Case | Expected |
|---|---|
| The computer's clock is wrong | Use the later of the clock and `as_of` for lifecycle; never for prices of past calls. More than 2 days slow: new lists are refused with "this computer's date may be wrong" |
| Gateway and CLI install at the same moment | The lock; the loser re-reads and finds nothing to do |
| Read-only or missing home folder, container | Bundled list, one warning, no retry storm |
| A company proxy that re-signs HTTPS | Works if the machine trusts it; the signature still protects the content |
| `CHEAPER_CATALOG_URL` points elsewhere | Must carry a valid signature from a known key. Own content goes through `CHEAPER_CATALOG_FILE` |
| Vendor changes a price without a date | A window that starts on the first day we read it; earlier calls keep the earlier price |
| Vendor's pages disagree | The lifecycle page wins for dates, the price page for prices; the row is marked and an issue opened |
| The signing key is lost or stolen | Section "Risks" in plan.md: switch to the second key, already in every package, and end the first with it |
| A target retires, or a new list moves it, in the middle of a conversation | A retired target is replaced at the next request. A target that only moved counts for conversations that start later, once spec 002's conversation plan exists; until then for the next request |
| Several lists arrive while a hold is on | They are read to see whether one of them withdraws the revision the user left; otherwise nothing is installed (`pinned`) |
| The first read of a new model gives a wrong tier or price | Nobody is sent to it; callers who name it keep it until it has both a price and a tier (FR-017) |
| A preview and its final version | One row: both ids mean the same model to the readers. A price change at release is a dated window |
| Files from a build before this work | A plain `current.json` is not an envelope: it is ignored and never copied to `last-good.json`. An operator's own file with schema 1 is refused with that reason |
| The new list has a wrong but valid price | `withdraws`, a new revision, and `cheaper catalog diff` shows what changed |
| GitHub is down for days | List in use stays; "out of date" after 14 days |
| A model id is reused for a different model | Refused for automatic publishing (price or context jump); a person decides |

## Success criteria

- **SC-001** On a machine with the released CLI and no upgrade, a model added to the channel is priced within 24 hours plus the random 10%, and at once after `cheaper catalog refresh`.
- **SC-002** A model that appears on a tracked vendor's page is in the channel within 24 hours in at least 95% of cases, measured by comparing the vendor's announced date with the revision's time for 60 days.
  `proposed`.
- **SC-003** No model on or past its retirement day is ever chosen automatically, by any chooser named in FR-004, checked with the clock moved forward 1, 30, 180 and 400 days and with the account's model
  list known, empty and failing.
- **SC-004** All bad documents in the shared folder (at least 30) are refused by both runtimes with the same code, and at least 10 good ones are accepted.
- **SC-005** Adding the check to a CLI command costs under 20 ms at the 95th percentile, and a gateway request pays nothing measurable (under 1 ms). `proposed`.
- **SC-006** After a bad revision, a corrected one reaches a test client in one check, and `rollback` works offline in under a second.
- **SC-007** 100% of the shipped price blocks have an official page and day, and 0 are shipped without; the check reports how many it read, and fewer than 80 is a failure.
- **SC-008** A network capture of a refresh shows one address when it answers, three request headers beyond the client library's defaults at most, and no identifier.
- **SC-009** Fourteen calls worked out by hand from the vendors' pages (standard, fast, priority, batch, flex, long prompt, 5-minute and 1-hour cache write, cached read, cheap hours, US-only, reseller, partner cloud, no
  price) give the same figure or the same "price unknown" in both runtimes, and the total leaves out exactly the calls without a price.
- **SC-010** For every id and every day before a new revision, the price is the same before and after, corrections apart.

## Acceptance criteria and the tests that prove them

Each test fails on `cb4bf79c`. "Seen" means the failure was already observed on 2026-12-24 (F1 to F15 there, F16 on by the review on `4d9df89b`).

| # | Test | Fails today because |
|---|---|---|
| A1 | A document with fewer ids and the same day is refused | Accepted (seen, F4) |
| A2 | Broken `current.json`, good `last-good.json`: last-good is used, both runtimes | Bundled is used (seen, F5) |
| A3 | Every shared case gets the same verdict in JS and Python, `cacheRead: null` included | They differ (seen, F6) |
| A4 | No row that is retired on `as_of` is among the automatic candidates | 27 are (seen, F8) |
| A5 | Account without the opus target gets the cheapest approved one that costs less than the model asked for, or its own | Gets `claude-fable-5`; `gpt-5.5-pro` for OpenAI (seen, F9) |
| A6 | `global.anthropic.claude-opus-5-5` matches in discovery | Does not (seen, F7) |
| A7 | `mistral-large-2512` and `deepseek-flash` have a price | None (seen, F11) |
| A8 | One changed byte in the payload is refused; the same file untouched is accepted | No signature exists |
| A9 | A target that retires tomorrow is used today and replaced the day after, offline | No lifecycle |
| A10 | A `gemini-2.5-pro` call on 2026-11-30 costs the old price, on 2026-12-01 the `gemini-3.8-flash` price | Always the old price (seen) |
| A11 | A gateway that sends an endless response is cut off at 2 MB | Whole body is read first |
| A12 | An unknown id goes out unchanged, with easy and hard text (after FR-017 is agreed) | `claude-sonnet-6` is sent to `claude-opus-5-5` (seen, F10) |
| A13 | The packed CLI with a local signed channel learns a model with no upgrade | Published CLI has no fetcher (seen, F1) |
| A14 | A model id written in a gateway module and in neither the list nor the exceptions file fails the check | No such check |
| A15 | A changed vendor table shape yields no change and an issue | No collector |
| A16 | A row without a price is "not priced" and has no cost in both runtimes, and every total stays a number | "Priced: yes", then `KeyError` in Python and `NaN` in JavaScript (seen, F16) |
| A17 | With a slot left out: the caller's model goes out, `grok-4.3` on the Claude route is still refused, triage mode answers | `grok-4.3` is answered by `claude-haiku-5-5`; a missing slot raises `KeyError` (seen, F17) |
| A18 | A retired target is replaced when the account's model list is unknown, empty or fails | The retired target is kept (seen, F18) |
| A19 | `claude-opus-5-6` with hard text is answered by itself | By `claude-opus-5-5`, at the same price (seen, F19) |
| A20 | The build leaves out a price with no evidence, or with a page on a reseller's host | No such check; Kimi's prices came from other sites (F20) |
| A21 | `gpt-5.5` as Fast costs $12.50 per million in and as Flex $2.50; a kind without a published price has none | $9.00 and $5.00 (seen, F21) |
| A22 | A signed list dated three days ahead is refused; after a list that ends the first key, a file signed only by it is refused | No revision, no key |
| A23 | A price change that alters an earlier day is held for review unless it is marked as a correction | Nothing compares days; reports use today's list for all days (read, F22) |
| A24 | No "safe" change alters the id sent to a provider, an approved row's lower price, or a capability of an approved row | No change classes |
| A25 | After `rollback`, a correction arrives at the next check, and a running gateway follows both within a minute | No rollback; the gateway watches one file only (read, F23) |
| A26 | A call in fast mode through the gateway costs the fast price | The normal price: the call's speed is not stored (read, F24) |

## Definition of done

1. US1 to US6 and US9 pass at a commit on `origin/dev`, with their fail-first proof recorded; US7 as far as the decide-path owner agreed; US8 in all three repositories.
2. The channel has been live for 7 days with at least 14 job runs, no wrong price found by a hand check of 20 random rows, one practised correction, and every line of "Rows due now" in tasks.md closed.
3. A copy of the **published** CLI, not a build from source, learned a real new row without an upgrade, and the output is in the document.
4. README, CHANGELOG, `docs/model-catalog/` and the website's privacy text describe what is true.
5. The report names what was not verified. Expected: prices for Moonshot and Qwen (so they show none), partner-cloud prices and dates, long-term timing (SC-002).

## Only the owner

| Step | Why only the owner | Undo |
|---|---|---|
| **O1** Create two signing keys. Store the first in the GitHub environment `catalog-publish`, which only `main` may use; keep the second offline. **Before the 0.5.0 candidate is frozen**, because the public halves go into it | Creates a credential | Replaceable, but the public halves ship in every package: losing both needs a new release |
| **O2** Put the two workflow files and the publish scripts on `main` | GitHub runs schedules only from the default branch, the key works only there, and moving `main` is the owner's step | Remove the files. **Cheapest moment**: with the 0.5.0 promotion |
| **O3** Make the first publication on the `catalog` branch, with one command from the runbook, before the candidate is frozen | Public, and copies cannot be recalled | A corrected revision |
| **O4** Turn on branch rules for `catalog` and `main`: no force push, no deletion, **nothing else**. A rule that asks for pull requests would stop the job and the promotion script | Repository setting; neither has any today | Reversible |
| **O5** Publish npm 0.5.0 and the desktop release | Spec 005. **Irreversible**: the address and keys in that package are fixed for everyone who does not upgrade. From then on the repository must stay public under its name until a list with another address (FR-042) has been out for some months | A later release |
| **O6** Deploy cheaper-web with the new privacy sentence | Production | Roll back the deploy |

### Questions, each with the default used until answered

- **D1** Move the automatic targets to newer models now? Vendors recommend `claude-opus-5-6` and `claude-sonnet-5-6` (same price as today's targets) and OpenAI's GPT-6 line (cheaper).
  *Default*: not in this work; each move is a reviewed change with evidence. With FR-015b nobody who asks for 5.6 is given 5.5 any more, so waiting costs no quality. The one forced move is DeepSeek, where the vendor already answers both `deepseek-v4-flash` slots with `deepseek-flash`. Opus 5.6 has a data-retention condition that some organisations cannot meet, so it must not replace 5.5 unseen.
- **D2** May the job publish the safe changes in FR-022 with nobody looking? *Default*: yes.
- **D3** Who approves the others? *Default*: a second agent with the evidence, plus the decide-path owner for targets. Not the owner.
- **D4** *Settled by your later word (official prices only)*. Google publishes cached prices for the four Gemini 4 models, so they go in (T015). On 2026-12-21 you had chosen to keep them out. Your choice of
  their tiers stays.
- **D5** Hold 0.5.0 until the reader and channel are in it? *Default*: yes. Without them 0.5.0 users would again need an upgrade for every new model.

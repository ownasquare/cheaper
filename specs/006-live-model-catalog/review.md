# Review: live model catalog (spec 006)

**Date**: 2026-12-24 | **Code read at**: cheaper-app `origin/dev` `4d9df89b`, cheaper-desktop `6ce4aea`, cheaper-web `ae09fc9`. Specs 002, 005, 007 and 008 changed while this review ran and were read again at `04823a49`

**The brief.** *Who*: one `spec-author-max` pass, as the owner's rule asks for, once; the coordinator settles what belongs to other specs. *What*: an adversarial reading of the five documents of this folder, with every
load-bearing claim checked against the code, and the edits made in place. *Why*: cheaper models will build this, and version 0.5.0 fixes its address, keys and reader for everyone who does not upgrade. *Where*: this folder, and the
requirements the coordinator asked for in `specs/008-desktop-savings-and-feature-evidence`. *How*: single probes against the code in an empty home folder, the vendors' and GitHub's own pages, and the neighbouring specs 002, 005, 007
and 008. *When*: before any task starts. *Requirements, acceptance criteria, definition of done*: spec.md. No product code was changed and no test suite was run.

**Instructions of the owner arrived during the review**, through the coordinator, and are worked in: every dollar figure rests on the price the vendor publishes (R6 to R10); in 008 the wording for people who pay a flat fee, and what
free and paid users may switch (R42, R43).

## Verdict

The idea holds: a signed list on a data-only branch, dates instead of states, two independent readers with one set of cases, three copies to fall back on. As first written it would still have done harm:

- **To the channel, for good**: the signing key lay within reach of every push to `dev` (R15), a stolen key stayed valid (R22), and one mistyped number would have stopped every later list (R21). Only a release could have helped.
- **To the figures**: rows without a price counted as priced (R7), some prices had no official source (R6), and wrong ids, prices and past costs could go out with nobody looking (R11 to R14).
- **To answers**, wherever a model may be swapped: the rule against other vendors' models could go off (R1) and a retired model stay the target (R2). Spec 007 was reviewed the same day and allows no swap without a record, so these
  two would hurt from the first such record on, and not on the first day.

All of it is changed in the documents. **Release 0.5.0 grew by two tasks**, T016 and T017, and by T030 unless three conditions hold (plan.md, "When T030 may wait"). Only code can do these, and a list cannot bring code later.

## Findings

**S1**: breaks routing, prices or trust, or cannot be repaired without a release. **S2**: a requirement cannot be met, or a cheaper implementer would very likely build it wrong. **S3**: a gap with a smaller effect.
*run* = executed and read; *read* = seen in the code or on the page. F numbers are in research.md, section 2.

### Routing

These concern what the router proposes. With spec 007's rule in the release (its T040 and T042) a proposal reaches an answer only through a swap record, and none exists yet.

| # | Sev. | Finding | Evidence | Edit |
|---|---|---|---|---|
| R1 | S1 | "If the list is empty, the slot holds nothing" breaks the router: model `None` or a failed request, and the rule against other vendors' models goes off for the whole route | *run*, F17: `grok-4.3` answered by `claude-haiku-5-5` | FR-015a, data-model 4, T030: the router patch lands in the same commit; until then no slot may be left out. A17 |
| R2 | S1 | "`select_model_map` stays as it is" keeps a retired target whenever the account's model list is unknown, empty or has no candidate. Spec 002 (A3) makes "unknown" normal for subscription logins | *run*, F18 | One function, `usableTargets`, is the only reader of the targets; T030, SC-003, A18 |
| R3 | S1 | "No dearer than the target" leaves no stand-in in 9 of 18 slots, Claude's cheap and top slots among them. An account without Haiku 5.5 would lose all savings although Haiku 4.5 costs a fifth of Opus 4.8 | *run*, F27 | FR-015: cheapest usable first, and cheaper than the model the caller named |
| R4 | S2 | T030 was outside the 0.5.0 list although US2 is P1, needs code, and one slot probably has to be left out now (xAI's cheap one, D12) | *read*, tasks.md "Order"; xAI's page | T030 is in 0.5.0, or waits under three written conditions |
| R5 | S2 | A newer model is answered by an older one at the same price, with nothing saved. Each new Claude generation would hit this | *run*, F19: `claude-opus-5-6` by `claude-opus-5-5` | FR-015b, US1 scenario 4, T030, A19 |
| R48 | S1 | The watch job may add a row by itself. The row alone changes who answers: easy requests for the new model go to Haiku | *run*, F26 | FR-017 now needs a price **and** a tier before anyone is moved; T032 |
| R24 | S2 | Six other choosers never ask the list (`decide_gemini`, `decide_kimi`, `decide_qwen`, `decide_meta`, its fallback, the reseller route). `context_advice.py` opens the bundled file itself | *read* | FR-004, FR-018, T033, new T035 |
| R25 | S2 | "The gateway sends the first API id" had no task. `mistral-large-4` is `mistral-large-4-0` on the vendor's page. JavaScript's candidates leave aliases out, Python's do not | *read* | data-model 3 and 4, T030 |
| R26 | S2 | T031 waits for retired models in the provider's list. Anthropic leaves them out unless asked, and a past date there means overdue, not gone | *read*, Anthropic's API reference | FR-016, T031, wording of the notice in data-model 4 |
| R27 | S2 | `lifecycleState(entry, day)` cannot know that an id has a partner cloud's form. `…-v1:0`, `apac.` and `us-gov.` ids match nothing today | *run* | `partnerForm(id)`: no notice, no price, no change to the request |

### Dollars

| # | Sev. | Finding | Evidence | Edit |
|---|---|---|---|---|
| R6 | S1 | Prices without an official source were to be shown with a label. The owner's rule is: official or none | *read*, F20: Kimi, Meta, Qwen, DeepSeek's holidays, `grok-build-0.1` | FR-036, "Rows due now" (19 lines), T016, SC-007, A20. `unverified` no longer applies to prices |
| R7 | S1 | A row without a price counts as priced in both runtimes, then fails or gives `NaN`. T014 did not mention it; 21 other files depend on it | *run*, F16 | FR-034, `resolveModel` keeps its meaning, new `catalogRow`, T014, A16 |
| R8 | S2 | Fixed factors for priority, batch and flex, and cache prices worked out by ratio, stay in the draft ("today's flat 1.8 stays") | *run* against three vendors' pages, F21 | Price sheets per kind of call; readers multiply nothing but a published regional factor; A21 |
| R9 | S2 | The gateway does not store fast, service tier or region, so a fast call shows half its price for Opus 5.5 | *read*, F24 | FR-037, new T017, A26 |
| R10 | S2 | Claude 4.7 and later count about 30% more tokens for the same text. Opus 4.6 to 5.5 is booked as 20% saved and costs about 4% more | *read*, Anthropic's price page; *worked out*, F25 | `tokenFactor`, FR-039, T015, T030; no dollar claim for such a swap (008 FR-041) |
| R13 | S1 | Reports price every past call again from today's list. A price change without a dated window rewrites history, and nothing checked for it | *read*, F22 | FR-038, check in the publisher, T016, SC-010, A23 |
| R49 | S2 | A call through OpenRouter is priced at the vendor's list price, on the assumption that the reseller passes it on. For three Mistral models it charges 2.5 to 5 times less | *run*, F32 | FR-036e, data-model 3, T014: the reseller's own sheet, or "price unknown" |
| R32 | S3 | The order of the price rules was not defined (window, off-peak, fast, long prompt), and a window took what it lacked from today's prices | *read*, `resolveModel` | data-model 3, "Which price applies to a call"; a window replaces every price block |
| R33 | S3 | Off-peak prices need the hour, but callers pass a day. DeepSeek excludes Chinese public holidays, and the code's list was "written from memory" | *read*, `fingerprints_deepseek.py`, DeepSeek's page | The time is passed on (T017); holidays need an official list; else "price unknown" |
| R31 | S2 | The script that moves the rows (T013) would have been the natural place to stamp evidence on all of them, guesses included | *read* | T013 writes no evidence and keeps each comment; T015 adds it from the page. The rule is built in T016 on planted rows and switched on for the real list by T015's last commit; earlier it would take every price away and tempt someone to stamp evidence |
| R40 | S3 | The list of due rows missed: cache-write price of Gemini 4 from 2027-01-12, regional 10%, fast price of Opus 4.8, five Claude 3 rows no longer on the page, retired models with no row at all | *read*, vendors' pages, partly through a summarising tool | research.md 4, "Rows due now" D03, D13 to D18 |
| R41 | S3 | D4 (keep Google's cached prices out) contradicts the owner's later word | coordinator's message | D4 settled: they go in. The tiers stay |

### Publishing with nobody looking

| # | Sev. | Finding | Evidence | Edit |
|---|---|---|---|---|
| R11 | S1 | "A new API id" was a safe change, and the first API id is what goes to the provider. One misread cell would send everybody to a wrong model | *read*, FR-022 against data-model 3 | FR-022 split by row: on approved rows and targets, ids, capabilities, lower prices and near retirements need a review. A24, T040 with 60 cases |
| R12 | S1 | A redirect changed the price without any limit, also for past days; four steps of just under two times in a day made 16 times | *read*, FR-022 | Limits count from the last reviewed price; redirects start today or later |
| R14 | S2 | "Seen in two runs" had nowhere to be remembered: a scheduled job starts empty | *read*, plan Phase 4 | `state/sightings.json` on the `catalog` branch |
| R15 | S1 | The key was to work in a run started by a push to `dev`, and in the job that reads vendors' pages. Many agents push to `dev` all day; each could have changed the workflow and taken the key | *read*, plan Phase 2; GitHub's documentation on environments | FR-020a: the key works in runs of `main` only; `dev` is data; three jobs with the least rights; T025 reads the workflow files |
| R16 | S1 | One unreviewed change on `dev` would have stopped every vendor's updates, because the list is published whole | *read*, FR-023a | The build holds back that vendor only; T025 |
| R17 | S2 | An approval for "exactly that difference" would be void after each safe revision, and nothing stopped an author from approving their own change | *read* | data-model 10. Its limit is stated: all agents push with one account, so it is a record and not a lock |
| R18 | S2 | Proposals as pull requests cannot be opened here | *run*, F31 | A branch and an issue; no setting to change |
| R19 | S3 | GitHub's own token *can* start a workflow by `workflow_dispatch`; the plan said it cannot start any | *read*, GitHub's documentation | plan.md corrected and used |
| R20 | S3 | A page could redirect to a foreign host, or put `@names` and links into issues | *read*; two vendors' hosts had just moved | Host list, harmless issue text, T041 |

### Tampering, keys, replay

| # | Sev. | Finding | Evidence | Edit |
|---|---|---|---|---|
| R21 | S1 | One signed list with a far-off revision number, mistyped or forged, and no later list is ever newer. Only a release would help | *read*, FR-008 | Refused when more than 2 days ahead (`future`); the publisher never passes today. A22 |
| R22 | S1 | A stolen key stayed valid on every installed copy until it upgraded | *read*, plan "Risks" | FR-040: the second key can end the first; never the other way round |
| R23 | S2 | Someone who went back from a bad list was held for 7 days and so missed the correction, against US3. A running gateway would not have noticed the `rollback` at all | *read*, F23 | `withdraws` ends the hold; the gateway also watches `settings.json`; A25 |
| R28 | S2 | The Python check as described accepts a signature that Node refuses (signature plus modulus). Not a forgery, but the two readers would differ. Node's base64 and UTF-8 decoders also accept what Python refuses | *run*, F28 and the table in data-model 5 | Strict decoding and a comparison with the modulus; cases for each |
| R29 | S2 | Address and reader are fixed in 0.5.0. A later word in a list would be refused whole, a later price rule priced wrongly, and a renamed or private repository would cut everybody off | *read* | FR-041 (`priceNeeds`, unknown words ignored) and FR-042 (`addresses`). O5 names the condition |
| R30 | S3 | A small packed answer can unpack to more than the limit; Python did not follow redirects and Node did; no limit over the whole download | *read*, `_refresh_catalog_once` | Request contract, FR-013, T022 |
| R34 | S3 | Text from the list is printed in terminals and on pages; an empty `id_prefixes` entry would claim every unknown id for one vendor | *read* | Checks 1 and data-model 2 |

### Readers on people's computers

| # | Sev. | Finding | Evidence | Edit |
|---|---|---|---|---|
| R35 | S2 | In eight ways JavaScript and Python differ on the same bytes, or both let something wrong through. Two were named, and one was wrong for Node: `JSON.parse` takes duplicate keys too, and has no hook | *run* | data-model 5, table; T010 has a case for each |
| R36 | S2 | A 24-hour timer stands still while a laptop sleeps, so "within 24 hours" fails on most users' machines. A next check stored with a wrong clock could lie years ahead | *run*, F29 (the clock; sleep itself not tried) | FR-010, T022 |
| R37 | S2 | A changed list is parsed and checked inside a request today, which FR-012 forbids; the task did not name that function. Six globals are set one by one | *read*, F23 | FR-012, T022: loaded beside the requests, swapped as one object |
| R38 | S2 | The CLI's background check cannot be registered as T024 says: unknown roles are refused, and the clean-up ends orphans, which this child always is. It would also start from about 15 test files and in CI | *read*, F30 | T024 |
| R39 | S2 | The browser suite's gateway has the refresh on. With a live channel, test results would change with the list of the day, against 005's three equal runs | *read*, `playwright.config.js` | T022 switches it off; a rule for every implementer |
| R44 | S2 | T051 edited `renderer/index.html`, which no window loads. Two desktop tests keep it so, and spec 008 and the interface review say the same | *read* | T051 moves to the dashboard, in 008's turn |
| R45 | S3 | Privacy: ids of private fine-tunes carry company names and would stand in a public issue's address; `/healthz` needs no token; the help of `peek` promises "100% local" | *read* | FR-030, FR-029, T021, T024 |
| R46 | S3 | FR-027 (a release holds a published list) had no task | *read* | Release check in T028 |
| R47 | S3 | Nothing said what happens to the plain files that older `dev` builds left in the same folder | *read*, `installDocument` | data-model 9, T021, T026. **The published 0.4.2 needs no migration**: it never wrote that folder (*read*, its commit `ebe63f1b`) |

### Other specs

| # | Sev. | Finding | Evidence | Edit, or why not |
|---|---|---|---|---|
| R42 | S2 | Flat fee: 008 and 002 call a list-price difference "worth at list price", next to a savings figure. For a subscriber nothing was saved. The savings line's own comment gives the same reason for a neighbouring sentence | coordinator's message; *read*, 002 FR-031, 008 "Edge cases", `tagline.js` | 008 FR-041, US1 scenario 7, SC-010, T017, and a line each in T060, T070 and T073 for the web. 002 keeps its text; 008 says which words replace it |
| R43 | S2 | Free users choose a profile, paid users each feature. **Landed in 008 by its author while this review ran** (FR-098, T035), and 005 FR-022 was corrected. The refusal was described for the route only | coordinator's message; *read*, both specs at `04823a49`; `features.set_state` is the only writer today | 008 FR-098 (a) and T035: the refusal sits in the writer, no greyed-out switch, savings and Reports named as visible; one line in its tasks points to 005 T041 to T043 for who has a paid plan. No second set of rules |
| R50 | S2 | A proof record of 007 holds a digest of the values a feature reads from the live list. A list that changes one sends that feature back to watching on every computer until a release. If the digest covers the whole list, **every new row** does | *read*, 007 FR-003 and its plan 1; `hoist.py` and `delta_context.py`, the first two to be proven, read `cache_prefix.py`, which T033 moves to the list | FR-018, FR-023, T025 (runs 007's gate on the new list), T033; 007 changed its digest the same day |
| R51 | S3 | 007 allows a swap only to a model that can do what the request uses and counts unknown as cannot. Nobody had to fill those facts, and trial functions (`betas`) had no field | *read*, 007 FR-018 and its plan 6 | data-model 7, T033 |

**For the coordinator to settle; I did not edit these specs:**

1. **005** still asks only for a refreshed list (FR-010, T021), and its risk table freezes without 006 if 006 is late, against D5 here. Its owner's table lacks O1 and O3, which come **before** the freeze (its T071).
2. **005 FR-001**: a commit made by the watch job has no CI run, so it cannot be the candidate.
3. **008 and 006 change the same files**: 006 T017 before 008 T012, T014 and T015; 008 T017 after 006 T014 and T017; 006 T051 in the turn that 008 T030 sets. 008's plan.md still says that 006 T051 names `renderer/index.html`; it no longer does.
4. **The decide-path owner** gets one more patch (T030), after 007's T043 and T042.

**Settled the same day by the authors of those specs**: 007's digest covers only the models that a record names, and its first swap record waits for T030 (`88c79379`); 005 FR-022 follows the rule for single switches (`9a766993`).

## What was asked, and where it stands

| Attack | Result |
|---|---|
| Tampering, key compromise | R15, R21, R22, R28. The signature design itself holds |
| Rollback, replay | Older lists are refused. An old signed list replayed for ever shows as "out of date" after 14 days, thanks to the weekly revision. R23 |
| Partial or stale data | A dropped id is refused, a stuck vendor's date stands still. R16, R29 |
| Offline | Lifecycle by dates works offline, once R2 is built |
| JavaScript and Python differ | R28, R35 |
| Price errors | R6 to R10, R13, R31 to R33, R49 |
| Retirement in the middle of a session | The next request goes to a stand-in or to the caller's model; spec.md, "Edge cases". Today every request is already routed on its own |
| Publication with no human look | R11, R12, R14, R16, R17, R48 |
| Privacy | R45. The request itself carries nothing personal |
| Migration from 0.4.2 | R47: nothing to migrate; tried in T026 and 005 T022 |
| Conflicts with 005, 007, 008 | R42, R43, R50, R51 and the four points above |

## Checked and right

F4 to F11 were run again and hold (F5 in JavaScript only), F13 was read; F1's missing fetcher was confirmed in the published commit; F2's stale file on `main` was read again. All 27 retired rows are still approved, and the retirement dates of the Anthropic and OpenAI
rows match the vendors' pages. The Claude prices on Anthropic's page, DeepSeek's prices and hours, and Google's cached prices for Gemini 4 are as research.md says. `robots.txt` was not looked at again.

## Left as it was, on purpose

- **A hand-written signature check in Python.** About 25 lines of the standard library, with a fixed comparison of the whole block. A new package would be a larger risk for the gateway. A second reviewer reads it (T020).
- **GitHub's raw address as the channel.** The signature protects the content; `addresses` covers the rest.
- **No expiry date in the list.** It would turn a dead job into broken pricing. The notice after 14 days does that work.
- **D2: safe changes publish with nobody looking.** Kept as the default, with the narrower list.
- **D1: targets are not moved to the 5.6 generation.** With R5 repaired nobody loses quality by waiting.

## Not verified

- No test suite was run, nothing was built, and no vendor or GitHub setting was changed.
- Vendor facts came through a summarising tool, Anthropic's price page, deprecation page and API reference apart, which were read in full. They are leads for T015, not evidence. Meta's and Alibaba's pages were not opened.
- That a Mac's monotonic clock stops during sleep is documented by Apple; it was not tried here.
- The sites' terms of use. How GitHub's branch rules treat its own job in a personal repository (O4 is worded so that it does not matter).
- The size of the drop in shown savings. No usage data was read.

## Only the owner

1. **Hold 0.5.0 for this?** (D5) *Default*: yes. The set is now two or three tasks larger.
2. **The repository must stay public under its name**, or every installed copy stops updating until a list with another address has gone out. Is that all right? *Default*: yes.
3. **Calls through Amazon Bedrock and Google Cloud will show "price unknown"**, because those companies set their own prices. *Default*: yes, until their pages are read.
4. Still open from the spec: D1 (newer targets), D2 (safe changes with nobody looking) and the steps O1 to O6. O1 and O3 now come before the release is frozen.

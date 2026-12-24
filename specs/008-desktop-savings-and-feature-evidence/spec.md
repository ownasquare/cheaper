# Feature Specification: Savings in the menu bar, an honest desktop view, and evidence per feature

**Feature directory**: `specs/008-desktop-savings-and-feature-evidence`

**Created**: 2026-12-24

**Status**: Draft. It has not had the one review at maximum effort that the owner's rule asks for.

**Added 2026-12-24**: FR-098, SC-027 and task T035, the plan rule on the computer. The text used that rule without stating it. The owner's decision came through the coordinator's brief and is not quoted.

**Added later on 2026-12-24**, with the review of spec 006: FR-041, SC-010 and task T017 (official prices, flat fees), and in FR-098 (a) where the refusal sits.

**Input**, the owner by voice, 2026-12-24, shortened:

> 1. "adding the actual menu bar on the desktop for cheaper, that actually shows how much someone saved... With a dollar amount"
> 2. "a really nice way of actually seeing the analytics, of being able to turn on, turn off features... understand exactly what harness, what model,
>    what reasoning level was actually used versus what was actually switched"
> 3. "a full understanding of how each features is pulling its own weight... not based off of what we claim it does, but what we can actually verify"
> 4. "if someone's model was Opus and... cheaper switched to Sonnet, then the... comparison is between Opus and Sonnet. Right, not from the highest
>    possible model"
> 5. "an equivalent web version that basically syncs with desktop for those that want to manage their account over the web. And want to turn on and turn off
>    features that automatically get updated on the desktop"
> 6. "if cheaper reports savings or reports usage related reporting, that should be able to be available online as well, so that someone is using their phone
>    as they're going about... They can still see what cheaper was able to do"
> 7. (paraphrased by the coordinator) Every dollar figure has to be what each company actually charges for its model, not something reasoned. A lower total is fine if it is accurate. Savings far above
>    the price of a subscription make no sense.

What exists today is in [audit.md](audit.md); for the web part it is in [contracts/web-sync.md](contracts/web-sync.md). Build steps are in [plan.md](plan.md) and [tasks.md](tasks.md).

## The brief

- **Who**: the owner asked and decides the questions at the end. Affected: everyone who opens the desktop app or the dashboard. The router's owner applies
  each change to `app.py` (board rule 1). The owner of the savings line applies changes that alter it (board rule 2). A fresh reviewer checks this spec once.
- **What**: (1) the saved amount beside Cheaper's icon; (2) screens that show chosen against used; (3) for each feature, what it did, how many tokens it saved
  and when it last ran; (4) the account on the web, with settings that follow the user between web and desktop, and, if the user wants it, the reports on the web and on a phone.
- **When**: the figure is there from the first launch and refreshes while the app runs. Order of work: correct records first, then the calculation, then
  screens, then the menu bar. It must land before spec 005 freezes the desktop candidate (005 FR-017).
  Part (4) needs the account service of 005, which is not deployed. It is **not** needed for release 0.5.0 and stays invisible until it opens (FR-095 to FR-097).
- **Where**: cheaper-app (`cli/assets/gateway/app/`, `cli/src/peek/`, `tests/e2e/`) and cheaper-desktop (`main.js`, `src/`, `scripts/`). On the user's own computer. Part (4) also in
  cheaper-web (`workers/account/`, `docs/account/`, `web/privacy.html`), hosted by the account service. Every hosted step is the owner's.
- **How**: the gateway works out every number; the desktop app only shows them. The window keeps showing the gateway's dashboard, so nothing is built twice.
  For (4) one small agent on the computer talks to the account service; the gateway itself never learns about accounts.
- **Why**: the owner believed this was done. The audit found the menu bar amount only on an unpushed branch, wrong reasoning levels for Claude, comparisons with a
  model the user did not choose, and no feature with a measured saving.

**In scope**: the menu bar figure and its menu rows; the savings calculation behind every Cheaper figure; the record of chosen and used model and level; the Dashboard, Reports,
Logs, Monitor and Features tabs; the web version of the account view, synced settings and reports on the web; tests and pictures.

**Out of scope, owned elsewhere**:

| Spec | Owns | Used here |
|---|---|---|
| [002](../002-feature-evaluation/spec.md) | Connecting Claude; machine cost beside money (FR-030, FR-033); scorecard, trials and real evidence (FR-036 to FR-047, FR-072); profile switch (FR-057) | Its words *proven*, *billed*, *estimated* (FR-031) and its privacy rule (FR-074) |
| [005](../005-release-readiness/spec.md) | Icon picture (FR-013), click opens the window (FR-014), signing (FR-018), current Electron (FR-040), release. For part (4): the account service, sign-in, the billing contract and the plan answer (FR-020 to FR-026) | The click and the icon as it delivers them |
| [006](../006-live-model-catalog/spec.md) | Which models exist, their prices and levels | Prices and level names |
| [007](../007-zero-loss-compression/spec.md) | Whether a feature may act at all | "Watching: not proven yet" (007 FR-006) on a switch |

**Two sentences of spec 002 are older than the owner's request of 2026-12-24 and contradict it**: FR-030 ("The website does not") and FR-074 (figures of a person's use stay on that person's computer). For users who turn on
reports on the web, FR-073 to FR-085 here apply instead. The owner of 002 corrects its text. FR-074 stays in force for this public repository.

Also out: a second dashboard inside cheaper-desktop, a popover, new saving features, budgets, currencies.

**Must not be touched**: the separation of gateway and account (`test_no_account_in_gateway.py`); the marketing Worker, apart from the text of the privacy page; `router.decide` and its results; stored history rows; the verdict policy and its constants; specs 002 to 007; billing fields; the user's real data;
the installed app.

## Words

- **Chosen**: the model and reasoning level the user or their tool asked for.
- **Used**: the model that answered, and the level in the request that Cheaper sent on. A provider does not confirm the level, so screens say "sent".
- **Billed**, **estimated**, **proven**: as in 002 FR-031. *Billed*: priced from the usage the provider reported. *Estimated*: from chat files or from a feature's own guess.
  *Proven*: with a control. The three are never added.

## User Scenarios & Testing

### US1 (P1) I see what I saved without opening anything

**Independent test**: feed the menu bar fixed gateway answers and compare text and rows with a table.

1. **Given** billed calls today, **When** I look at the menu bar, **Then** Cheaper's icon has the saved amount beside it, such as `$4.20`.
2. **Given** only estimates today, **Then** it reads `~$4.20`.
3. **Given** Cheaper cost me more, **Then** it reads `-$0.35`.
4. **Given** the gateway is stopped, or nothing can be priced, **Then** it reads `$—`, never `$0.00`, and the tooltip says why.
5. **Given** I left-click, **Then** the Cheaper window opens. **Given** I right-click, **Then** the menu shows today, this week and this month, each with dollars, basis and tokens used.
6. **Given** I choose "This month" for the menu bar, **Then** the figure reads `$42 / mo`, after a restart too.
7. **Given** I pay a flat fee, **Then** the menu bar shows tokens used, such as `2.1M tok`, and no dollar sign. The menu says how many of them a cheaper model answered, and puts "value at API list prices" beside any amount (FR-041).

### US2 (P1) The saving is compared with what I chose

**Independent test**: known calls, worked out by hand.

1. **Given** I chose Opus and Sonnet answered, **Then** saved = the price of those tokens on Opus minus their price on Sonnet.
2. **Given** I chose Sonnet and Sonnet answered, **Then** saved is $0.00, however expensive other models are.
3. **Given** I started a chat on Opus and switched it to Sonnet myself, **Then** later helper calls are compared with Sonnet.
4. **Given** nobody knows which model I chose, **Then** the call shows its tokens and "no dollar claim: chosen model unknown".
5. **Given** a dearer model answered than I chose, **Then** the difference is negative, in red, and taken off the total.

### US3 (P1) I see what I asked for and what was used

**Independent test**: send requests in every request shape and level to a test gateway and read the screen.

1. **Given** Claude Code asked for Opus at `xhigh` and Cheaper sent Sonnet at `xhigh`, **Then** Reports has one row: Claude Code, Opus xhigh, Sonnet xhigh, calls, tokens, spent, saved.
2. **Given** Cheaper changed the level, **Then** both levels are shown and the row is marked "level changed".
3. **Given** a call from before this work, or from a chat file, **Then** the level reads "not recorded", never "none".
4. **Given** I click a row, **Then** Logs opens with those calls.

### US4 (P1) I see whether each feature pulls its weight

**Independent test**: seeded records for each verdict family; check the row, the opened view and the figures.

1. **Given** a feature that acted, **Then** its row says what it did, how many calls, tokens saved as an estimate, when it last acted, and its verdict.
2. **Given** a feature that is on and never acted, **Then** its row says so with the main reason.
3. **Given** a feature that only watches, **Then** it says "only watches, saves nothing".
4. **Given** no measured saving exists, **Then** the top of the page says "0 of 351 features have a measured saving".

### US5 (P2) The app is calm and quick to read

**Independent test**: the size, overflow, contrast and keyboard checks of SC-006 and SC-007.

1. **Given** the Features tab, **When** it opens, **Then** I see features that are on or did something. The rest are in closed groups with counts and a search field.
2. **Given** a switch, **When** I press it, **Then** it reacts at once; if the gateway refuses, it goes back and says why.

### US7 (P2) I manage Cheaper from any browser

**Independent test**: a local account service, two computers with stand-in gateways and one browser; change things on each side.

1. **Given** I am signed in on my Mac and on the website, **When** I choose Speed on the website, **Then** the Mac uses Speed within 60 seconds and the page says "applied on your Mac, 14:05".
2. **Given** the same, **When** I choose Quality on the Mac, **Then** the website shows Quality within 60 seconds.
3. **Given** the Mac was offline on Tuesday when I changed a setting there, and I changed the same one on the web on Wednesday, **When** it comes back, **Then** Wednesday's choice stands and the Mac tells me, with "Use mine".
4. **Given** I have the free plan, **Then** the web shows only Speed, Balanced and Quality, and the service refuses a change to a single feature.
5. **Given** a feature without a proof of no quality loss, **Then** I cannot switch it on from the web, and if such a wish reaches the Mac it changes no request.
6. **Given** I never make an account, **Then** nothing is different from today, apart from the plan rule (FR-098).

### US8 (P2) I see on my phone what Cheaper did while I am away

**Independent test**: the same set-up with seeded calls; compare web and desktop figures at phone width.

1. **Given** I turned on "Reports on the web" on my Mac, **When** I open the website on my phone, **Then** the first screen shows saved with its basis, spent, tokens used and "MacBook: up to date, 14:05".
2. **Given** I never turned it on, **Then** no count has left the computer, and the page says how to turn it on there.
3. **Given** the Mac sleeps, **Then** the page says since when the figures are old. It never shows them as current.
4. **Given** two computers with the same copied chat files, **Then** each call is counted once.
5. **Given** I press "Delete my reports", **Then** they are gone from the page and the database at once, a later restore of the database does not bring them back, and nothing is sent until I turn it on again.

### Edge cases

- One period has both billed and estimated calls: the menu bar shows billed; the menu lists estimated on its own line.
- Zero calls in the period: `$—` and "no calls yet". Calls that saved exactly nothing: `$0.00`.
- A saving under one cent: `<$0.01`. A loss under one cent: `-<$0.01`.
- Part of the period cannot be priced: the existing withholding rule stays; the menu bar shows `$—` and the menu gives tokens.
- A model is not in the price list: tokens and "price unknown" (002 FR-034).
- The clock passes midnight, or the time zone changes: the next refresh uses the new day.
- Another program answers on the port: `$—` and "something else is using Cheaper's port". Nothing is stopped.
- An old gateway with a new app: rows it cannot fill say "update Cheaper".
- Recording is off (`CHEAPER_ATTRIBUTION=off`): harness and levels say "recording is off"; dollars still work.
- One request is retried or falls back to another provider: one row, with the model that answered.
- Subscription users pay no price per token: FR-041.
- Nobody can tell how the user pays (a chat file does not say it, an unknown login): treated like a flat fee. The user can say it once, in one place.
- Text in the menu bar is hidden by the notch: the tooltip, the menu and the window carry the same figure.
- Web: the account service is down: the computer works as before; pages say so; nothing is lost and nothing piles up beyond one version of each day.
- Web: signed out, a password change or "sign out everywhere": sync stops, local settings stay.
- Web: another account signs in on the same computer: nothing of the first account is sent to the second; consent starts again at off.
- Web: a feature that this computer's version does not have: "not in this computer's version".
- Web: the paid plan ends: choices per feature are kept by the service, not sent, and come back if the plan does. What the computer does with its own is set by the plan rule (FR-098).
- Web: a wrong clock on the computer, a clock change, a day with 23 or 25 hours; `cheaper forget` on old chats: the days concerned are sent again.

## Requirements

### Savings calculation

- **FR-001** For each priced call: `saved = price(chosen model) - price(used model)`, on the same tokens, the same cache split and the price list of the call's own day. The sign is
  kept.
- **FR-002** Chosen model, first match wins: (a) the model named in the request the gateway received; (b) for a helper call read from a chat file, the model of the last main turn before
  it in that chat; (c) unknown. No other source may be used, least of all the most expensive model of a chat or of a price list.
- **FR-003** Chosen model unknown, or a price missing: **no dollar claim**. Calls and tokens are still counted, with the reason.
- **FR-004** In tools whose chat files do not mark helper calls, a cheaper model alone MUST NOT count as Cheaper's saving. Those calls make no dollar claim.
- **FR-005** Stored history rows MUST NOT be rewritten. Rows made with the old method (`bsrc = tx_session_ceiling`) are left out of every headline and shown on their own line, "older method". See owner
  question 1.
- **FR-006** A changed reasoning level has no price of its own. The dollar figure covers the model difference only. The screen says "effect of the level: not measured" until 002 has compared runs. The
  constants for tokens and seconds MUST NOT produce a figure on any screen.
- **FR-007** The comparisons "vs all-frontier" and "vs your history" MUST go from every Cheaper screen and command. API keys stay for one version, marked deprecated.
- **FR-008** Every dollar figure MUST have beside it, or in its row: tokens used, basis, period and number of calls. The menu bar title has no room, so its tooltip and menu carry them.
- **FR-009** Routing savings and each feature's savings stay separate and MUST NOT be summed (constitution III). The menu bar shows routing only.
- **FR-010** The same period MUST show the same figure on the menu bar, Dashboard, Reports and `cheaper report`, from one gateway function. A figure for another set of calls names that set.
- **FR-011** Display: `$—` unknown, `$0.00` only for a true zero, `<$0.01` for less than a cent, minus sign and red for a loss, `~` for an estimate. A loss is never hidden or
  clamped to zero.

### Record of chosen and used

- **FR-012** The gateway MUST record for each routed call, on every route: harness, chosen model, used model, **chosen level** exactly as sent (`xhigh` and `max` kept), and **sent level**: the level in the
  body that left the gateway after all edits.
- **FR-013** Chosen level MUST be read from `output_config.effort`, `reasoning_effort`, `reasoning.effort` and `thinking`. "No level in the request", "not recorded" and "a level Cheaper does not know" are
  three different values. None of them is `none`, unless the client sent `none`.
- **FR-014** Recording MUST NOT change a byte of the request, delay it by more than 1 ms (95th percentile), or fail it. No prompt text, header or raw client name is stored.
- **FR-015** `decide()`, its inputs and its results stay the same.
- **FR-016** Harness MUST reach history rows and reports. A guessed harness is marked as a guess, and an unknown one says "unknown".

### Screens

- **FR-017** Reports MUST open with **"Chosen and used"**: one row per harness, chosen model and level, used model and sent level, with calls, tokens used, spent, saved, basis and unpriced calls.
  Filters: period, harness, model, level, "changed only".
- **FR-018** Logs MUST show the same fields per call, with chosen level beside chosen model and sent level beside used model, visible at 1280 pixels without scrolling sideways.
- **FR-019** "Savings by level" and "Live decision feed" MUST use the corrected level and the model that answered.
- **FR-020** The Dashboard tab MUST show, before any scrolling at 1280 x 860: saved, spent and tokens for the chosen period, and at most two charts. Everything else is one click away.
- **FR-021** Long notes go behind an information icon with a tooltip of fixed height. No row has more than two text buttons. The "Measured" banner becomes one line.
- **FR-022** States on every panel: loading (same size as the content), empty (says what would fill it), partial, error with Retry, old data with its age, gateway stopped. None shows `$0.00` for missing
  data.
- **FR-023** Light and dark are both designed and checked. Colour is never the only sign of gain, loss, on or off.
- **FR-024** The desktop window MUST show this same dashboard and MUST NOT have a page of its own.

### Feature evidence

- **FR-025** Every registered feature MUST have a row that says in one sentence what it does and then, from records only: state, calls it acted on, calls it could have acted on, tokens saved or added,
  **first and last time it acted**, basis, verdict, and the main reason when it did not act.
- **FR-026** Tokens saved are shown net of tokens added. Below zero stays below zero.
- **FR-027** A feature that only watches, or is not connected, MUST say so and show no saving.
- **FR-028** The page MUST start with counts: connected, on, acted in the period, with an estimate, with a **measured** saving. "Measured" counts only 002's steps *tried* and *compared*. It is 0 today.
- **FR-029** A feature able to act but unable to write its record MUST show "cannot be judged: not recorded" and count as a fault.
- **FR-030** Tools for which features cannot act today (Codex, Grok and others on the chat route) MUST be named on the page.
- **FR-031** The opened view keeps its sections and adds by day, harness, model and level, with a link to those calls.
- **FR-032** Switches use the existing `PUT /api/v1/features/<id>`. The switch moves at once and goes back if refused. A feature locked by 007 says why.
- **FR-033** On opening, Features MUST list only features that are on or acted in the period. All others are in closed groups with counts, reached by search or by opening a group. So one group is open, "On or active" (interface review D1).

### Official prices and flat fees

- **FR-041** *(added 2026-12-24)* **A dollar figure rests on an official price, and a flat fee has no "saved".** *Reason*: the owner's words 7.
  - (a) Every dollar figure MUST come from the price that the company which bills the call publishes for that model and day (spec 006, FR-036). Without one the call shows "price unknown", its tokens count, and no total
    includes it. A swap between two models that count the same text as a different number of tokens (006, FR-039) makes no dollar claim.
  - (b) For a person who pays a **flat fee** (a subscription login, or one that cannot be told), a difference in list prices is not money saved. Every screen, the menu bar, `cheaper report`, the line at the end of a chat and
    the reports on the web MUST lead with tokens: how many were used; how many of them a cheaper model than the chosen one answered, which is not called "tokens saved", because moving a call saves none; and how much of the plan's
    own limit is left, or "not reported by the provider".
  - (c) A dollar amount may stand beside them only with the words **"value at API list prices"**. It is never called saved, never part of a savings total, and never compared with the fee. These words replace "worth at list
    price" (002 FR-031).
  - (d) Calls paid per token and calls under a flat fee are never added. On the web, each row that a computer sends says how the call was paid, because the service cannot know it.

### Menu bar

- **FR-034** On macOS the saved amount MUST stand beside Cheaper's icon in digits of equal width. On Windows the tooltip carries it. On Linux it is shown where the desktop allows, else the tooltip.
- **FR-035** The figure MUST come from the gateway. The app only formats it. It never adds two amounts.
- **FR-036** Period: today by default; week and month by choice in the menu, kept over a restart, with `/ wk` and `/ mo`.
- **FR-037** Refresh every 60 seconds, every 5 minutes on battery, and at once when the gateway starts or stops. No request while the computer sleeps. One request at a time.
- **FR-038** The user can hide the amount; the icon stays.
- **FR-039** A left click opens the window (005 FR-014). There is no popover.

### Privacy

- **FR-040** No figure from the owner's use may be in a commit, picture or test (002 FR-074). Pictures use seeded data and show the words "test data" in the page.

### Account on the web and synced settings

Numbers from FR-060 on are used on purpose, to leave room for the parts above. Details, routes and tables: [contracts/web-sync.md](contracts/web-sync.md) (S1 to S5).

- **FR-060** The website MUST offer the account view of the desktop: email, plan, computers, settings, reports, delete and log out. It lives in the account service, not on the marketing site.
- **FR-061** Profile, profile on/off and (paid plan) the choice per feature MUST follow the user: a change on one side acts on the other within 60 seconds when both are online (5 minutes for a computer on battery), without any press.
- **FR-062** On a computer there is **one** place for these settings, the gateway's `features.json`. Dashboard, menu, command line and gateway read it; the sync agent writes to it only through the gateway.
- **FR-063** Conflicts MUST be decided per setting: the later edit wins, by the service's clock (S1). Changes to different settings both stay. The replaced side is told and can take its own back with one press.
- **FR-064** A local change MUST act locally at once, with or without network, and MUST NOT be undone by an older one from the web. Repeating a request MUST NOT act twice.
- **FR-065** First sign-in MUST NOT lose settings: S1, rule 6.
- **FR-066** The switch that turns everything off on a computer MUST win over anything from the web and is never synced. Nor is anything else on the "never synced" list.
- **FR-067** Sync MUST NOT make a feature act that 007 has not proven. The gateway's own lock decides, whatever the service or page says. A refused wish does not start by itself later.
- **FR-068** The plan rule holds on the service, not only on the page: free accounts change profiles only. The plan comes from 005's plan answer (005 FR-020, FR-021), never from the page or the app. Unknown plan means free.
- **FR-069** The page MUST show per computer whether a change was applied, is waiting (since when offline) or was refused, with the reason.
- **FR-070** The gateway MUST NOT see an account token, email or plan document. Only the agent holds the token, in the computer's own secret store.
- **FR-071** Settings sync starts with sign-in; the sign-in page says so. It can be turned off per computer. Nothing but the keys in S1 is sent for it.
- **FR-072** `cheaper login` alone MUST be enough: without the desktop app the background service of the command line runs the same agent. `cheaper sync status` says what is synced, when, and what waits.

### Reports on the web

- **FR-073** Off by default, per computer. It starts only after the consent of S2, given on that computer. The website can turn it off and never on. New kinds of data need a new consent. The consent text and the privacy page MUST name every kind of data in S2's table "What each text must
  say", amounts of money, computer id and call marks included; a test compares them with the fields of the contract. *(Changed 2026-12-24 after the privacy review in cheaper-web, `docs/legal/2026-12-24-warrior-review.md`, actions 7 to 9; also
  FR-074, FR-083, FR-096.)*
- **FR-074** Only the fields of S2 are sent: counts, tokens, tool, model and level chosen and used, how the call was paid (per token, flat fee or unknown; FR-041 d), feature, day and hour, **amounts of money in US dollars** (spent, price of the chosen model, saved, a feature's estimated worth), verdict; and to sort and count them the random computer id, a keyed mark per call when
  the account has two or more computers, and the versions of the app and the price list. **Never** machine figures (waiting, CPU, memory, disk, processes), prompts, answers, code, file or folder names, chat names or ids, request ids, or names of
  the person or computer. Unknown model and tool names are sent as `other`.
- **FR-075** The service MUST refuse a request with any other field, whole, and store nothing of it.
- **FR-076** The user can see the exact data before turning it on, and later the last data sent.
- **FR-077** The web MUST show every report the desktop shows, from the same definitions: savings by period, chosen and used, by tool, by model, trend, feature evidence. It shows hours instead of single calls and chats, and leaves out machine figures; it says both. *(Changed 2026-12-24: machine figures removed. The owner asked for savings, usage and reports only, and nothing more than that is collected.)*
- **FR-078** For the same computer and calendar day, web and desktop show the same figures once that day has been sent. FR-001 to FR-011 hold on the web. The service adds; it never prices.
- **FR-079** Several computers are added without counting a call twice (S2, "Counting each call once"), within one basis. The user can look at one computer alone.
- **FR-080** Every page shows when each computer last sent. Figures older than ten minutes are marked with their age; an offline computer is named.
- **FR-081** Evidence per feature follows the plan rule: the free plan sees totals and the profile's result, the paid plan sees each feature.
- **FR-082** Hourly detail is kept 90 days, days 13 months (`proposed`, questions W2 and W3). A clean-up job deletes what is older and is tested.
- **FR-083** The user can delete the reports of one computer or all, and export them as CSV and JSON, without writing to anyone. Deleting the account deletes everything. Each deletion, that of **one computer** included, MUST leave a deletion record outside the database, so that a restore
  cannot undo it (S2, "Storage").
- **FR-084** Stored encrypted as in S2, sent over TLS only. No text may call it end-to-end encrypted.
- **FR-085** The agent sends a changed day at most every five minutes, less on battery, none in sleep. It stays under 0.5% of one core and 5 MB a day (`proposed`), and never slows a model request.

### Web pages

- **FR-086** Built for the phone first: from 360 pixels, no sideways scrolling, cards instead of wide tables, touch targets of at least 44 pixels, saved, spent, tokens and freshness without scrolling.
- **FR-087** The rules of `docs/ui/2026-12-24-ui-clutter-review.md` and FR-020 to FR-023 hold: closed sections, long text behind an information icon, at most two text buttons in a row, one set of design tokens, light and dark.
- **FR-088** Pages work without script, apart from live refresh. No third-party script, font or tracker.
- **FR-089** `cheaper.app/admin.html` stays a tool for one's own computer. It gets no account, and the plan rule applies to it too. When the web page is open, its link points there.

### Safety and opening

- **FR-090** Every read and write is bound to the account of the session or token. A device token cannot read or delete reports or change the account.
- **FR-091** A confirmed email address is required for both kinds of sync. Limits per account and address, as S4.
- **FR-092** No log of the service, the agent or the gateway may hold a token, email address, body or computer id.
- **FR-093** Without an account, or with the service down, every function of the free plan works (005 FR-022, FR-098).
- **FR-094** cheaper-web writes and owns the sync contract. Desktop, command line and service test against the same file by digest.
- **FR-095** Both parts have their own switch on the service, off at first. While off, nothing about them is visible anywhere.
- **FR-096** Before `REPORTS_OPEN` may be turned on: the privacy page describes it (every row of S2's table "What each text must say", hours and amounts of money included; purpose, times, recovery history, hosting provider, deletion and its records, company name and contact), a **legal review** is recorded with reviewer, date and findings, and every
  text that says nothing leaves the computer has been corrected. At least `web/privacy.html`, two places in the gateway's sign-in page and its test texts say so today.
- **FR-097** Opening is the owner's step, after a trial with made-up accounts on a staging service. No agent deploys, creates a database or turns a switch.

### The plan rule on the computer

- **FR-098** *(added 2026-12-24)* **On the free plan the user chooses Speed, Balanced or Quality, or turns the profile off. Switches for single features belong to the paid plan.** No account, signed out, no answer about
  the plan, and a plan that has ended all count as free. *Reason*: the owner's decision of 2026-12-24; FR-068 states it for the service, and the computer had no rule. The decision covers
  who chooses what, and (a). Points (b), (c), (e) and (g) are this spec's defaults, `proposed`; the owner may change them.
  - (a) **Hidden**: on the free plan the dashboard, the menu and `admin.html` show no switch for a single feature, not even a greyed-out one. On the computer, savings, Reports, Logs and what each feature did stay readable (FR-025); on the web FR-081 applies.
    The refusal sits in the writer, `features.set_state`, so that the API, the command line and any later caller get it: `PUT /api/v1/features/<id>` answers `plan_required` and writes nothing.
  - (b) **Choices already stored** are neither deleted nor changed, and can only make Cheaper do **less**: the state is the lower of the stored choice and what the profile, or without one the default, gives
    (`off`, then `shadow`, then `on`). So a feature that the user switched off stays off, and a stored `on` does not act by itself.
  - (c) If a stored choice holds a feature back, the page names the feature and offers one button, "Follow my profile". Only that press removes these choices.
  - (d) **Paid plan**: stored choices count again as they are, always behind 007's lock.
  - (e) On every plan: the profile and its switch, and the switch that turns everything off. Environment variables are for developers and tests; they work as before, behind 007's lock, and no page offers them.
  - (f) A change of plan acts on new conversations only (002 FR-014).
  - (g) The gateway learns only "may single features be chosen, and until when" from the agent, never the plan, email or token (FR-070). Without a valid answer it is "no". T060 fixes the form. This is a
    product rule and no copy protection: whoever edits their own files can get round it, but not round 007's lock.
  - (h) While no paid plan can be bought, no page mentions one (005 FR-026).

## Acceptance criteria (success criteria)

- **SC-001** Twelve calls worked out by hand (cheaper, dearer, same, unknown choice, no price, user switch, helper call, sub-cent, level changed, cached, estimate, fallback) give the same figures in the gateway,
  the command line and the menu bar.
- **SC-002** For Claude, Codex and Grok request shapes and every level, 100% of new calls show the exact chosen and sent level. Today 0 of 40 Claude levels are right in the ledger.
- **SC-003** The same period gives one figure in all four places, tested on one seeded store.
- **SC-004** All 351 features (or the number that day) have a row that meets FR-025; a test fails if one is missing.
- **SC-005** Every state of US1 and FR-022 has a picture in light and dark, and somebody looked at each.
- **SC-006** Features opens under 3,000 pixels tall at 1280 wide with ten features on, and Reports under 4,000. No tab scrolls sideways at 1280, 768 or 375. LCP under 2.5 s, response to a click under 200 ms, layout
  shift under 0.1, on the seeded store.
- **SC-007** Text contrast is at least 4.5 to 1 in both themes; every control works by keyboard; axe reports no serious fault.
- **SC-008** Recording adds at most 1 ms at the 95th percentile over 2,000 calls.
- **SC-009** No Cheaper screen or command contains "all-frontier" or a figure made from the constants of FR-006.
- **SC-010** For a flat-fee user, 0 places put a dollar amount next to "saved" or into a savings total: every screen, the menu bar, `cheaper report`, the line at the end of a chat and the pages on the web are searched, with a planted one that
  must be found. A call without an official price is in 0 totals.
- **SC-020** With both sides online and on mains power, 20 of 20 changes in each direction arrive within 60 seconds. A table of 15 conflict cases (offline edits, same second, wrong clocks, repeats, two computers, plan ended, old gateway) gives the written result.
- **SC-021** For each of the 351 features (or the number that day) without a valid proof, a forged "on" from the service changes 0 bytes of a request.
- **SC-022** A planted word in every text field of a made-up chat (prompt, answer, path, file, chat name, model name) is found in 0 requests to the service, 0 stored bytes and 0 log lines.
- **SC-023** One seeded store gives the same figures for seven periods on desktop and web. Two computers with half their chats copied give the total of one count per call.
- **SC-024** With reports off, a network record of one day shows 0 report requests. After "Delete", a search of the database finds 0 rows and blocks of that account's reports. Two computers, one deleted, then the database put back to before that: after one hourly run 0 rows of the deleted computer remain, and all rows of the other.
- **SC-025** At 360 x 740 the four values of FR-086 are visible at first; no page scrolls sideways; axe finds no serious fault; LCP under 2.5 s on a slow phone profile.
- **SC-026** The removal and skip tests of the desktop account pass unchanged: without an account there is no request at all.
- **SC-027** Every stored choice (none, `off`, `shadow`, `on`) with every state from the profile or default (`off`, `shadow`, `on`) and every plan answer (paid, free, missing, ended): 48 of 48 cases give the state of
  FR-098, and the stored file is byte for byte the same afterwards.

## Which test proves what

| Requirements | Test, which must fail before the change |
|---|---|
| FR-001 to FR-006, SC-001 | `cli/test/chosen_model.test.js` and `GW/tests/test_chosen_model.py`, one shared table `cli/test/fixtures/chosen_model_cases.json` |
| FR-007, SC-009 | `cli/test/no_ceiling_claims.test.js`: searches every shipped screen and command, with a planted phrase that it must find |
| FR-010, SC-003 | `GW/tests/test_one_savings_figure.py` |
| FR-012 to FR-016, SC-002, SC-008 | `GW/tests/test_effort_capture.py`, `GW/tests/test_usage_match.py` |
| FR-017 to FR-023 | `cli/test/chosen_used_dashboard.test.js`, `tests/e2e/evidence-008.spec.js` |
| FR-024 | `cheaper-desktop/scripts/test-features.js` (the test exists) |
| FR-025 to FR-033, SC-004 | `GW/tests/test_feature_evidence_rows.py`, `cli/test/features_layout.test.js`, `tests/e2e/evidence-008.spec.js` |
| FR-034 to FR-039 | `cheaper-desktop/scripts/test-tray-savings.js` |
| FR-041, SC-010 | `GW/tests/test_flat_fee.py`, `cli/test/flat_fee.test.js`, `cheaper-desktop/scripts/test-tray-savings.js`; for the web `workers/account/tests/reports-schema.test.mjs` and `tests/e2e/sync-pages.spec.js` there |
| FR-061 to FR-066, FR-072, SC-020 | `cli/test/sync_settings.test.js` (agent), `GW/tests/test_settings_local.py`, `workers/account/tests/settings-*.test.mjs`, one shared table `sync-conflicts.json` |
| FR-067, SC-021 | `GW/tests/test_sync_cannot_unlock.py`, over the whole registry |
| FR-068, FR-081, FR-090 to FR-092 | `workers/account/tests/settings-access.test.mjs`, `reports-access.test.mjs` |
| FR-070, FR-093, SC-026 | `GW/tests/test_no_account_in_gateway.py` and the desktop's `test-account-skip.js`, `test-account-removal.js` (all exist) |
| FR-073 to FR-076, SC-022, SC-024 | `cli/test/sync_reports.test.js`, `workers/account/tests/reports-schema.test.mjs`, `reports-delete.test.mjs`; for the texts `tests/unit/sync-contract.test.mjs` |
| FR-077 to FR-080, SC-023 | `workers/account/tests/reports-merge.test.mjs`, `cli/test/reports_web_parity.test.js` |
| FR-082 to FR-084 | `workers/account/tests/reports-retention.test.mjs`, `reports-crypto.test.mjs`, and for FR-083 `reports-delete.test.mjs`, `deletions.test.mjs` (exists, extended) |
| FR-060, FR-069, FR-086 to FR-089, SC-025 | `workers/account/tests/e2e/sync-pages.spec.js` |
| FR-094 to FR-096 | contract drift tests in all three repositories; `workers/account/tests/sync-closed.test.mjs`; `workers/account/tests/privacy-claims.test.mjs` (exists, extended) |
| FR-098, SC-027 | `GW/tests/test_plan_rule.py` (the 48 cases, the refused `PUT`, the "Follow my profile" press), `cli/test/plan_rule_dashboard.test.js` (no switch on the free plan, no word about a plan while none can be bought) |
| FR-040 | a check in `tests/e2e/evidence-008.spec.js` that the words "test data" are on every pictured page |

`GW` = `cli/assets/gateway`.

## What it does for each pillar of the app mandate

- **Speed**: figures come from one cached gateway answer; long lists open closed; switches react at once.
- **Reliability**: every missing figure has its own state; a failed record never fails a request.
- **Convenience**: the figure is visible without opening anything; the period is remembered; rows lead to their calls.
- **Consistency**: one function, one set of words, one dashboard for browser and desktop.
- **Web part**: pages are drawn by the server and small; changes act locally first; repeats are harmless; the service adds and never prices; if it is lost, each computer still has everything and sends it again.
- **Redundancy**: N/A on the computer, a local program with one store. When the gateway stops, the title turns to `$—` at once, and the menu rows keep the last amounts with their time.

## Definition of done

1. All requirements have a passing test that was seen to fail first. Tests run at the landed commit.
2. Pictures from the real desktop window and menu bar, light and dark, on seeded data, were looked at, by someone other than the author of the code. A browser picture does not replace them.
3. The documents named in the tasks are updated, and [audit.md](audit.md) has a dated "after" column.
4. Commits are read back on `origin/dev` in both repositories.
5. What was not verified is written down: at least Windows, Linux, a real provider and the owner's own data, unless done.

A desktop picture needs a signed app on a current Electron (005 T029, T030), and T030 needs the owner's Apple certificate. Until then point 2 stays open and is reported as open.

6. For the web part "done" means: everything passes against a **local** account service. Staging, production and opening are separate steps of the owner (FR-097) and are reported as not done until read back.

## Questions only the owner can decide

1. **Old estimates.** Amounts from chat files so far were compared with the priciest model of each chat. *Default*: they leave the headline and stay in Reports as "older method", so lifetime savings will drop.
   Alternative: work them out again from chat files that still exist.
2. **What the menu bar shows first.** *Default*: today. It will often be a small amount, or `$—`, until Claude is connected through Cheaper (002). "This month" would look fuller.
3. **Who chose a helper's model?** When Cheaper's own helper file names a small model, *default*: compare with the model of your main chat, marked as an estimate.

For the web part (work goes on with the defaults):

- **W1. Single calls on the web?** *Default*: no, only hours. A list of single calls would need times to the second and says more about your day.
- **W2. How long are web reports kept?** *Default*: hours 90 days, days 13 months.
- **W3. Legal review.** Company name, contact address and the time that backups are kept must be confirmed for the privacy page. *Default*: reports on the web stay closed until then.
- **W4. Are web reports part of the free plan?** *Default*: yes, with an account; evidence per feature only with the paid plan.
- **W5. Choice per feature.** *Answered 2026-12-24*: only on the paid plan (FR-098); 005 FR-022 was corrected the same day. *Still open*: does this start in 0.5.0, before anyone can buy the paid plan? *Default*: yes. Until
  then nobody can switch a single feature on their computer, except by the switch that turns everything off.

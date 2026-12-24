# Feature Specification: Zero quality loss

**Feature directory**: `specs/007-zero-loss-compression` (the name is older than the scope)

**Created**: 2026-12-24

**Status**: Draft. It has not had the one review at maximum effort that the owner's rule asks for.

**Input**, the owner by voice, 2026-12-24, shortened:

> 1. "anything that deals with compressing text, anything that deals with reformatting or restructuring what's read... has a zero loss effect in
>    terms of quality of what the model reads versus the original text... it needs to be a one-to-one quality comparison"
> 2. "What about all the other features that could potentially degrade the quality of the actual model's performance... we want zero loss in quality
>    even if some certain things are removed, or certain things are rearranged, or if only parts of things are being shown"
> 3. "there's a pretty clear consensus on which models are best used for what, and which ones are less expensive and still give you the same or even
>    greater quality... we got to balance this thing out based off of what the actual user wants"

Companion files: [inventory.md](inventory.md) (every feature, one by one), [research.md](research.md) (evidence and sources), [plan.md](plan.md),
[tasks.md](tasks.md).

## The brief

**Who**: the owner asked and decides the questions at the end. Affected: everyone who uses Cheaper. The router's owner applies every change to
`app.py` and `router.py`. Implementers build one task each. A fresh reviewer checks this spec once.

**What**: with Cheaper, the result must be no worse than without it. So: a written definition of zero loss, a proof for each kind of feature, a
lock that keeps anything unproven off, and a release check. A saving never pays for a worse result.

**When**: on every request, at every prompt where Cheaper adds text, and at install. This blocks the release: spec 005 (FR-006) lets no such feature be on
by default until it has passed here.

**Where**: `cli/assets/gateway/app/`, `cli/assets/plugin/`, `cli/src/`, `scripts/`, CI. Not the website or the desktop app, which only show what
the gateway reports.

**How**: one file of proof records, one lock that reads it, proof tests run by CI, and a paired comparison for what no program can prove. Details in
[plan.md](plan.md).

**Why**: 351 features exist and none has such a proof. A few are on today without one, and the biggest is the choice of a cheaper model.

**In scope**: anything that removes, shortens, reorders, rewrites, replaces or withholds what the model gets, and anything that changes how it
answers: another model, lower effort, length limits, sampling, requests for short answers, stopping early, answering without the model.

**Out of scope**: how much a feature saves and what it costs the machine (spec 002), the release itself (005), the model list (006), a redesign of the
three profiles, new saving features.

**Must not be touched**: the three profiles' names and meaning; the switch that turns everything off; `specs/005` and `specs/006`; session
transcripts, which nobody may open.

## Current state: what is on today and not proven

This is the short answer to "what are we doing to people now". Each row was read in the code; "observed" means that it was also run.

The gateway rows apply only to requests that go through the gateway. Nothing in Cheaper sends Claude's requests there by itself (spec 002).

| # | On today | Who gets it | What can go wrong | Verdict |
|---|---|---|---|---|
| 1 | **A cheaper model replaces the one the user asked for** | Everyone behind the gateway | A request in which the word list finds no risk and fewer than two middling signs goes to the cheapest model. Observed: "Fix the failing test in the payment refund calculation", sent for Opus 5.5, goes to Haiku 5.5. With the built-in model list, even a risky request for Opus 5.6 is answered by Opus 5.5 (a stale target; spec 006 owns the list). The project's own replay found the choice no better than chance (0.517, where 0.5 is chance) | **Not proven, and contradicted for agent work** (research R3) |
| 2 | **The policy text**: fewest words, line ranges and not whole files, less effort, subtasks to smaller models | Every default install. The `hook` component sends it in full at every prompt | The model reads less, thinks less and explains less because Cheaper told it to | Not proven |
| 3 | **The guide for summarising a long chat**: drop tool output, file contents, logs and stack traces | Users of the plugin | What is dropped is gone from the conversation | Lossy |
| 4 | **Fixed smaller subagents**, one with `effort: medium` | Every default install, used when row 2 says so | As row 1, for subtasks | Not proven |
| 5 | **Helper tools removed from a request** (`tool_diet`), the only gateway feature that is on by default | Everyone behind the gateway, except under the Quality profile | The model cannot call or ask for a tool it was never shown. Observed: 24 tools became 4 | Lossy |
| 6 | **Helper servers switched off at install** | Every default install with such a server | The tools do not exist in the session | Lossy (tools) |
| 7 | **The request is rebuilt as new JSON** | Everyone behind the gateway | Observed: a repeated key loses a value, `1e400` becomes invalid JSON, `1.10` becomes `1.1`. Ordinary requests keep their values | Lossy for rare inputs |
| 8 | The savings line, and the "verify first" rules in each tool's instruction file | Plugin users; every default install | Extra text. Effect on answers unknown | Not proven (class `added`; owner question 7) |

On the maintainer's computer `hoist` is also on and `delta` watches. Both only add cache marks. They are expected to pass (class `same`), but they have no proof
record yet either.

**Everything else in the gateway is off by default.** 202 connected features could be switched on by hand today and would then change content or
behaviour without a proof. The full list is in [inventory.md](inventory.md).

## What "zero loss" means

**Zero loss**: for the same task, the result with the feature is no worse than without it. Six points make that testable.

1. **The comparison is with the user's own request**: their text, tools, model and effort, not with an average or another cheap option.
2. **Every feature has one class.** The class decides the proof.
3. **A copy the model cannot reach does not count.** Text kept in Cheaper's memory, in a log or on the user's disk is lost, unless the same request still
   shows it to the model.
4. **"The model can run the tool again" does not count either**, by itself. The second run can give another answer, change something, or never happen. It needs
   the paired comparison.
5. **The same program is not the same text.** Two pieces of code with an equal syntax tree can differ in comments, names, layout and spelling, and the
   user may be asking about exactly that. An equal tree is one check, never the whole proof.
6. **Not proven means off.** A feature may watch and count (shadow), as long as the request goes out unchanged.

| Class | Meaning | Proof it needs |
|---|---|---|
| `same` | The model reads exactly the same content; only cache marks differ | **A.** Remove the allowed marks: both requests are then equal, value by value and byte by byte in every text |
| `recoverable` | Something is replaced by a pointer or a shorter layout, and the original can be rebuilt from text that is still in full in the same request | **B.** A program rebuilds the original, byte for byte, from the sent request alone. **And D**, because rebuilding by a program does not show that a model follows the pointer |
| `rewritten` | Different text with the same program result or meaning | **C.** The equality it claims (syntax tree, literal values, comments and names kept) is checked for each change. **And D** |
| `lossy` | Content or tools are gone | **D**, on tasks that need what was removed |
| `behaviour` | Another model, effort, length, sampling or answerer, or a request to answer differently | **D**, per task type |
| `added` | The user's content is whole. Cheaper adds a text that asks for nothing less (the savings line, "verify first", "risky work goes to a stronger model") | **E.** Proof A for everything else, a check that the text asks for no less, and a person's reading of it. That it does no harm is **not** shown until D has run, and the record says so |
| `observer` | Changes nothing | **A**, with no marks allowed |
| `unknown` | Nobody has decided | Treated as `lossy` |

A feature that shows code or file text must also pass the edit check (FR-009), whatever its class.

### What the paired comparison (proof D) can and cannot prove

It runs the same tasks twice, once with the original request and once with the feature, and scores both by program where possible: tests pass, the value
is right, the edit applies.

- **It can prove** that on these tasks, with this model and effort, the feature is not worse by more than a stated margin.
- **It cannot prove zero.** A margin of 2 points means that a loss of 1 point can go unseen. It says nothing about other task types, models, efforts,
  languages or much longer chats. A new model version ends the proof.
- **Few tasks prove nothing.** If one task in ten comes out differently between two runs, about 1,500 pairs per task type are needed to see a 2-point
  loss reliably, and about 6,200 for 1 point (research R5).
- **An answer that merely looks as good is not a score.** A model as judge may only support a result scored by program.

## Can a cheaper model be "zero loss"?

**Stated plainly: replacing the model the user asked for with a cheaper one conflicts with zero loss, unless evidence for that kind of task says otherwise.**
It is a different model. Today Cheaper makes the swap with a word list that its own measurement calls no better than chance, and with no evidence per task type.

The owner believes there is a clear consensus on which cheaper models match. The published evidence supports that in part (research R3, read 2026-12-24):

| Task type | Cheaper choice | What the sources say | Verdict |
|---|---|---|---|
| Documents, slides, spreadsheets, office analysis | Sonnet 5.5 for Opus 5.5 | Anthropic's own table: 1844 against 1846, and 1811 against 1822 | **Strongest candidate.** Test it |
| Well-scoped bug fixes and everyday coding | Sonnet 5.5 for Opus 5.5 | Anthropic recommends Sonnet for it. One agent test favours Sonnet (70.6% against 66.4%), another favours Opus. Effort levels differ | Candidate. Mixed |
| Short, fully specified coding and data tasks | Haiku 5.5 for Sonnet 5.5 | 6 of 6 equal in one test: one run each, by a company that sells both | Candidate. Far too little |
| Summaries, sorting into categories | Haiku 5.5 | Anthropic calls it suited to this, without a comparison | No evidence yet |
| Computer use | Sonnet 5.5 for Opus 5.5 | 80.1% against 81.8% | Slightly worse as published |
| Many-step agent coding | Haiku 5.5 | 39.2% against Sonnet's 70.6%; Anthropic advises against it | **Contradicted** |
| Open-ended work with judgement; hard reasoning | Sonnet for Opus, Haiku for Sonnet | Anthropic: Opus "remains clearly stronger"; Haiku 45.9% against Sonnet 56.9% on a hard exam | **Contradicted** |

So there is no general consensus, but there are task types worth testing. A published table picks candidates. Only our own paired comparison, run through Cheaper's
own choice of task type, lets a swap happen, because a wrong guess of the task type is part of the loss.

## What each profile may switch on

The profiles stay as they are. A profile decides **what to aim for** among proven features. It never lowers the bar.

| Profile | Aims for | May switch on |
|---|---|---|
| **Quality** | Highest quality at the lowest price | Features with a valid proof in class `same`. Then `recoverable` ones with both proofs. A model or effort change only where the comparison shows no loss for that task type, and only if the owner agrees (question 1) |
| **Balanced** | Good savings, no loss | Everything Quality may, plus `rewritten`, `lossy` and `behaviour` features with a valid proof |
| **Speed** | Faster results | The same proven features as Balanced, but only those that cut waiting or steps |

**The present sets, checked** on `ee5c65a5` by building the table and by asking the rule what it would admit:

| # | Finding | Kind |
|---|---|---|
| P1 | All three profiles switch on **nothing** today, so no member breaks the rule | No violation |
| P2 | `tool_diet` stays on under Speed, Balanced and no profile. It has no record, so the profiles leave it alone. Only Quality holds it off | **Violation today** |
| P3 | Speed waits for `budget` and `structured_output`. All that is missing is "measured on real traffic", which counts tokens and not answer quality | Violation as soon as that evidence arrives |
| P4 | The evidence rule never asks about loss. If all facts said "measured on real traffic" and the reviewers agreed, Balanced would admit 53 features that rewrite text, and Speed the two in P3 | Hole in the rule |
| P5 | Quality promises "Never changes what the model sees". Model choice, the policy text and the summary guide are outside every profile, so a Quality user still gets rows 1 to 4 above | Promise not kept |
| P6 | Quality and Balanced wait only for `hoist` and `delta`, both `same` | Fine once proof A has passed |
| P7 | 138 features have no usable record; the profiles leave them alone, but a person can still switch them on | Covered by the lock (FR-004) |

`cli/src/profile.js` only shows and sends the choice; it switches nothing on by itself.

## User scenarios

### Story 1 - Nothing unproven touches my work (P1)

I install Cheaper and change nothing. My requests reach the model as I sent them, except for features that have passed.

**Independent test**: send the request corpus through a gateway with default settings to a stand-in provider, and compare.

1. **Given** a default install, **when** any request passes, **then** the provider receives the model, effort, tools and text I sent, apart from proven features.
2. **Given** a feature without a valid proof, **when** I, a profile or an environment variable switch it on, **then** it only watches, and the screen says why.
3. **Given** a feature whose code changed after its proof, **when** the gateway starts, **then** the feature only watches until it is proven again.

### Story 2 - The model can still edit my files (P1)

The model copies a line it was shown into an edit. The edit applies.

**Independent test**: for every shown text, take each run of lines and look for it in the original file.

1. **Given** a file read that a feature changed, **when** the model copies any run of shown lines, **then** that exact text is in the file, or the run
   contains a visible marker that no one would copy.
2. **Given** a feature that rewrites a line in place, **then** it fails the check and stays off. `type_strip` is the known example.

### Story 3 - A cheaper model only where it is as good (P1)

I ask for a strong model. I get it, unless evidence for this kind of task says that the cheaper one does as well and my profile allows the swap.

**Independent test**: route a labelled set of made-up tasks; every swap must point to a valid record.

1. **Given** no record for a task type, **when** I ask for Opus, **then** Opus answers, and Cheaper only notes what it would have done.
2. **Given** a task type that Cheaper cannot tell with confidence, **then** my model answers.
3. **Given** a valid record, **then** the swap happens, and the log names the record.

### Story 4 - A new feature cannot slip in (P2)

A developer adds a feature without a class or a proof. CI refuses the change and says what is missing.

**Independent test**: add a fake feature in each of the ways in FR-013 and see the check fail each time.

### Story 5 - I can see what was proven (P2)

For each feature I see its class, whether it is proven, on what, and when that was. "Proven" never appears without its limits.

### Edge cases

- **The feature fails or is slow in mid-request**: the original request goes out, whole.
- **The feature stops in mid-conversation** (a restart, the breaker, a switch, a proof that ends): the provider can refuse a conversation whose earlier text
  changes. The rule of spec 002 (FR-014 to FR-017) applies: the choice is fixed when the conversation starts; a lost proof acts on new conversations only.
  The one exception is a proof withdrawn for a fault that harms: it stops at once and is counted as a broken conversation.
- **Two features act on the same text**: each may pass alone and fail together. Only tested combinations may run together (FR-010).
- **The text already contains something that looks like Cheaper's marker**: the feature leaves it alone.
- **A pointer names text that the provider then clears or the user's tool summarises**: it does not count as recoverable; the feature stands down.
- **Requests with thinking, signatures, images, documents, citations or a check of permissions**: never changed by a feature whose proof does not
  cover them.
- **A very large request**: over the feature's proven size, the original goes out.
- **Not English, right-to-left text, emoji, combined characters, half of a character pair, Windows line ends, tabs, spaces at line ends, no final newline**: each is in the corpus.
- **Repeated keys, huge or precise numbers in JSON**: the original bytes go out.
- **The proof file is missing, damaged or from another version**: nothing is proven, so nothing unproven acts, and the gateway still works.

## Requirements

### The rule and the lock

- **FR-001** Every feature in the registry, and every id in the inventory's "Outside the registry" table, MUST have exactly one class from the table above.
  A missing class counts as `unknown`.
- **FR-002** Every feature that is to act MUST have a proof record that names: its id and class, the proofs passed, the digest of the code they ran on, the
  corpus version, the limits (request types, sizes, languages, models, efforts), the other features it was tested with, the date and the result file.
- **FR-003** A record is valid only when its class's proofs all passed, the digest equals that of the running code, and the request lies within its
  limits. Any doubt means not valid. After a code change, proofs A to C run again. Proof D may be carried over only when the feature's output over the
  whole corpus is byte for byte the same as before.
- **FR-004** Without a valid record a feature MUST NOT act, however it was switched on: by its default, a profile, the screen, a request header, a file or an
  environment variable. It may watch. This lock sits in one place that every feature's switch passes.
- **FR-005** A feature MUST NOT act in a state that its registry row does not offer (today seven can, through the environment).
- **FR-006** The screen, `cheaper features` and the API MUST show a refused switch as "watching: not proven yet", with the missing proof. A
  silent refusal is a fault.
- **FR-007** The switch that turns everything off MUST go on working, with and without a proof file.

### Proof by program

- **FR-008** Proofs A, B and C MUST run on the shared corpus: code in at least Python, JavaScript, TypeScript, Go and shell; formats where spaces matter
  (YAML, Makefile, Markdown tables and hard line breaks, diffs, numbered file reads); strings that look like code, comments or markers; every text case
  under "Edge cases"; and requests from empty to 5 MB. Generated cases are added, with a fixed seed. Each run says how many cases the feature
  really changed. **Fewer than 50 changed cases is not a pass**.
- **FR-009** **Edit check.** For every text shown to the model that came from a file or from code the user pasted, any run of 1 to 20 shown lines
  without a visible marker MUST occur in the original, line numbers and line ends included. An edit made from it with the harness's exact match MUST
  change the same place as an edit made from the original. A run that was unique and is no longer unique fails.
- **FR-010** Features that may act on one request together MUST be proven together, in their real order. An untested combination: only the first acts.
- **FR-011** Proof B MUST rebuild from the request as sent, and from nothing else. A test hides Cheaper's own memory and the original while it rebuilds.
- **FR-012** Each check MUST be shown to fail on a planted fault: one lost character, one wrong pointer, one line changed without a marker, one missing tool, one
  changed number. If a planted fault passes, the whole run is void.

### The release check

- **FR-013** CI MUST fail, and name the feature and the missing thing, when: a registry entry has no class; a default is `on` without a valid record; a
  record's digest is out of date for something that is on by default; the inventory differs from the registry; a request changes under default settings
  and no valid record explains it; or model-facing text (FR-019) changes without its own record.
- **FR-014** The check MUST compare what a stand-in provider **receives** with what the client sent, for every registry entry: off changes no byte,
  watching changes no byte, acting changes only what its record allows. This is the common run of spec 005 (FR-008, its task T010); it is built once,
  there, and this spec adds the records.

### While it runs

- **FR-015** If a feature raises an error, returns something odd, passes its time limit or goes beyond its proven limits, the original request MUST go out in full, and the
  event MUST be counted.
- **FR-031** No feature may add more than 200 ms to a request of any size it accepts, and its time MUST NOT grow faster than the size. Measured now: six layers on `seq_fold` and those on
  `container_fold` take four times as long for twice the text, up to 16 seconds for 30,000 characters (research R7). The latency breaker acts only after three slow requests.
- **FR-016** A `recoverable` feature MUST rebuild and compare on every request before sending. If they differ, the original goes out.
- **FR-017** The gateway MUST send the client's original bytes when nothing had to change. When only the model changed, every other value MUST stay
  equal. If the request cannot be rebuilt exactly (repeated keys, numbers that change), the original goes out, with the user's own model.

### What changes how the model answers

- **FR-018** Another model than the user asked for (an older version of the same family included), or a lower effort, MUST be used only when a valid record exists for that task type, from that model and effort to the other,
  and the task type was recognised with the confidence that the record demands. Otherwise the user's own choice is used, and what would have happened is
  noted. "No risk word found" is not a task type. This rule comes before spec 006's FR-015 to FR-017: those decide which model may stand in for a *target* of a permitted swap. A
  stand-in needs its own record. If the provider refuses the model that the user named, the user gets that answer.
- **FR-019** Text that Cheaper adds for the model to read (the policy, the reminder, the summary guide, skills, agent files, hints) MUST NOT ask for shorter
  answers, less reading, less effort, a smaller model or dropped content, unless that text has its own proof D. Until then the default text leaves
  those parts out.
- **FR-020** Cheaper MUST NOT lower `max_tokens`, change sampling, stop an answer early or answer without the model, unless a proof D exists for it.
- **FR-021** Tools MUST NOT be withheld from a request without a proof D that includes tasks which need the withheld tool and never name it.
- **FR-022** The comparison for a model swap MUST run through Cheaper's own choice of task type, wrong guesses included, and be compared with two
  controls: always the cheaper model, and the same share of swaps by chance. If the choice does no better than chance, only task types that pass
  with the swap always on may use it.
- **FR-023** What a user asks for themselves is their request, not a loss: a cheaper model, a shorter answer, and the limits outside the gateway that are off until a person sets a
  number (output cap, call cap, session cap, `cheaper compaction --at`, `cheaper tools`). These are named `user_choice` in the classes file, are exempt from FR-004, and MUST say in plain words
  what gets lost when they are set. Nothing else may use the exemption: features of the gateway, those that need a request header included, stay behind the lock.

### The paired comparison

- **FR-024** It MUST use the evaluation tools that exist (`scripts/baseline`), made-up tasks only, and a plan fixed before the first run: tasks, scores,
  margin, number of pairs, when to stop. Order is mixed; both sides use the same model version and effort.
- **FR-025** It passes for a task type only when the lower end of the 95% range of the difference is above minus the margin **and** no task marked critical
  (security, data loss, money, a broken edit) is lost with the feature and won without it. Margin: 2 points, `proposed`, the owner decides (question 2).
- **FR-026** A result MUST be shown with its margin, number of pairs, task types, models and date. The words "zero loss" may be used without them only for class `same`.
- **FR-027** A record from proof D ends when the model version changes, and at the latest after 90 days (`proposed`).
- **FR-028** Paid runs MUST NOT start without the owner's word. Everything else in this spec works without them; features that need D stay off.

### Profiles

- **FR-029** A profile MUST NOT hold a feature without a valid record. "Measured on real traffic" says that a saving is real, never that the result is as
  good; both are needed.
- **FR-030** A caption MUST be true for the whole product. While model choice and policy text can act under Quality, its caption says so or they are off.

## Success criteria

- **SC-001** With default settings, 100% of the corpus reaches the stand-in provider unchanged, apart from features with a valid record.
- **SC-002** 0 of 351 registry entries and 0 of the outside ids, `user_choice` apart, can act without a valid record, tried through each of the six ways in FR-004.
- **SC-003** All planted faults (FR-012, FR-013) are caught.
- **SC-004** 0 failed exact-match edits over the corpus for every feature that is allowed to act.
- **SC-005** With no evidence records, 0 requests are answered by another model, or a lower effort, than the one asked for.
- **SC-006** The lock and the checks add at most 5 ms at the 95th percentile for a 1 MB request (`proposed`), inside spec 002's limit.

## Acceptance criteria and the tests that prove them

Each test is written first and seen to fail on `ee5c65a5`. Task numbers are in [tasks.md](tasks.md).

| # | Criterion | Test | Why it fails today |
|---|---|---|---|
| A1 | Default settings change nothing | `test_loss_default_wire.py` | `tool_diet` removes tools; the model is replaced |
| A2 | Unproven features cannot act, by any way in | `test_loss_lock.py` | Any switch works |
| A3 | A state the row does not offer is refused | `test_loss_lock.py` | Seven features answer `on` |
| A4 | Edits from shown text apply | `test_loss_edit_safety.py` | `type_strip` changes a line without a marker |
| A5 | Proof A holds for `hoist`, `delta` | `test_loss_same.py` | No such test |
| A6 | Proof B holds, with memory hidden | `test_loss_recoverable.py` | No such test |
| A7 | CI refuses a feature without class or proof | `test_loss_gate.py` | No such check |
| A8 | Exact bytes or exact values on the wire | `test_loss_wire_exact.py` | The three cases in row 7 |
| A9 | No swap without a record | `test_route_evidence.py` | Every downgrade is allowed |
| A10 | Default model-facing text asks for no less | `cli/test/loss_policy_text.test.js` | It asks for the fewest words |
| A11 | No profile holds an unproven feature | `test_profiles_loss.py` | The rule has no such gate |
| A13 | No feature is slow on a large block | `test_fold_time_bound.py` | 26 layers grow with the square of the size |
| A12 | The comparison refuses a harmful feature and too few pairs | `test_loss_paired.py` | It does not exist |

## Definition of done

1. A1 to A13 pass on one commit of `origin/dev`, each with the run in which it failed first.
2. Every row of "What is on today and not proven" is proven, off, or named as an owner decision with its date.
3. The generated inventory equals the registry in CI.
4. Documents: `docs/quality/zero-loss.md` (the rule, the classes, how to prove a feature) and the changelog, in plain words, saying which savings stop until
   they are proven.
5. Read back from a freshly installed package, not from the source folder: the default corpus run of A1.
6. The report lists what was not verified, at least: any behaviour of a real model, and each feature that the corpus never made act.

**Not proven by this spec, even when done**: that a real model answers equally well with any feature that needs proof D. That needs paid runs.

## Owner questions

Each has a recommended default. The build goes ahead on it, and each can be undone in one commit.

1. **Model swaps.** Cheaper's main saving today is answering with a cheaper model than the user asked for. That conflicts with zero loss. *Recommended*: keep the
   user's model by default, note the possible saving, and allow a swap per task type only after its comparison has passed (first documents and office work, then
   well-scoped fixes, Sonnet for Opus). **Cost, plainly**: until then the gateway saves close to nothing, and the product may not claim routing savings.
2. **Is "not worse by more than 2 points" zero loss for you?** No test can show exactly zero. *Recommended*: yes, if no critical task is lost and the figure is
   always shown. If no, only class `same` can ever act, and model swaps never.
3. **`tool_diet`.** You said "Turn it on" on 2026-12-23, for both halves. This rule, which came later, turns the request half off again, because the model cannot ask
   for a tool it was never shown. *Recommended*: the request half watches only. The install half asks the user first, and says which tools go.
4. **The policy text.** *Recommended*: take out the parts that ask for less (rows 2 to 4), and offer them as a choice with a plain warning.
5. **Paid comparisons.** They need your word and a limit. *Recommended*: a first round for two features, `tool_diet` and Sonnet for Opus on office work. The plan
   and its size come to you before any run.
6. **May a user force an unproven feature on?** *Recommended*: no in the released product; developers can in tests only.
7. **May the savings line and the "verify first" rules stay on before a comparison?** They add text and take nothing away. *Recommended*: yes, shown as "effect not measured".

## Assumptions

- Marks for the provider's cache do not change what the model reads. This is the provider's documentation as recorded in `cache_prefix.py`; not tested here.
- A text block and a plain string with the same system text read the same to the model. `hoist` relies on it (observed: it turns the string into a block). The
  provider documents both forms; `unverified` by test.
- The class of each feature was set from its family and description. The first task checks it feature by feature.
- Figures from outside sources were read through a summarising tool on 2026-12-24 and are not our measurements.

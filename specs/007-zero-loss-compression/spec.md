# Feature Specification: Zero quality loss

**Feature directory**: `specs/007-zero-loss-compression` (the name is older than the scope)

**Created**: 2026-12-24

**Status**: Draft, reviewed once at maximum effort on 2026-12-24 ([review.md](review.md)). The owner's later decisions of that day are built in.

**Input**, the owner by voice, 2026-12-24, shortened:

> 1. "anything that deals with compressing text, anything that deals with reformatting or restructuring what's read... has a zero loss effect in
>    terms of quality of what the model reads versus the original text... it needs to be a one-to-one quality comparison"
> 2. "What about all the other features that could potentially degrade the quality of the actual model's performance... we want zero loss in quality
>    even if some certain things are removed, or certain things are rearranged, or if only parts of things are being shown"
> 3. "there's a pretty clear consensus on which models are best used for what, and which ones are less expensive and still give you the same or even
>    greater quality... we got to balance this thing out based off of what the actual user wants"

**Later the same day**, by voice, paraphrased by the coordinator:

> 4. Quality first. Cheaper must be a net gain: no extra revisions, and nothing that would have worked the first time without it. Do not cut by default what a
>    request may need. Watch first.
> 5. A second try costs tokens too, so watch before saving. Speed needs the least watching, Balanced more, Quality the most. When misses rise, go back to watching.
> 6. Watching is not a fixed rule. Decide in the moment, from what can be analysed, whether to act, to watch or to skip.
> 7. All paid comparison runs together may cost $5.

Companion files: [inventory.md](inventory.md) (every feature, one by one), [research.md](research.md) (evidence and sources), [plan.md](plan.md),
[tasks.md](tasks.md), [review.md](review.md) (findings, and conflicts with other specs).

## The brief

**Who**: the owner asked and decides the questions at the end. Affected: everyone who uses Cheaper. The router's owner applies every change to
`app.py` and `router.py`. Implementers build one task each. A fresh reviewer checks this spec once.

**What**: with Cheaper, the result must be no worse than without it. So: a written definition of zero loss, a proof for each kind of feature, a
lock that keeps anything unproven off, a step that decides when a proven feature is worth using, and a release check. A saving never pays for a worse
result, and a second try that Cheaper caused counts against what it saved.

**When**: on every request, at every prompt where Cheaper adds text, and at install. This blocks the release: spec 005 (FR-006) lets no such feature be on
by default until it has passed here.

**Where**: `cli/assets/gateway/app/`, `cli/assets/plugin/`, `cli/src/`, `scripts/`, CI. Not the website or the desktop app, which only show what
the gateway reports.

**How**: one file of proof records, one lock that reads it, one step that chooses between act, watch and skip, proof tests run by CI, and a paired
comparison for what no program can prove. Details in [plan.md](plan.md).

**Why**: 351 features exist and none has such a proof. A few are on today without one, and the biggest is the choice of a cheaper model.

**In scope**: anything that removes, shortens, reorders, rewrites, replaces or withholds what the model gets, and anything that changes how it
answers: another model, lower effort, length limits, sampling, requests for short answers, stopping early, answering without the model. Also the way back:
the provider's answer must reach the user's tool as it was sent.

**Out of scope**: how much a feature saves and what it costs the machine (spec 002), the release itself (005), the model list (006), which
plan offers single switches (005 FR-022, 008 FR-098), a redesign of the three profiles, new saving features.

**Must not be touched**: the three profiles' names and meaning; the switch that turns everything off; `specs/005` and `specs/006`; session
transcripts, which nobody may open.

## Current state: what is on today and not proven

This is the short answer to "what are we doing to people now". Each row was read in the code, again at `472ecf2a`; "observed" means that it was also run.

The gateway rows apply only to requests that go through the gateway. Nothing in Cheaper sends Claude's requests there by itself (spec 002).

| # | On today | Who gets it | What can go wrong | Verdict |
|---|---|---|---|---|
| 1 | **A cheaper model replaces the one the user asked for** | Everyone behind the gateway | A request in which the word list finds no risk and fewer than two middling signs goes to the cheapest model. Observed: "Fix the failing test in the payment refund calculation", sent for Opus 5.5, goes to Haiku 5.5. With the built-in model list, even a risky request for Opus 5.6 is answered by Opus 5.5 (a stale target; spec 006 owns the list), and so is one for Fable 5.2. Observed too: a chat of about 500,000 tokens at effort `xhigh` goes to Haiku when the last message is "go on", because only that message is read. The project's own replay found the choice no better than chance (0.517, where 0.5 is chance) | **Not proven, and contradicted for agent work** (research R3) |
| 2 | **The policy text**: fewest words, line ranges and not whole files, less effort, subtasks to smaller models | Every default install. The `hook` component sends it in full at every prompt | The model reads less, thinks less and explains less because Cheaper told it to | Not proven |
| 3 | **The guide for summarising a long chat**: drop tool output, file contents, logs and stack traces | Users of the plugin | What is dropped is gone from the conversation | Lossy |
| 4 | **Fixed smaller subagents**, one with `effort: medium` | Every default install, used when row 2 says so | As row 1, for subtasks | Not proven |
| 5 | **Helper tools removed from a request** (`tool_diet`) | **Nobody by default since 2026-12-24** (`4d9df89b`): it watches, under every profile and none. It acts only if someone switches it on | When it acts, the model cannot call or ask for a tool it was never shown. Observed before the change: 24 tools became 4. What it would have removed is counted in memory only and is gone after a restart | Watching. Lossy if switched on, until it has a way back (FR-021) |
| 6 | **Helper servers switched off at install** | New installs: only after a typed yes (`4d9df89b`). Where an earlier install switched them off, they stay off until `cheaper tools restore` | The tools do not exist in the session | New installs: the user's own choice. Earlier ones: lossy; the install printed one line about it and did not ask |
| 7 | **The request is rebuilt as new JSON** | Everyone behind the gateway | Observed: a repeated key loses a value, `1e400` becomes invalid JSON, `1.10` becomes `1.1`. Ordinary requests keep their values | Lossy for rare inputs |
| 8 | The savings line, and the "verify first" rules in each tool's instruction file | Every default install | Extra text. Effect on answers unknown | Not proven (class `added`; owner question 7) |
| 9 | **"Spend fewer tokens" in the instruction files of other tools**: fewest words, line ranges, lower effort, smaller helpers, compact the chat. It stands in the same file as the "verify first" rules | Every default install that finds Codex, Cursor, Copilot, Gemini, Grok, OpenCode or Pi. They read it on every request, with or without the gateway | As row 2 | Not proven |
| 10 | Hints to run `/compact` or `/clear` | Plugin users, from 100,000 tokens on | File contents and tool output are gone afterwards. The hint does not say so | Not said plainly |
| 11 | **Parts of the request get lost**: the address query, and all but the last of a header that is sent twice | Everyone behind the gateway, also with `x-router-bypass: 1` | Beta functions named there may be lost. Observed | Fault |
| 12 | **A compressed answer without streaming cannot be read** | Everyone behind the gateway whose provider compresses such answers (`unverified` for the real ones) | The gateway unpacks it and still calls it packed. Observed on all four paths with a stand-in; two ordinary clients failed | Fault |
| 13 | **A fault in Cheaper's own routing code stops the request** | Everyone behind the gateway | The user gets an error 500 and nothing is sent. Observed by planting three faults | Fault |

On the maintainer's computer `hoist` is also on and `delta` watches. Both only add cache marks. They are expected to pass (class `same`), but they have no proof
record yet either.

**Everything else in the gateway is off by default.** 202 connected features could be switched on by hand today and would then change content or
behaviour without a proof (on the free plan such switches go away, spec 008 FR-098). The full list is in [inventory.md](inventory.md).

## What "zero loss" means

**Zero loss**: for the same task, the result with the feature is no worse than without it. Seven points make that testable.

1. **The comparison is with the user's own request**: their text, tools, model and effort, not with an average or another cheap option.
2. **Every feature has one class.** The class decides the proof.
3. **A copy the model cannot reach does not count.** Text kept in Cheaper's memory, in a log or on the user's disk is lost, unless the same request still
   shows it to the model.
4. **"The model can run the tool again" does not count either**, by itself. The second run can give another answer, change something, or never happen. It needs
   the paired comparison.
5. **The same program is not the same text.** Two pieces of code with an equal syntax tree can differ in comments, names, layout and spelling, and the
   user may be asking about exactly that. An equal tree is one check, never the whole proof.
6. **Not proven means off.** A feature may watch and count (shadow), as long as the request goes out unchanged.
7. **The answer counts as well.** It reaches the user's tool as the provider sent it.

| Class | Meaning | Proof it needs |
|---|---|---|
| `same` | The model reads exactly the same content; only cache marks differ | **A.** Remove the allowed marks: both requests are then equal, value by value and byte by byte in every text |
| `recoverable` | Something is replaced by a pointer or a shorter layout, and the original can be rebuilt from text that is still in full in the same request | **B.** A program rebuilds the original, byte for byte, from the sent request alone. **And D**, because rebuilding by a program does not show that a model follows the pointer |
| `on_request` | Something is left out, the request says what, and the model can get it back whole in the same conversation. Empty today: `tool_diet` moves here from `lossy` when its way back exists | **F**, below |
| `rewritten` | Different text with the same program result or meaning | **C.** The equality it claims (syntax tree, literal values, comments and names kept) is checked for each change. **And D** |
| `lossy` | Content or tools are gone | **D**, on tasks that need what was removed |
| `behaviour` | Another model, effort, length, sampling or answerer, or a request to answer differently | **D**, per task type |
| `added` | The user's content is whole. Cheaper adds a text that asks for nothing less (the savings line, "verify first", "risky work goes to a stronger model") | **E.** Proof A for everything else, a check that the text asks for no less, and a person's reading of it. That it does no harm is **not** shown until D has run, and the record says so |
| `observer` | Changes nothing | **A**, with no marks allowed |
| `unknown` | Nobody has decided | Treated as `lossy` |

A feature that shows code or file text must also pass the edit check (FR-009), whatever its class.

**Proof F** has four parts. (1) By program: the request names each thing left out, and each comes back whole when asked for. (2) By watching with nothing left out: how often
conversations of this kind use such a thing. (3) With a real model, on made-up tasks that need the thing and do not name it: how often the model asks for it. (4) While the
feature acts, some conversations, chosen by chance, keep everything, so that misses stay visible. Part 1 opens the lock. Part 3 is in
the shipped record too; without it the model counts as one that never asks, and only the strict 2% of Quality remains. Parts 2 and 4 are seen on the user's own computer and belong to "Act, watch or skip".

### What the paired comparison (proof D) can and cannot prove

It runs the same tasks twice, once with the original request and once with the feature, and scores both by program where possible: tests pass, the value
is right, the edit applies.

- **It can prove** that on these tasks, with this model and effort, the feature is not worse by more than a stated margin.
- **It cannot prove zero.** A margin of 2 points means that a loss of 1 point can go unseen. It says nothing about other task types, models, efforts,
  languages or much longer chats. A new model version ends the proof.
- **Few tasks prove nothing.** If one task in ten comes out differently between two runs, about 1,500 pairs per task type are needed to see a 2-point
  loss reliably, and about 6,200 for 1 point (research R5).
- **A feature that never acted proves nothing.** Only pairs in which it was seen to act count.
- **An answer that merely looks as good is not a score.** A model as judge may only support a result scored by program.
- **The owner's $5 buys one verdict**, for one kind of short task (research R9). It is far too little for coding agents.

## Can a cheaper model be "zero loss"?

**Stated plainly: replacing the model the user asked for with a cheaper one conflicts with zero loss, unless evidence for that kind of task says otherwise.**
It is a different model. Today Cheaper makes the swap with a word list that its own measurement calls no better than chance, and with no evidence per task type.

The owner believes there is a clear consensus on which cheaper models match. The published evidence supports that in part (research R3, read 2026-12-24):

| Task type | Cheaper choice | What the sources say | Verdict |
|---|---|---|---|
| Documents, slides, spreadsheets, office analysis | Sonnet 5.5 for Opus 5.5 | Anthropic's own table: 1844 against 1846, and 1811 against 1822 | **Strongest candidate.** Test it |
| Well-scoped bug fixes and everyday coding | Sonnet 5.5 for Opus 5.5 | Anthropic recommends Sonnet for it. One agent test favours Sonnet (70.6% against 66.4%), another favours Opus. Effort levels differ | Candidate. Mixed |
| Short, fully specified coding and data tasks | Haiku 5.5 for Sonnet 5.5 | 6 of 6 equal in one test: one run each, by a company that sells both | Candidate. Far too little |
| Summaries, sorting into categories | Haiku 5.5 | Anthropic calls it suited to this, without a comparison | No evidence yet. **Sorting comes first in the paid round**, because $5 can give a verdict there |
| Computer use | Sonnet 5.5 for Opus 5.5 | 80.1% against 81.8% | Slightly worse as published |
| Many-step agent coding | Haiku 5.5 | 39.2% against Sonnet's 70.6%; Anthropic advises against it | **Contradicted** |
| Open-ended work with judgement; hard reasoning | Sonnet for Opus, Haiku for Sonnet | Anthropic: Opus "remains clearly stronger"; Haiku 45.9% against Sonnet 56.9% on a hard exam | **Contradicted** |

So there is no general consensus, but there are task types worth testing. A published table picks candidates. Only our own paired comparison, run through Cheaper's
own choice of task type, lets a swap happen, because a wrong guess of the task type is part of the loss.

## What each profile may switch on

The profiles stay as they are. A profile decides **what to aim for** among proven features, and how much must have been seen before one acts (next section).
It never lowers the bar.

| Profile | Aims for | May switch on |
|---|---|---|
| **Quality** | Highest quality at the lowest price | Features with a valid proof in class `same`. Then `recoverable` and `on_request` ones with all their proofs. A model or effort change only where the comparison shows no loss for that task type, and only if the owner agrees (question 1) |
| **Balanced** | Good savings, no loss | Everything Quality may, plus `rewritten`, `lossy` and `behaviour` features with a valid proof |
| **Speed** | Faster results | The same proven features as Balanced, but only those that cut waiting or steps |

**The present sets, checked** on `ee5c65a5` by building the table and by asking the rule what it would admit (P2 again on `472ecf2a`):

| # | Finding | Kind |
|---|---|---|
| P1 | All three profiles switch on **nothing** today, so no member breaks the rule | No violation |
| P2 | `tool_diet` stayed on under Speed, Balanced and no profile. Since `4d9df89b` it only watches, under all of them | Closed on 2026-12-24 |
| P3 | Speed waits for `budget` and `structured_output`. All that is missing is "measured on real traffic", which counts tokens and not answer quality | Violation as soon as that evidence arrives |
| P4 | The evidence rule never asks about loss. If all facts said "measured on real traffic" and the reviewers agreed, Balanced would admit 53 features that rewrite text, and Speed the two in P3 | Hole in the rule |
| P5 | Quality promises "Never changes what the model sees". Model choice, the policy text and the summary guide are outside every profile, so a Quality user still gets rows 1 to 4 above | Promise not kept |
| P6 | Quality and Balanced wait only for `hoist` and `delta`, both `same` | Fine once proof A has passed |
| P7 | 138 features have no usable record; the profiles leave them alone, but a person can still switch them on | Covered by the lock (FR-004) |

`cli/src/profile.js` only shows and sends the choice; it switches nothing on by itself.

## Act, watch or skip

The lock says whether a feature may ever act. A second step decides, for each allowed feature and each conversation, whether it acts **now**. It can only be stricter than
the lock.

| Answer | What happens |
|---|---|
| **act** | The changed request goes out |
| **watch** | The request goes out as the user sent it. Cheaper counts what the change would have saved, and whether it would have been wrong |
| **skip** | The request goes out as the user sent it, and nothing is worked out. This spares the computer too |

It looks at what can be known at that moment: the kind of request and its risk, how much has been seen in conversations like this one, the cost of a miss against the size of the
saving, misses in the latest conversations, and the state of the provider's cache.

- **Proven by program to lose nothing** (class `same`): act at once. Nothing has to be watched.
- **Nothing to gain**, or more to lose in the cache than to gain: skip.
- **Enough evidence, and the saving is larger than what misses cost**: act. The evidence is what was seen here (proof F) or a passed comparison (proof D).
- **Not enough evidence, and more watching could change the answer**: watch.
- **More watching could not change the answer**: skip. The saving is too small, or too few such conversations come along.

**Two kinds of miss.** An *open* miss: the model asks for what was left out and gets it. That costs tokens and time, and is weighed against the saving. A *silent* miss: the model needed it and
did not ask. The result is worse and nobody sees it. **No saving pays for that.** Its limit is 2 points under every profile, the same as in the paired comparison (FR-025).

**The profiles differ in how much must have been seen first.** Starting values, `proposed`; they can be changed (FR-044):

| | Speed | Balanced | Quality |
|---|---|---|---|
| Share of conversations that would have needed what is left out, at most (highest likely value, 95%) | 10% | 5% | 2% |
| So, if none needed it, at the earliest after this many watched conversations | 29 | 59 | 149 |
| On at least this many days | 2 | 3 | 7 |
| Share of cases in which the model asks when it needs the thing, at least (lowest likely value, 95%) | 80% | 60% | no test needed |
| The saving must be larger than the cost of misses, times | 1 | 2 | 4 |
| Conversations that keep everything afterwards, as a check | 1 in 20 | 1 in 10 | 1 in 5 |

**Why these values.** The number of conversations is not chosen; it follows from the share above it (research R8). The shares go together with the test of asking, so that silent misses stay at or under
2 points each time: 10% × 20%, 5% × 40%, 2% × 100%. Leaving 8,000 tokens of tools out of a chat of 100,000 pays for itself if fewer than 9% (five requests) to 25% (sixty requests) of such chats have a
miss, so in most chats the shares decide, and in very short ones the saving does. Speed learns fastest and pays for more open misses; Quality hardly ever has one.

**What watching can show depends on the feature:**

| What the feature does | Does watching show a miss? | So |
|---|---|---|
| Leaves tools out | Yes: the model calls one of them later in the conversation | Proof F |
| Shortens or removes old results | In part: the model later edits or quotes text that only the removed part held, or fetches the same thing again | It can say no, never yes. Proof D stays needed |
| Puts pointers in place of text, or rewrites it | No | Proof D |
| Uses another model, effort or length | No: the other answer was never made | Proof D |

## User scenarios

### Story 1 - Nothing unproven touches my work (P1)

I install Cheaper and change nothing. My requests reach the model as I sent them, except for features that have passed.

**Independent test**: send the request corpus through a gateway with default settings to a stand-in provider, and compare.

1. **Given** a default install, **when** any request passes, **then** the provider receives the model, effort, tools and text I sent, apart from proven features.
2. **Given** a feature without a valid proof, **when** I, a profile, an environment variable, a synced setting or a trial switch it on, **then** it only watches, and the screen says why.
3. **Given** a feature whose code changed after its proof, **when** the gateway starts, **then** the feature only watches until it is proven again.
4. **Given** any answer of the provider, streamed, compressed or an error, **then** my tool reads the same content as without Cheaper.
5. **Given** a fault in Cheaper's own code before the request is sent, **then** my request goes out as I sent it.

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

### Story 6 - Cheaper saves only where it pays (P2)

A saving that has to be paid back by a second try is not a saving, and I can see that.

**Independent test**: feed made-up histories of conversations to the step and read its answers and the figures.

1. **Given** an allowed feature that leaves something out and too few watched conversations, **then** it watches, and the screen says "watching first: 22 of 59 conversations".
2. **Given** enough evidence and a saving larger than the cost of misses, **then** it acts in new conversations, and the reason is kept.
3. **Given** misses rise above what my profile allows, **then** it goes back to watching, and every miss is in the figure that I see, also when that is below zero.
4. **Given** a feature whose misses cannot be seen by watching, **then** Cheaper does not wait for evidence that cannot come; it says "needs a comparison".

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
- **The body is not an object, or Cheaper's router or model list fails**: the original request goes out.
- **The provider compresses its answer, or sends a header twice**: the client can still read it, and gets both.
- **No conversation id, two agents in one session, or watch records switched off**: conversations that cannot be told apart are not counted, so nothing that can miss acts.
- **A miss after the first words have reached the user**: they cannot be taken back, so Cheaper never sends a request again behind the user's back. The way back is a normal next request.
- **The provider or the harness changes how it uses tools**: old evidence may mislead; when the latest 50 conversations show too many misses, it no longer counts (FR-041).

## Requirements

### The rule and the lock

- **FR-001** Every feature in the registry, and every id in the inventory's "Outside the registry" table, MUST have exactly one class from the table above.
  A missing class counts as `unknown`.
- **FR-002** Every feature that is to act MUST have a proof record that names: its id and class, the proofs passed, the digest of what they ran on, the
  corpus version, the value of every setting it was tested with, the limits (request types, sizes, languages, models, efforts), the other features it was tested with, the
  date and the result file.
- **FR-003** A record is valid only when its class's proofs all passed, the digest equals that of the running code, every setting has a tested value, and the request
  lies within its limits. Any doubt means not valid. The digest covers the feature, what it imports, what calls it, the order of the features, its data files, and the values
  it reads from the live price and model list for the models that the record names (not the whole list: a new row for another model must not end a proof). After a change, proofs A to C run again. A proof with a real model may be carried over only when the feature changed at least 50 cases
  of the corpus, those of its own paired tasks included, and every output is byte for byte the same as before.
- **FR-004** Without a valid record a feature MUST NOT act, however it was switched on: by its default, a profile, the screen, a request header, a file, an
  environment variable, a setting synced from the website (spec 008), or a conversation plan or trial (spec 002). It may watch. **The lock has the last word**: it works on the
  result of the switch, in one place that every feature passes, and a plan or trial asks it before it takes a feature.
- **FR-005** A feature MUST NOT act in a state that its registry row does not offer (today seven can, through the environment).
- **FR-006** The screen, `cheaper features` and the API MUST show two different states. *Not proven yet*, with the missing proof: the lock refuses, nothing is stored, and the
  wish does not start by itself later (spec 008, FR-067). *Watching first*, with how much was seen and how much is needed: the feature is allowed and waits (FR-036). A silent refusal is
  a fault.
- **FR-007** The switch that turns everything off MUST go on working, with and without a proof file.

### Proof by program

- **FR-008** Proofs A, B and C MUST run on the shared corpus: code in at least Python, JavaScript, TypeScript, Go and shell; formats where spaces matter
  (YAML, Makefile, Markdown tables and hard line breaks, diffs, numbered file reads); strings that look like code, comments or markers; every text case
  under "Edge cases"; and requests from empty to 5 MB. Generated cases are added, with a fixed seed. The corpus also holds **growing conversations** with a conversation id, because
  some features depend on what was sent before; what was sent earlier must stay the same there. Each feature has at least one case in which it must act, taken from its own tests. Each
  run says how many cases the feature really changed. **Fewer than 50 changed cases is not a pass**; for an `observer`, fewer than 50 cases in which it had something to look at.
- **FR-009** **Edit check.** For every text shown to the model that came from a file or from code the user pasted, any run of 1 to 20 shown lines
  without a visible marker MUST occur in the original, line numbers and line ends included. An edit made from it with the harness's exact match MUST
  change the same place as an edit made from the original. A run that was unique and is no longer unique fails.
- **FR-010** Features that may act on one request together MUST be proven together, in their real order. An untested combination: only the first acts.
- **FR-011** Proof B MUST rebuild from the request as sent, and from nothing else. A test hides Cheaper's own memory and the original while it rebuilds.
- **FR-012** Each check MUST be shown to fail on a planted fault: one lost character, one wrong pointer, one line changed without a marker, one missing tool, one
  changed number. If a planted fault passes, the whole run is void.

### The release check

- **FR-013** CI MUST fail, and name the feature and the missing thing, when: a registry entry has no class; a default is `on` without a valid record; a
  record's digest is out of date, or proofs A to C no longer pass for any feature that has a record; the inventory differs from the registry; a request changes under
  default settings and no valid record explains it; or model-facing text (FR-019) changes without its own record.
- **FR-014** The check MUST compare what a stand-in provider **receives** with what the client sent, for every registry entry: the method, the address with its query, every header
  meant for the provider, and the raw bytes before anything reads them as JSON. Off changes nothing, watching changes nothing, acting changes only what its record allows. It MUST also compare
  what the client gets back with what the stand-in sent (FR-032). This is the common run of spec 005 (FR-008, its task T010); it is built once, there, and this spec adds the records.

### While it runs

- **FR-015** If a feature raises an error, returns something odd, passes its time limit or goes beyond its proven limits, the original request MUST go out in full, and the
  event MUST be counted. The same holds for everything else in Cheaper that runs before the request is sent: the choice of model, the account's model list, reading the body. A
  request that Cheaper does not understand goes out as it came.
- **FR-031** No feature may add more than 200 ms to a request of any size it accepts, and its time MUST NOT grow faster than the size. Measured now: six layers on `seq_fold` and those on
  `container_fold` take four times as long for twice the text, up to 16 seconds for 30,000 characters (research R7). The latency breaker acts only after three slow requests.
- **FR-016** A `recoverable` feature MUST rebuild and compare on every request before sending. If they differ, the original goes out. The code that rebuilds is part of the package, not
  only of the tests.
- **FR-017** The gateway MUST send the client's original bytes when nothing had to change. When only the model changed, every other value MUST stay
  equal. If the request cannot be rebuilt exactly (repeated keys, numbers that change), the original goes out, with the user's own model.
- **FR-032** What comes back MUST reach the client with the same status and content, and with headers that are true for it: an answer that was unpacked is not labelled as packed. A
  streamed answer MUST be passed on piece by piece. With `x-router-bypass: 1` the client's exact request MUST go out: address, query, headers and bytes.

### What changes how the model answers

- **FR-018** Another model than the user asked for (an older version of the same family included), or a lower effort, MUST be used only when all of this holds. Otherwise the user's own choice is
  used, and what would have happened is noted.
  - A valid record exists for that task type, from that model and effort to the other.
  - The task type was recognised with the confidence that the record demands. That figure is the measured share of right guesses for the type (T041), not a count of words. "No risk word found"
    is not a task type, and a risk word forbids the swap.
  - The last message that a person wrote decides the type. Type and model then stay until the next such message, so that a tool result never changes the model.
  - The other model can do what the request uses: its size, output length, effort, tools and beta functions.

  A stronger model of the same maker, which the operator allowed (`ROUTER_ALLOW_UPGRADE`), is left alone.

  This rule comes before spec 006's FR-015 to FR-017: those decide which model may stand in for a *target* of a permitted swap. A stand-in needs its own record. If the provider refuses the
  model that the user named, the user gets the provider's answer, not one that Cheaper wrote.
- **FR-019** Text that Cheaper adds for the model to read (the policy, the reminder, the summary guide, skills, agent files, hints, and the rules it writes into the instruction files of **any**
  tool) MUST NOT ask for shorter answers, less reading, less effort, a smaller model or dropped content, unless that text has its own proof D. Until then the default text leaves
  those parts out.
  - **Named exception (owner, 2026-12-29, spec 016 FR-014):** the script-runner instruction (switch `script_runner`, on by default) may ask for a helper agent on the cheapest model to run scripts and read their output. It is the only one, it covers the pattern `smaller_model` alone, and it has no proof D: the helper never judges and a failure comes back to the session's model.
- **FR-020** Cheaper MUST NOT lower `max_tokens`, change sampling, stop an answer early or answer without the model, unless a proof D exists for it.
- **FR-021** Tools MUST NOT be withheld from a request by default; that would need a proof **and** a new decision of the owner (spec 005, FR-006). Where a person or a profile allows it, all of this
  MUST hold: the request still names each tool that was left out and says what it is for; the model can get it back whole in the same conversation; proof F has passed; and the step of FR-033 says
  `act`. Until the way back exists, `tool_diet` is `lossy` and only watches.
- **FR-022** The comparison for a model swap MUST run on what Cheaper's own choice of task type takes for that type, **wrong guesses included** in the share that T041 measured. A round that covers several types is also
  compared with two controls, worked out from the same answers: always the cheaper model, and the same share of swaps by chance. If the choice does no better than chance, or was not compared with it, only a
  task type that passes with the swap always on may use it.
- **FR-023** What a user asks for themselves is their request, not a loss: a cheaper model, a shorter answer, and the limits outside the gateway that are off until a person sets a
  number (output cap, call cap, session cap, `cheaper compaction --at`, `cheaper tools`). These are named `user_choice` in the classes file, are exempt from FR-004, and MUST say in plain words
  what gets lost when they are set. Hints that suggest `/compact` or `/clear` MUST say it too. Nothing else may use the exemption: features of the gateway, those that need a request header
  included, stay behind the lock.

### The paired comparison

- **FR-024** It MUST use the evaluation tools that exist (`scripts/baseline`), made-up tasks only, and a plan fixed before the first run: tasks, scores,
  margin, number of pairs, when to stop. Order is mixed; the two sides are equal in everything except the feature under test.
- **FR-025** It passes for a task type only when all of this holds:
  - The loss is below the margin: the upper end of a one-sided 95% range for it, by a method that also holds when few pairs differ (research R5). Margin: 2 points, `proposed`, the owner decides
    (question 2).
  - The plan named at least 150 pairs, the result was looked at once, and the feature was seen to act in every pair that counts.
  - A version known to be harmful, run on the same tasks, was refused. That shows that the tasks can tell.
  - No task marked critical (security, data loss, money, a broken edit) is lost. At least 20 are named before the run. One that the feature lost is run five more times on each side, and counts as lost
    if the feature fails at least two times more often.
- **FR-026** A result MUST be shown with its margin, number of pairs, task types, models and date. The words "zero loss" may be used without them only for class `same`.
- **FR-027** A record that rests on a real model ends when the model version changes, when an answer names another model than the record does, and at the latest after 90 days (`proposed`).
- **FR-028** All paid comparison runs together, those of spec 002 (its FR-072) included, MUST NOT cost more than **$5 in total**. This is the owner's decision of 2026-12-24, reported by
  the coordinator. A run that fits needs no second yes, but its written plan, its estimate, the confirmation flag, and a key that only the owner can make. No flag, file or setting raises the limit. Everything else in this spec works without paid runs; features that need a real model for their proof stay off until they have it.
- **FR-046** The limit MUST hold by the way the tool is built. Before a run its cost is estimated from measured sizes, and the run is refused if that does not fit into what is left. Before each call the
  most that the call can cost is put aside; if that does not fit, the run stops. A call whose use is not reported keeps its whole amount. There is **one** record of spending for every paid run, pilots and
  stopped runs included, on one computer and outside the repository, and paid runs happen only there. The provider's limits on all keys used add up to at most $5 as well.
- **FR-047** The first round follows the order in research R9: first the kind of task for which $5 can give a verdict. Every result MUST say how many pairs it has and what they cannot show. Coding
  agents, office work, long chats and effort levels are not in this round, because the money would buy too few pairs. The repository gets results, never the amount spent.

### Act, watch or skip

- **FR-033** For each feature that the lock allows, one step MUST answer `act`, `watch` or `skip`. It can only be stricter than the lock. For a change that stays in place it answers at the
  conversation's first request, and the answer holds for that conversation (spec 002, FR-014). For a change to the newest message only, it answers on each request.
- **FR-034** It MUST look at these facts, and take a missing one as the worst case: the kind of request and its risk (an unknown kind is high risk, and so is code that is being written or fixed); what
  was seen in conversations of the same kind, that is, with the same feature, settings, task type, model and tool; the expected saving and the cost of a miss, both over the whole conversation; misses
  in the latest conversations; and the state of the provider's cache.
- **FR-035** A feature of class `same` with a valid proof MUST NOT wait for watching. Only its own cost can hold it back, such as writing a cache that nobody reads.
- **FR-036** **No evidence, no action.** Any other feature acts only if two things hold: the highest likely share of misses is within the profile's limit, and the expected saving is larger than the
  factor times that share times the cost of a miss. For a feature with proof F the highest likely share is worked out exactly, at 95%, from conversations really seen in which it would have acted; with none, it is 100%. For a feature
  with proof D it is the upper end of the loss in its comparison; without one, it is 100%. Fixed in the code, whatever a setting says: this rule, the 95%, a factor of at least 1, and FR-038. A request
  of high risk needs the values of the next stricter profile (Quality keeps its own).
- **FR-037** The cost of a miss MUST include the wasted answer, sending everything again, writing the provider's cache again, and the saving lost for the rest of the conversation.
- **FR-038** Silent misses MUST stay within the margin of FR-025 under every profile. Their highest likely share is the share of conversations that would have needed the thing, times the share of
  cases in which the model does not ask for it.
- **FR-039** Watching counts as evidence of no harm only for a feature whose misses can be seen by watching. Its record names the sign, and a test plants a miss that the sign must show. For every other
  feature watching shows what it would save, never that it does no harm: it needs proof D, the lock keeps it from acting until then, and the screen says "needs a comparison". A sign that was never checked
  against real misses may take a permission away, never give one.
- **FR-040** It MUST watch only while more watching can change the answer. If the conversations still needed will not come within 30 days (`proposed`) at the present pace, the answer is `skip`; it is
  asked again when a fact changes.
- **FR-041** While a feature acts, a share of new conversations, chosen by chance, keeps everything, and the test of FR-036 runs again after each finished conversation. If it fails, the feature goes back to watching in
  new conversations. The latest 50 conversations are also looked at alone: if their misses can hardly be chance under the profile's limit (10 under Speed, 6 under Balanced, 4 under Quality; research R8), something has
  changed, the feature goes back to watching, and only what is seen from then on counts. In the conversation that had the miss it stops in any case.
- **FR-042** Misses, second tries and lost cache MUST be booked as tokens spent by the feature that caused them. Every figure for that feature, and the total, comes after these costs and may be below
  zero.
- **FR-043** Every answer MUST be kept with its reason, the numbers it rests on and the version of the rules, without any text of the user, and be shown with the feature.
- **FR-044** The conditions MUST be a list. A new one is a function, a line in the rules file and a test; no feature changes. A condition can only make the answer stricter. The values per profile are
  starting values and can be changed; a value outside its range, or a damaged file, gives the values of the package.
- **FR-045** What watching finds MUST be on disk and survive a restart: for each conversation and feature, how much would have been saved, whether it would have been wrong, and the answer given.
  It goes into the table that already holds one row per request (`call_attr`), not into a second store, and holds no text and no tool name. It stays on the user's computer, is limited in size, and
  `cheaper forget` deletes it.

### Profiles

- **FR-029** A profile MUST NOT hold a feature without a valid record. "Measured on real traffic" says that a saving is real, never that the result is as
  good; both are needed.
- **FR-030** A caption MUST be true for the whole product. While model choice and policy text can act under Quality, its caption says so or they are off.

## Success criteria

- **SC-001** With default settings, 100% of the corpus reaches the stand-in provider unchanged, apart from features with a valid record.
- **SC-002** 0 of 351 registry entries and 0 of the outside ids, `user_choice` apart, can act without a valid record, tried through each of the ways in FR-004.
- **SC-003** All planted faults (FR-012, FR-013) are caught.
- **SC-004** 0 failed exact-match edits over the corpus for every feature that is allowed to act.
- **SC-005** With no evidence records, 0 requests are answered by another model, or a lower effort, than the one asked for.
- **SC-006** The lock and the checks add at most 5 ms at the 95th percentile for a 1 MB request (`proposed`), inside spec 002's limit.
- **SC-007** Over 10,000 made-up histories, 0 answers `act` break FR-036 or FR-038, whatever the rules file says, and 100% of the answers have a reason.
- **SC-008** In 1,000 simulated paid rounds with lost answers, timeouts, restarts and two runs at once, spent plus put aside is never above $5.
- **SC-009** 100% of the stand-in provider's answers (streamed, compressed, errors) reach an ordinary client with the same content.
- **SC-010** The step adds at most 1 ms at the 95th percentile and never reads the disk while a request waits (`proposed`).

## Acceptance criteria and the tests that prove them

Each test is written first and seen to fail on the code before the change. Task numbers are in [tasks.md](tasks.md).

| # | Criterion | Test | Why it fails today |
|---|---|---|---|
| A1 | Default settings change nothing | `test_loss_default_wire.py` | The model is replaced; the address query is lost |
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
| A12 | The comparison refuses a harmful feature, too few pairs, and a feature that did not act | `test_loss_paired.py` | It does not exist |
| A13 | No feature is slow on a large block | `test_fold_time_bound.py` | 26 layers grow with the square of the size |
| A14 | No evidence, no action; each answer has a reason; a rules file cannot loosen the fixed part | `test_act_gate.py` | The step does not exist |
| A15 | What was watched survives a restart, and two agents of one session stay apart | `test_watch_history.py` | Sizes are in memory; the stored key does not name the agent |
| A16 | Rising misses end the acting; misses are in the figures | `test_act_gate_wired.py` | Neither exists |
| A17 | An ordinary client reads every answer; a streamed one arrives in pieces | `test_loss_answer.py` | The compressed answer cannot be read; the bypass holds the stream back |
| A18 | A fault in Cheaper's own code lets the request through | `test_loss_own_fault.py` | Error 500, nothing sent |
| A19 | Paid runs together never pass $5 | `test_spend_cap.py` | The present limit is per run and is checked after a call |

## Definition of done

1. A1 to A19 pass on one commit of `origin/dev`, each with the run in which it failed first. **Release 0.5.0** needs A1, A2, A3, A5, A7 to A10, A17 and A18: until the others pass, no feature that
   can miss gets a record, so none can act.
2. Every row of "What is on today and not proven" is proven, off, or named as an owner decision with its date.
3. The generated inventory equals the registry in CI.
4. Documents: `docs/quality/zero-loss.md` (the rule, the classes, how to prove a feature) and the changelog, in plain words, saying which savings stop until
   they are proven.
5. Read back from a freshly installed package, not from the source folder: the default corpus run of A1.
6. The report lists what was not verified, at least: any behaviour of a real model, and each feature that the corpus never made act.

**Not proven by this spec, even when done**: that a real model answers equally well with any feature that needs one for its proof, apart from what the $5 round shows for one kind of task.

## Owner questions

Each has a recommended default. The build goes ahead on it, and each can be undone in one commit. **Questions 3 and 5 are answered.**

1. **Model swaps.** Cheaper's main saving today is answering with a cheaper model than the user asked for. That conflicts with zero loss. *Recommended*: keep the
   user's model by default, note the possible saving, and allow a swap per task type only after its comparison has passed. The $5 can show this for one kind of short task; documents, office work and
   well-scoped fixes (Sonnet for Opus) would need about four to ten times as much (research R9). **Cost, plainly**: until then the gateway saves close to nothing, and the product may not claim routing savings.
2. **Is "not worse by more than 2 points" zero loss for you?** No test can show exactly zero. *Recommended*: yes, if no critical task is lost and the figure is
   always shown. If no, only class `same` can ever act, and model swaps never.
3. **`tool_diet`.** *Answered 2026-12-24*: quality first; it watches by default, and install asks first. Done in `4d9df89b`, `8d9b94f1` and `472ecf2a`; it replaces "Turn it on" of 2026-12-23. Later
   trimming needs evidence that such requests do not use the tools, and a way back for the model (FR-021, FR-033 to FR-045).
4. **The policy text.** *Recommended*: take out the parts that ask for less (rows 2, 3, 4 and 9), and offer them as a choice with a plain warning.
5. **Paid comparisons.** *Answered 2026-12-24*: yes, at most $5 for all runs together, spec 002's included. What that buys, and what it cannot show, is in research R9. **One thing only you can do**: make the
   key or keys at the provider, with limits that add up to $5. Nobody else makes or types a key.
6. **May a user force an unproven feature on?** *Recommended*: no in the released product; developers can in tests only.
7. **May the savings line and the "verify first" rules stay on before a comparison?** They add text and take nothing away, once the part "Spend fewer tokens" (row 9) is out of the same files.
   *Recommended*: yes, shown as "effect not measured".

## Assumptions

- Marks for the provider's cache do not change what the model reads. This is the provider's documentation as recorded in `cache_prefix.py`; not tested here.
- A text block and a plain string with the same text read the same to the model. `hoist` relies on it for the system text (observed: it turns the string into a block), `delta` for a message too (read). The
  provider documents both forms; `unverified` by test. T020 names a check with the provider's own token count.
- The values per profile and the counts of conversations follow from a formula and list prices, not from real use. They are `proposed` until real use shows how often misses happen.
- The class of each feature was set from its family and description. The first task checks it feature by feature.
- Figures from outside sources were read through a summarising tool on 2026-12-24 and are not our measurements.

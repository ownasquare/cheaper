# Research: zero quality loss

Read and run on 2026-12-24 at commit `ee5c65a5`; R8 to R11 and the additions marked *review* at `472ecf2a`. **Observed** = seen in a command's output. **Read** = seen in the code. **Reported** = from an
outside page. Anything else is marked `unverified`.

## R1. What acts today

- **Observed**: loading the registry gives 351 features, 332 connected; one default is not `off`: `tool_diet`, `on` at `ee5c65a5` and `shadow` since `4d9df89b` (*review*). All three profiles have no member.
- **Observed** before `4d9df89b`: with no settings at all, `apply_more` turned a request with 24 tools into one with 4. Three other bodies came out equal.
- **Observed**: `~/.cheaper/features.json` on the maintainer's computer holds `hoist: on` and `delta: shadow`.
- **Read**: a plain install sets up `skill, agents, hook, gateway, cli, stop-trippin, tool-diet` (`install.js`, `DEFAULT_KEYS`). The `hook` component runs `cat` on the policy file at
  `SessionStart` and at `UserPromptSubmit`, so the full text goes out at every prompt. The plugin sends it once, then a reminder.
- **Read** (*review*): the `stop-trippin` component writes `ruleBody` and, for every tool except Claude Code, `thriftBody` (`stop_trippin.js`, 150 to 171): fewest words, line ranges, lower effort, smaller helpers, compact.
- **Reported** (Claude Code documentation, hooks page): the plain output of a `PreCompact` hook "becomes instructions for the compaction summary".

## R2. What the probe showed

326 features, each switched `on` alone over 11 made-up bodies.

- 50 changed a request. Of these, 26 changed the syntax tree of the user's Python, or replaced a repeated part by a stub. Comment stripping and blank-line removal
  left the tree equal **while deleting text**: an equal tree does not show that the model reads the same.
- No feature of the kinds "advise" and "plan" changed a request.
- `type_strip` changed a numbered file read in place, without a marker. An edit copied from such a line cannot match the file.
- JSON rebuilding: `{"a":1,"a":2}` becomes `{"a": 2}`; `1e400` becomes `Infinity`; `1.10` becomes `1.1`; a 23-digit integer and non-English text keep their value.

**A second probe** (*review*): 328 features, each alone, `on` and then `shadow`, over 100 made-up bodies in 27 growing conversations, so that features which look back at earlier requests had a chance.

- 122 observers changed nothing. `shadow` changed nothing for any feature, and none changed the caller's own object.
- 31 features that change content acted. Together with the first probe 52 of 206 were seen to act. **154 never were**: 108 `rewritten`, 40 `recoverable`, 4 `lossy`, 2 `behaviour`. Their class rests on their code and description alone (T005).
- Two that the first probe had seen idle did act: `substring_hoist` in a long chat, `incremental_inject` on a large file read.

Both probes were scratch scripts; T003 and T005 make permanent ones.

## R3. Is a cheaper model as good?

**The project's own measurement (read, `router.py`)**: over 817 of the author's turns, the word-list choice scored 0.517 (0.5 is chance) at telling hard from easy
requests, and 0.499 in a second replay. "Hard" was guessed from the output length. The code calls the cheapest tier "a default, not a finding".

**Observed** with default settings and `claude-opus-5-5` requested: these go to `claude-haiku-5-5`, effort label `low`: "Fix the failing test in the payment refund calculation";
"Refactor the parser module so nested brackets work"; "Why does the build fail on arm64 only when LTO is on?". A question about a lock-free queue stays on Opus.
**Observed** too: a request for `claude-opus-5-6` is given `claude-opus-5-5`, because the built-in list names that model for the tier. Whether the live list of an account
changes this is `unverified`.

**Reported**:

| Source | What it says | Limit |
|---|---|---|
| [Anthropic, Haiku 5.5](https://www.anthropic.com/news/claude-haiku-5-5) | Haiku against Sonnet 5.5: Terminal-Bench 4.0 39.2% / 70.6%; FrontierCode 46.4% / 52.1%; OSWorld 72.4% / 83.9%; GDPval 1620 / 1840; a hard exam without tools 45.9% / 56.9%. Sonnet and Opus "remain better choices for complex agentic coding tasks" | The maker's own figures. Effort mostly not stated |
| [Anthropic, Sonnet 5.5](https://www.anthropic.com/news/claude-sonnet-5-5) | Sonnet against Opus 5.5: Terminal-Bench 70.6% / 66.4%; CursorBench 55.5% / 57.8%; GDPval 1844 / 1846; Briefcase 1811 / 1822; OSWorld 80.1% / 81.8%; hard exam with tools 64.5% / 67.7%. Opus "remains clearly stronger at complex, open-ended work requiring sustained judgment" | As above; one row could not be read clearly |
| [Anthropic, choosing a model](https://platform.claude.com/docs/en/about-claude/models/choosing-a-model) | Sonnet for bug fixes, targeted code, data analysis; Opus for complex agent work; Haiku for speed, price and subagents. "Tuning effort often works better than switching models". Make your own tests | Advice, no figures. It names newer models than the ones Cheaper routes to |
| [OmniaKey](https://omniakey.com/blog/claude-haiku-5-5-vs-sonnet-5-5) | Haiku and Sonnet 5.5 both passed 6 of 6 short tasks | Sells both; one run per task |
| [Study of four routers](https://arxiv.org/abs/2608.14641) | On 290 tasks, always taking the middle model matched one router on three of four tests; the only router that varied with the prompt was best on none | Summary read only |

**Conclusion**: evidence differs per task type. It supports testing Sonnet for Opus on documents and office work, and on well-scoped fixes. It speaks against Haiku for agent
work. It supports no swap without our own comparison. These pages were read through a summarising tool; T050 checks each figure at its source before use.

## R4. What exists and is reused

| Need | Exists | Missing |
|---|---|---|
| Classes and evidence per feature | `layer_class.py`, made by `scripts/gen_layer_class.py`, 229 rows | A loss class; 122 features without a row |
| One switch point | `layer_kit.layer_mode` and its live environment `_default_env` | Six settings are read elsewhere: trim, the stop watcher, `constrain`, Grok effort, Meta, triage. 18 modules read a switch or setting themselves (*review*; list in plan 2) |
| A provider that shows what arrived | `scripts/scorecard/strict_provider.py` | - |
| Paired runs with a spending limit | `scripts/baseline/` (a dry run unless told otherwise) | A pass rule per task type; tasks that need what a feature removes |
| Task types | `task_class.py`: summarize, explain, review, code_fix, code_gen, default | Its accuracy was never measured; no type for office work |
| Run of all features through the gateway | Planned: spec 005, T010 and T011 | This spec's records |

## R5. How many pairs

For yes/no scores, with share *d* of tasks that come out differently, margin *m*, a one-sided 95% test and an 80% chance to see a true "no difference":
pairs = (1.645 + 0.842)² × d / m². With d = 0.10: 1,546 for 2 points, 6,185 for 1 point. The value of *d* is a guess until a pilot measures it.

**The method matters** (*review*). Let *b* be the pairs won without the feature and lost with it, *c* the reverse, *n* all pairs. The simple formula takes (b - c)/n plus 1.645 times the square root of (b + c - (b - c)²/n), divided by n.
When no pair differs it gives a range of zero width, so any handful of equal pairs passes. A **score interval for pairs** (Tango 1998) does not. It is the largest loss δ for which the test value (b - c - nδ) / √(n(2q + δ(1 - δ))) is still above
-1.645, where q is the larger root of 2n·q² + (-b - c + (2n - b + c)δ)·q - cδ(1 - δ) = 0.

Known answers, the upper end of the loss at a one-sided 95%:

| b | c | n | Score interval | Simple formula |
|---|---|---|---|---|
| 0 | 0 | 20 | 11.92% | 0.00% |
| 0 | 0 | 100 | 2.63% | 0.00% |
| 0 | 0 | 133 | 1.99% | 0.00% |
| 0 | 0 | 150 | 1.77% | 0.00% |
| 1 | 0 | 100 | 4.36% | 2.64% |
| 5 | 5 | 100 | 5.71% | 5.20% |
| 10 | 10 | 500 | 1.56% | 1.47% |
| 20 | 10 | 500 | 3.93% | 3.80% |
| 77 | 77 | 1,546 | 1.33% | 1.32% |

**Observed** in 4,000 simulated studies each, with a true loss of exactly the 2-point margin, where at most about 5 in 100 may pass:

| Pairs | Share that differ | Passes with the score interval | Passes with the simple formula |
|---|---|---|---|
| 60 | 2% | 0 in 100 | 29 in 100 |
| 100 | 3% | 4 in 100 | 11 in 100 |
| 200 | 4% | 4 in 100 | 7 in 100 |
| 300 | 5% | 5 in 100 | 7 in 100 |

With no true loss, d = 0.10 and 1,546 pairs, the score interval passes 77 times in 100. A single look only: every further look raises the chance of a wrong pass.

## R6. Decisions

- **Lock at the live switch point, not inside each feature.** 123 test files switch features on directly. A lock in each feature would break them; a lock on the live path covers people and
  leaves those tests as they are. Its own tests run without that exemption.
- **A cheaper-model rule after `decide()`, not inside.** `decide()` is compared with a JavaScript copy in CI and has one owner.
- **Digest of code for A to C, digest of output for D.** Shared files change every day. Without this, each such change would throw away paid evidence.
- **Rejected**: accepting "lossless" from `layer_class.py` (it means something else); accepting an equal syntax tree; a model as the only judge; a weaker bar for the result under Speed (the owner asked for zero loss everywhere).
- **Amended on 2026-12-24** (the owner): the bar for the result is the same under every profile, but how much must have been *seen* before a feature acts differs: Speed least, Quality most (R8).
- **The lock and the step are two things.** The lock answers "is it proven not to harm" from a record that is shipped. The step answers "is it worth it now" from what this computer has seen. Putting both into one would let a good saving
  argue against a missing proof.
- **A hidden second sending was rejected** as a way back: it cannot be taken back once the first words have reached the user, and spec 002 (FR-006) forbids it.
- **No third counter.** What was watched goes into the table that exists (R11).

## R7. Slow folds (carried over from the alignment board)

The board's row for `append_collapse` says that a large block of append runs took seconds, that this was fixed there only, and that the other `seq_fold` layers are still open. **Observed** (one run each on the owner's
Mac, blocks made of many short runs):

| Layer | 7,300 characters | 14,800 | 29,800 |
|---|---|---|---|
| `append_collapse`, `insert_collapse`, `discard_collapse`, `clear_collapse` | left whole at once | left whole | left whole |
| `set_add_collapse` | 1.0 s | 4.0 s | 16.1 s |
| `set_clear_collapse` | 0.8 s | 3.1 s | 12.6 s |
| `dict_clear_collapse` | 0.7 s | 2.9 s | 11.1 s |
| `reverse_collapse` | 0.6 s | 2.4 s | 9.7 s |
| `dict_update_collapse` | 0.5 s | 2.0 s | 8.4 s |
| `pop_collapse` | 0.5 s | 1.8 s | 7.2 s |

So four of the ten are bounded today, not one, and six are open. The engine accepts blocks up to 60,000 characters. **Cause** (read): each fold parses the whole block again to check itself (`seq_fold._verify`).

`container_fold.py` uses the same check, for 20 more layers. Nine of them were timed at about 4,000 and 8,000 characters: 0.14 to 0.27 s, then 0.55 to 1.0 s, again about four times. The other eleven were not timed.
All of these layers are off by default; in shadow they cost the same time.

## R8. When is a saving worth a miss?

A change that is right most of the time still loses if a miss costs much more than it saves. With list prices of 2026-12-15 (`model_prices.json`), per million tokens for Opus 5.5: input 4, from the cache 0.20, written to the cache 5, output 20.

**Example**: 8,000 tokens of tools left out of a chat of 100,000 tokens that is read from the cache. If the model needed one of them, the first answer (500 tokens) is wasted, and the whole prompt goes again and is written to the cache again.

| What is compared | Saved | One miss costs | Pays if fewer than this share miss |
|---|---|---|---|
| One later request, cache warm | $0.0016 | $0.53 | 0.3% of requests |
| The whole chat, 5 requests | $0.046 | $0.53 | 8.8% of chats |
| The whole chat, 20 requests | $0.070 | $0.53 | 13.3% of chats |
| The whole chat, 60 requests | $0.134 | $0.53 | 25.4% of chats |

So the **whole conversation** has to be looked at, not single requests: the tools are left out from the first request on, and one miss anywhere costs one rewrite. Conversations are also the right unit for another reason: requests in one chat are not
independent of each other (the project's own policy says the same).

**How many conversations have to be seen.** With `m` misses among `n` conversations, the highest likely share is the one at which so few misses would come up only 1 time in 20.

| Limit | No miss | One miss | Two misses |
|---|---|---|---|
| 10% | 29 | 46 | 61 |
| 5% | 59 | 93 | 124 |
| 2% | 149 | 236 | 313 |

For the chat of 5 requests the saving asks for a little more: 33 conversations with factor 1, 67 with factor 2. With factor 4 it asks for 135, so there the 2% of Quality decides (149).

**When misses rise.** The table above is slow after a long clean time: 500 good conversations hide ten bad ones. So the latest 50 are also looked at alone. They count as a change when so many misses would come up less than 1 time in 20 at the
profile's limit: **10 of 50** at 10%, **6** at 5%, **4** at 2%. A fixed "two of 50", tried first, would have gone off 72 times in 100 under Speed
at half its limit. **Simulated**, 400 histories of 300 conversations at half the limit: this look goes off in 0, 4 and 2 of 100 histories (Speed, Balanced, Quality). The test of FR-036 itself sends the feature back to watching 1.4, 1.1 and 0.2 times
on average, mostly while few conversations have been seen. It acted at some time in 97, 81 and 39 of 100 histories: under Quality a feature with one miss in 100 conversations often never gets to act, as intended.

**Silent misses.** A model that was never shown a tool cannot ask for it, and nobody sees that. This can only happen in a conversation that would have used the tool. Watching with everything sent shows how often that is. So: silent misses are at most the
highest likely share of such conversations, times the highest likely share in which the model does not ask. The three pairs of values give 10% × 20% = 5% × 40% = 2% × 100% = 2 points. Both figures are 95% limits, so together they hold with at least
90% certainty.

**What asking back needs**: 45 of 50 made-up cases give a lowest likely share of 80%; 43 of 60 give 61%.

**Not verified**: how often real conversations use such tools, how long they are, and whether a model asks. The prices are list prices.

## R9. What $5 buys

All paid runs of specs 002 and 007 together. Estimates at list price, with guessed sizes (a pilot measures them). *d* is the share of pairs in which the two answers differ.

| Task and swap | Size in / out | Cost of a pair | Pairs for $3.20 | Smallest loss they show, at d = 3% / 5% / 10% | Pairs for the whole $5 |
|---|---|---|---|---|---|
| **Sorting into categories, Haiku for Opus** | 600 / 10 | $0.0027 | 1,200 | **1.2 / 1.6** / 2.3 points | 1,876 |
| The same with thinking | 600 / 300 | $0.0086 | 371 | 2.2 / 2.9 / 4.1 | 580 |
| Sorting, Sonnet for Opus | 600 / 10 | $0.0039 | 820 | 1.5 / 1.9 / 2.7 | 1,282 |
| Taking fields out of a text, Haiku for Opus | 1,200 / 80 | $0.0066 | 487 | 2.0 / 2.5 / 3.6 | 762 |
| Office writing, Sonnet for Opus | 2,000 / 500 | $0.027 | 118 | 4.0 / 5.1 / 7.2 | 185 |
| A small function with tests, Sonnet for Opus | 1,500 / 800 | $0.033 | 96 | 4.4 / 5.7 / 8.0 | 151 |
| A coding agent, 15 turns, Sonnet for Opus | 20,000 growing / 400 a turn | $0.68 | 4 | nothing useful | 7 |

**The order for the first round**, each step only if its estimate still fits, with $0.50 never planned:

1. With the stand-in provider, free: the whole run from start to verdict, the harmful version included.
2. Pilot, up to $0.30: about 20 pairs for each of three kinds, to measure sizes and *d*. Pilot pairs do not count for the verdict.
3. **One verdict: sorting into given categories, Haiku 5.5 for Opus 5.5, without thinking.** The tasks are what Cheaper *takes* for sorting, so its wrong guesses are among them, in the share that T041 measured (at most 5%; estimated at 1,000 tokens in and
   200 out). 773 pairs if *d* is 5% (about $2.28), 928 if it is 6% (about $2.73): both fit beside step 4. 1,237 pairs at 8% (about $3.64) fit only if spec 002's runs wait. Above that the round stops and reports *d*.
4. Spec 002's own small runs, by its estimate about $0.60.
5. Once a way back for tools exists (T019): 50 cases in which the model must ask for a left-out tool, about $0.80 on Opus or $0.40 on Sonnet.

**What this cannot show**, whatever comes out:

- Anything about coding agents, long chats, office work, summaries, other languages, other efforts, or requests with thinking. Most requests of Claude Code are of these kinds, so **the saving that this verdict allows is small**. Its use is that the whole
  way from proof to swap has then been walked once, with a measured *d*.
- That there is no loss at all. It shows "not worse by more than 2 points", at 95%.
- That Cheaper's choice of task type beats chance. That needs tasks of the other kinds too. The verdict permits a swap only for what Cheaper takes for sorting, with the swap always on, and only if T041 found at least 95% of those guesses right.
- Anything about a feature that rewrites or shortens text.

**What a real answer would cost**: office writing or small functions, Sonnet for Opus, 2 points: 773 to 1,546 pairs, about **four to ten times** the $5. A coding agent: hundreds of times. The provider's half-price batch route might double the pairs; whether its
price applies here is `unverified`, and our price list does not hold it.

## R10. The way there and back (*review*)

The gateway, started from the source with an empty home folder, against a stand-in provider on the same computer. **Observed**:

| Tried | Result |
|---|---|
| A plain answer that the provider packed with gzip, on four paths | Arrives unpacked, labelled `gzip`. `httpx`: `DecodingError`. Node's `fetch`: `Z_DATA_ERROR` |
| `/v1/messages?beta=true` | Arrives as `/v1/messages`, also with `x-router-bypass: 1`. Other paths keep the query |
| Two `anthropic-beta` headers | Only the second arrives, on the three paths tried |
| A streamed answer of 1.6 seconds, first piece | After 0.0 s on the normal path; after 1.6 s with the bypass and on other paths |
| `decide()` raises; the model list raises; the body is a list | Error 500 each time, nothing sent |
| The provider is down | 502 with a clear text on the normal path; a bare 500 on other paths |
| *Simulated*: a stand-in for the lock, placed on the environment | `comment_strip` watches instead of acting, so a laboratory side would do the same. With a stand-in for spec 002's plan step it acts again |

**Observed** in `decide()`: Opus 5.6 and Fable 5.2 become Opus 5.5 even with `ROUTER_MIN_TIER=opus`; a chat of about 500,000 tokens at effort `xhigh` goes to Haiku on "go on"; the task type of one question is `summarize` before and `default` after a tool result.

**Not verified**: whether the real provider packs plain answers, and whether it needs the lost query.

## R11. Where a watched feature leaves its trace today (*review*, read at `472ecf2a`)

- `call_attr` in the gateway's database: one row per request, with a salted key for the conversation (`x-session-id`, else Claude Code's own session header), model, tool, and one entry per feature that is not off: mode, outcome, reason, and a slot for
  an estimate that `tool_diet` leaves empty while it watches.
- `tool_diet` counts sizes and its sign of a miss (`widened`) in memory. A restart ends them.
- The key in that row has no agent id, so a session and its subagents look like one conversation. The key that features use (`session_key`) has it, but gives nothing for Claude Code unless `CHEAPER_CLAUDE_SESSION_KEY` is on (default off). So `hoist` and
  `delta`, which need that key, do nothing for Claude Code today, even when switched on (read, not run).
- `feature_verdict.py` reads these rows and says whether a feature is useful to this user. It needs 20 conversations and 300 requests. It does not ask about harm.

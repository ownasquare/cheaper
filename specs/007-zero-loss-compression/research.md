# Research: zero quality loss

Read and run on 2026-12-24 at commit `ee5c65a5`. **Observed** = seen in a command's output. **Read** = seen in the code. **Reported** = from an
outside page. Anything else is marked `unverified`.

## R1. What acts today

- **Observed**: loading the registry gives 351 features, 332 connected; one default is not `off`: `tool_diet` = `on`. All three profiles have no member.
- **Observed**: with no settings at all, `apply_more` turned a request with 24 tools into one with 4. Three other bodies came out equal.
- **Observed**: `~/.cheaper/features.json` on the maintainer's computer holds `hoist: on` and `delta: shadow`.
- **Read**: a plain install sets up `skill, agents, hook, gateway, cli, stop-trippin, tool-diet` (`install.js`, `DEFAULT_KEYS`). The `hook` component runs `cat` on the policy file at
  `SessionStart` and at `UserPromptSubmit`, so the full text goes out at every prompt. The plugin sends it once, then a reminder.
- **Reported** (Claude Code documentation, hooks page): the plain output of a `PreCompact` hook "becomes instructions for the compaction summary".

## R2. What the probe showed

326 features, each switched `on` alone over 11 made-up bodies.

- 50 changed a request. Of these, 26 changed the syntax tree of the user's Python, or replaced a repeated part by a stub. Comment stripping and blank-line removal
  left the tree equal **while deleting text**: an equal tree does not show that the model reads the same.
- No feature of the kinds "advise" and "plan" changed a request.
- `type_strip` changed a numbered file read in place, without a marker. An edit copied from such a line cannot match the file.
- JSON rebuilding: `{"a":1,"a":2}` becomes `{"a": 2}`; `1e400` becomes `Infinity`; `1.10` becomes `1.1`; a 23-digit integer and non-English text keep their value.

The probe was a scratch script; T003 makes it a permanent tool.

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
| One switch point | `layer_kit.layer_mode` and its live environment `_default_env` | Six settings are read elsewhere: trim, the stop watcher, `constrain`, Grok effort, Meta, triage |
| A provider that shows what arrived | `scripts/scorecard/strict_provider.py` | - |
| Paired runs with a spending limit | `scripts/baseline/` (a dry run unless told otherwise) | A pass rule per task type; tasks that need what a feature removes |
| Task types | `task_class.py`: summarize, explain, review, code_fix, code_gen, default | Its accuracy was never measured; no type for office work |
| Run of all features through the gateway | Planned: spec 005, T010 and T011 | This spec's records |

## R5. How many pairs

For yes/no scores, with share *d* of tasks that come out differently, margin *m*, a one-sided 95% test and an 80% chance to see a true "no difference":
pairs = (1.645 + 0.842)² × d / m². With d = 0.10: 1,546 for 2 points, 6,185 for 1 point. The value of *d* is a guess until a pilot measures it.

## R6. Decisions

- **Lock at the live switch point, not inside each feature.** 123 test files switch features on directly. A lock in each feature would break them; a lock on the live path covers people and
  leaves those tests as they are. Its own tests run without that exemption.
- **A cheaper-model rule after `decide()`, not inside.** `decide()` is compared with a JavaScript copy in CI and has one owner.
- **Digest of code for A to C, digest of output for D.** Shared files change every day. Without this, each such change would throw away paid evidence.
- **Rejected**: accepting "lossless" from `layer_class.py` (it means something else); accepting an equal syntax tree; a model as the only judge; a stronger rule for
  Quality and a weaker one for Speed (the owner asked for zero loss everywhere).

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

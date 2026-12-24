# Token-thrift: the harness-side token savings (plugin 0.4.0)

Date: 2026-12-15. Branch `wt/harness-thrift`, merged to `dev` by verify-and-reap (merge SHA recorded in the handoff).

## What changed

The harness-side items of `docs/strategy/2026-12-15-token-savings-catalog.md` are delivered in three ways:

1. **Claude Code hooks**: `cli/assets/plugin/hooks/thrift.js`, one self-contained script that dispatches on the event
   Claude Code sends. It is wired in `hooks/hooks.json`.
2. **Guidance**:
   - the `token-thrift` skill, which is loaded on demand;
   - a short always-on section in `hooks/context/router-policy.md`.
3. **Instruction blocks for hookless harnesses**: `stop_trippin.js` `thriftBody()`. It is appended to the managed block
   that `cheaper install` already writes for Codex, Cursor (.mdc), Copilot, Gemini, Grok, OpenCode and PI.dev. The Claude
   rules file (`~/.claude/rules/never-assume-verify-first.md`) does not get it. That file loads on every request, and the
   plugin already delivers the guidance to Claude.

The plugin is bumped from 0.3.1 to 0.4.0, and the content manifest is updated (0.3.1 moved to `published`).

## Biggest single saving: the policy is no longer injected on every prompt

Before 0.4.0, `hooks.json` ran `cat router-policy.md` on SessionStart and on every UserPromptSubmit. Injected hook text
is saved in the transcript (Claude Code hooks docs), so a session with N prompts carried N+1 copies of the policy, at
about 1.1k tokens each by the chars/3.5 estimate. Now the full policy is injected:

- at SessionStart, which Claude Code also fires with `source: compact` after compaction;
- on the first prompt of a session whose start was never seen.

Every 25 prompts (`CHEAPER_POLICY_REFRESH`) a 210-byte reminder points back to it. Setting the variable to 1 restores
the old every-prompt full policy.

This meets backlog B2 (`docs/strategy/2026-12-15-token-savings-backlog.md` on `wt/savings-audit`).

| Measure | Before | After |
|---|---|---|
| Policy | 3,322 bytes, at SessionStart and on every prompt | 3,854 bytes, once at SessionStart |
| Policy bytes per prompt | 3,322 | 0 on 24 of every 25 prompts; 210 on the 25th |
| Policy bytes over 50 prompts | 169,422 | 4,274 |

`thrift_hooks.test.js` asserts the per-prompt bytes: none, or the reminder, always under 300.
`thrift_budget.test.js` asserts the new scheme costs less than the old one at 3, 10 and 50 prompts.

B16 (#33, #61, #63, #65, #68, #69, #81) is covered in the on-demand `token-thrift` skill. A compact copy is also in
the policy, which is now sent once per session, so the per-prompt bytes do not grow. The audit counts #4, #75 and #82
as already done; they were not rebuilt.

The standalone (non-plugin) hook that `cheaper install hook` writes to `settings.json` still injects the policy on
every prompt. That is `install.js`, which I did not change; `freshness.js` checks that wiring. It is a follow-up.

## Catalog items: where each one is delivered

Status values:
- **built**: code or guidance now ships.
- **guidance**: an instruction to the model, whose effect on behaviour is not measured.
- **partial**: only part of the item is covered.
- **not built**: not covered at all.

| # | Item | Delivered by | Status |
|---|---|---|---|
| 4 | Subagent model sized per task | policy (existing), skill, instruction block | guidance |
| 9 | Lower effort for mechanical work | policy, skill, block | guidance |
| 32, 33 | Trim history; compact at a threshold | `/compact` nudge in `thrift.js` UserPromptSubmit (≥100k tokens, then every 50k), plus PreCompact guide | built |
| 36 | Line ranges, not whole files | policy, skill, block | guidance |
| 37 | Diffs, not full files | policy, skill (`path:line` pointers) | guidance |
| 41 | Cap tool output, with a "more available" marker | PostToolUse on `Bash\|mcp__.*`; 12k chars with head and tail kept | built |
| 42 | Load tool schemas only when needed | the daily audit flags enabled-but-unused MCP servers and plugins | partial (Claude Code owns deferred loading) |
| 43 | Load skills and rules on demand | policy debounce; detail moved to an on-demand skill; audit suggests `paths:` rules | built |
| 44 | Trim the system prompt | memory-size audit (>8k tokens always loaded) | built |
| 45 | Retrieve chunks, not whole documents | skill ("grep first, then read the lines") | partial |
| 46 | Memory files, load only the relevant ones | audit names the largest always-loaded files | partial |
| 50 | Short subagent briefs | policy, skill, block | guidance |
| 51 | Repository maps, not directory dumps | skill | guidance |
| 52 | Describe binaries by size and type | skill | guidance |
| 53 | Skip lockfiles, vendored code and build output | skill | guidance |
| 56 | Transcript on disk, summary plus pointer | PreCompact guide ("write a pointer instead of content") | built |
| 61–65, 68, 69 | Diffs, structured output, no preamble, conclusions not dumps, no echoed code, one answer, minimal code | policy, skill, block | guidance |
| 66 | Stream and cancel early | not built: cancelling is the user's Esc key; a hook cannot do it | not built |
| 71 | Batch small questions | skill ("group related edits") | partial |
| 72 | Parallel independent tool calls | policy, skill, block | guidance |
| 73 | Deterministic work in code | skill, block | guidance |
| 74 | Rules or regex before a model | gateway item, out of scope here | not built |
| 75 | No agent just to classify | policy (existing boundary-tax rule) | guidance |
| 76 | Stop retry loops | skill, block; the tool-call cap is the backstop | built |
| 77 | Debounce every-turn hooks | policy injection debounced (above). The tagline hook still runs every prompt, because its line changes every turn | built |
| 78 | Scheduled jobs less often | habit, no harness hook | not built |
| 79 | Turn and spend caps | PreToolUse cap of 500 tool calls per prompt; opt-in `CHEAPER_SESSION_TOKEN_CAP` blocks the prompt | built (token cap, not dollars) |
| 80–84 | Read first, plan strong and execute cheap, delegate when it pays, no polling, combine edits | policy, skill, block | guidance |
| 102 | One short example | skill | guidance |
| 103 | Shared prompt library | not built | not built |
| 104 | Fresh session for a new task | stale-session nudge (idle > 60 min with ≥40k context) | built |
| 105 | Precise prompts | the user's habit; no hook | not built |
| 106 | Point to exact files and lines | skill | guidance |
| 107 | Short CLAUDE.md and rules | memory-size audit | built |
| 108 | Turn off unused MCP servers and plugins | unused audit (≥5 sessions over ≥3 days of history, otherwise silent) | built |
| 109 | Tests by blast radius | skill | guidance |
| 110 | Plan mode for large changes | skill | guidance |
| 111 | Clean up stale memories and duplicates | memory-size audit (size only, not duplicates) | partial |
| 112 | Terse CLI tools | skill, block | guidance |
| 113 | Check with a test, don't re-read | skill | guidance |

## Does each piece cost less than it saves?

- **Nudges** (compact, stale, audit) go out as `systemMessage`, which is shown to the user and never enters the model's
  context. They cost the model 0 tokens.
- **The PostToolUse cap** fires only when an output exceeds 12k chars, and it replaces that output with about 12.1k.
  The saving is the difference, every time it fires. Claude Code's own Bash limit is about 30k chars, so the saving on
  Bash is up to about 18k chars (~5k tokens) per oversized call.
- **The PreCompact guide** (~130 tokens) is read by the compaction call only, and aims at a shorter summary. The
  summary is re-sent on every later turn. Not measured.
- **The policy grew by about 150 tokens**, but it is now injected about 3 times instead of N+1 times. The test proves
  this is net negative from the first prompt.
- **The skill description** (~52 tokens) sits in every session's skill list. The 726-token body loads only when invoked.
- **The instruction block** for hookless harnesses (~330 tokens) is loaded on every request there. It pays for itself
  only if the guidance shortens output by more than about 66 output tokens per request, since output costs ~5x input.
  That is inferred, not measured.

Budgets (chars/3.5 estimate; `cli/test/thrift_budget.test.js` fails past them):

| Piece | Budget (tokens) |
|---|---|
| skill body | 800 |
| skill description | 64 |
| policy | 1150 |
| instruction block | 380 |
| compaction guide | 200 |

## Files

- `cli/assets/plugin/hooks/thrift.js` (new)
- `cli/assets/plugin/hooks/hooks.json`
- `cli/assets/plugin/hooks/context/router-policy.md`
- `cli/assets/plugin/skills/token-thrift/SKILL.md` (new)
- `cli/assets/plugin/README.md`
- `cli/assets/plugin/.claude-plugin/plugin.json`
- `cli/assets/plugin/.claude-plugin/content-manifest.json`
- `cli/src/stop_trippin.js` (`thriftBody`, `blockBody`)
- `cli/test/thrift_hooks.test.js` (new, 18 tests)
- `cli/test/thrift_budget.test.js` (new, 5 tests)
- `CHANGELOG.md`

## Proof and what is not verified

**Proof:** `node --test` through heavy-run on these files: `thrift_hooks`, `thrift_budget`, `stop_trippin`, `install`,
`cli_help`, `inject_tagline`, `plugin_model_ids` and `freshness`. The receipts are named in the handoff.

**Not verified:**
- **Untested in a live Claude Code session.** The hooks are exercised only by the tests above, which feed the script
  the documented stdin shapes.
- **`updatedToolOutput` for Bash.** The docs say it works for built-in tools. Whether Claude Code accepts an object with
  the same shape as `tool_response`, rather than a string, is not verified live.
- **PreToolUse deny under bypass-permissions mode** is not documented and not verified.
- **Subagent tool calls** may share the parent's `session_id` and count toward the tool-call cap. Not verified.
- **Concurrent PreToolUse calls** read, modify and write one state file. A lost increment only makes the cap more
  lenient.
- **Token figures** use a chars/3.5 estimate, not a tokenizer.

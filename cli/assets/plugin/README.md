# Adaptive Model Router (plugin)

Bundles two things so they install and activate together:

1. **The `adaptive-model-router` skill** — the full triage-and-escalate procedure:
   route each request through the cheapest model first, escalate to a stronger one
   only when warranted, with auto-escalate categories and per-subtask sizing for
   spawned agents.
2. **An always-on hook** — injects the policy at session start, with a short
   reminder every 25 prompts (`CHEAPER_POLICY_REFRESH`). Since 0.5.5 the policy asks for nothing less: it sends risky
   work to a stronger model and keeps the savings line. Routing to smaller models and saving tokens act only when you
   ask for them (the two skills), with one exception: script runs go to a helper agent by default (below).
3. **Token-thrift** (v0.5.0) — the `token-thrift` skill plus `hooks/thrift.js`:
   compaction and stale-session nudges, compaction instructions (only with `CHEAPER_COMPACT_GUIDE=1`), opt-in caps (tool-call
   count, tool-output size, session tokens) that are all OFF by default, and a daily audit of always-loaded
   memory size and unused MCP servers/plugins. See `docs/plugin/` in the repo.

## What it does when enabled

For every new session, the hook puts the policy in front of Claude:
correctness-critical work is delegated to a stronger-model subagent. Claude does not
move work to a smaller model unless you ask for routing, apart from running scripts
and reading their output, which go to a helper agent on the cheapest tier (switch
`script_runner`, on by default). Every completed reply ends
with the **Cheaper.app savings line** — the real tokens and dollars this chat saved
and which tiers did the work (via `cheaper peek --tagline`), with a `Stop`-hook
backstop so it lands even if the model forgets.

## Honest limits

- **A hook cannot change the session model.** No hook can — Claude Code/Cowork has
  no field that sets the model. This plugin enforces the routing *policy*; the
  actual tier change happens by delegating work to subagents with a per-agent model
  override, as the skill describes.
- **It applies to new sessions, not already-open ones.** Hooks load when a session
  starts, so enabling the plugin affects sessions opened afterward. Restart/refresh
  an existing chat for it to pick the plugin up.

## Components

| Component | Location | Purpose |
|-----------|----------|---------|
| Skill | `skills/adaptive-model-router/` | The routing procedure + complexity rubric. Runs in your session like any skill; it keeps the main loop thin and delegates the actual work to the tiered agents. |
| Agents | `agents/` | Three ready-made tiered solvers to dispatch to by name: `router-triage` (haiku), `router-solver-sonnet` (sonnet), `router-solver-opus` (opus). Since 0.5.6 the Opus solver offers itself only when the session runs a model known to be weaker than Opus; asking for it by name always works. Plus `cheaper-script-runner` (haiku, tools Bash and Read), used when the script-runner line is in the session. |
| Thrift skill | `skills/token-thrift/` | Short guidance on spending fewer tokens; size is pinned by `cli/test/thrift_budget.test.js`. |
| Tool-call hooks | `hooks/limit-tool-calls.json`, `hooks/limit-tool-output.json` | PreToolUse and PostToolUse. Named in `plugin.json` by the installer only while their limit is on; with none on, a tool call starts no process. |
| Hook | `hooks/hooks.json` → `hooks/thrift.js` | Injects `hooks/context/router-policy.md` at SessionStart and a short reminder every `CHEAPER_POLICY_REFRESH` prompts; runs the thrift hooks on UserPromptSubmit and PreCompact. |

## Rule compaction (0.5.25, switch `rule_compact`, on by default)

It uses your own tokens and edits your Claude Code user settings. That a model behaves the same with the shorter copies
was not measured, and no saving is measured. Off: `cheaper rules compact off`.

At a session start with the switch on and 10,000 or more estimated tokens of user rule text, `thrift.js` tells you once
what Cheaper will do, and how to stop it (`cheaper rules compact off`). Afterwards it tells you what each automatic run
did (files, bytes, tokens), at most once a day, and starts `cheaper rules compact sync` detached, at most once an hour
and as part of the rule or MCP diet's process when one is due. The model is given none of this. See
[docs/plugin/2026-12-29-rule-compaction-model-calls.md](../../../docs/plugin/2026-12-29-rule-compaction-model-calls.md).

## Script runner (switch `script_runner`, on by default)

At session start the model is asked to hand test, build, gate and other script runs, and the reading of their output, to
the `cheaper-script-runner` agent. Switched off, a running session gets one line at its next prompt that withdraws it.
`CHEAPER_SCRIPT_RUNNER=off` or the Features tab turns it off. No saving is measured, and the model can ignore the line.
See [docs/plugin/2026-12-29-script-runner.md](../../../docs/plugin/2026-12-29-script-runner.md).

## Versioning discipline (read before editing anything in this directory)

This plugin exists as **three copies**, and the one that actually runs is the last
one in the list:

| Copy | Path | Written by |
|------|------|------------|
| Product source | `cli/assets/plugin/` | you, in the repo |
| Marketplace | `~/.cheaper/marketplace/plugins/adaptive-model-router/` | `cheaper install plugin` |
| Claude Code cache | `~/.claude/plugins/cache/cheaper-local/adaptive-model-router/<version>/` | `claude plugin install` |

The cache directory is **named after the version in `.claude-plugin/plugin.json`**.
So editing a file here without bumping that version leaves the running copy stale
at the same path, with no signal anywhere that it is stale. That is not
hypothetical: at the time this section was written, `hooks/stop-tagline.js` already
differed between the source and both installed copies while all three declared
`0.2.0` — the fix was in the repo and the bug was still running.

**The rule: any change to a file in this directory requires a version bump in
`.claude-plugin/plugin.json` and a refreshed `.claude-plugin/content-manifest.json`.**

`content-manifest.json` records the declared version, a SHA-256 over every shipped
file (the manifest itself excluded, and Claude Code's `.in_use/` runtime lockfiles
excluded so an installed copy can be checked in place), and the digest of every
version previously published. `cli/test/inject_tagline.test.js` asserts all three:
that the manifest's version matches `plugin.json`, that the digest matches the tree,
and that no already-published version is being re-shipped with different content.
Editing without bumping therefore fails the test suite instead of silently shipping.

To refresh after a legitimate change: run the suite, copy the computed digest out of
the failure message, move the OLD `{version: digest}` pair into `published`, and set
the new `version` + `sha256`. Then `cheaper install plugin` to propagate.

### What v0.2.0 added

The bundled agents use `model`/`effort` frontmatter to pin their tier declaratively —
which the Agent tool honors — so routing doesn't depend only on the orchestrator
remembering to set a model on each Agent-tool call. (The skill itself has no `model`
field: a skill always runs on the session model, so the savings come from delegating
work down to the agents, not from the skill running "on Haiku.") This widens coverage
within the plugin layer — but
note it still cannot change the *base session model* or reach background/utility
calls, scheduled tasks, or non-plugin surfaces. For routing that covers *every*
surface uniformly, use the companion LLM-gateway router (a proxy in front of the
API).

### What v0.5.0 changed

The policy was injected on every prompt, and every injection stays in the
transcript, so a 50-prompt session carried 51 copies (~1k tokens each). It is now
injected once at session start (which Claude Code re-runs after compaction), with a
210-byte reminder every 25 prompts. The thrift hooks are new; their nudges go to the user as `systemMessage`
and cost the model no tokens. The tool-call cap (`CHEAPER_MAX_TOOL_CALLS`), the output cap
(`CHEAPER_TOOL_OUTPUT_CAP`, e.g. 12000) and the session token cap are off unless you set them: they
can deny a tool call or rewrite its output, so nothing does either by default. Hook state lives in
the plugin data directory only.
The idle-thread advisor (Features tab, on by default, `CHEAPER_IDLE_ADVISOR=off`) warns when a session's prompt
cache has expired, using the 5- or 60-minute lifetime the transcript reports; `CHEAPER_STALE_MINUTES` overrides it.

`CHEAPER_MAX_TOOL_CALLS` and `CHEAPER_TOOL_OUTPUT_CAP` need their hook installed: after setting one (in the
environment or in `env` in Claude's settings file), run `cheaper install plugin` and start a new session. A session
that finds a limit on without its hook says so. After switching a limit off, the same command removes its hook. Settings: `CHEAPER_POLICY_REFRESH`,
`CHEAPER_COMPACT_AT`, `CHEAPER_STALE_MINUTES`, `CHEAPER_MAX_TOOL_CALLS`,
`CHEAPER_SESSION_TOKEN_CAP`, `CHEAPER_TOOL_OUTPUT_CAP`, `CHEAPER_MEMORY_BUDGET`.

### Spend notices (0.5.11, all off by default)

Each is a switch on the gateway's Features tab (also the desktop window and web console) or an environment variable;
the stored choice wins. A notice goes to you only (`systemMessage`), never to the model, blocks nothing and claims no
saving. Sizes are estimates (characters / 3.5). Spec: `specs/011-spend-notices/`.

| Switch | Notice | Threshold (`proposed`, 0 disables) |
|---|---|---|
| `recon_notice` / `CHEAPER_RECON_NOTICE` | the last turn ran many repo-wide Grep, Glob or Bash searches | `CHEAPER_RECON_SEARCHES`, 6 |
| `full_read_notice` / `CHEAPER_FULL_READ_NOTICE` | the last turn read a large file whole | `CHEAPER_FULL_READ_TOKENS`, 10000 |
| `parallel_sessions_notice` / `CHEAPER_PARALLEL_NOTICE` | other sessions wrote to their transcript recently; once per crossing | `CHEAPER_PARALLEL_SESSIONS`, 3, within `CHEAPER_PARALLEL_MINUTES`, 5 |

They read only the transcript bytes added since the previous prompt, skip subagent lines and store no path, command
or text. In doubt a search is not counted. A `cd` in an earlier Bash call can make a later search look repo-wide.

**Plan gate** (`plan_gate` / `CHEAPER_PLAN_GATE`, off by default). When a typed line starts with `/speckit-analyze` or
`/speckit-implement` (or with a dot, with or without a `name:` prefix), the hook runs `cheaper plan-score` on
`SPECIFY_FEATURE_DIRECTORY`, else `.specify/feature.json`, with a 4 s limit. The model gets the score and at most 25
findings (codes and ids only); you get one line naming the directory. Nothing is blocked. The minimum is
`CHEAPER_PLAN_MIN`, else 0.80. Not seen: a model that starts the command by itself, a request in plain words, or a
command after a file path on the same line. It needs a CLI with `plan-score`; without one you are told to run it by
hand. See [plan-score.md](../../../docs/quality/plan-score.md) in the repo.

### Rule diet (0.5.14, off by default)

`rule_diet` / `CHEAPER_RULE_DIET` (`shadow` or `on`), on the Features tab. At session start the hook starts
`cheaper rules sync` detached, at most once a day per project (every start while exclusions are on record and the
switch is not `on`). While rules are excluded in the project, the model gets one line of at most 600 characters naming
them and the folder to read them from. With the switch off and nothing on record, nothing is started or written. The
memory notice now counts rules in subfolders and leaves out files matched by `claudeMdExcludes`. It needs a CLI with
`rules`. Spec: `specs/013-rule-diet/`.

### MCP diet (0.5.17, off by default)

`mcp_diet` / `CHEAPER_MCP_DIET` (`shadow` or `on`), on the Features tab. The hook starts `cheaper mcp sync` as it does
for the rule diet, and one `cheaper diets sync` when both are due. While servers are switched off in the project, the
model gets one line of at most 400 characters naming them and `cheaper mcp keep <name>`. With `shadow` or `on`, the
unused-server half of the start notice is left out. With the switch off and nothing on record, nothing changes. It
needs a CLI with `mcp`. Spec: `specs/015-mcp-diet/`.

### Block handover (0.5.12, off by default)

`block_handover` / `CHEAPER_BLOCK_HANDOVER`, on the Features tab. A long session re-sends its whole history every turn.
With this on, the model is told to end a block of long-running work by writing a brief under 2 KB to
`~/.cheaper/handover/`, starting a fresh session with the same title that reads it, and telling you the old one can be archived. It is
an instruction: the hook cannot start or archive anything, the model may not follow it, and it needs the Claude desktop
app's session tools. No saving is measured. Spec: `specs/012-block-handover/`.

### What you lose when you set one (0.5.5)

- `CHEAPER_TOOL_OUTPUT_CAP`: the model does not see the middle of a long tool result.
- `CHEAPER_MAX_TOOL_CALLS`: a long run stops before the work is done.
- `CHEAPER_SESSION_TOKEN_CAP`: further prompts in that session are refused.
- `CHEAPER_COMPACT_GUIDE=1`: the summary drops file contents and tool output, which the model can then no longer see.

### What v0.3.0 changed

Three corrections, all of them things the plugin was previously getting wrong in the
user's favour-sounding direction:

1. **The triage mandate is gone.** The skill used to require a cheap-model triage
   pass on every request, on the grounds that "Haiku deciding 'escalate to Opus'
   costs almost nothing". That priced only Haiku's tokens. The orchestrator is the
   session model and pays top-tier OUTPUT to author each Agent-tool prompt (the
   request is re-emitted verbatim) and top-tier INPUT to read the result back — so
   the pass costs 169x what was claimed, and 1.69x simply answering the request.
   `SKILL.md` now shows the full arithmetic and replaces the mandate with a
   break-even rule: delegate when the subagent's private churn dwarfs what crosses
   the boundary, which is fan-out research, not routing.
2. **The hooks can no longer publish failure text as a money claim.**
   `stop-tagline.js` and `inject-tagline-cmd.js` read the CLI's stdout without
   checking `status`, `signal` or `error`, so a timeout SIGTERM, a non-zero exit or
   a crash emitted a half-written figure — or a stack frame — as the branded savings
   line. Both now require a clean run *and* well-formed output, and fall back to
   silence.
3. **The rubric states where it disagrees with the gateway.** The model-side rubric
   and `router.py`'s regex cascade are two policies under one brand; the rubric now
   carries the measured divergence and the list of changes the gateway needs. See
   `skills/adaptive-model-router/references/complexity-rubric.md`.

## Install & enable

The `cheaper` CLI registers this plugin as a local marketplace and enables it for
you:

```bash
npx cheaper install plugin
```

Under the hood that builds a one-plugin marketplace at `~/.cheaper/marketplace`,
then runs `claude plugin marketplace add` + `claude plugin install` (falling back to
writing the plugin registry directly when the `claude` CLI isn't on PATH), and sets
`enabledPlugins["adaptive-model-router@cheaper-local"] = true`. Verify with:

```bash
claude plugin list        # -> adaptive-model-router@cheaper-local   Status: ✔ enabled
```

New sessions will run with routing active. To confirm it's working, start a new chat
and send a hard prompt (e.g., a concurrency-bug question) — the reply should note it
was escalated to a stronger tier.

## Cost note

The hook injects a short policy every turn, so there's a small constant per-turn
overhead in exchange for guaranteed activation. If you'd rather only route on
substantive work, use the skill alone (disable the hook).

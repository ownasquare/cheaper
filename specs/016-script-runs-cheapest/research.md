# Research: Script runs on the cheapest model

All prices come from the repository's catalog through `pricing.rates_for` (`cli/assets/gateway/app/model_prices.json`, as of 2026-12-24). Every figure below is **calculated at list price**; no hand-off was run. Dollars per million tokens: input / output / cache read / 5-minute write / 1-hour write.

| Model | in | out | read | write 5m | write 1h |
|---|---|---|---|---|---|
| Opus 5.5 and 5.6 | 4 | 20 | 0.20 | 5 | 8 |
| Sonnet 5.5 and 5.6 | 2 | 10 | 0.10 | 2.50 | 4 |
| Fable 5.2 | 8 | 40 | 0.20 | 10 | 16 |
| Haiku 5.5, up to 100,000 input tokens | 0.10 | 0.50 | 0.01 | 0.125 | 0.20 |
| Haiku 5.5, whole call above 100,000 | 0.50 | 2.50 | 0.05 | 0.625 | not read |
| Haiku 4.5 | 1 | 5 | 0.10 | 1.25 | 2 |

## 1. Moving a turn in the gateway

A prompt cache belongs to one model. Moving a turn means the cheap model writes the whole context instead of the session's model reading it. Table 1: dollars saved by moving `k` tool turns in a row, with 250 output tokens each (negative = costs more).

| Session to cheap | Context | k=1 | k=3 | k=10 |
|---|---|---|---|---|
| Opus 5.6 to Haiku 5.5 | 50k | +0.0086 | +0.0374 | +0.1380 |
| | 95k | +0.0120 | +0.0578 | +0.2183 |
| | 150k | -0.0594 | -0.0056 | +0.1825 |
| Opus 5.6 to Haiku 4.5 | 50k | -0.0488 | -0.0312 | +0.0300 |
| | 95k | -0.0960 | -0.0695 | +0.0232 |
| Sonnet 5.6 to Haiku 5.5 | 50k | +0.0011 | +0.0149 | +0.0630 |
| | 95k | +0.0000 | +0.0219 | +0.0983 |
| | 150k | -0.0769 | -0.0581 | +0.0075 |
| Sonnet 5.6 to Haiku 4.5 | 50k | -0.0563 | -0.0537 | -0.0450 |

So the common claim that a one-turn downgrade always costs more is **not** true with Haiku 5.5 under 100,000 tokens. It is true above that, and with Haiku 4.5 unless many turns follow.

**Decision: no gateway change.** Reasons, any one of which is enough:

1. The model that answers a tool result also chooses the next step. That is the diagnosis the source rule keeps away from the cheapest model.
2. `model_switch.py` `_READS`: Haiku 5.5 reads only its own thinking blocks. The answer would silently lose the session's earlier reasoning (constitution I).
3. Spec 007 FR-018: a tool result never changes the model.
4. Which turn "only runs a script" is a guess from the text of the call, and a guard for context size, effort and thinking parameters would be needed on the one decide path.

If it is ever wanted, the change would sit in `_routed_messages` in `app.py`, just before `body["model"] = decision.model`, and belongs to the owner of the decide path under spec 007's evidence rules.

## 2. Handing the run to a helper

In the session, each command costs a re-read of the context, and its output is written to the session's cache and read again on every later turn. Handed over, the session pays for the call and one more turn for the answer; the helper pays its start-up, the output and its own turns at the cheap price.

Assumed: 200-token brief, 200-token answer, 250 output tokens per call in the session and 200 in the helper, 1-hour cache in the session, 5-minute in the helper, one extra session turn. `n` = commands, `T` = later turns in the session.

The two costs, with `C` context, `O` output of all commands, `H` helper start-up; session prices `read`, `out`, `write1h` at `C` tokens (`C+O` for the first formula), helper prices `h.*` at `H+O` tokens:

```text
in session  = n*(C*read + 250*out) + O*write1h + O*T*read
handed over = 2*C*read + 200*out + 80*out + 200*write1h + 200*T*read
            + (H+O)*h.write5m + n*(H+O)*h.read + (200*n + 200)*h.out
```

Table 2 takes `O` in steps of 100. Table 1 is `k*(C*read + 250*out) - (C*h.write5m + (k-1)*C*h.read + 250*k*h.out)`, with `C` held still, which favours neither side by much. The prices come from `pricing.rates_for(pricing.resolve_model(id), input_tokens=...)`.

Table 2: smallest output, in tokens, from which the hand-off is cheaper (range over helper start-up 8k to 20k and T from 30 down to 5).

| Session to helper | 50k, n=1 | 150k, n=1 | 50k, n=3 | 150k, n=3 |
|---|---|---|---|---|
| Opus 5.6 to Haiku 5.5 | 1,100 to 1,800 | 2,600 to 4,000 | 0 | 0 |
| Sonnet 5.6 to Haiku 5.5 | 1,200 to 2,100 | 2,700 to 4,400 | 0 | 0 |
| Fable 5.2 to Haiku 5.5 | 800 to 1,100 | 1,700 to 2,300 | 0 | 0 |
| Opus 5.6 to Haiku 4.5 | 2,100 to 5,500 | 3,700 to 8,100 | 0 to 2,400 | 0 |
| Sonnet 5.6 to Haiku 4.5 | 3,500 to 11,200 | 5,300 to 14,400 | 1,500 to 8,900 | 0 to 5,500 |

This gives "very small command" a number: **about 2,000 tokens, 8 KB**. A session on Haiku itself does not gain (Haiku 5.5 to 4.5 never paid back in a normal case), so it keeps the work.

Table 3: saving for one worked case (context 100k, 3 commands, 12,000 output tokens, 20 later turns) by the helper's start-up size.

| Session to helper | 8k | 20k | 50k | 100k | 240k |
|---|---|---|---|---|---|
| Opus 5.6 to Haiku 5.5 | 76% | 76% | 74% | 38% | -12% |
| Sonnet 5.6 to Haiku 5.5 | 75% | 73% | 69% | -3% | -102% |
| Opus 5.6 to Haiku 4.5 | 62% | 54% | 32% | -3% | -102% |
| Sonnet 5.6 to Haiku 4.5 | 46% | 29% | -13% | -84% | -282% |

**What this decides.** The helper must start small: `omitClaudeMd: true` and a two-tool list. A session with large instruction files can start above 200,000 tokens (measured in `docs/plugin/2026-12-29-block-handover.md`), which would turn the saving into a loss.

**Limits.** A session that already sends output to a log and reads the last lines keeps little output, and then the hand-off gains little or nothing. The percentages are for this step only, never for a whole bill.

## 3. Claude Code facts (its documentation, read 2026-12-29, again 2026-12-30)

- An agent's `model` accepts `haiku`, a full id or `inherit`. Order: the model named in the call, then the agent file, then `CLAUDE_CODE_SUBAGENT_MODEL`, then the session. `CLAUDE_CODE_SUBAGENT_MODEL_FORCE=1` overrides all.
- `haiku` is Haiku 5.5 on Anthropic's API and Haiku 4.5 on Bedrock, Google Cloud and Foundry; `ANTHROPIC_DEFAULT_HAIKU_MODEL` pins it. The catalog's cheap Anthropic representative is Haiku 5.5, so alias and catalog agree.
- `omitClaudeMd` needs 2.1.271 or later. The owner's Mac has 2.1.346. A field that Claude Code does not know is ignored without an error. Managed policy files, the git status, and the `CLAUDE.md` and path rules of a subfolder in which the agent works with files still load.
- `effort` levels exist for Haiku 5.5. Haiku 4.5 is not in the list of models that support them.
- An agent that Claude starts from the main conversation runs in the background by default, with a smaller set of built-in tools; its answer arrives as a message, and its permission questions appear in the main session. Whether Bash and Read are in that set is not stated (`unverified`, T008).
- Session-start sources are `startup`, `resume`, `clear`, `compact` and `fork`. A hook that fails to start does not stop anything. Hook text is capped at 10,000 characters.
- By default a subagent may start agents of its own, up to three layers. A tools list of Bash and Read takes away that and the edit tools. Bash can still write files, so "never edits" stays an instruction, not a lock.
- A plugin's agent is listed as `plugin-name:agent-name`; a user's agent by its bare name. Seen in a live session with this plugin (`adaptive-model-router:router-triage`).
- A user's agent wins over a plugin's agent of the same name.
- The harness writes a small record beside each subagent transcript that has an `agentType` key (key names read on the owner's Mac). Runs of this helper can therefore be counted; Cheaper's reader does not use the key today.

## 4. Other harnesses

Codex reads agents from `~/.codex/agents/*.toml`, Gemini CLI from `~/.gemini/agents/*.md`, Cursor from several folders including `~/.claude/agents` (documentation only; none was run). Cheaper's text in those harnesses is a static block in a file, so "off at once" would need new code in each. Left out until a live run shows both the hand-off and the switch. Catalog cheap models, for that day: OpenAI `gpt-5.6-luna`, Google `gemini-2.5-flash-lite`, xAI `grok-build-0.1`.

## 5. Alternatives refused

| Alternative | Why not |
|---|---|
| A hook at each Bash call that redirects it | a process at every call, which `cli/test/thrift_hooks.test.js` forbids for the plugin; it cannot start an agent, only refuse or remind |
| Choose the agent by its description alone | the switch could not turn it off |
| Put the line in `context/router-policy.md` | the plain install prints that file with `cat`; no switch |
| Plugin only | misses everyone who runs a plain `cheaper install` |
| Refuse the standalone parts at install time when the plugin is there | the plugin can be disabled later, and then nothing would be left; a check at run time follows the settings |
| A saving row | the other path is not observable |

## 6. Release facts (2026-12-29)

- npm: `cheaper` latest is 0.4.2; `cli/package.json` is also 0.4.2, so a new number is needed. This Mac is not logged in to npm (401), and the repository has no `NPM_TOKEN` secret, which the tag workflow `.github/workflows/publish-cli.yml` needs. A publish from `dev` also ships everything unreleased from specs 001 to 015.
- Plugin: source version 0.5.25; the next free number is taken when T003 is written.
- Desktop: "Electron 31.7.7 is killed by macOS at launch" is **out of date**. `cheaper-desktop` pins `^45.8.2`, and the installed app 0.4.1 carries 45.8.2, signed ad hoc. Whether it starts was not tested. The packaged app runs the gateway bundled inside it (`gatewayDir()` in its `main.js`), so it needs a rebuild to show the row whenever it starts its own gateway.
- CI on `dev`: the last three Linux runs were red, Windows green; cause not looked at.

# The lab's made-up conversations (spec 002, T009)

`scripts/scorecard/workloads.py` writes the chats the lab sends: nine shapes, from a seed, with no text from anywhere
but that file. Contract: `specs/002-feature-evaluation/contracts/scorecard.md`, "Made-up conversations".

## Why

The lab has to show whether a feature can act on Claude Code at all, without a transcript, a key or a paid request.
That needs requests with the headers and parts Claude Code sends, built turn by turn from the answers, so that a
feature which edits earlier text is refused by the strict stand-in (`lab-provider.md`).

## How to use it

- `make(shape, seed, turns=12, tokens=32000)` is a generator. Each request is `{"path", "headers", "body"}`; send the
  answer back with `gen.send(...)` to get the next one. `tokens` is the rough size of the last request.
- `post(url, request)` sends one and returns the answer (plain or streamed); `drive(gen, url)` runs a whole chat.
  A status other than 200 raises `Refused`.
- The stand-in needs this file's `responder`, or it never asks for a tool:
  `StrictProvider(responder=workloads.responder)`.
- `python3 scripts/scorecard/workloads.py [--full]` runs all nine shapes against the stand-in. `--full` is 40 turns at
  256k. It exits 1 on a refusal, a dropped thinking block or an error.
- `turns` is per agent in `claude_two_agents` (so twice as many requests), the number of checks in `claude_check`, and
  ignored by `claude_small`.
- Same seed, same bytes, given the same answers. A fresh `StrictProvider` gives the same answers; its signatures
  count requests, so a reused one does not.

## What one run of Claude Code showed

Claude Code 2.1.346, headless (`-p`), default permission mode, one tool call, so two requests. Own empty `HOME` and
`CLAUDE_CONFIG_DIR`, a made-up key, a made-up prompt, the strict stand-in as the only address (any other outbound
connection was pointed at a closed port). Kept: names and the label words below.

- **Path:** `POST /v1/messages?beta=true`, streaming. No `HEAD` probe arrived (the public guide says it is skipped when
  a proxy is configured).
- **Header names:** `accept`, `accept-encoding`, `anthropic-beta`, `anthropic-dangerous-direct-browser-access`,
  `anthropic-version`, `connection`, `content-length`, `content-type`, `host`, `user-agent`, `x-api-key`, `x-app`,
  `x-claude-code-session-id`, `x-stainless-arch`, `x-stainless-lang`, `x-stainless-os`,
  `x-stainless-package-version`, `x-stainless-retry-count`, `x-stainless-runtime`, `x-stainless-runtime-version`,
  `x-stainless-timeout`.
- **Body fields:** `context_management` (`edits`: `type`, `keep`), `max_tokens`, `messages`, `metadata`, `model`,
  `output_config` (`effort`), `stream`, `system`, `thinking` (`type`, `display`), `tools`.
- **First `system` block:** its own text block without a cache marker, beginning `x-anthropic-billing-header:` with the
  keys `cc_version` and `cc_entrypoint`. Two more blocks follow, each with `cache_control`.
- **`metadata.user_id`:** JSON text with the keys `device_id`, `account_uuid`, `session_id`, `cc_entrypoint`.
- **Tools:** keys `name`, `description`, `input_schema`, `defer_loading`.
- **`role: "system"` in `messages`:** after the first user message, with `output_config`. While it is the newest entry
  its content is a block list with the cache marker; on the next request the marker is on the `tool_result` and the
  same content is a plain string. Both mean the same to the stand-in's signature.

The run did not send `safeguards`.

## What the shapes hold

| Shape | Made of |
|---|---|
| `claude_main` | The above, 20 tools, tool calls and results, thinking replayed, `safeguards` |
| `claude_agent`, `claude_two_agents` | The same with `x-claude-code-agent-id`; two agents alternate in one session |
| `claude_compacted` | After half the turns the messages start again from a made-up summary |
| `claude_late` | The first request already holds earlier answers and tool results, without thinking blocks |
| `claude_small` | One short request, no tools |
| `claude_check` | No tools, `system` is the first block only; every second one has `fallback_check` in `metadata.user_id` |
| `anthropic_plain` | Messages format, lower-case tools, no Claude headers, fields or cache markers |
| `openai_chat` | Chat completions with tool calls made on the client side, because the stand-in only answers "OK" there |

Tool results rotate through generated code, logs, diffs, JSON and search output, with repeats and trailing spaces.

## Made up, not observed (unverified)

- The inner form of `safeguards`. It is a placeholder; only "arrives as sent" is tested. It goes with the
  `anthropic-beta` value the public guide names, `dangerous-tool-use-2026-09-03`.
- The `anthropic-beta` list is only publicly documented values, not the list the run sent.
- The form of the agent id, the header values, the body of a permission check, and the value `true` of
  `fallback_check` (`request-scope.md` asks only for the key).
- The size and number of tools; the run sent fewer than the contract's 20.
- `claude_late` has no earlier thinking blocks: the stand-in refuses a signature it never issued, so a resumed chat
  with real thinking cannot be reproduced.
- An interactive session or auto mode may send other fields; only a headless run was looked at.

## Tests

`scripts/scorecard/tests/test_workloads.py`: all nine pass the stand-in with signed thinking replayed; one changed
earlier character is refused; same seed gives the same bytes, also across processes; generation works with no file or
environment access; each shape has the headers and parts above.

## What else it touches

Nothing in the product imports it. T011, T012, T013, T015 and T050 use it.

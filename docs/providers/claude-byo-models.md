# Claude Code (or any Anthropic client) with your own models

## Claude models you choose

Point `ANTHROPIC_BASE_URL=http://localhost:8787` and pick any model with `ANTHROPIC_MODEL` or
`/model`.

- **Routing** is unchanged. Cheaper never spends more than the model you named
  (`ROUTER_ALLOW_UPGRADE` is off by default).
- **Savings** are claimed only when the served model differs from the one requested.

## A non-Claude model on the Anthropic endpoint

If the model id names a namespace (`z-ai/glm-4.6`, `openai/gpt-5.5`, `vendor/anything:free`),
`/v1/messages` passes the call through **unchanged** and claims no saving. The same rule applies
to `/v1/chat/completions`.

Before this change, an id from a vendor the router did not recognise could be replaced with a
Claude model. That could swap a free model for a paid one, or move to a more expensive model,
without anyone choosing it.

## Through OpenRouter's Anthropic-compatible API

Point the client at `http://localhost:8787/openrouter/v1/messages`. In most clients that means
`ANTHROPIC_BASE_URL=http://localhost:8787/openrouter`, so that the client's own `/v1/messages`
lands on the mount. Pass your OpenRouter key as the client's API key.

- Rows are stored as `openrouter:<id>` and priced as described in [OpenRouter](openrouter.md).
- Routing stays off unless you set `CHEAPER_OPENROUTER_ROUTE_VENDORS`.
- **Unverified:** this mount is covered by mocked contract tests only. It has not been exercised
  against the live OpenRouter Messages API.

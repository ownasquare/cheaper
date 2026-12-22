# Harness coverage matrix (2026-12-15)

What Cheaper can really do for each AI-coding harness today, and what is proven.
The source of truth for detection and routing is `cli/src/harnesses.js` (`HARNESSES`, `ROUTES`,
`GATEWAY_WIRES`). Peek parsing lives in `cli/src/peek/adapters.js`, and the savings-line targets
are in `cli/src/tagline_install.js` (`TARGETS`).

## What each column means

- **Detect**: how `cheaper install` decides the tool is on this machine. It checks a directory,
  any extra directories (`dirs`), and a CLI on PATH.
- **Route**: whether the tool's model calls can be pointed at the gateway. The gateway serves
  exactly two wire formats: `POST /v1/messages` (Anthropic) and `POST /v1/chat/completions`
  (OpenAI Chat).
  - Any other path hits the `passthrough` route, which forwards to the **Anthropic** upstream.
    So a tool speaking OpenAI `/v1/responses` or Gemini `generateContent` cannot route.
  - "yes (docs)" means the tool's own docs, read on 2026-12-15, document an override that
    speaks a served wire. It does not mean that tool's client was run against the gateway.
  - "unconfirmed" means the docs could not be reached.
  - Rows with no docs note come from recall, and are marked `source: 'recall'` in `ROUTES`.
- **Peek**: whether `cheaper peek` reads the tool's local usage logs.
- **Tagline**: whether `cheaper taglines` / `cheaper install` writes the end-of-chat
  savings-line instruction into the tool's global instructions file.
- **Tested today**: the test that proves the cell. "none" means there is no test.

The gateway wire tests live in `gateway/tests/test_app.py`:
- `test_openai_chat_completions_routes` covers the OpenAI Chat front-end.
- the Anthropic `/v1/messages` tests in the same file cover the Anthropic front-end.

Those tests prove the wire. They do not prove any particular harness's client. No harness
other than Claude Code has been run end to end through the gateway: **unverified**.

## Matrix

| Harness | Detect | Route | Peek reads usage | Tagline | Tested today |
|---|---|---|---|---|---|
| Claude Code | `$CLAUDE_CONFIG_DIR/projects` or `~/.claude/projects`, bin `claude` | **yes** (anthropic, `ANTHROPIC_BASE_URL`) | **yes**, supported (exact tokens, dedup by message id) | via adaptive-model-router plugin | `peek.test.js`, `peek_reconciliation.test.js`, gateway `test_app.py` |
| Codex CLI | `$CODEX_HOME/sessions` or `~/.codex/sessions`, bin `codex` | **no**. Codex's docs say `wire_api` "responses" is the only supported value, and the gateway has no `/v1/responses`. | yes, experimental (tokens estimated from text) | `~/.codex/AGENTS.md` | No Codex session-format fixture test exists; `harness_coverage.test.js` pins route = no. |
| Gemini CLI | `~/.gemini/tmp`, bin `gemini` | **no** (Gemini `generateContent` shape, not served) | partial. The generic collector walks `~/.gemini/tmp`; the per-message `tokens` field is not parsed. | `~/.gemini/GEMINI.md` | `harness_coverage.test.js` pins route = no; no Gemini fixture |
| Grok CLI | `~/.grok`, bin `grok` | **unconfirmed**: the docs page was not reachable on 2026-12-15 | yes, experimental (sessions read again by `wt/harness-adapters`) | `~/.grok/AGENTS.md` | `peek_adapters.test.js` (on dev since `8c9df97`) |
| GitHub Copilot CLI | `~/.copilot`, bin `copilot` | **yes** (docs): `COPILOT_PROVIDER_BASE_URL` with `COPILOT_PROVIDER_TYPE=anthropic` (or `openai`). Not run. | yes, experimental (`session-state/*/events.jsonl`) | `~/.copilot/AGENTS.md` | `peek_adapters.test.js` (on dev since `8c9df97`) |
| OpenCode | `~/.local/share/opencode`, bin `opencode` | yes (docs): `providers.<id>.settings.baseURL`. Its anthropic package speaks `/v1/messages`, its openai/chat package Chat. Not run. | **broken in practice**. 1.x keeps one JSON file per message and 2.x uses SQLite `opencode.db`. The generic collector reads neither shape. | `~/.config/opencode/AGENTS.md` | none |
| Pi (pi.dev) | `~/.pi`, bin `pi` | yes (docs): `models.json` `providers.<id>.baseUrl` with api `anthropic-messages` or `openai-completions`. Not run. | partial. The generic collector reads `~/.pi/agent/sessions` only (narrowed in this lane; it used to walk all of `~/.pi`, including `agent/auth.json`). Pi's `usage.input`/`usage.output` field names are not parsed, so tokens are estimated. | `~/.pi/AGENTS.md` | `peek_pi_scope.test.js` (scope, with mutation control) |
| Cursor (IDE) | bin `cursor` | **no**. The OpenAI base-URL override is called from Cursor's servers, which cannot reach localhost. | **no**. SQLite `state.vscdb`, with local tokens recorded as 0 (CodeBurn). | `~/.cursor/rules/cheaper-tagline.mdc` | install `--harness cursor` test only |
| Cursor Agent | bin `cursor-agent` (**new**; replaces the `agent` row) | **unconfirmed**: the docs URL redirected off-site on 2026-12-15 | no | no | `harness_coverage.test.js` (detect) |
| Windsurf | `~/.codeium/windsurf`, bin `windsurf` | **no** (calls go to Codeium) | **no**. CodeBurn has no Windsurf provider, and no local usage log is known. | no | none |
| Continue | `~/.continue` (observed on this Mac), bin `cn` | yes (docs): `config.yaml` `models[].apiBase`; the wire is not stated in the docs. Not run. | **not yet** (see gap C1). Local logs exist: `dev_data/0.2.0/tokensGenerated.jsonl` (model, promptTokens, generatedTokens; no session id, no text) and `chatInteraction.jsonl` (prompt, completion, modelName, sessionId). | no | `harness_coverage.test.js` (detect) |
| Aider | `~/.aider`, bin `aider` | yes (docs): `OPENAI_API_BASE` with `--model openai/<name>`. No Anthropic base-URL variable is documented. Not run. | **no**. Aider writes per-repo `.aider.chat.history.md` with no token counts. | no | none |
| Zed | `~/.config/zed`, `~/Library/Application Support/Zed`, `~/.local/share/zed`, bin `zed` | yes (docs): `language_models.openai_compatible.<name>.api_url` (Chat by default) or `anthropic_compatible`. Not run. | **no**. SQLite `threads.db` with zstd-compressed JSON (CodeBurn); not implemented. | no | none |
| Warp | `~/.warp`, Warp group container, no bin | **no** (calls go to Warp) | **no**. SQLite `warp.sqlite`, input estimated and output 0 (CodeBurn). | no | none |
| Cline | `~/.cline`, VS Code `globalStorage/saoudrizwan.claude-dev`, bin `cline` (**fixed**: bin was null) | yes (docs): Anthropic "Use custom base URL" in the UI, or OpenAI Compatible "Base URL". Not run. | **no**. JSON `ui_messages.json` / `~/.cline/data/sessions` (CodeBurn); not implemented. | no | `harness_coverage.test.js` (detect) |
| Goose (**new**) | `~/.local/share/goose`, `~/.config/goose`, bin `goose` | **unconfirmed**: the Goose provider docs returned 404 on 2026-12-15 | **no**. SQLite `sessions.db` `usage_ledger` (CodeBurn). | no | none |
| Qwen Code (**new**) | `~/.qwen`, bin `qwen` | yes (docs): `OPENAI_BASE_URL` / `--openai-base-url` (Chat by default). Not run. | **no**. JSONL `~/.qwen/projects/<p>/chats/*.jsonl` with `usageMetadata` (CodeBurn). | no | none |
| Amazon Q | `~/.aws/amazonq` (bin `q` **dropped**: other tools use that name) | **no** (calls go to AWS) | **no** known local usage log | no | none |
| Tabnine | `~/.tabnine` | **no**; self-hosted enterprise only | **no** | no | none |
| Sourcegraph Cody | VS Code `globalStorage/sourcegraph.cody-ai`, bin `cody` | **no**; enterprise instance only | **no** | no | `harness_coverage.test.js` (detect) |
| Replit | cloud-only, never detected | **cannot support**: browser product, no local client, no base-URL override | **cannot support**: no local logs | no | `harness_coverage.test.js` (never detected) |
| Bolt | cloud-only, never detected | **cannot support**: same reason | **cannot support** | no | same |
| v0 | cloud-only, never detected | **cannot support**: same reason | **cannot support** | no | same |

## Comparison with CodeBurn

CodeBurn (getagentseal/codeburn, `docs/providers/`) parses usage for about 42 tools. Its index
was enumerated on 2026-12-15. Five provider pages were read in full (Claude, Codex, Cursor,
OpenCode, Gemini), and nine more by path and field (Copilot, Pi, Grok Build, Cline, Cline CLI,
Warp, Zed, Goose, Qwen).

- Windsurf, Continue, Aider, Amazon Q, Tabnine, Cody, Replit, Bolt and v0 do not appear in
  CodeBurn's provider index.
- Continue is the one among them with a local usage log, observed on this Mac.
- CodeBurn documents no base-URL or proxy override for any harness: it is a usage reader, not a
  router. The Route column comes from each tool's own docs, read on 2026-12-15 (URLs are in the
  handoff), and is not run.

## Gaps, in priority order

Routing comes before peek, as the task asked.

- **R1 (gateway lane, not this lane): `/v1/responses`.** Codex is the largest harness that cannot
  route. Today `/v1/responses` falls through to the Anthropic upstream. Owner: the provider or
  gateway session.
- **R2 (gateway lane): Gemini `generateContent`.** Same pattern, for Gemini CLI.
- **R3: per-harness routing proof.** For Copilot, Pi, OpenCode, Continue, Aider, Zed, Cline and
  Qwen the override is documented but no client has been run.
  - Grok, Cursor Agent CLI and Goose need their docs re-checked. Each needs that tool's real request captured against the gateway
  with a stub upstream before the Route cell can say "tested". That work belongs to e2e-proof.
- **P1: done.** Pi's peek directory is now `~/.pi/agent/sessions`, so the generic collector no
  longer opens `~/.pi/agent/auth.json`. Still open: parse Pi's own usage field names. No real Pi
  session exists on this Mac, so the shape is unobserved.
- **C1: Continue peek collector.** Not attempted in this lane, for this reason:
  - `tokensGenerated.jsonl` has exact tokens but no prompt text. peek classifies empty text as
    "simple/short", so every Continue call would be priced as Haiku-routable. That is a savings
    claim with no evidence behind it.
  - The text would have to come from `chatInteraction.jsonl` `prompt`. That field's structure
    was not inspected, so it has not been checked against the user-text-only rule in
    `pullUserText`.
  - It needs a decision on how to extract user text, not a guess.
- **P2: OpenCode, Zed, Goose, Warp and Cursor** need SQLite readers. Cheaper's CLI has no SQLite
  dependency today, and adding one is a supply-chain decision for the owner.
- **P3: Qwen and Cline** are plain JSON/JSONL. They are candidates for real-format collectors once
  a real session file is available to copy the shape from. CodeBurn's field list is doc-derived.

## What changed in this lane

See `docs/harnesses/2026-12-15-harness-coverage.md`.

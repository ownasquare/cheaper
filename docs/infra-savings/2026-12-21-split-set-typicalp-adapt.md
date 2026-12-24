# typicalp_adapt: boundary doc and sourced verdict per served family (no code)

Written 2026-12-21 against `origin/dev` `d7d9979`. Spec (owner text): `2026-12-21-split-set-spec.md` section 3. Survey:
`2026-12-21-split-set-survey.md` section 5 item 3 and section 7 item 1. **observed** = I ran or read it this session;
**by proxy** = a fetch subagent reported it and I did not re-open it; **inferred** = not checked; **unverified** = named
so nobody relies on it. "My grep did not match" is never written as "there is no X". Numbers below are counts of
case-insensitive `typical` hits per page, with a control (`temperature`) so a blank page cannot pass for an absence.

## Result

No `typicalp_adapt.py`, test, patch, `LAYERS` name or `Feature` row is built. The deliverable is this doc, a board row
and a docs-only PR. The spec's own condition for a library ("some served family accepts it") is not met:

1. **No served API family documents `typical_p`.** Anthropic, OpenAI, xAI, Mistral, DeepSeek, Moonshot, Qwen, Google
   and the Meta route's first-party API each came back with 0 hits for it on every page or schema I counted in full
   (section 1). Where I could not read a page in full I say so and write `unverified`.
2. **The field exists only in self-hosted runtimes** (llama.cpp, Text Generation Inference, Ollama, which marks it
   deprecated), none of which the gateway can name: an upstream it does not recognise is the family `openai`
   (`app.py:224`), so even a documented runtime field could not be tied to a family in code (section 2).
3. **For Claude it is not possible as specified.** The Messages request has no `typical_p`, and from API version
   `2026-10-21` it rejects `temperature`, `top_p` and `top_k` even at their defaults (section 1).
4. **The spec's three premises fail inside the gateway** (section 3): no "deterministic" class exists, the two classes
   a reader would call deterministic are the ones every layer leaves alone, and no starting value or length effect is
   sourced.
5. **The writer is not this lane's.** Eight specs want one sampling-field writer; none is on `origin/dev` (section 4).

## 1. Provider facts: one row per route the gateway can serve

`OPENAI_COMPAT_FAMILY` accepts exactly `openai, xai, mistral, deepseek, moonshot, qwen, google` (`app.py:209`); the
other route is `anthropic` on `/v1/messages`, and the Meta route (`ROUTER_META_UPSTREAMS`, off by default) serves
Llama and Muse through seven provider ids (`fingerprints_meta.py`). Kimi is the `moonshot` family and Meta is the Meta route;
`xai` and `openai` are served too.

| Route | Page read (final URL, how) | `typical`, control | Sampling fields the page documents | Verdict for `typical_p` |
|---|---|---|---|---|
| anthropic | `POST /v1/messages` schema from the docs server (4,819 lines, observed); docs "Migrating to API version 2026-10-21" (observed); docs "Thinking configuration" (observed) | 0, controls: the field list holds `max_tokens`, `messages`, `model`; `temperature`, `top_p`, `top_k` also 0. An exact-phrase docs search for `typical_p` returned no result (the same tool found `typical` prose and the sampling page, so it ran) | none in the current schema. Migration page: a request that sends `temperature`, `top_p` or `top_k` "returns a 400 error, even at the parameter's default". Older table (API `2023-06-01`): Claude 4.7 and later take `temperature` only 1, `top_p` only 0.99, no `top_k`; Opus 4.6, Sonnet 4.6, Opus 4.5 and Haiku 4.5 take `temperature` and `top_p` 0 to 1 and `top_k` 0 or more, without thinking | **Never.** Not a field on either API version in the docs I read. A 400 for an unknown field is inferred (the errors page shows `Extra inputs are not permitted` for other fields), not probed |
| openai | `openai/openai-openapi` `openapi.yaml`, raw, 4,735,681 bytes, `CreateChatCompletionRequest` at line 49979 (observed) | 0 (the one `typical` hit is the word "Typically," at line 63532); control `temperature` 176; `top_k` 0 over the whole spec | `temperature` 0 to 2 default 1; `top_p` 0 to 1 default 1; `frequency_penalty`, `presence_penalty` -2 to 2 default 0; `seed` | **Not documented.** Unknown-field behaviour: not stated in the spec |
| xai | docs.grok.com `.../inference/chat-completions`, rendered in the browser pane, 10,938 characters in full (observed); the Responses page, 15,060 characters, also read | 0 and 0; controls 6 and 4 | `temperature` 0 to 2 (values above 1 sampled as 1), `top_p` up to 1, penalties (not for reasoning models), `seed`, `stop` | **Not documented** |
| mistral | `mistralai/client-python` `docs/models/chatcompletionrequest.md`, raw, 109,002 bytes, 31 request-field rows (observed); `docs.mistral.ai/api/endpoint/chat`, 2,060,461 bytes of HTML (counts only) | 0 and 0; controls 3 and 12 | `temperature`, `top_p`, `top_k`, `repetition_penalty`, both penalties, `random_seed` | **Not documented.** The SDK page is a client model, not the API reference |
| deepseek | `api-docs.deepseek.com/api/create-chat-completion`, 143,182 bytes (counts mine) | 0; control 4 | by proxy (a subagent read it in full): `temperature` 0 to 2 with no effect in thinking mode, `top_p`, penalties deprecated | **Not documented** |
| moonshot | `platform.kimi.ai/docs/api/chat`, 8,691 characters in full, and `/docs/api/models-overview`, 3,823 characters in full (both observed, browser pane) | chat page `typical` 1 (the word "typically" in `prompt_cache_key`), `typical_p` 0, control `temperature` 0 because the page lists no sampling field; overview 0, control 2 | the chat page lists no sampling field at all. The overview fixes `temperature` 1.0, `top_p` 0.95, `n` 1, both penalties 0 for K3 and says any other value "returns an error" | **Not documented**; the family rejects other sampling values |
| qwen | `alibabacloud.com/help/en/model-studio/compatibility-of-openai-with-dashscope`, 70,154 bytes (counts mine); the DashScope reference `.../qwen-api-via-dashscope`, 31,623 characters (observed, browser pane) | 0 and 0; controls 4 and 5 | `temperature`, `top_p`, `top_k`, `repetition_penalty` (the DashScope page); `presence_penalty`, `seed` (by proxy) | **Not documented.** The current OpenAI-compatible chat page was not read: `unverified` |
| google | Gemini API discovery document `v1beta`, revision 20261220, 429,878 bytes; `GenerationConfig` has 25 properties (observed) | 9 hits, all prose ("typically", "A typical example"); `typical_p`, `typicalp`, `typical-p` 0; control 12 | `temperature` 0 to 2 (silently ignored on Gemini 3.6 Flash and newer), `topP`, `topK`, both penalties, `seed` | **Not documented.** The OpenAI-compatibility page was not read: `unverified` |
| meta: `meta-api` | `dev.meta.ai/docs/protocols/chat-completions`, 15,082 characters in full (observed, browser pane) | 0; control 6 | `temperature` 0 to 2 default 1.0, `top_p` default 1.0 (0 < p <= 1), `seed` (deprecated); penalties not supported; "an unsupported parameter" returns 400 | **Not documented** |
| meta: `openrouter` | `openrouter.ai/docs/api_reference/parameters.md`, 10,702 bytes (observed) | `typical_p` 0; `typical` 1 (the word "typical responses" in the temperature text); control 3 | `temperature`, `top_p`, `top_k` | **Not documented** |
| meta: `aws-bedrock` | Converse `InferenceConfiguration` page, 17,368 bytes (observed) | 0; control 2 | `maxTokens`, `stopSequences`, `temperature`, `topP` | **Not documented** (the Meta route's wire to Bedrock is not checked) |
| meta: `deepinfra`, `baseten`, `upend`, `architect-inference` | `docs.deepinfra.com/chat/overview` is an overview, not a parameter reference (0 hits, control 5); the Baseten reference URL I tried returned 404 and the other Baseten page is not a parameter reference; Upend and Architect Inference were not fetched | n/a | n/a | **unverified** |

Self-hosted runtimes, the only places the field is documented (none is a family the gateway names):

| Runtime | Observed | Reading |
|---|---|---|
| llama.cpp `tools/server/README.md`, raw, 163,147 bytes | `--typical, --typical-p N`: "locally typical sampling, parameter p (default: 1.00, 1.0 = disabled)"; `/completion` `typical_p` "Default: `1.0`, which is disabled". The chat endpoint says `/completion`-specific features "such as `mirostat`" are also supported; `typical_p` is not named there | the default is off |
| Text Generation Inference `docs/openapi.json`, 68,003 bytes | `GenerateParameters.typical_p`: number, default null, maximum 1, exclusive minimum 0, example 0.95, "Typical Decoding mass", citing arXiv 2202.00666 | the default is unset; I did not read the paper |
| Ollama `docs/api.md`, raw, 54,888 bytes | line 381: "`typical_p` is deprecated and may be removed in a future release." | being removed |

No page above says anything about output length. No request was sent to any provider: **unknown-field behaviour is
not probed anywhere**, and only the Moonshot, Meta and Anthropic pages state a 400 for an unsupported value.

## 2. Gateway facts (observed at `d7d9979`)

- **No sampling field is read or written.** `git grep -i` for `temperature|top_p|top_k|typical|presence_penalty|
  frequency_penalty|repetition_penalty|min_p` over `cli/assets/gateway/app` (excluding `.json`, `.html`, `.js`) matched
  3 lines: two in `fingerprints_kimi.py` (`:265` and `:301`, the name `MIN_PROVIDER_UPTIME`, which contains `min_p`) and a
  `typically` comment in `metrics.py:188`; none is a sampling field. The control `family` matched 37 lines in `app.py`.
- **`messages()`** rewrites `body["model"]` (`app.py:1066`), then `layers.apply_request` (`:1075`) and
  `more_layers.apply_more` (`:1084`, the only call site in the file, `family="anthropic"`), then `json.dumps(up_body)`
  (`:1087`). **`chat_completions()`** (`:1496`) rewrites the model (`:1595`), its only body write is the xAI effort
  injection (`:1609-1612`), then `json.dumps(body)` (`:1615`); `learning_store.observe_request` (`:1617`) records only.
  It never calls `apply_more`, so even `budget` does not run there.
- **The Meta route** is chosen first (`:1517-1527`) and `prepare_body` (`meta_gateway.py:179-182`) copies every
  field except `_STRIP_FIELDS = ("reasoning_effort", "reasoning", "thinking")` (`:56`): a client's own `typical_p`
  would pass through untouched, and the gateway adds none.
- **`_compatible_family()`** (`app.py:206-224`) returns `openai` for any upstream URL it does not recognise, so a
  llama.cpp or TGI upstream is `openai` to the gateway and the model name does not identify it.

## 3. The spec's premises, each with a verdict

| Premise (spec 3.1 to 3.3, survey section 5 item 3) | Verdict |
|---|---|
| "classifies requests as deterministic using existing heuristics" | **Fails.** `task_class.py` has five classes and `default` (`:35`); none is "deterministic". `code_fix` and `code_gen` are `CRITICAL` (`:36`) and its docstring says layers leave them alone. The open `temp_adapt` PR (#30, head `94a75d0`) adds its own cue list (`json_schema`, `exact`): a second classifier, so one should be chosen before any writer lands |
| "default reduction 0.1, never below 0.5" | **No starting value.** No served API documents the field; in runtimes that do, the default is off (llama.cpp 1.0 = disabled, TGI null), so "lower by 0.1" would switch the sampler on at 0.9, not reduce an active setting |
| "producing longer or less direct output" | **Unproven.** None of the three runtime pages ties the field to length. The paper they cite is unread: `unverified`. The only observable is output tokens per task class, shadow against `on`, with the confound `budget` has (its arms follow `mode`, not a per-request draw) |

## 4. Who writes the field

| Spec | Field | State on `origin/dev` `d7d9979` |
|---|---|---|
| `temp_adapt` (fragment 3) | `temperature` | PR #30 open: shadow planner, writes only when a caller passes `allow_write=True`, which nothing does |
| `topp_adapt` (multi-line 3), `topk_adapt` (dict-expand 3) | `top_p`, `top_k` | spec and survey only |
| `presence_adapt` (setnorm 3), `presence_anneal` (dict-update 3) | `presence_penalty` | spec and survey only |
| `freq_adapt` (list-expand 3) | `frequency_penalty` | boundary doc landed, PR #26 merged, no code |
| `complexity_temp` (dict-update 5) | `temperature` | spec and survey only |
| `typicalp_adapt` (this) | `typical_p` | this doc |

My `git ls-tree` of `cli/assets/gateway/app/` lists no module for any of them (control: `max_tokens_adapt.py`, the
landed shadow estimator, is listed). **Nobody writes a sampling field today.** If one is ever built it needs one
classifier (`task_class.py`) and one field table; a `typical_p` row there would carry an empty allow list for every
family. I add no ninth writer and no `app.py` call site, so there is no patch.

## 5. Not built, and what that leaves untested

The spec's three tests (a deterministic request reduced, an open-ended one untouched, the 0.5 floor) and the
mutation check were not written: there is no module to test, and a test of a library that changes nothing would
prove only itself. No kill switch, no `layer_kit.timed` measurement and no event schema exist for this layer.

## 6. Ceiling

**Measured traffic: 0.** The measured ledger is 137,749 Claude Code calls in 264 sessions (population line of
`2026-12-21-step-one-traffic-measurement.md`, read by me; its "100% Anthropic Messages" is relayed through the
`freq_adapt` doc). No measured call used a route where the field exists, and no served family documents it, so the
bound is `tokens saved <= 0` until one does. Nothing here is an estimate of a saving.

## 7. Not verified

Unknown-field behaviour on every family (no request was sent); Gemini's OpenAI-compatibility page; Qwen's current
OpenAI-compatible chat reference; DeepInfra's parameter reference; Baseten, Upend and Architect Inference; Bedrock on
the Meta route's wire; the arXiv paper; sibling local worktrees (I read `origin/dev`, open PRs and remote branches only); the Anthropic `2023-06-01` schema itself (the docs show the current reference
plus the sampling table); live traffic; quality. Four fetch subagents were blocked by the board gate (they have no
Read tool) and came back partial: I used them only as leads, and a row marked "by proxy" is the only place one is
relied on. Every count above was run by me from a saved page or a rendered page.

## 8. Recommendation and process deviation

Close the lane at this doc; add no `LAYERS` name or `Feature` row. Reopen only if a served family documents the field
and a sampling-field writer exists. **Owner decision still open:** one thread and one field table for all eight
sampling specs (survey section 7 item 1). Process deviation: `dev-implementer`, `reviewer`, `qa-runner`,
`reviewer-qa`, `uat-releaser` and `auditor` are N/A as phases (docs only; nothing to build, test or audit beyond the
evidence), and one advisor read of the transcript stood in for the reviewer.

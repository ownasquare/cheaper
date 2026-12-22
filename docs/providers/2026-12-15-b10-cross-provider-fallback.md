# B10, cross-provider part: proposal (not implemented)

Owner of B10's same-vendor tier walk: **gw-cache-guard**. This note is the **providers** lane's
part, to be built on top of that walk once it lands, so the two do not fork `_forward`.

## Proposal

- **Trigger.** The upstream answers 429 or `overloaded_error`, **and** the operator has named a
  fallback for that provider. The proposed setting is
  `CHEAPER_FALLBACK_<PROVIDER>=<provider>:<exact model id>`, for example
  `CHEAPER_FALLBACK_ANTHROPIC=openrouter:anthropic/claude-haiku-4.5`.
- **Only same-format hops.** Allowed: Anthropic Messages → OpenRouter `/messages`, and Chat
  Completions → any OpenAI-compatible mount. A hop that would need a format translation is not
  offered.
- **The key problem.** The caller's credential is for the **original** provider. A cross-provider
  hop needs the target provider's credential, and the gateway deliberately holds none (see the
  key note in `openrouter.md`). So this can only work if the client sends the second credential
  in a dedicated header, for example `x-cheaper-fallback-authorization`, which is forwarded only
  to the fallback upstream. **This needs a product and security decision before any code.**
- **Records.**
  - Both attempts are rows, matching gw-cache-guard's acceptance criteria.
  - The first is a non-2xx row, which is never priced.
  - The second is the served row, with `original_model` set to the model first requested.
  - The saving is claimed only when both sides have a published price on the row's day.
- **Quality floor.** No hop to a model below the floor that `decide()` computed for the request.

## Why it is not built yet

- gw-cache-guard's same-vendor retry is not on `origin/dev`.
- The credential question above is open.

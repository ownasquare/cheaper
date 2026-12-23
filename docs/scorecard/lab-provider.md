# The lab's stand-in provider (spec 002, T008)

`scripts/scorecard/strict_provider.py` answers like the Anthropic Messages API on 127.0.0.1, and refuses what the
real one refuses when an earlier part of a conversation changes. It is `scripts/baseline/fake_provider.py`, imported
and not edited, with the seven points of `specs/002-feature-evaluation/contracts/scorecard.md`, "Strict stand-in
provider".

## Why

The baseline fake can refuse nothing, so a feature that edits earlier text looks safe against it (research.md
sections 3 and 8). FR-046 and FR-068 need a lab that never reaches a real provider and still catches a broken
conversation and a changed permission check.

## What it does

- **Thinking and signature.** A request that asks for thinking gets a `thinking` block first. Its signature stands for
  the digests of the `system`, `tools` and each message received. `cache_control` (at any depth), `model`,
  `max_tokens`, `metadata` and key order are not part of them.
- **The check.** A later request whose earlier part differs gets 400 `invalid_request_error`, "The block is bound to a
  different conversation". An unknown or altered block gets 400 "Invalid `signature` in `thinking` block".
- **Records.** `refusals`: request id, part (`system`, `tools`, `messages`, `block`), message position, position of the
  block. `dropped_blocks`: blocks the target model cannot read (`READABLE_BY`). No text is kept in either.
- **Wire.** Streaming with `ping`, `request-id`, `anthropic-ratelimit-*`, `/v1/models`, `count_tokens`, `HEAD`, 401
  without a key, `fail_next(429|500|529)`, `/v1/chat/completions`.
- **Doubled requests.** `doubled()` gives each request content received more than once, a retry included.
- **As sent.** `expect(body, headers, exact=False)` registers what the client sent. The next request of the same
  `x-claude-code-session-id` and agent id is compared; `differences` names `first_system_block`, `safeguards`,
  `metadata`, `anthropic_beta`, `tool_use_ids`, and with `exact` (a permission check) `model` and `body`. A request of a
  session nobody registered is `unexpected_session`. A difference is recorded, never refused. Register again before the
  next turn: one conversation has one request under way at a time.
- **Holding answers.** `gate.clear()` holds every answer and `gate.set()` releases them. `in_flight`,
  `peak_in_flight`.

## Choices to check against the real provider (unverified)

- A string and a single text block with the same text count as the same content.
- `READABLE_BY` reads research.md section 3 as: an Opus 5.6 block is read by Opus 5.6 only; a Sonnet 5.6 block by
  Sonnet 5.6 and Opus 5.6; any other model's block by that model only.
- The wording of the signature error.

## Tests

`scripts/scorecard/tests/test_strict_provider.py`: the three self-tests (40 unchanged turns, plain and streamed; one
changed character in each part refused; only ignored fields changed), one difference in each thing that must arrive as
sent, and 200 answers held open at once.

## What else it touches

New folder `scripts/scorecard/`. Nothing in the product imports it. T009 (`workloads.py`) and T050
(`conformance.py`) use it.

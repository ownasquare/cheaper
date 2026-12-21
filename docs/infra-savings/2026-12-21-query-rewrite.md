# Layer 1: local query rewriting (`query_rewrite.py`), version r1

Step zero, the ceiling and the verdict: `2026-12-20-query-rewrite-feasibility.md`. **Status: a library, off,
and not wired. Nothing in the gateway calls it, and `layer_kit.layer_mode("rewrite")` is `off` for any
environment because the name is not in `layer_kit.LAYERS`. The measured ceiling is near zero, so the
wiring is held for the owner's decision.**

## What it does

Shortens the user's own long text blocks with fixed rules: it drops greetings, "please", request frames
("I want you to", "could you"), a few intensifiers ("basically", "obviously", "very") and closers
("Thanks in advance"), swaps wordy phrases ("in order to" to "to"), collapses blank lines, trailing
spaces, decorative rules and exact repeated lines. There is no paraphrase step and no model: the model-backed
rewrite of the spec is phase two (no runtime, no eval, no dependency added here).

It never touches: `tool_result`, image or assistant blocks; `system` and `tools`; a block that holds a
harness marker (`<system-reminder>`, command wrappers, hook output, a compaction summary); fenced or
indented code, inline code, URLs, paths, quoted strings, error and stack lines, diff, table and JSON-looking
lines, any line over 8,000 characters or holding a 100-character token; anything with a digit or internal
punctuation; "just", "only", "literally", "actually", "completely" or any negation or modal. A block under 800
characters (the 200-token floor, estimated as chars/4) is left alone, as is any request carrying
`x-cheaper-literal`.

Fail closed: after the rules, an independent check compares protected lines, technical tokens, ALL-CAPS
words and negations and modals before and after. Any difference returns the whole block unchanged
(`reason: invariant`, with `fact` naming the check). A saving under 8 tokens or 2% is not worth a decision
(`negligible`).

## Why it is built around a memo

The client re-sends its original history on every call and the provider caches by prefix, so a turn
rewritten once and sent as the original later moves every token after it from a 0.1x read to a 1.25x write
(one miss is about 27 applied blocks' lifetime value, feasibility section 5). So: a turn is decided only
while it is the tail of the request; later calls replay only decisions recorded as applied; `compress` is a
pure, idempotent function, so a replay is byte-identical; and the record (`Memo`) is a 0600 file of 16-byte
digests of (version, conversation, block hash), so a restart does not forget and no text is stored. An
undecided older turn is never touched, which also covers switching on mid-session, a shadow-to-on flip and a
literal request. The conversation key is `x-session-id` when present, else a digest of the first user
message of the original body (Claude Code sends no session header).

## Events and accounting

`pre_forward` emits one event per request: `apply`, `shadow` or `skip:<reason>`, with est. token counts
before and after for the tail and for replayed blocks, the skip reasons, the rules that fired, the overhead
in ms and whether the memo is durable. `post_usage` adds an `observe` event from provider-reported usage:
`est_tokens_avoided` is net of the cache effect (each removed span valued at the rate of the cache region
it falls in, 0.1x read, 1.25x or 2x write, 1x fresh; a suspected prefix break on an applied call is charged
1.15x the tokens that should have been read, so a net loss is negative). In `shadow` the figure goes in
`detail.would_net_est`, never as an avoided estimate. No event holds prompt text.

## What it touches, and the checks

- Touches nothing at runtime. Files: `cli/assets/gateway/app/query_rewrite.py`; tests
  `test_query_rewrite.py` (compressor), `test_query_rewrite_stability.py` (replay, restart, shadow flip,
  literal, memo file), `test_query_rewrite_layer.py` (blast radius, kill switches, malformed bodies, events),
  `test_query_rewrite_accounting.py` (net estimate), `rewrite_fixtures.py`;
  `scripts/rewrite_ceiling.py` with `test_rewrite_ceiling.py` (a counts-only reader that cannot emit what it
  read; its test plants a sentinel).
- Kill switches, when wired: `CHEAPER_LAYER_REWRITE`, `CHEAPER_LAYERS_DISABLE`, `x-cheaper-layers-off`,
  `x-cheaper-literal`. The kill-switch tests patch `LAYERS` and assert the same environment without the kill
  gives `on`, so they are not vacuous.
- **Results at the landed commit: not yet read** (the queued heavy-run request runs all five files with a
  throwaway HOME, the corrected census and a 19-mutant check: decide on any turn, replay off, survival check
  off, floor off, literal ignored, assistant turns rewritten, harness text rewritten, memo not durable, kill
  switch ignored, negations or ALL-CAPS unchecked, wrong read rate, break not charged, shadow claiming a
  saving, caller body mutated, single pass, conversation key from JSON, session key collapsed, no per-request
  cap). An earlier run was invalid: a falsy empty `Memo` fell through to the real `~/.cheaper/rewrite_memo`.
- Not verified: rewrite quality; any behaviour on a live gateway; p95 on real traffic (the overhead test is
  a bound, not a measurement); the 532 refusals on real text.

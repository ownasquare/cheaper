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
- **Results (heavy-run, at `16e7f0e`):** the five test files, 101 passed, 0 failed, with a throwaway `HOME` that
  stayed empty. Mutation check, 19 mutants (the runner lives in the session scratchpad, not the repo): 17 killed.
  `invariant-off` was never applied (its anchor line had been renamed; fixed) and `single-pass` survived because
  no test needed a second pass; `test_a_rule_that_enables_an_earlier_rule_needs_the_fixed_point_loop` closes that,
  and a `respace-punctuation` mutant guards the fix below. Two earlier runs were invalid (an empty `Memo` fell
  through to the real memo file; then a throwaway HOME hid pytest) and are not counted.
- **Found by the census, fixed after landing:** a "tidy spacing before punctuation" rule (and `!!` / `??`
  shortening) changed code mentioned in prose (`r.status !== 200` became `r.status!== 200`), so the survival
  check refused those blocks (fact `tokens`): 8 of 150 qualifying blocks in a 300-file sample of the
  transcripts, 8 of 1,419 blocks of this repo's docs. The rules are removed, with
  `test_code_in_a_prose_line_is_not_respaced`; on the docs corpus the refusals went from 8 to 0 and the 9
  changed blocks stayed changed. **Tests and mutants at the fixing commit: not yet read.**
- Not verified: rewrite quality; any behaviour on a live gateway; p95 on real traffic (the overhead test is
  a bound, not a measurement); the 532 refusals on real text.

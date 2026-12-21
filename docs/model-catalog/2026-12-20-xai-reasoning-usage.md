# xAI reasoning tokens: the gateway under-counted output

Date: 2026-12-20. Branch `wt/xai-reasoning-usage`. Follow-up to
`2026-12-20-grok-effort-routing.md` ("Observed 2026-12-20: xAI usage does not fold reasoning into
`completion_tokens`").

## What changed

`cli/assets/gateway/app/app.py`: `_usage_from_body` now adds a provider's reasoning tokens to the
output count when, and only when, the response proves they were left out of `completion_tokens`.
Two small helpers carry it: `_is_count` (an int that is not a bool) and
`_reasoning_outside_completion`.

Tests: `cli/assets/gateway/tests/test_forward_usage.py`, eleven new tests (nine on the normaliser,
two end to end; table below). Nothing was deleted.

## Why

A live call to xAI (grok-4.7, `reasoning_effort=low`, on both api.grok.com and api.x.ai) returned:

```
prompt_tokens 1258   completion_tokens 1   total_tokens 1378
completion_tokens_details.reasoning_tokens 119
```

1258 + 1 + 119 = 1378, so xAI keeps reasoning **outside** `completion_tokens`. Its own
`cost_in_usd_ticks` (1 USD = 1e10 ticks) equals prompt, cached prompt and
**completion + reasoning** at the $6/M output rate, to the tick. The gateway read
`completion_tokens` alone, so it recorded 1 output token for a call that was billed for 120. Every
dollar figure and every effort-versus-tokens measurement built on the stored row was low for xAI
reasoning calls.

OpenAI is the opposite: its reasoning tokens are **inside** `completion_tokens`. Adding them there
would double-count every o-series call. Both vendors use the same field names, so the field names
cannot tell them apart.

## The rule

The only thing on the wire that separates the two readings is the arithmetic of `total_tokens`:

| `total_tokens` equals | Meaning | Output booked |
| --- | --- | --- |
| prompt + completion + reasoning | reasoning excluded (xAI) | completion + reasoning |
| prompt + completion | reasoning included (OpenAI) | completion |
| anything else, or absent | cannot tell | completion (unchanged) |

It also requires every one of the four numbers to be a real int (not a bool, string, float or
negative) and reasoning to be above zero. A response that proves nothing leaves the row exactly as
before: an under-count is the safe side of a guess, and a row is never made larger by something the
code cannot prove. Anthropic-shaped usage (`output_tokens`) is never adjusted.

The streaming path needed no separate change: the terminal usage chunk goes through the same
`_usage_from_body`.

## Tests (all in `test_forward_usage.py`)

| Test | Pins |
| --- | --- |
| `..._adds_reasoning_when_total_proves_it_is_excluded` | the xAI shape books 120 |
| `..._does_not_double_count_openai_included_reasoning` | the OpenAI shape stays at completion |
| `..._leaves_output_alone_when_total_is_missing` | ambiguous means unchanged |
| `..._leaves_output_alone_when_total_matches_neither_reading` | an unknown extra component is not guessed |
| `..._ignores_zero_and_malformed_reasoning` | strings, floats, negatives, None, lists, a non-dict details block |
| `..._does_not_treat_a_bool_as_a_reasoning_count` | `True` with arithmetic that lines up is still ignored |
| `..._counts_reasoning_when_completion_is_zero` | a genuine 0 completion is a measurement |
| `..._passes_a_non_numeric_completion_through_unchanged` | provider quirks never start raising |
| `..._never_touches_anthropic_output_tokens` | `output_tokens` wins even with a fully OpenAI-looking block present |
| `test_buffered_xai_chat_completion_books_reasoning_as_output` | end to end through `/v1/chat/completions` |
| `test_streamed_xai_terminal_usage_chunk_books_reasoning_as_output` | the streamed terminal chunk |

## Validation

Selected by blast radius: `_usage_from_body` is imported only by `app.py` and this test file
(grep). The wider set is the gateway tests that touch the chat path, `out_tokens` or
`completion_tokens`: `test_forward_usage`, `test_app`, `test_auth`, `test_metrics`,
`test_reporting`, `test_router`, `test_router_grok_parity`, `test_router_meta_parity`.

| Check | Result |
| --- | --- |
| First ten new tests before the fix (control) | 4 failed, 18 passed: the four that need the fix were red, the guards were green |
| `test_forward_usage.py` after the fix | 24 passed |
| Eight-file blast-radius set | 496 passed, 1 skipped (the known `grok-4.7` catalogue gap), 0 failed (run before the last two tests were added; the 24-pass run above includes them) |

Red-green-red, each mutation applied to `app.py`, the named test confirmed red, the file restored and
compared byte-identical:

| Mutation | Tests that went red |
| --- | --- |
| helper always returns 0 | the four that need the fix |
| drop the total-equality proof | no-double-count, matches-neither |
| `_is_count` accepts any non-None | malformed-reasoning, bool, non-numeric completion |
| unconditional `ot += extra` | non-numeric completion |
| also adjust the Anthropic `output_tokens` branch | never-touches-anthropic |
| bool allowed in `_is_count` | bool |

Not run: the other eleven gateway test files, `cli/test`, Playwright. Hosted-dev proof is N/A (no
hosted surface for this gateway). The fix was **not** run against a live xAI response through the
gateway; the live evidence is the raw xAI response above and the tests replay its exact shape.

## The Grok CLI collector needs no change

`cli/src/peek/adapters.js` `collectGrok` reads the Grok CLI's own `usage.json`, a different source
from the API response. Whether its `outputTokens` already includes reasoning had to be measured, not
assumed. On this machine's usage files (numeric fields and arithmetic only; no prompts, paths or ids
were printed), 5,451 model rows all carry `reasoningTokens > 0`, and every one has
`totalTokens == inputTokens + outputTokens`, which cannot decide it. The rows also carry
`costUsdTicks`, the CLI's own bill. A no-intercept regression of that bill on the token components fit
with R^2 = 1.0000:

| Rows | $ per M, fresh input | cached read | `outputTokens` | `reasoningTokens` |
| --- | --- | --- | --- | --- |
| 298 single-call rows | 0.68 | 0.17 | 1.996 | 0.044 |
| 3,288 multi-call rows (average input under 100k per call) | 0.68 | 0.17 | 2.04 | 0 |

Reasoning is billed (the live API result above), and its fitted coefficient is about zero here while
`outputTokens` carries the full output rate. So the CLI's `outputTokens` already contains reasoning,
and `collectGrok` is correct as written. The undercount was gateway-only.

## Left alone, on purpose

* `pushFromMessages` in `adapters.js` says reasoning is "already INCLUDED in the prompt/completion
  totals". That is true for OpenAI-shaped history and false for a raw xAI API response. I did not
  find a source that feeds raw xAI API usage into that function (the Grok collector above is separate),
  but I did not enumerate every harness collector for it, so this is **unverified**. If one exists, the
  same total-arithmetic rule applies and would need its own test in `cli/test`.
* **Observation, not changed:** the same regression implies the Grok Build model `grok-4.7-build`
  bills at about $0.68 fresh input / $0.17 cached / $2.04 output per M, which is 0.34x the grok-4.7
  list ($2 / $0.50 / $6). The catalogue has no `grok-4.7-build` entry, so peek and the gateway treat the
  id as xAI but unpriceable. It was investigated afterwards: no xAI page states a `-build` id or that
  rate, and the CLI's own cost is exactly 0.34x list for `-build` ids and 1.0x for the plain `grok-4.7`
  id. Peek now carries that cost as its own labelled figure rather than guessing a rate; see
  `docs/peek/2026-12-20-grok-reported-cost.md`. Fit quality (R^2 = 1) is on this machine's rows only.

## Affects

* Stored `out_tokens` for xAI calls that report `completion_tokens_details.reasoning_tokens` with a
  `total_tokens` that proves the exclusion. Historical rows are not rewritten.
* Anything that prices or aggregates `out_tokens` (`pricing.py`, `metrics.py`, reports), which now read
  a higher, correct figure for those rows. No schema change, no new column.
* The effort-versus-tokens data a future retry-rate or medium-effort measurement would use.
* Nothing in `router.py` or the `decide` path; no `fingerprints_*` file.

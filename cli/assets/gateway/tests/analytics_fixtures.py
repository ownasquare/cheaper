"""A seeded ledger for the /analytics/v1 tests, with every figure worked out by hand.

Rows are written straight to SQLite (not through ``Metrics.record``) so the stored offset,
usage source and effort are exactly what each test says, on a machine in any zone.

Prices at 1M input + 1M output tokens on the fixture day (2026-12-10), which
``test_the_fixture_prices_are_what_the_hand_arithmetic_assumes`` pins against the live
catalog so a catalog refresh fails THERE, loudly, and not as a mystery in a total:

    claude-haiku-5-5   3.00      claude-sonnet-5-5   12.00      claude-opus-5-5   24.00
    kimi-k3           18.00      gpt-5.5             55.00

THE LEDGER (tokens in M; "saved" = what the REQUESTED model would have cost - what ran)

  id  served            requested         tokens   effort  usage    result
  A   haiku-5-5         opus-5-5          1 / 1    high    body     actual  3  cf 24  saved  21
  B   haiku-5-5         opus-5-5          2 / 2    low     body     actual  6  cf 48  saved  42
  C   sonnet-5-5        opus-5-5          1 / 1    medium  ''       actual 12  cf 24  saved  12
  D   sonnet-5-5        opus-5-5          .5/ .5   none    body     actual  6  cf 12  saved   6
  E   opus-5-5          sonnet-5-5        1 / 1    high    body     actual 24  cf 12  saved -12
  F   kimi-k3           gpt-5.5           1 / 1    NULL    body     actual 18  cf 55  saved  37
  G   haiku-5-5         opus-5-5          1 / 1    high    estimate EXCLUDED  estimated_usage
  H   haiku-5-5         opus-5-5          1 / 1    high    body 529 EXCLUDED  non_2xx
  I   zz-not-a-model    opus-5-5          1 / 1    high    body     EXCLUDED  model_not_in_catalog
  J   haiku-5-5         opus-5-5          cold cache write, switched model
                                                              EXCLUDED  cache_state_indeterminate
"""

from __future__ import annotations

import sqlite3
from datetime import datetime, timezone

TS = datetime(2026, 12, 10, 18, 0, tzinfo=timezone.utc).timestamp()
M = 1_000_000

# (id, served, requested, in, out, effort, usage_source, status, cache_create_5m)
LEDGER = [
    ("A", "claude-haiku-5-5", "claude-opus-5-5", M, M, "high", "body", 200, 0),
    ("B", "claude-haiku-5-5", "claude-opus-5-5", 2 * M, 2 * M, "low", "body", 200, 0),
    ("C", "claude-sonnet-5-5", "claude-opus-5-5", M, M, "medium", "", 200, 0),
    ("D", "claude-sonnet-5-5", "claude-opus-5-5", M // 2, M // 2, "none", "body", 200, 0),
    ("E", "claude-opus-5-5", "claude-sonnet-5-5", M, M, "high", "body", 200, 0),
    ("F", "kimi-k3", "gpt-5.5", M, M, None, "body", 200, 0),
    ("G", "claude-haiku-5-5", "claude-opus-5-5", M, M, "high", "estimate", 200, 0),
    ("H", "claude-haiku-5-5", "claude-opus-5-5", M, M, "high", "body", 529, 0),
    ("I", "zz-not-a-model", "claude-opus-5-5", M, M, "high", "body", 200, 0),
    ("J", "claude-haiku-5-5", "claude-opus-5-5", M, M, "high", "body", 200, 50_000),
]

# What the route must say about that ledger.
EXPECTED_WATERFALL = [          # ordered by savings, descending
    ("claude-haiku-5-5", "anthropic", 9.0, 72.0, 63.0, "low", 42.0),
    ("kimi-k3", "moonshot", 18.0, 55.0, 37.0, None, None),
    ("claude-sonnet-5-5", "anthropic", 18.0, 36.0, 18.0, "medium", 12.0),
    ("claude-opus-5-5", "anthropic", 24.0, 12.0, -12.0, "high", -12.0),
]
EXPECTED_EFFORT = [             # (family, level, spend, savings, calls), level order none..high
    ("anthropic", "none", 6.0, 6.0, 1),
    ("anthropic", "low", 6.0, 42.0, 1),
    ("anthropic", "medium", 12.0, 12.0, 1),
    ("anthropic", "high", 27.0, 9.0, 2),
]
EXPECTED_EXCLUDED = {"estimated_usage": 1, "non_2xx": 1,
                     "model_not_in_catalog": 1, "cache_state_indeterminate": 1}


def seed(metrics, ledger=LEDGER, ts=TS):
    """Insert the ledger into ``metrics``' database, newest id last."""
    with sqlite3.connect(metrics.db_path) as c:
        for i, (rid, served, req, tin, tout, eff, usrc, status, c5) in enumerate(ledger):
            c.execute(
                "INSERT INTO decisions (ts, tier, model, original_model, requested_tier,"
                " reason, source, in_tokens, out_tokens, status, requested_effort, session,"
                " cache_read, cache_create_5m, cache_create_1h, request_id, usage_source,"
                " tzo) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (ts + i, "haiku", served, req, "opus", "fixture", "claude-code", tin, tout,
                 status, eff, "s1", 0, c5, 0, "rid_" + rid, usrc, 0))
        c.commit()

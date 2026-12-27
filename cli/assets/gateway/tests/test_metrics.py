import contextlib
import time
import os
import sqlite3
import sys
import tempfile
from datetime import datetime, timezone

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "app"))
import metrics as metrics_mod  # noqa: E402
import periods  # noqa: E402
import pricing  # noqa: E402
from metrics import Metrics  # noqa: E402

# A DST-observing zone that is never UTC. Every offset assertion below is written
# against THESE two numbers rather than against whatever the host happens to be.
PINNED_ZONE = "America/Los_Angeles"
PINNED_WINTER_OFFSET = -480      # PST
PINNED_SUMMER_OFFSET = -420      # PDT


@contextlib.contextmanager
def pinned_zone(name: str = PINNED_ZONE):
    """Pin the PROCESS timezone for the body of the test.

    Three tests below guard the frozen-offset behaviour, and all three used to compute
    their expectation from ``periods.local_offset_minutes()`` ON THE HOST. On a host at
    UTC -- the default for most CI runners -- that expectation is 0, which is also
    exactly what the bug produces, so the assertion could not tell "reconstructed" from
    "silently read as UTC". Negative control: with ``_effective_tzo`` reverted to
    ``int(tzo) if tzo is not None else 0`` and ``record()`` reverted to resolving at
    ``time.time()``, the suite passed 183/183 under TZ=UTC and failed exactly these
    three under TZ=America/Los_Angeles.

    A test must SUPPLY the frame it asserts about, never read it from the machine.
    """
    if not hasattr(time, "tzset"):          # Windows: no tzset, no pinning
        pytest.skip("time.tzset() unavailable; cannot pin the process timezone")
    old = os.environ.get("TZ")
    os.environ["TZ"] = name
    time.tzset()
    try:
        yield
    finally:
        if old is None:
            os.environ.pop("TZ", None)
        else:
            os.environ["TZ"] = old
        time.tzset()


def test_the_zone_pin_actually_takes_effect():
    """Guard the guard. If tzset() stopped biting, the three tests that depend on it
    would silently go back to asserting against the host's own zone."""
    winter = datetime(2026, 1, 15, 18, 0, tzinfo=timezone.utc).timestamp()
    summer = datetime(2026, 7, 15, 18, 0, tzinfo=timezone.utc).timestamp()
    with pinned_zone():
        assert periods.local_offset_minutes(winter * 1000) == PINNED_WINTER_OFFSET
        assert periods.local_offset_minutes(summer * 1000) == PINNED_SUMMER_OFFSET
        # UNCONDITIONAL: the pinned zone observes DST, so the two instants MUST differ.
        # The old guard was `if winter_offset != summer_offset:` and self-disabled on a
        # fixed-offset host.
        assert PINNED_WINTER_OFFSET != PINNED_SUMMER_OFFSET

# 23:30 on 2026-08-31 for a machine seven hours west of UTC. In UTC that instant is
# already 2026-09-01, when gemini-3.8-flash's introductory window begins. The UTC frame
# gets the promo while the row's own local frame does not. Same call, same tokens, 50%
# apart on both input and output.
PROMO_EDGE_TS = datetime(2026, 9, 1, 6, 30, tzinfo=timezone.utc).timestamp()
PROMO_EDGE_TZO = -420           # minutes EAST of UTC


def insert_row(path, *, ts, tzo, served="claude-sonnet-5", base="claude-opus-5",
               in_tok=1_000_000, out_tok=1_000_000, request_id="req_tz_1",
               session="c", status=200, usage_source="body", tier="sonnet",
               cache_read=0, cache_create_5m=0, cache_create_1h=0):
    """A decisions row written with an EXPLICIT stored offset (or None for a legacy row).

    Written straight to SQLite rather than through record() on purpose: record()
    correctly stamps the offset of the machine running the test, and these assertions
    have to hold on a machine in any zone.

    The three cache columns default to 0 -- the same figure ``COALESCE(cache_read,0)``
    produces for the NULLs a row written without them -- so every caller predating them
    is byte-for-byte unaffected. They exist for the cache-migration tests below, which
    need a row whose SPLIT (not just its totals) is under test.

    ``tier`` defaults to the "sonnet" this helper always hard-coded, so every caller
    predating the parameter is likewise unaffected. It is settable because
    ``summary()["downgrade_rate"]`` is computed from the TIER column alone (rows whose
    tier is not the priciest, over all rows) -- a fixture that cannot vary the tier
    cannot exercise that figure or the honest rate published beside it.
    """
    with sqlite3.connect(path) as c:
        c.execute(
            "INSERT INTO decisions (ts, tier, model, original_model, requested_tier, "
            "reason, source, in_tokens, out_tokens, status, session, usage_source, "
            "request_id, tzo, cache_read, cache_create_5m, cache_create_1h) "
            "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (ts, tier, served, base, "opus", "s", "t", in_tok, out_tok, status,
             session, usage_source, request_id, tzo,
             cache_read, cache_create_5m, cache_create_1h))
        c.commit()


def test_records_and_summarizes_savings():
    with tempfile.TemporaryDirectory() as d:
        m = Metrics(db_path=os.path.join(d, "m.db"))
        # 8 cheap requests that would otherwise have run on opus.
        for _ in range(8):
            m.record(tier="haiku", model="h", original_model="opus", requested_tier="opus",
                     reason="simple", in_tokens=1000, out_tokens=500)
        m.record(tier="opus", model="o", original_model="opus", requested_tier="opus",
                 reason="hard", in_tokens=1000, out_tokens=500)
        s = m.summary()
        assert s["total"] == 9
        assert s["by_tier"]["haiku"]["count"] == 8
        assert s["downgrade_rate"] > 80          # most requests were downgraded
        assert s["est_savings_pct"] > 0          # cheaper tiers => positive savings
        assert len(s["recent"]) == 9


def test_summary_scopes_to_a_single_session():
    with tempfile.TemporaryDirectory() as d:
        m = Metrics(db_path=os.path.join(d, "m.db"))
        # Two concurrent chats routing through the same gateway.
        # Model ids must be REAL catalog ids: pricing fails closed, so a placeholder
        # like "h"/"opus" is unpriceable and every dollar figure collapses to 0.
        for _ in range(5):
            m.record(tier="haiku", model="claude-haiku-4-5", original_model="claude-opus-5",
                     requested_tier="opus", reason="simple",
                     in_tokens=1000, out_tokens=500, session="chatA")
        for _ in range(2):
            m.record(tier="opus", model="claude-opus-5", original_model="claude-opus-5",
                     requested_tier="opus", reason="hard",
                     in_tokens=1000, out_tokens=500, session="chatB")
        # Global view sees everything…
        assert m.summary()["total"] == 7
        # …but the tagline asks for one chat and must get ONLY that chat.
        a = m.summary(session="chatA")
        assert a["total"] == 5
        assert a["by_tier"]["haiku"]["count"] == 5
        assert "opus" not in a["by_tier"]
        assert a["dollars"]["saved"] > 0
        b = m.summary(session="chatB")
        assert b["total"] == 2
        assert "haiku" not in b["by_tier"]
        # An unknown session is empty, never a cross-chat leak.
        assert m.summary(session="ghost")["total"] == 0


def test_none_vs_empty_session_semantics():
    # None = no filter (whole ledger, e.g. the dashboard); "" = a real value that scopes
    # to the empty-session rows and must NOT silently fall back to the whole ledger.
    with tempfile.TemporaryDirectory() as d:
        m = Metrics(db_path=os.path.join(d, "m.db"))
        for _ in range(3):
            m.record(tier="haiku", model="h", original_model="opus", requested_tier="opus",
                     reason="s", in_tokens=1000, out_tokens=500, session="chatA")
        m.record(tier="opus", model="o", original_model="opus", requested_tier="opus",
                 reason="h", in_tokens=1000, out_tokens=500)  # session defaults to ""
        assert m.summary()["total"] == 4              # None → whole ledger
        assert m.summary(session=None)["total"] == 4
        assert m.summary(session="")["total"] == 1    # "" → only the empty-session row
        assert m.summary(session="chatA")["total"] == 3


def test_saved_uses_the_served_model_not_a_tier_representative():
    """The routed leg is priced at the model actually served.

    This used to call estimate_call(original_model, ..., tier), which priced the
    routed leg at the FAMILY'S REPRESENTATIVE for that tier rather than at the
    `model` column record() already writes. Requesting claude-opus-5 and serving
    claude-sonnet-4-5 over 1M/1M reported $18.00 saved when the truth is $12.00 --
    a 50% over-report, on the one path whose figure prints with no "about" hedge.
    """
    with tempfile.TemporaryDirectory() as d:
        m = Metrics(db_path=os.path.join(d, "m.db"))
        m.record(tier="sonnet", model="claude-sonnet-4-5", original_model="claude-opus-5",
                 requested_tier="opus", reason="s",
                 in_tokens=1_000_000, out_tokens=1_000_000, session="c")
        s = m.summary(session="c")
        # opus-5 = 5 + 25 = $30 ; sonnet-4-5 = 3 + 15 = $18 ; saved = $12.00, not $18.00.
        assert abs(s["dollars"]["saved"] - 12.0) < 1e-6, s["dollars"]
        assert abs(s["dollars"]["spent"] - 18.0) < 1e-6, s["dollars"]
        # The tagline names models, so the summary must carry them.
        assert s["baseline_model"] == "claude-opus-5"
        assert s["downgraded_by_model"] == {"claude-sonnet-4-5": 1}
        assert s["upcharged_by_model"] == {}


def test_a_costlier_route_is_a_signed_negative_not_a_dropped_row():
    """Serving something pricier than requested must subtract, not silently vanish."""
    with tempfile.TemporaryDirectory() as d:
        m = Metrics(db_path=os.path.join(d, "m.db"))
        m.record(tier="opus", model="claude-fable-5", original_model="claude-opus-5",
                 requested_tier="opus", reason="s",
                 in_tokens=1_000_000, out_tokens=1_000_000, session="c")
        s = m.summary(session="c")
        # opus-5 = $30 baseline ; fable-5 = 10 + 50 = $60 served -> -$30.
        assert abs(s["dollars"]["saved"] + 30.0) < 1e-6, s["dollars"]
        assert abs(s["dollars"]["extra"] - 30.0) < 1e-6, s["dollars"]
        assert s["counts"]["models_upcharged"] == 1
        assert s["counts"]["models_changed"] == 0
        assert s["upcharged_by_model"] == {"claude-fable-5": 1}


def test_tokens_downgraded_is_reported():
    with tempfile.TemporaryDirectory() as d:
        m = Metrics(db_path=os.path.join(d, "m.db"))
        for _ in range(4):  # opus requested, routed to haiku → downgraded
            # Real catalog ids on BOTH legs: pricing fails closed, so a placeholder
            # served-model makes the row unpriceable and it claims nothing at all.
            m.record(tier="haiku", model="claude-haiku-4-5", original_model="claude-opus-4",
                     requested_tier="opus", reason="s", in_tokens=1000, out_tokens=500, session="c")
        s = m.summary(session="c")
        assert s["tokens"]["downgraded"] == 6000  # 4 rows * (1000+500)
        assert s["downgraded_by_tier"] == {"haiku": 4, "sonnet": 0, "opus": 0}


def test_a_purely_upcharged_chat_publishes_a_token_count():
    """THE LEDGER RATCHET, at its source.

    `tokens.downgraded` only accumulates on the `saved > 0` branch, so a chat that was
    PURELY an upcharge published `tokens.downgraded == 0` with a real negative
    `dollars.saved`. cli/src/peek/tagline.js feeds that number to `ledger.record()` as
    `tokensCredited`, and ledger.record() gates on `tokens > 0` (cli/src/peek/ledger.js)
    -- so the entire chat was a no-op against the lifetime total and the all-time figure
    could only ever move UP. Same shape as the whole-conversation routing ratchet and as
    `baselines.highest_tier` being clamped with max(0.0, ...); both were fixed by making
    the losing direction a first-class published figure, and so is this.
    """
    with tempfile.TemporaryDirectory() as d:
        m = Metrics(db_path=os.path.join(d, "m.db"))
        m.record(tier="opus", model="claude-fable-5", original_model="claude-opus-5",
                 requested_tier="opus", reason="s",
                 in_tokens=1_000_000, out_tokens=1_000_000, session="c")
        s = m.summary(session="c")
        # opus-5 = $30 baseline ; fable-5 = $60 served -> -$30. The MONEY was always
        # right; it was the token count that stranded it.
        assert abs(s["dollars"]["saved"] + 30.0) < 1e-6, s["dollars"]
        assert s["counts"]["models_upcharged"] == 1
        # The direction that used to be publishable...
        assert s["tokens"]["downgraded"] == 0
        # ...and the one that was not.
        assert s["tokens"]["upcharged"] == 2_000_000
        # THE PROPERTY A `tokens > 0` GATE DOWNSTREAM ACTUALLY NEEDS: a chat with a real
        # signed dollar figure must publish a non-zero token count in SOME direction, or
        # it cannot reach a lifetime total at all.
        assert s["dollars"]["saved"] != 0.0
        assert s["tokens"]["downgraded"] + s["tokens"]["upcharged"] > 0


def test_downgraded_and_upcharged_tokens_are_not_netted_against_each_other():
    """THE SIGN HAS TO SURVIVE THE PUBLICATION, not just the arithmetic.

    A single netted token count would zero out a chat whose downgrades and upcharges
    happen to balance -- reinstating the same `tokens > 0` gate one level up, and doing
    it as a suppression inside the math where no reader can see it. Two non-negative
    counts keep the DIRECTION in the key name while `dollars.saved` keeps the SIGN.

    Constructed so the two directions carry IDENTICAL token counts: a netted
    implementation reads 0 here and both assertions below fail.
    """
    with tempfile.TemporaryDirectory() as d:
        m = Metrics(db_path=os.path.join(d, "m.db"))
        m.record(tier="haiku", model="claude-haiku-4-5", original_model="claude-opus-5",
                 requested_tier="opus", reason="down",
                 in_tokens=1_000_000, out_tokens=1_000_000, session="c")
        m.record(tier="opus", model="claude-fable-5", original_model="claude-opus-5",
                 requested_tier="opus", reason="up",
                 in_tokens=1_000_000, out_tokens=1_000_000, session="c")
        s = m.summary(session="c")
        assert s["tokens"]["downgraded"] == 2_000_000
        assert s["tokens"]["upcharged"] == 2_000_000
        # opus-5 $30 vs haiku-4-5 $6 = +$24 ; opus-5 $30 vs fable-5 $60 = -$30 -> -$6.
        assert abs(s["dollars"]["saved"] + 6.0) < 1e-6, s["dollars"]
        assert s["counts"]["models_changed"] == 1
        assert s["counts"]["models_upcharged"] == 1


def test_tokens_priced_covers_exactly_the_rows_the_dollars_cover():
    """THE POPULATION THE SPEND SENTENCE NEEDED AND COULD NOT GET.

    The tagline pairs a token count with a dollar figure. Its only token source was
    `by_tier` -- an UNBOUNDED `GROUP BY` over every row in the session -- while
    `dollars.spent` covers only `counts.priced` of them, so the two halves of one
    sentence described different populations and `populationNote()` in
    cli/src/peek/tagline.js had to LABEL the mismatch ("the token count covers all N
    calls, the dollar figure only the M that could be priced"). Labelling is right when a
    figure is genuinely unavailable. This one was available and simply unpublished.

    Same six-row fixture as the reconciliation invariant above, so the two figures are
    pinned against the SAME population: 2 priceable, 1 unpriceable served model, 1
    estimated usage, 1 non-2xx, 1 cold-start-after-a-switch.
    """
    ts = datetime(2026, 8, 20, 12, 0, tzinfo=timezone.utc).timestamp()
    with tempfile.TemporaryDirectory() as d:
        path = os.path.join(d, "m.db")
        m = Metrics(db_path=path)
        insert_row(path, ts=ts, tzo=0, request_id="p1")            # 1M + 1M
        insert_row(path, ts=ts, tzo=0, request_id="p2")            # 1M + 1M
        insert_row(path, ts=ts, tzo=0, served="llama-4-maverick", request_id="u1")
        insert_row(path, ts=ts, tzo=0, usage_source="estimate", request_id="e1")
        insert_row(path, ts=ts, tzo=0, status=529, request_id="n1")
        insert_row(path, ts=ts, tzo=0, served="claude-haiku-4-5", request_id="c1",
                   in_tok=0, out_tok=1000, cache_read=0, cache_create_5m=200_000)

        s = m.summary(session="c")
        assert s["counts"]["priced"] == 2
        # Exactly the two priced rows: 2 x (1M + 1M).
        assert s["tokens"]["priced"] == 4_000_000, s["tokens"]

        # THE TWO POPULATIONS REALLY DO DIFFER, or this test proves nothing. `by_tier` is
        # the number the tagline was forced to use, and it is 2.5x larger.
        by_tier_tokens = sum(v["in_tokens"] + v["out_tokens"]
                             for v in s["by_tier"].values())
        assert by_tier_tokens == 10_001_000, s["by_tier"]
        assert s["tokens"]["priced"] < by_tier_tokens
        # ...and the published token count belongs to the published dollars: $12 each at
        # 2026-08-20 over 2M tokens each.
        assert abs(s["dollars"]["spent"] - 24.0) < 1e-6, s["dollars"]


def test_tokens_priced_tracks_every_exclusion_reason():
    """One row per exclusion reason, added one at a time: `tokens.priced` must fall to
    zero alongside `counts.priced`. A figure that kept counting tokens for a row the
    dollars had dropped would be the mismatch again, only now with a key name claiming
    otherwise -- which is worse than the label it replaces."""
    ts = datetime(2026, 8, 20, 12, 0, tzinfo=timezone.utc).timestamp()
    for kwargs in ({"served": "llama-4-maverick"},          # model_not_in_catalog
                   {"usage_source": "estimate"},            # estimated_usage
                   {"status": 529},                         # non_2xx
                   {"served": "claude-haiku-4-5", "in_tok": 0, "out_tok": 1000,
                    "cache_read": 0, "cache_create_5m": 200_000}):  # indeterminate
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "m.db")
            m = Metrics(db_path=path)
            insert_row(path, ts=ts, tzo=0, request_id="only", **kwargs)
            s = m.summary(session="c")
            assert s["counts"]["priced"] == 0, kwargs
            assert s["tokens"]["priced"] == 0, (kwargs, s["tokens"])
            assert s["dollars"]["spent"] == 0.0, kwargs
        # An UNDATABLE row is the fifth reason and needs a ts the read path can date
        # but whose offset cannot be reconstructed; it is already covered by
        # test_one_undatable_row_does_not_take_down_the_whole_audit_log.


def test_tokens_priced_is_null_not_zero_when_pricing_is_unavailable(monkeypatch):
    """There is no priced population without pricing, and `0` would read as "this
    session ran no tokens" -- a claim, where None is the honest absence of one. Same rule
    the `tzo` column follows: a missing value is never rendered as a plausible number.

    The dollars in that configuration are the legacy tier-weight ESTIMATE over `by_tier`,
    and `catalog.priced` already says so, so a consumer has both signals.
    """
    with tempfile.TemporaryDirectory() as d:
        m = Metrics(db_path=os.path.join(d, "m.db"))
        m.record(tier="haiku", model="claude-haiku-4-5", original_model="claude-opus-5",
                 requested_tier="opus", reason="s",
                 in_tokens=1000, out_tokens=500, session="c")
        assert m.summary(session="c")["tokens"]["priced"] == 1500
        monkeypatch.setattr(metrics_mod, "_PRICING", False)
        s = m.summary(session="c")
        assert s["tokens"]["priced"] is None, s["tokens"]
        assert s["catalog"]["priced"] is False
        # The other two token figures are real counters and stay integers; only the
        # population-scoped one has no answer to give.
        assert s["tokens"]["downgraded"] == 0
        assert s["tokens"]["upcharged"] == 0


def test_old_db_without_session_column_still_records():
    # A metrics.db created before the `session` column must migrate + accept records.
    import sqlite3
    with tempfile.TemporaryDirectory() as d:
        path = os.path.join(d, "legacy.db")
        con = sqlite3.connect(path)
        con.execute(
            "CREATE TABLE decisions (ts REAL, tier TEXT, model TEXT, original_model TEXT,"
            " requested_tier TEXT, reason TEXT, source TEXT, in_tokens INTEGER,"
            " out_tokens INTEGER, status INTEGER)")
        con.commit(); con.close()
        m = Metrics(db_path=path)  # __init__ runs the additive ALTERs
        m.record(tier="haiku", model="h", original_model="opus", requested_tier="opus",
                 reason="simple", in_tokens=10, out_tokens=5, session="chatX")
        assert m.summary(session="chatX")["total"] == 1


def test_cache_split_reaches_the_dollar_figure():
    """A cache-read-heavy row must not be priced as if every input token were fresh.

    The decisions table used to carry only in_tokens/out_tokens, so the gateway priced
    all input at the FRESH rate. Anthropic bills a cache read at 0.1x input and a
    1-hour cache write at 2x, and Claude Code writes 1-hour entries -- so the gateway's
    unhedged dollar figures were computed from a minority of the real billing shape.
    """
    with tempfile.TemporaryDirectory() as d:
        m = Metrics(db_path=os.path.join(d, "m.db"))
        # 1M cache-read + 1M fresh out, on Opus 5 ($5 in / $25 out, read = 0.1 * 5 = $0.50).
        m.record(tier="opus", model="claude-opus-5", original_model="claude-opus-5",
                 requested_tier="opus", reason="s", in_tokens=0, out_tokens=1_000_000,
                 cache_read=1_000_000, session="c")
        s = m.summary(session="c")
        # 1M read @ $0.50 + 1M out @ $25 = $25.50 -- NOT $30 (which is the all-fresh price).
        assert abs(s["dollars"]["spent"] - 25.5) < 1e-6, s["dollars"]

        # A 1-hour cache WRITE bills at 2x input, which is more than fresh.
        m2 = Metrics(db_path=os.path.join(d, "m2.db"))
        m2.record(tier="opus", model="claude-opus-5", original_model="claude-opus-5",
                  requested_tier="opus", reason="s", in_tokens=0, out_tokens=0,
                  cache_create_1h=1_000_000, session="c")
        s2 = m2.summary(session="c")
        assert abs(s2["dollars"]["spent"] - 10.0) < 1e-6, s2["dollars"]  # 2 * $5


def test_old_rows_without_cache_columns_still_price():
    """The migration is additive; pre-existing rows read as 0 rather than NULL-poisoning."""
    with tempfile.TemporaryDirectory() as d:
        path = os.path.join(d, "m.db")
        m = Metrics(db_path=path)
        # Simulate a legacy row: insert without the cache columns at all.
        import sqlite3
        with sqlite3.connect(path) as c:
            c.execute(
                "INSERT INTO decisions (ts, tier, model, original_model, requested_tier, "
                "reason, source, in_tokens, out_tokens, status, session) "
                "VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                (time.time(), "sonnet", "claude-sonnet-4-5", "claude-opus-5", "opus",
                 "legacy", "t", 1_000_000, 1_000_000, 200, "c"))
            c.commit()
        s = m.summary(session="c")
        assert abs(s["dollars"]["spent"] - 18.0) < 1e-6, s["dollars"]
        assert abs(s["dollars"]["saved"] - 12.0) < 1e-6, s["dollars"]


# ---------------------------------------------------------------------------
# ONE TIME FRAME: /logs and /metrics price at the row's own local day
# ---------------------------------------------------------------------------

def test_the_two_frames_really_do_disagree_on_this_instant():
    """Guard the guard: if the catalog window ever moves, the tests below stop testing
    anything and would still pass. Assert the divergence exists before relying on it."""
    assert pricing.cost_of_model("gemini-3.8-flash", 1_000_000, 1_000_000,
                                 at="2026-08-31") == 9.0     # list 1.5 / 7.5
    assert pricing.cost_of_model("gemini-3.8-flash", 1_000_000, 1_000_000,
                                 at="2026-09-01") == 4.5     # promo .75 / 3.75
    assert periods.pday_of(PROMO_EDGE_TS * 1000, PROMO_EDGE_TZO) == "2026-08-31"
    assert periods.pday_of(PROMO_EDGE_TS * 1000, 0) == "2026-09-01"


def test_logs_prices_at_the_rows_local_day_not_the_utc_day():
    """ITEM-4. `/logs` used to price at metrics._day(ts) -- the UTC calendar date --
    while store.derive_row priced at pday. This row is 2026-08-31 locally and
    2026-09-01 in UTC, so the old frame applied Gemini's intro rate ($4.50) instead of
    the local-day list rate ($9.00) and over-reported saving on a $22 baseline."""
    with tempfile.TemporaryDirectory() as d:
        path = os.path.join(d, "m.db")
        m = Metrics(db_path=path)
        insert_row(path, ts=PROMO_EDGE_TS, tzo=PROMO_EDGE_TZO,
                   served="gemini-3.8-flash", base="gemini-3.1-pro")
        row = m.logs(session="c")["rows"][0]
        assert row["pday"] == "2026-08-31"
        assert row["tzo"] == PROMO_EDGE_TZO
        assert abs(row["actual_cost"] - 9.0) < 1e-6, row       # NOT 4.5 (the UTC frame)
        assert abs(row["original_cost"] - 22.0) < 1e-6, row
        assert abs(row["savings"] - 13.0) < 1e-6, row


def test_summary_prices_at_the_rows_local_day_not_the_utc_day():
    """ITEM-4, the aggregate half. summary() passed the same UTC date to cost_of_model,
    so the dashboard's headline dollars carried the identical error."""
    with tempfile.TemporaryDirectory() as d:
        path = os.path.join(d, "m.db")
        m = Metrics(db_path=path)
        insert_row(path, ts=PROMO_EDGE_TS, tzo=PROMO_EDGE_TZO,
                   served="gemini-3.8-flash", base="gemini-3.1-pro")
        s = m.summary(session="c")
        assert abs(s["dollars"]["spent"] - 9.0) < 1e-6, s["dollars"]
        assert abs(s["dollars"]["saved"] - 13.0) < 1e-6, s["dollars"]


def test_a_stored_offset_beats_the_machines_current_zone():
    """ITEM-5. The offset is FROZEN on the row, so a machine that has since moved
    timezone cannot restate the price date of a call it already recorded.

    +330 (Asia/Kolkata) is used deliberately: it is a half-hour zone, so any
    hour-based shortcut gets it wrong.

    The zone is PINNED rather than assumed. The final assertion used to encode the host
    zone as a precondition ("no CI host sits at +05:30"), and on a host at Asia/Kolkata
    the test hard-failed on correct code: TZ=Asia/Kolkata gave 1 failed, 182 passed on
    the unmodified implementation. Pinning turns that precondition into a controlled
    fact, and the != 330 assertion stays as a genuine invariant of the pinned zone."""
    ts = datetime(2026, 8, 31, 20, 0, tzinfo=timezone.utc).timestamp()
    with pinned_zone(), tempfile.TemporaryDirectory() as d:
        path = os.path.join(d, "m.db")
        m = Metrics(db_path=path)
        insert_row(path, ts=ts, tzo=330,
                   served="gemini-3.8-flash", base="gemini-3.1-pro")
        row = m.logs(session="c")["rows"][0]
        # 20:00Z + 05:30 = 01:30 on 2026-09-01 local -> the promo has begun for this row.
        assert row["tzo"] == 330
        assert row["pday"] == "2026-09-01"
        assert abs(row["actual_cost"] - 4.5) < 1e-6, row
        # The pinned machine is at -420 for this instant, so the stored +330 provably
        # came from the ROW and not from a reconstruction.
        assert periods.local_offset_minutes(ts * 1000) == PINNED_SUMMER_OFFSET
        assert periods.local_offset_minutes(ts * 1000) != 330


def test_a_legacy_row_with_no_offset_is_reconstructed_never_read_as_utc():
    """tzo IS NULL is a real state: nobody recorded an offset for that call. It is
    reconstructed with periods.local_offset_minutes -- the SAME helper reporting.py
    falls back to -- and never silently read as 0/UTC, which would be a claim.

    The zone is PINNED, so the expectation is a NUMBER this test supplies rather than
    whatever the host reports. Read from the host, the expectation is 0 on a UTC runner
    -- byte-identical to the bug -- and the assertion proves nothing."""
    ts = PROMO_EDGE_TS
    with pinned_zone(), tempfile.TemporaryDirectory() as d:
        path = os.path.join(d, "m.db")
        m = Metrics(db_path=path)
        insert_row(path, ts=ts, tzo=None,
                   served="gemini-3.8-flash", base="gemini-3.1-pro")
        with sqlite3.connect(path) as c:
            stored = c.execute("SELECT tzo FROM decisions").fetchone()[0]
        assert stored is None, "the migration must not backfill a fabricated offset"
        expected = periods.local_offset_minutes(ts * 1000)
        assert expected == PINNED_SUMMER_OFFSET   # -420, provably NOT 0
        row = m.logs(session="c")["rows"][0]
        assert row["tzo"] == expected
        assert row["pday"] == periods.pday_of(ts * 1000, expected)
        # The two answers are DIFFERENT DAYS and DIFFERENT DOLLARS, which is what makes
        # this test bite: reconstructed -> 2026-08-31 (list, $9); read as UTC ->
        # 2026-09-01 (promo live, $4.50).
        assert row["pday"] == "2026-08-31"
        assert periods.pday_of(ts * 1000, 0) == "2026-09-01"
        assert abs(row["actual_cost"] - 9.0) < 1e-6, row


def test_record_freezes_the_offset_at_the_rows_own_instant_not_at_now():
    """ITEM-5, the write side. record() accepts an explicit ts= (backfill, replay), and
    the offset stored must be the one in force AT THAT INSTANT. Resolving at "now"
    would let a DST transition restate history twice a year.

    The zone is PINNED to a DST-observing one, so the DST assertion is UNCONDITIONAL.
    It used to be wrapped in `if winter_offset != summer_offset:` and therefore
    self-disabled on a fixed-offset host -- including a UTC CI runner, where resolving
    at time.time() and resolving at the row's instant give the same 0 and the test
    passes against the bug.
    """
    winter = datetime(2026, 1, 15, 18, 0, tzinfo=timezone.utc).timestamp()
    summer = datetime(2026, 7, 15, 18, 0, tzinfo=timezone.utc).timestamp()
    with pinned_zone(), tempfile.TemporaryDirectory() as d:
        path = os.path.join(d, "m.db")
        m = Metrics(db_path=path)
        for i, ts in ((1, winter), (2, summer)):
            m.record(tier="sonnet", model="claude-sonnet-5",
                     original_model="claude-opus-5", requested_tier="opus", reason="s",
                     in_tokens=10, out_tokens=5, status=200, usage_source="body",
                     session="c", request_id=f"req_freeze_{i}", ts=ts)
        with sqlite3.connect(path) as c:
            got = dict(c.execute("SELECT ts, tzo FROM decisions").fetchall())
        # The explicit ts= is honoured verbatim -- not replaced by time.time().
        assert set(got) == {winter, summer}
        # Literal expectations, supplied by this test, not read back from the host.
        assert got[winter] == PINNED_WINTER_OFFSET
        assert got[summer] == PINNED_SUMMER_OFFSET
        assert got[winter] != got[summer]
        # And they match the shared reconstruction helper at those same instants.
        assert got[winter] == periods.local_offset_minutes(winter * 1000)
        assert got[summer] == periods.local_offset_minutes(summer * 1000)


# ---------------------------------------------------------------------------
# TOTALITY: one undatable row is a counted exclusion, never an outage
# ---------------------------------------------------------------------------

# metrics.db stores SECONDS. This is a MILLISECOND value -- the unit periods.js and the
# event store use -- so it lands in year 55840, which datetime cannot represent.
UNIT_SLIP_TS = 1700000000000.0


def test_pday_of_is_total_and_never_raises_on_an_unrepresentable_instant():
    """periods.pday_of is annotated `-> str | None` and every caller treats it as total.
    It briefly called datetime.utcfromtimestamp unguarded, so an out-of-range instant
    raised straight out of Metrics.logs / Metrics.summary / gateway_row_to_event and
    500'd /logs, /metrics, /api/v1/logs, /api/v1/reports/* and /api/v1/export -- the
    whole audit log, for one poisoned row."""
    assert periods.pday_of(UNIT_SLIP_TS * 1000.0, 0) is None
    assert periods.pday_of(UNIT_SLIP_TS * 1000.0, -420) is None
    assert periods.pday_of(-1e18, 0) is None
    assert periods.pday_of(float("nan"), 0) is None
    assert periods.pday_of(float("inf"), 0) is None
    assert periods.pday_of("not-a-number", 0) is None
    # ...and it still answers for everything it CAN represent.
    assert periods.pday_of(PROMO_EDGE_TS * 1000, PROMO_EDGE_TZO) == "2026-08-31"


def test_a_pday_year_is_always_four_digits_on_every_libc():
    """A `pday` is a PRICE DATE -- the key rows are bucketed, sorted and range-compared
    by -- so its year must be four digits ALWAYS. `periods.js::pdayOf` fixes that
    contract literally, ending `${String(y).padStart(4, '0')}-${m}-${d}`.

    `periods.py::pday_of` rendered it with `strftime("%Y-%m-%d")` instead, and `%Y`
    zero-padding for years < 1000 is a property of the platform's C library, not of
    Python: BSD/macOS libc pads, glibc does not. Every session before this one validated
    on macOS, so the drift was invisible until `check-period-parity.js` ran on
    `ubuntu-latest` for the first time and reported `138 of 2097 disagree` -- JS
    '0001-01-01' against Python '1-01-01'. Every Linux host runs the unpadded form,
    INCLUDING the gateway's own Docker container.

    HONEST NOTE about what this test can and cannot watch fail, because a test claiming
    more than it does is the defect this file exists to prevent: on BSD libc a reverted
    `strftime("%Y-%m-%d")` produces these same padded strings and this test still passes.
    It cannot fail on a Mac, because the bug does not exist on a Mac. It is a GLIBC
    detector, and the Linux lane of `ci.yml` is where it earns its place -- alongside
    `test_a_reconstructed_offset_is_refused_outside_the_calendar`, whose
    `== "0001-01-01"` had been asserting this contract all along and was simply never
    executed on a platform that could break it.
    """
    # The first representable instant, across the reconstruction path (`tzo` absent) and
    # the explicit path, east and west. All four are year 1.
    for tzo in (0, 330, -480, None):
        got = periods.pday_of(periods.CAL_MIN_MS, tzo)
        if got is None:              # the reconstruction path may refuse; that is its
            continue                 # documented answer and a different test's subject
        assert got == "0001-01-01", f"tzo={tzo!r} rendered an unpadded year: {got!r}"

    # The whole sub-1000 range, where the two libcs differ, plus the first year they
    # agree on -- so a regression cannot hide in the boundary.
    for ms, want in ((-62135596800000, "0001-01-01"),      # year 1
                     (-61851600000000, "0010-01-01"),      # year 10
                     (-59011459200000, "0100-01-01"),      # year 100
                     (-30641760000000, "0999-01-01"),      # year 999
                     (-30610224000000, "1000-01-01")):     # year 1000 -- libcs agree
        assert periods.pday_of(ms, 0) == want

    # Structural, not just value-equal: ten characters, YYYY-MM-DD, for every one of them.
    for ms in (-62135596800000, -59011459200000, 0, 1788220800000):
        day = periods.pday_of(ms, 0)
        assert day is not None and len(day) == 10 and day[4] == "-" and day[7] == "-"

    # The same `%Y` hazard, same file: `local_bounds_label` is written into the export
    # header as `period_bounds_label` from the REQUEST's own bounds, so a caller can
    # reach year < 1000 there too, and an export header whose stated job is to make the
    # export reproducible must not depend on which libc rendered it.
    label = periods.local_bounds_label(periods.CAL_MIN_MS, periods.CAL_MIN_MS, "UTC")
    assert label.startswith("0001-01-01 00:00"), label


def test_one_undatable_row_does_not_take_down_the_whole_audit_log():
    """The row is UNPRICEABLE and VISIBLY COUNTED. Every other row keeps its dollars."""
    with tempfile.TemporaryDirectory() as d:
        path = os.path.join(d, "m.db")
        m = Metrics(db_path=path)
        insert_row(path, ts=PROMO_EDGE_TS, tzo=PROMO_EDGE_TZO, request_id="req_good")
        insert_row(path, ts=UNIT_SLIP_TS, tzo=0, request_id="req_poisoned")

        out = m.logs(session="c")          # must not raise
        assert out["total"] == 2
        poisoned = [r for r in out["rows"] if r["request_id"] == "req_poisoned"][0]
        good = [r for r in out["rows"] if r["request_id"] == "req_good"][0]
        # A labelled non-number, never $0.00.
        assert poisoned["pday"] is None
        assert poisoned["actual_cost"] is None
        assert poisoned["original_cost"] is None
        assert poisoned["savings"] is None
        # A DISTINCT reason: "we could not date it", not "we do not know the model".
        # And emphatically not a figure priced at today, which is what at=None would
        # have produced inside cost_of_model.
        assert poisoned["unpriced_reason"] == "undatable"
        # The healthy row is untouched.
        assert good["pday"] == "2026-08-31"
        assert abs(good["actual_cost"] - 12.0) < 1e-6

        s = m.summary(session="c")         # must not raise
        assert s["counts"]["examined"] == 2
        assert s["counts"]["unpriced"]["undatable"] == 1
        assert s["counts"]["unpriced"]["model_not_in_catalog"] == 0
        assert s["counts"]["priced"] == 1
        assert abs(s["dollars"]["spent"] - 12.0) < 1e-6, s["dollars"]


def test_record_refuses_a_timestamp_the_read_path_cannot_represent():
    """The write path must not accept what the read path cannot render. The refusal is
    VISIBLE (it raises at the call site) and COUNTED (`rejected_ts`), never a silent
    drop that shrinks the ledger with no trace."""
    with tempfile.TemporaryDirectory() as d:
        path = os.path.join(d, "m.db")
        m = Metrics(db_path=path)
        with pytest.raises(ValueError):
            m.record(tier="sonnet", model="claude-sonnet-5",
                     original_model="claude-opus-5", requested_tier="opus", reason="s",
                     in_tokens=10, out_tokens=5, status=200, usage_source="body",
                     session="c", request_id="req_slip", ts=UNIT_SLIP_TS)
        assert m.rejected_ts == 1
        with sqlite3.connect(path) as c:
            assert c.execute("SELECT COUNT(*) FROM decisions").fetchone()[0] == 0
        # A legitimate backfill still writes.
        m.record(tier="sonnet", model="claude-sonnet-5",
                 original_model="claude-opus-5", requested_tier="opus", reason="s",
                 in_tokens=10, out_tokens=5, status=200, usage_source="body",
                 session="c", request_id="req_ok", ts=PROMO_EDGE_TS)
        assert m.rejected_ts == 1
        assert m.summary(session="c")["total"] == 1


# ---------------------------------------------------------------------------
# An unpriceable row claims NOTHING -- and the two figures reconcile
# ---------------------------------------------------------------------------

def test_an_unpriceable_served_model_never_borrows_the_requested_models_rate():
    """The served model is absent from the catalog, so NO dollar may be claimed for this
    row -- not at the requested model's rate, and above all not at TODAY's rate.

    The old fallback booked `estimate_call(original_model, ...)["new_cost"]` into
    dollars.spent. Both estimate_call and is_priceable resolve inside resolve_model at
    pricing.today_utc(), so a dated row could be priced on the wrong side of a model's
    promotional window. And /logs reported actual_cost=None for the very same call.
    """
    ts = datetime(2026, 9, 5, 12, 0, tzinfo=timezone.utc).timestamp()
    with tempfile.TemporaryDirectory() as d:
        path = os.path.join(d, "m.db")
        m = Metrics(db_path=path)
        insert_row(path, ts=ts, tzo=0, served="llama-4-maverick",
                   base="gemini-3.8-flash", request_id="req_unpriceable")
        # The two frames genuinely disagree on this row, or the test proves nothing.
        assert pricing.cost_of_model("gemini-3.8-flash", 1e6, 1e6, at="2026-09-05") == 4.5
        assert pricing.cost_of_model("gemini-3.8-flash", 1e6, 1e6, at="2026-08-31") == 9.0
        assert not pricing.is_priceable("llama-4-maverick")

        s = m.summary(session="c")
        assert s["dollars"]["spent"] == 0.0, s["dollars"]
        assert s["dollars"]["saved"] == 0.0, s["dollars"]
        assert s["dollars"]["savings_pct"] == 0.0
        assert s["counts"]["unpriced"]["model_not_in_catalog"] == 1
        assert s["counts"]["priced"] == 0
        # ...and /logs already said exactly this about the same row.
        row = m.logs(session="c")["rows"][0]
        assert row["actual_cost"] is None
        assert row["unpriced_reason"] == "model_not_in_catalog"


def test_spent_covers_exactly_the_rows_counted_as_priced():
    """THE RECONCILIATION INVARIANT. Every examined row either contributes to the dollar
    accumulators or is counted in counts.unpriced -- never both, never neither. An
    exclusion that is counted but not actually excluded is worse than no count at all."""
    ts = datetime(2026, 8, 20, 12, 0, tzinfo=timezone.utc).timestamp()
    with tempfile.TemporaryDirectory() as d:
        path = os.path.join(d, "m.db")
        m = Metrics(db_path=path)
        # 2 priceable, 1 unpriceable served model, 1 estimated usage, 1 non-2xx,
        # 1 cold-start-after-a-switch whose counterfactual cache state is not derivable.
        insert_row(path, ts=ts, tzo=0, request_id="p1")
        insert_row(path, ts=ts, tzo=0, request_id="p2")
        insert_row(path, ts=ts, tzo=0, served="llama-4-maverick", request_id="u1")
        insert_row(path, ts=ts, tzo=0, usage_source="estimate", request_id="e1")
        insert_row(path, ts=ts, tzo=0, status=529, request_id="n1")
        insert_row(path, ts=ts, tzo=0, served="claude-haiku-4-5", request_id="c1",
                   in_tok=0, out_tok=1000, cache_read=0, cache_create_5m=200_000)

        s = m.summary(session="c")
        c = s["counts"]
        assert c["examined"] == 6
        assert c["unpriced"] == {"estimated_usage": 1, "non_2xx": 1,
                                 "model_not_in_catalog": 1, "undatable": 0,
                                 "cache_state_indeterminate": 1}
        assert c["priced"] == 2
        assert c["priced"] + c["unpriced_total"] == c["examined"]
        # Exactly the two priced rows are inside the dollars: sonnet-5 at 2026-08-20 is
        # $12 each, baseline opus-5 $30 each.
        assert abs(s["dollars"]["spent"] - 24.0) < 1e-6, s["dollars"]
        assert abs(s["dollars"]["saved"] - 36.0) < 1e-6, s["dollars"]
        # The per-period roll-up is fed by the same rows and must agree.
        assert s["periods"]["all"]["calls"] == c["priced"]
        assert abs(s["periods"]["all"]["spent"] - s["dollars"]["spent"]) < 1e-6


# ---------------------------------------------------------------------------
# THE COUNTERFACTUAL'S PROMPT-CACHE STATE
# ---------------------------------------------------------------------------
#
# Both legs of every subtraction in summary()/logs() are priced off ONE token split --
# the SERVED arm's. A model switch invalidates the prompt cache, so the served arm pays
# a cache CREATE for a prefix the un-switched baseline model may still have held and
# would merely have READ. Charging the baseline a CREATE for those tokens inflates it by
# the whole write/read spread, and the claimed saving with it.
#
# Rates in force on 2026-08-20, from model_prices.json:
#     claude-opus-5     in $5  out $25  cacheRead $0.50  cacheWrite $6.25
#     claude-haiku-4-5  in $1  out $5   cacheRead $0.10  cacheWrite $1.25
#
# The fixture row below (0 fresh in, 1k out, 200k written, nothing read, haiku served
# against an opus baseline) prices as:
#     spent                                          $0.255
#     baseline charged a CREATE  (what shipped)      $1.275  ->  claims +$1.020
#     baseline charged a READ    (un-switched)       $0.125  ->  implies -$0.130
# The two readings do not merely differ in size, they differ in SIGN, and nothing in the
# schema says which is true. Invariant 4: the row makes no claim and is labelled.

CACHE_TS = datetime(2026, 8, 20, 12, 0, tzinfo=timezone.utc).timestamp()


def test_a_cold_start_after_a_model_switch_withholds_the_counterfactual():
    with tempfile.TemporaryDirectory() as d:
        path = os.path.join(d, "m.db")
        m = Metrics(db_path=path)
        insert_row(path, ts=CACHE_TS, tzo=0, served="claude-haiku-4-5",
                   base="claude-opus-5", in_tok=0, out_tok=1000,
                   cache_read=0, cache_create_5m=200_000, request_id="cold1")

        # First prove the interval is real, and prove its DIRECTION, from pricing.py
        # itself rather than from a transcribed constant.
        spent = pricing.cost_of_model("claude-haiku-4-5", 0, 1000,
                                      cache_create_5m=200_000, at="2026-08-20")
        base_if_cold = pricing.cost_of_model("claude-opus-5", 0, 1000,
                                             cache_create_5m=200_000, at="2026-08-20")
        base_if_warm = pricing.cost_of_model("claude-opus-5", 0, 1000,
                                             cache_read=200_000, at="2026-08-20")
        assert abs(spent - 0.255) < 1e-9
        assert abs(base_if_cold - 1.275) < 1e-9
        assert abs(base_if_warm - 0.125) < 1e-9
        # DIRECTION, asserted explicitly: pricing the baseline on the served arm's split
        # can only move it UP. A write is never cheaper than a read anywhere in the
        # catalog, so the shipped bias was one-directional -- it never understated.
        assert base_if_cold > base_if_warm
        # ...and the interval STRADDLES ZERO. Not a rounding difference: the shipped code
        # books +$1.02 of savings on a call that may have cost the user $0.13.
        assert base_if_cold - spent > 0
        assert base_if_warm - spent < 0

        s = m.summary(session="c")
        c = s["counts"]
        assert c["examined"] == 1
        assert c["priced"] == 0
        assert c["unpriced"]["cache_state_indeterminate"] == 1
        # No dollar figure on the summary may carry it -- not saved, not spent, not the
        # per-period roll-up. A withheld row is not a $0.00 row.
        assert s["dollars"]["saved"] == 0.0 and s["dollars"]["spent"] == 0.0
        assert s["periods"]["all"]["calls"] == 0

        # /logs says the same thing about the same row, per cell. `actual_cost` is a
        # FACT -- the model that ran, priced at its own split -- and survives. The
        # COUNTERFACTUAL is what is unknowable, so it and the saving are withheld.
        row = m.logs(session="c")["rows"][0]
        assert abs(row["actual_cost"] - 0.255) < 1e-9
        assert row["original_cost"] is None
        assert row["savings"] is None
        assert row["unpriced_reason"] == "cache_state_indeterminate"


def test_a_warm_switched_call_keeps_its_credit():
    """An incremental cache write on an already-warm chain is NEW content that the
    baseline model would have had to create too, so the served split IS the
    counterfactual split and the existing pricing is exactly right.

    This is the over-correction guard. In a 22,481-row snapshot of the author's store
    (2026-08-07) withholding these rows would have deleted $156.03 of correctly-earned
    credit across the 3,301 rows of this shape -- the mirror-image fabrication of the one
    being fixed.
    """
    with tempfile.TemporaryDirectory() as d:
        path = os.path.join(d, "m.db")
        m = Metrics(db_path=path)
        insert_row(path, ts=CACHE_TS, tzo=0, served="claude-haiku-4-5",
                   base="claude-opus-5", in_tok=0, out_tok=1000,
                   cache_read=200_000, cache_create_5m=20_000, request_id="warm1")
        s = m.summary(session="c")
        assert s["counts"]["priced"] == 1
        assert s["counts"]["unpriced"]["cache_state_indeterminate"] == 0
        assert abs(s["dollars"]["spent"] - 0.05) < 1e-6, s["dollars"]
        assert abs(s["dollars"]["saved"] - 0.20) < 1e-6, s["dollars"]


def test_a_session_that_never_switches_model_is_unchanged_to_the_cent():
    """THE NO-OP GUARD. Nothing was switched, so nothing was invalidated: both arms are
    the same model on the same split and the saving is zero under EVERY cache
    assumption. A guard that fired here would manufacture an anti-saving on the 14,902
    un-switched eligible rows in the author's store.
    """
    with tempfile.TemporaryDirectory() as d:
        path = os.path.join(d, "m.db")
        m = Metrics(db_path=path)
        # The IDENTICAL cold 200k write as the withheld row above -- but served on the
        # baseline model, so there was no migration to mis-price.
        insert_row(path, ts=CACHE_TS, tzo=0, served="claude-opus-5",
                   base="claude-opus-5", in_tok=0, out_tok=1000,
                   cache_read=0, cache_create_5m=200_000, request_id="same1")
        s = m.summary(session="c")
        assert s["counts"]["priced"] == 1
        assert s["counts"]["unpriced"]["cache_state_indeterminate"] == 0
        assert abs(s["dollars"]["spent"] - 1.275) < 1e-6, s["dollars"]
        assert s["dollars"]["saved"] == 0.0, s["dollars"]
        row = m.logs(session="c")["rows"][0]
        assert abs(row["actual_cost"] - 1.275) < 1e-9
        assert abs(row["original_cost"] - 1.275) < 1e-9
        assert row["savings"] == 0.0
        assert row["unpriced_reason"] == ""


def test_the_cache_state_rule_is_identical_in_both_runtimes():
    """CROSS-RUNTIME PARITY for this rule specifically.

    ``metrics.py::_cache_state_indeterminate`` and
    ``cli/src/peek/derive.js::cacheStateIndeterminate`` decide which rows carry a
    publishable saving. Two readers that disagree here republish the same defect on one
    surface while the other withholds it -- and the divergence is silent, because each
    surface stays internally consistent. So BOTH are executed over the same case table
    and compared.

    NOT COVERED BY THIS GATE: ``gateway/app/store.py::derive_row``, the third reader of
    this question (over the event store rather than SQLite). It does not yet carry the
    rule. ``tests/test_store_parity.py`` diffs it against derive.js byte-for-byte and
    currently passes only because no row in ``cli/test/fixtures/golden-events.json``
    is a cold start after a switch -- every switched fixture row with a cache write also
    carries a cache read. That is luck, not coverage.
    """
    import json
    import shutil
    import subprocess
    from pathlib import Path

    node = shutil.which("node")
    if not node:
        pytest.skip("node is not on PATH -- the cross-runtime parity gate cannot run")
    # resolve() first: this directory is reached through the `gateway/` symlink, so a
    # relative walk from the unresolved path lands outside the repo.
    derive_js = (Path(__file__).resolve().parent.parents[3]
                 / "cli" / "src" / "peek" / "derive.js")
    assert derive_js.exists(), derive_js

    # served, base, cache_read, cache_create
    cases = [
        ("claude-haiku-4-5", "claude-opus-5", 0, 200_000),      # cold switch -> withhold
        ("claude-haiku-4-5", "claude-opus-5", 200_000, 20_000),  # warm switch -> price
        ("claude-haiku-4-5", "claude-opus-5", 1, 200_000),       # one read is still warm
        ("claude-haiku-4-5", "claude-opus-5", 0, 0),             # no cache at all
        ("claude-opus-5", "claude-opus-5", 0, 200_000),          # NO SWITCH -> price
        ("claude-opus-5", "", 0, 200_000),                       # no baseline
        ("", "claude-opus-5", 0, 200_000),                       # no served model
        ("claude-haiku-4-5", "claude-opus-5", 0, 1),             # smallest write
    ]
    harness = (
        "const d=require(process.argv[1]);"
        "const cs=JSON.parse(process.argv[2]);"
        "process.stdout.write(JSON.stringify("
        "cs.map(c=>d.cacheStateIndeterminate(c[0],c[1],c[2],c[3]))));"
    )
    proc = subprocess.run([node, "-e", harness, str(derive_js), json.dumps(cases)],
                          capture_output=True, text=True, timeout=120)
    assert proc.returncode == 0, proc.stderr
    js = json.loads(proc.stdout)
    py = [metrics_mod._cache_state_indeterminate(*c) for c in cases]
    assert js == py, f"cache-state rule diverged\n  node:   {js}\n  python: {py}"
    # A gate over a rule that never fires proves nothing: both answers must appear.
    assert True in py and False in py


# ---------------------------------------------------------------------------
# The all-frontier baseline: the row's own day, and a SIGNED difference
# ---------------------------------------------------------------------------

@contextlib.contextmanager
def promo_window_on(model_id: str, window: dict):
    """Transcribe a dated promotional window onto a catalog entry for the body of the
    test, then take it away again.

    Without this the `billed_top` assertion below CANNOT bite. No TOP representative in
    model_prices.json carries a dated window (the current window sits on Gemini 3.8
    Flash, a MID model), so `cost_of_model(top_rep, ..., at=<row day>)` and
    `cost_of_model(top_rep, ..., at=None)` return the SAME number and an assertion
    comparing them to each other is satisfied by the defect as readily as by the fix.
    The catalog has to be made to disagree with itself across dates before a date-frame
    claim can be substantiated at all.
    """
    entry = None
    for e in pricing.CATALOG:
        if pricing.canonical(e["id"]) == pricing.canonical(model_id):
            entry = e
            break
    assert entry is not None, f"{model_id} is not in the catalog"
    had = "window" in entry
    old = entry.get("window")
    entry["window"] = window
    try:
        yield
    finally:
        if had:
            entry["window"] = old
        else:
            entry.pop("window", None)


# A local calendar day that can NEVER be today -- the whole point of the test below is
# that the row's day and today's day price differently, so the row's day must be a date
# the clock cannot wander onto. 2019-06-15 11:00 for a machine seven hours west of UTC.
OLD_DAY = "2019-06-15"
OLD_DAY_TS = datetime(2019, 6, 15, 18, 0, tzinfo=timezone.utc).timestamp()
OLD_DAY_TZO = -420
# Deliberately unlike claude-opus-5-5's list sheet ($4 in / $20 out) so the two frames are
# tellable apart by inspection: 1M in + 1M out is $3.00 on promo and $24.00 at list.
OLD_DAY_PROMO = {"from": "2019-01-01", "until": "2019-12-31", "in": 1.0, "out": 2.0}


def test_the_top_representative_really_does_price_differently_on_the_two_days():
    """GUARD THE GUARD. If promo_window_on() ever stopped biting -- a renamed catalog
    field, a changed representative, a resolve_model that ignores `window` -- the test
    below would go back to comparing a number against itself and would pass against the
    defect it exists to catch. Prove the disagreement BEFORE relying on it."""
    rep = pricing.representative_for("anthropic", "opus")
    assert rep == "claude-opus-5-5", rep  # opus target since 2026-12-15
    with promo_window_on(rep, OLD_DAY_PROMO):
        on_day = pricing.cost_of_model(rep, 1_000_000, 1_000_000, at=OLD_DAY)
        at_today = pricing.cost_of_model(rep, 1_000_000, 1_000_000, at=None)
        today_explicit = pricing.cost_of_model(
            rep, 1_000_000, 1_000_000, at=pricing.today_utc())
        assert abs(on_day - 3.0) < 1e-9, on_day
        assert abs(at_today - 24.0) < 1e-9, at_today
        # at=None IS at=today_utc(): that identity is what makes the defect a date-frame
        # substitution rather than a rounding difference.
        assert at_today == today_explicit
        assert on_day != at_today
    # ...and the window is really gone again, so no later test inherits it.
    assert abs(pricing.cost_of_model(rep, 1_000_000, 1_000_000, at=OLD_DAY) - 24.0) < 1e-9


def test_billed_top_is_priced_at_the_rows_own_day_not_at_today():
    """`billed_top` used to go through pricing.cost_of(), which takes no `at` and always
    resolves at today_utc(). Passing the row's own day is not decorative: the moment a
    promotional window is transcribed onto a TOP representative, an `at=None` here
    restates every historical row's all-frontier baseline -- and therefore
    baselines.highest_tier -- at today's rates, with no code or data change to point at.

    So the catalog is made to carry exactly that window for the length of this test, and
    the row is dated inside it while today is outside it. The assertion then DEPENDS on
    `at`: it is $3.00 if the row is priced on its own day and $24.00 if it is priced at
    today, and no third answer is available.
    """
    rep = pricing.representative_for("anthropic", "opus")
    with tempfile.TemporaryDirectory() as d, promo_window_on(rep, OLD_DAY_PROMO):
        path = os.path.join(d, "m.db")
        m = Metrics(db_path=path)
        insert_row(path, ts=OLD_DAY_TS, tzo=OLD_DAY_TZO)
        s = m.summary(session="c")
        on_day = pricing.cost_of_model(rep, 1_000_000, 1_000_000, at=OLD_DAY)
        at_today = pricing.cost_of_model(rep, 1_000_000, 1_000_000, at=None)
        assert on_day is not None and at_today is not None
        assert on_day != at_today, "guard: the two frames must disagree"
        assert abs(s["dollars"]["billed_top"] - on_day) < 1e-6, s["dollars"]
        # State the negative explicitly. "equals the right number" and "is not the wrong
        # number" read the same only while the catalog cooperates.
        assert abs(s["dollars"]["billed_top"] - at_today) > 1e-6, s["dollars"]
        assert s["counts"]["billed_top_missing"] == 0


def test_billed_top_asks_pricing_for_the_rows_own_day():
    """The same claim again, from the other side: whatever the catalog happens to hold,
    the top-representative leg must be REQUESTED at the row's own local day. A behaviour
    assertion can only see a date frame the catalog makes visible; this one sees the
    argument itself, so it keeps biting on a day when no top rep is on promo."""
    rep = pricing.representative_for("anthropic", "opus")
    seen: list = []
    real = metrics_mod.cost_of_model

    def spy(model_id, *a, **kw):
        seen.append((model_id, a, kw.get("at")))
        return real(model_id, *a, **kw)

    # Two deliberate choices, both so that a call named `rep` at these tokens can ONLY be
    # the all-frontier leg:
    #  - tokens are NOT 1M/1M, because summary() also prices a fixed 1M-in/1M-out basket
    #    to RANK models for the tagline's "...instead of X" name (it orders models, it
    #    claims no dollar). That basket is now priced at the row's own day too -- see
    #    test_the_baseline_name_is_ranked_at_the_rows_own_day -- so the token amounts,
    #    not the `at`, are what tell the two legs apart;
    #  - the requested model is claude-opus-4-8, NOT the top representative itself, so the
    #    requested-leg call cannot stand in for a missing baseline call.
    with tempfile.TemporaryDirectory() as d:
        path = os.path.join(d, "m.db")
        m = Metrics(db_path=path)
        insert_row(path, ts=OLD_DAY_TS, tzo=OLD_DAY_TZO, base="claude-opus-4-8",
                   in_tok=2_000_000, out_tok=3_000_000)
        metrics_mod.cost_of_model = spy
        try:
            m.summary(session="c")
        finally:
            metrics_mod.cost_of_model = real
    billed_top_calls = [at for (mid, a, at) in seen
                        if mid == rep and a[:2] == (2_000_000, 3_000_000)]
    assert billed_top_calls == [OLD_DAY], seen


def test_highest_tier_baseline_keeps_its_sign():
    """A period in which Cheaper spent MORE than the all-frontier baseline must READ as
    negative. `round(max(0.0, billed_top - spent), 4)` suppressed that in the ARITHMETIC,
    so an overspend was indistinguishable from a measured $0.00."""
    with tempfile.TemporaryDirectory() as d:
        path = os.path.join(d, "m.db")
        m = Metrics(db_path=path)
        # claude-fable-5 (10 in / 50 out) costs MORE than the opus top representative.
        insert_row(path, ts=PROMO_EDGE_TS, tzo=PROMO_EDGE_TZO,
                   served="claude-fable-5", base="claude-opus-5")
        s = m.summary(session="c")
        assert s["dollars"]["spent"] > s["dollars"]["billed_top"], s["dollars"]
        assert s["baselines"]["highest_tier"] < 0, s["baselines"]
        assert abs(s["baselines"]["highest_tier"]
                   - (s["dollars"]["billed_top"] - s["dollars"]["spent"])) < 1e-4


# The all-frontier leg is priced on the SAME token classes as `spent` and the
# requested-model baseline: fresh, cache read, cache write 5m, cache write 1h.
# Rates are the catalog's (claude-opus-5-5 is the anthropic top-tier representative,
# claude-sonnet-5 the served model), written out by hand below, per million tokens:
#   opus-5-5   in 4,  out 20, cache read 0.2, write5m 5,   write1h 8
#   sonnet-5   in 2,  out 10, cache read 0.2, write5m 2.5, write1h 4
CACHE_ROW = dict(in_tok=100_000, out_tok=50_000, cache_read=2_000_000,
                 cache_create_5m=300_000, cache_create_1h=100_000)


def test_all_frontier_prices_cache_tokens_like_the_other_baselines():
    """Known answer with cache tokens. spent = 0.1*2 + 0.05*10 + 2*0.2 + 0.3*2.5 +
    0.1*4 = 2.25. billed_top = 0.1*4 + 0.05*20 + 2*0.2 + 0.3*5 + 0.1*8 = 4.10, so
    highest_tier = +1.85. Priced on fresh tokens only (the defect) billed_top is 1.40 and
    the baseline reads -0.85: "you spent more than all-frontier" about a call that
    Cheaper made cheaper."""
    with tempfile.TemporaryDirectory() as d:
        path = os.path.join(d, "m.db")
        m = Metrics(db_path=path)
        insert_row(path, ts=PROMO_EDGE_TS, tzo=PROMO_EDGE_TZO, served="claude-sonnet-5",
                   base="claude-opus-5", **CACHE_ROW)
        s = m.summary(session="c")
        assert s["counts"]["priced"] == 1 and s["counts"]["billed_top_missing"] == 0
        assert abs(s["dollars"]["spent"] - 2.25) < 1e-6, s["dollars"]
        assert abs(s["dollars"]["billed_top"] - 4.10) < 1e-6, s["dollars"]
        assert abs(s["baselines"]["highest_tier"] - 1.85) < 1e-4, s["baselines"]
        # The three baselines now share one basis: the requested model (opus-5, dearer
        # than the representative) saves at least as much as all-frontier does.
        assert s["baselines"]["highest_tier"] > 0


def test_all_frontier_saving_is_never_negative_when_every_call_was_cheaper_than_top():
    """Property: every row served by a model no dearer than the top representative on
    every token class => billed_top >= spent and highest_tier >= 0, whatever the cache
    mix. A fixed-seed sweep over fresh/cache-read/write mixes, including zero columns."""
    import random
    rnd = random.Random(20261226)
    served_pool = ["claude-sonnet-5", "claude-opus-5-5"]
    with tempfile.TemporaryDirectory() as d:
        path = os.path.join(d, "m.db")
        m = Metrics(db_path=path)
        n = 40
        for i in range(n):
            insert_row(
                path, ts=PROMO_EDGE_TS + i, tzo=PROMO_EDGE_TZO,
                served=rnd.choice(served_pool), base="claude-opus-5",
                in_tok=rnd.choice([0, 1_000, 500_000]),
                out_tok=rnd.choice([0, 2_000, 400_000]),
                cache_read=rnd.choice([0, 3_000_000, 50_000]),
                cache_create_5m=rnd.choice([0, 200_000]),
                cache_create_1h=rnd.choice([0, 100_000]),
                request_id=f"req_prop_{i}")
        s = m.summary(session="c")
        assert s["counts"]["priced"] >= n // 2, s["counts"]   # non-empty companion
        assert s["dollars"]["billed_top"] + 1e-9 >= s["dollars"]["spent"], s["dollars"]
        assert s["baselines"]["highest_tier"] >= -1e-9, s["baselines"]


def test_all_frontier_overspend_still_reads_negative_with_cache_tokens():
    """The honest-negative case stays reachable: a served model dearer than the top
    representative on a cache-heavy row (claude-fable-5, 10/50) is a real overspend."""
    with tempfile.TemporaryDirectory() as d:
        path = os.path.join(d, "m.db")
        m = Metrics(db_path=path)
        insert_row(path, ts=PROMO_EDGE_TS, tzo=PROMO_EDGE_TZO, served="claude-fable-5",
                   base="claude-opus-5", **CACHE_ROW)
        s = m.summary(session="c")
        assert s["dollars"]["spent"] > s["dollars"]["billed_top"] > 0, s["dollars"]
        assert s["baselines"]["highest_tier"] < 0, s["baselines"]


# ---------------------------------------------------------------------------
# The baseline/top NAME is ranked in the row's own time frame
# ---------------------------------------------------------------------------
#
# `baseline_model` and `top_model` leave summary() as STRINGS. cli/src/peek/tagline.js
# reads them as `ceilingModel` / `topModel` and prints them in the "...instead of X"
# clause; no dollar on the summary is derived from the ranking. That is why this is a
# naming bug rather than a money bug -- and why it still has to be fixed: the ranking
# used to resolve at pricing.today_utc() while every other price in the same loop used
# the row's own day, and two frames in one loop have no defensible reading.

# A promotional window that makes claude-fable-5 (list: 10 in / 50 out = $60 on the
# 1M/1M ranking basket) the CHEAPEST thing in the catalog for the whole of 2019 -- and
# therefore reverses its order against claude-opus-5 ($30) on OLD_DAY only.
FABLE_2019_PROMO = {"from": "2019-01-01", "until": "2019-12-31", "in": 0.1, "out": 0.1}


def test_the_ranking_basket_really_does_reorder_across_the_promo_boundary():
    """GUARD THE GUARD, same discipline as the billed_top pair above. If the window
    stopped biting, the test below would assert a name that both the fix and the defect
    produce. Prove the ORDER genuinely flips before relying on it."""
    with promo_window_on("claude-fable-5", FABLE_2019_PROMO):
        on_day_fable = pricing.cost_of_model("claude-fable-5", 1_000_000, 1_000_000, at=OLD_DAY)
        on_day_opus = pricing.cost_of_model("claude-opus-5", 1_000_000, 1_000_000, at=OLD_DAY)
        today_fable = pricing.cost_of_model("claude-fable-5", 1_000_000, 1_000_000, at=None)
        today_opus = pricing.cost_of_model("claude-opus-5", 1_000_000, 1_000_000, at=None)
        assert abs(on_day_fable - 0.2) < 1e-9, on_day_fable
        assert abs(today_fable - 60.0) < 1e-9, today_fable
        # The whole point: opus is dearer on the row's day, fable is dearer today.
        assert on_day_opus > on_day_fable
        assert today_fable > today_opus
    assert abs(pricing.cost_of_model("claude-fable-5", 1_000_000, 1_000_000, at=OLD_DAY)
               - 60.0) < 1e-9


def test_the_baseline_name_is_ranked_at_the_rows_own_day():
    """b_rank/t_rank used to call cost_of_model(..., 1M, 1M) and is_priceable() with NO
    `at`, i.e. at pricing.today_utc(), inside a loop where every other price used
    at=kw["at"]. ONLY THE NAME is affected -- no dollar on this summary moves -- but the
    name is what the tagline prints, and across a promotional boundary the two frames
    order two models differently and the wrong one gets named.

    Both rows are dated OLD_DAY, when the promo makes claude-fable-5 the cheapest model
    in the catalog. Priced on the row's own day the priciest REQUESTED model is
    claude-opus-5; priced at today (the promo long expired) it is claude-fable-5. Two
    names, no third answer available.
    """
    with tempfile.TemporaryDirectory() as d, promo_window_on("claude-fable-5",
                                                             FABLE_2019_PROMO):
        path = os.path.join(d, "m.db")
        m = Metrics(db_path=path)
        insert_row(path, ts=OLD_DAY_TS, tzo=OLD_DAY_TZO,
                   base="claude-opus-5", served="claude-opus-5", request_id="rank_opus")
        insert_row(path, ts=OLD_DAY_TS, tzo=OLD_DAY_TZO,
                   base="claude-fable-5", served="claude-fable-5", request_id="rank_fable")
        s = m.summary(session="c")
        assert s["baseline_model"] == "claude-opus-5", s["baseline_model"]
        assert s["top_model"] == "claude-opus-5", s["top_model"]
        # State the negative too: "equals the right name" and "is not the wrong name"
        # only read the same while the catalog cooperates.
        assert s["baseline_model"] != "claude-fable-5"
        assert s["top_model"] != "claude-fable-5"


def test_priceability_for_the_ranking_is_asked_at_the_rows_own_day():
    """The companion half of the same fix. `is_priceable(om)` with no date answers "can
    we price this model TODAY?", which is a different question from the one the loop is
    answering. A model whose only published rates live inside a window that has since
    closed is priceable ON THE ROW'S DAY and must be eligible to be named."""
    # Prove the two questions really do disagree for this model on these two days.
    with promo_window_on("claude-fable-5", FABLE_2019_PROMO):
        assert pricing.is_priceable("claude-fable-5", OLD_DAY)
        assert pricing.is_priceable("claude-fable-5", None)
        # ...and the date reaches the resolver rather than being ignored:
        assert (pricing.resolve_model("claude-fable-5", OLD_DAY)["in"]
                != pricing.resolve_model("claude-fable-5", "2026-09-01")["in"])
    assert pricing.is_priceable("claude-sonnet-5", "2026-09-01")
    assert not pricing.is_priceable("llama-4-maverick", "2026-09-01")
    assert not pricing.is_priceable("llama-4-maverick", None)


# ---------------------------------------------------------------------------
# resolve_model() is memoised -- and the memo key carries the DAY
# ---------------------------------------------------------------------------
#
# summary() with no session filter resolves ~7 models per row over up to max_rows=5000
# rows, and /ws pushes that summary on every routed request plus a 5s heartbeat, per
# connected dashboard client. Before the index + memo, one such summary cost 35,000
# resolve_model() calls and 677,266 catalog-entry comparisons (1.185s wall clock here);
# after, the same 35,000 calls do ZERO comparisons and 0.054s. The tests below pin both
# halves: that the work really is gone, and that removing it did not flatten the date
# out of the price.


def _count_entry_comparisons(fn):
    """Run `fn` with pricing._entry_matches instrumented; return (result, comparisons).

    Comparisons, not seconds. A wall-clock assertion on a shared CI box is a coin flip;
    the number of catalog-entry comparisons a summary performs is deterministic, is the
    exact quantity the memo removes, and moves by five orders of magnitude between the
    two implementations.
    """
    n = {"v": 0}
    real = pricing._entry_matches

    def counting(cand, entry):
        n["v"] += 1
        return real(cand, entry)

    pricing._entry_matches = counting
    try:
        return fn(), n["v"]
    finally:
        pricing._entry_matches = real


def test_summary_does_not_rescan_the_catalog_once_per_priced_leg():
    """THE PERFORMANCE REGRESSION TEST. 5,000 rows, ~7 model resolutions each. The old
    linear scan canonicalised every catalog id on every one of them; measured here at
    677,266 entry comparisons for this exact fixture. The index answers from a dict, so
    the only comparisons left are the ones a test double introduces -- zero.

    The bound is deliberately generous (one comparison per examined row would still be
    ~5,000): this test exists to catch a REINTRODUCED per-call scan, not to police a
    constant factor.
    """
    ts = datetime(2026, 8, 20, 12, 0, tzinfo=timezone.utc).timestamp()
    served = ["claude-haiku-4-5", "claude-sonnet-5", "claude-opus-5", "gpt-5",
              "gemini-2.5-pro"]
    base = ["claude-opus-5", "claude-sonnet-5", "gpt-5"]
    rows = 5000
    with tempfile.TemporaryDirectory() as d:
        path = os.path.join(d, "m.db")
        m = Metrics(db_path=path)
        with sqlite3.connect(path) as c:
            c.executemany(
                "INSERT INTO decisions (ts, tier, model, original_model, requested_tier, "
                "reason, source, in_tokens, out_tokens, status, session, usage_source, "
                "request_id, tzo) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                [(ts - i, "sonnet", served[i % len(served)], base[i % len(base)], "opus",
                  "r", "t", 1000 + i, 500 + i, 200, "c", "body", "perf_%d" % i, -420)
                 for i in range(rows)])
            c.commit()
        # Warm once so the measurement is of steady state, not of the first build.
        m.summary(session="c", max_rows=rows)
        s, comparisons = _count_entry_comparisons(
            lambda: m.summary(session="c", max_rows=rows))
    assert s["counts"]["examined"] == rows
    assert s["counts"]["priced"] == rows
    assert comparisons <= rows, (
        "resolve_model is scanning the catalog per call again: %d entry comparisons "
        "for %d rows" % (comparisons, rows))


def test_the_resolution_memo_key_includes_the_day():
    """A memo keyed on the model id ALONE would be a pricing bug wearing an
    optimisation's clothes: gemini-3.8-flash's introductory window begins 2026-09-01,
    so a cache warmed on one side would keep quoting the wrong rates on the other.

    Asked in BOTH warming orders, because a single-key cache is correct for whichever
    date happens to be asked first, and a test that only warms one way would pass
    against the defect half the time.
    """
    want = {"2026-08-31": 9.0, "2026-09-01": 4.5}
    for first, second in (("2026-08-31", "2026-09-01"), ("2026-09-01", "2026-08-31")):
        for day in (first, second):
            got = pricing.cost_of_model("gemini-3.8-flash", 1_000_000, 1_000_000, at=day)
            assert abs(got - want[day]) < 1e-9, (first, second, day, got)
    # The same claim at the resolver, where the wrong answer would be a whole entry.
    outside = pricing.resolve_model("gemini-3.8-flash", "2026-08-31")
    inside = pricing.resolve_model("gemini-3.8-flash", "2026-09-01")
    assert outside["in"] == 1.5 and outside["out"] == 7.5, outside
    assert inside["in"] == 0.75 and inside["out"] == 3.75, inside


def test_the_resolution_index_matches_a_brute_force_scan_id_for_id():
    """The index replaced a linear scan over `_entry_matches`, which is now the
    SPECIFICATION rather than the hot path. Prove they agree -- by entry IDENTITY, not by
    equality, because two entries with equal rates would hide a changed tie-break that a
    later price edit would then expose.

    Includes the fail-closed near-misses: an id the catalog has never seen must resolve
    to nothing in BOTH implementations. An index built with any prefix or fuzzy fallback
    is exactly the failure `_entry_matches` was written to prevent.
    """
    ids = []
    for e in pricing.CATALOG:
        ids.append(e["id"])
        ids.extend(e.get("aliases") or [])
    ids += ["claude-opus-4-9", "claude-sonnet-5-2", "gpt-5.6", "gpt-5-codex",
            "o3-deep-research", "claude-opus-6", "grok-5", "llama-4-maverick",
            "us.anthropic.claude-opus-5", "claude-opus-5-20260101",
            "CLAUDE-OPUS-5", "openrouter/claude-opus-5", "", None]
    for model_id in ids:
        cand = pricing.canonical(model_id)
        scan = None
        if cand:
            for entry in pricing.CATALOG:
                if pricing._entry_matches(cand, entry):
                    scan = entry
                    break
        indexed = pricing._catalog_index().get(cand) if cand else None
        assert indexed is scan, model_id


def test_an_in_place_catalog_edit_is_never_served_from_a_stale_memo():
    """The suite transcribes promotional windows onto catalog entries at runtime
    (promo_window_on), so the memo has to notice. Warm it on the row's day BEFORE the
    edit, edit, read again, then leave the block and read a third time. A memo that
    trusted its key alone would return the pre-edit price at step two and the promo price
    at step three -- both wrong, and both invisible.
    """
    list_price = pricing.cost_of_model("claude-fable-5", 1_000_000, 1_000_000, at=OLD_DAY)
    assert abs(list_price - 60.0) < 1e-9, list_price          # warm: no window
    with promo_window_on("claude-fable-5", FABLE_2019_PROMO):
        promo = pricing.cost_of_model("claude-fable-5", 1_000_000, 1_000_000, at=OLD_DAY)
        assert abs(promo - 0.2) < 1e-9, promo                 # window seen immediately
    after = pricing.cost_of_model("claude-fable-5", 1_000_000, 1_000_000, at=OLD_DAY)
    assert abs(after - 60.0) < 1e-9, after                    # ...and given back again
    # The explicit hook clears everything without changing any answer.
    pricing.invalidate_catalog_cache()
    assert abs(pricing.cost_of_model("claude-fable-5", 1_000_000, 1_000_000, at=OLD_DAY)
               - 60.0) < 1e-9


# ---------------------------------------------------------------------------
# Durability: a write either LANDS or is COUNTED. There is no third outcome.
# ---------------------------------------------------------------------------
#
# app.py fires record() from `_fire()`, inside
#     except Exception: pass  # metrics must never break the proxied response
# so an exception raised here is swallowed one frame up. That is the right call for the
# PROXY -- a monitoring write must never break a user's request -- but it means the
# counters below are the ONLY trace a lost write leaves anywhere. record() therefore
# both raises AND counts, exactly like `rejected_ts`.

RECORD_KW = dict(tier="haiku", model="claude-haiku-4-5",
                 original_model="claude-opus-5", requested_tier="opus",
                 reason="simple", in_tokens=1000, out_tokens=500,
                 status=200, usage_source="body", session="c")


def test_the_store_runs_in_wal_with_a_bounded_sync():
    """WAL is not a preference here, it is the fix for a measured starvation. Under the
    default rollback journal a commit needs an EXCLUSIVE lock and cannot take one while
    any reader holds SHARED; measured on this machine, a reader holding an open read
    transaction refused the writer with "database is locked" after the full busy timeout,
    and the row was gone. Under WAL the same reader costs the writer 0.000s.

    `synchronous` is asserted on a FRESH connection on purpose: unlike journal_mode it is
    NOT persisted in the database header, so a connection that does not re-send it comes
    back at the FULL default and record() gets none of the setting.
    """
    with tempfile.TemporaryDirectory() as d:
        path = os.path.join(d, "m.db")
        m = Metrics(db_path=path)
        assert m.journal_mode == "wal", m.journal_mode
        # Read it back off the FILE, not off the object that claims to have set it.
        c = sqlite3.connect(path)
        try:
            assert c.execute("PRAGMA journal_mode").fetchone()[0] == "wal"
        finally:
            c.close()
        c2 = m._conn()
        try:
            assert c2.execute("PRAGMA synchronous").fetchone()[0] == 1   # NORMAL
            assert c2.execute("PRAGMA busy_timeout").fetchone()[0] == 5000
        finally:
            c2.close()
        dur = m.summary()["durability"]
        assert dur["journal_mode"] == "wal"
        assert dur["journal_mode_error"] == ""
        assert dur["synchronous"] == "NORMAL"
        assert dur["busy_timeout_ms"] == 5000


class _WalRefusingConn:
    """A real connection that refuses exactly one statement: the WAL upgrade.

    Wrapped rather than monkeypatched because `sqlite3.Connection.execute` is read-only,
    and subclassed into Metrics rather than patched onto the module because `_conn()` is
    called from inside `__init__`, before an instance exists to patch.
    """

    def __init__(self, inner):
        self._inner = inner

    def execute(self, sql, *rest):
        if "journal_mode=WAL" in sql:
            raise sqlite3.OperationalError("database is locked")
        return self._inner.execute(sql, *rest)

    def __getattr__(self, name):
        return getattr(self._inner, name)


class _WalRefusingMetrics(Metrics):
    def _conn(self):
        return _WalRefusingConn(Metrics._conn(self))


def test_a_refused_wal_upgrade_is_reported_and_does_not_kill_the_gateway():
    """The one-time WAL upgrade needs a moment of exclusive access, so a process holding
    the database as the gateway starts can refuse it with SQLITE_BUSY. app.py builds
    METRICS at import time, so raising there would turn a transient lock into a dead
    proxy -- but hiding the refusal would leave the store quietly back on the rollback
    journal, which is the exact state this change exists to make visible.

    So: construction survives, and the mode ACTUALLY in force is read back and reported
    with SQLite's own reason attached. Nothing is discarded and nothing is asserted.
    """
    with tempfile.TemporaryDirectory() as d:
        path = os.path.join(d, "m.db")
        m = _WalRefusingMetrics(db_path=path)
        assert m.journal_mode == "delete", m.journal_mode      # the SQLite default
        assert "locked" in m.journal_mode_error
        dur = m.summary()["durability"]
        assert dur["journal_mode"] == "delete"
        assert dur["journal_mode_error"] == m.journal_mode_error
        # ...and the store is still usable, which is the reason for not raising.
        assert m.record(request_id="after_refusal", **RECORD_KW) is True
        assert m.logs(session="c")["total"] == 1


def test_an_external_reader_cannot_starve_the_writer():
    """THE DURABILITY REGRESSION TEST, written as the real exposure rather than as the
    pragma. self._lock already serialises the gateway's OWN writers inside one uvicorn
    process, so the threat model is EXTERNAL: `cheaper peek`, the desktop app or a
    sqlite3 shell reading ~/.cheaper/metrics.db while the gateway commits.

    A second connection holds an open read transaction for the whole of the write. Under
    WAL the writer never contends with it. Under the rollback journal the commit blocks
    for the busy timeout, on all three attempts, and then raises -- into app.py's
    `except Exception: pass`, where the routed call disappears.
    """
    with tempfile.TemporaryDirectory() as d:
        path = os.path.join(d, "m.db")
        m = Metrics(db_path=path)
        m.record(request_id="seed", **RECORD_KW)
        reader = sqlite3.connect(path, timeout=1, isolation_level=None)
        try:
            reader.execute("BEGIN")
            # The SELECT is what actually takes the lock; BEGIN alone is deferred.
            reader.execute("SELECT COUNT(*) FROM decisions").fetchone()
            t0 = time.perf_counter()
            stored = m.record(request_id="under_reader", **RECORD_KW)
            elapsed = time.perf_counter() - t0
        finally:
            reader.execute("ROLLBACK")
            reader.close()
        assert stored is True
        # Generous by two orders of magnitude against the 5s busy timeout the rollback
        # journal would burn -- this asserts "did not contend", not a latency budget.
        assert elapsed < 1.0, "writer waited %.3fs behind an external reader" % elapsed
        assert m.write_failures == 0
        assert m.write_retries == 0
        assert m.logs(session="c")["total"] == 2


class _AlwaysLocked:
    """A connection stand-in that refuses exactly the way a lock contest does."""

    def __init__(self):
        self.attempts = 0

    def execute(self, *_a, **_kw):
        self.attempts += 1
        raise sqlite3.OperationalError("database is locked")

    def commit(self):                       # pragma: no cover - never reached
        raise AssertionError("commit() after a refused execute()")

    def close(self):
        pass


def test_a_write_that_never_lands_is_counted_and_raised_never_silent():
    """A refused write used to leave NO trace: record() raised, app.py's `_fire()`
    swallowed the exception, and the routed call was simply missing from every figure the
    dashboard drew. A shrinking denominator nobody announces reads exactly like a quiet
    week. It is now retried a bounded number of times, then COUNTED, then re-raised --
    all three, not one of them.
    """
    with tempfile.TemporaryDirectory() as d:
        path = os.path.join(d, "m.db")
        m = Metrics(db_path=path)
        fake = _AlwaysLocked()
        m._conn = lambda: fake
        try:
            with pytest.raises(sqlite3.OperationalError):
                m.record(request_id="never_lands", **RECORD_KW)
        finally:
            del m._conn                 # unshadow the real method
        assert fake.attempts == metrics_mod.WRITE_ATTEMPTS, fake.attempts
        assert m.write_failures == 1
        assert m.write_retries == 0     # nothing ever succeeded, so nothing "retried OK"
        assert m.logs(session="c")["total"] == 0
        # ...and it is VISIBLE, which is the whole point of counting it.
        assert m.summary()["durability"]["write_failures"] == 1


def test_a_transient_lock_is_retried_and_the_row_still_lands():
    """The bounded retry is the backstop behind WAL, for the residual race WAL does not
    remove (a checkpoint, an exclusive-locking client). One refusal must not cost a row,
    and the fact that a retry was needed must still be legible."""
    with tempfile.TemporaryDirectory() as d:
        path = os.path.join(d, "m.db")
        m = Metrics(db_path=path)
        real_conn = m._conn
        calls = {"n": 0}

        def flaky():
            calls["n"] += 1
            if calls["n"] == 1:
                raise sqlite3.OperationalError("database is locked")
            return real_conn()

        m._conn = flaky
        try:
            stored = m.record(request_id="retried", **RECORD_KW)
        finally:
            del m._conn
        assert stored is True
        assert calls["n"] == 2
        assert m.write_retries == 1
        assert m.write_failures == 0
        assert m.logs(session="c")["total"] == 1
        assert m.summary()["durability"]["write_retries"] == 1


def test_a_suppressed_duplicate_is_counted_not_indistinguishable_from_a_write():
    """INSERT OR IGNORE against the partial unique index on request_id is what makes a
    replayed write idempotent instead of a double count -- the single most important
    property of a financial record. But `cursor.rowcount` was never inspected, so
    "stored" and "silently discarded" were the same observable at every layer: record()
    returned None either way and nothing was tallied. A replay storm and a healthy
    gateway looked identical from outside.
    """
    with tempfile.TemporaryDirectory() as d:
        path = os.path.join(d, "m.db")
        m = Metrics(db_path=path)
        assert m.record(request_id="rid_1", **RECORD_KW) is True
        assert m.record(request_id="rid_1", **RECORD_KW) is False
        assert m.duplicate_suppressed == 1
        assert m.logs(session="c")["total"] == 1
        assert m.summary(session="c")["durability"]["duplicate_suppressed"] == 1
        # A row with NO provider id is NOT a duplicate. The unique index is PARTIAL
        # (`WHERE request_id IS NOT NULL`) precisely so that pre-migration rows, which
        # all have request_id NULL, do not collapse into one another.
        assert m.record(request_id=None, **RECORD_KW) is True
        assert m.record(request_id=None, **RECORD_KW) is True
        assert m.duplicate_suppressed == 1
        assert m.logs(session="c")["total"] == 3
        # The suppression must not be mistaken for a failure, nor vice versa.
        assert m.write_failures == 0


def test_the_durability_block_says_what_it_is_scoped_to():
    """The counters are PROCESS-LOCAL and NOT session-scoped: they describe writes this
    gateway attempted since it started, not rows in the store. A reader who takes a
    per-chat summary's `durability` for a per-chat figure would be reading it wrong, so
    pin the behaviour rather than leaving it to the comment."""
    with tempfile.TemporaryDirectory() as d:
        path = os.path.join(d, "m.db")
        m = Metrics(db_path=path)
        m.record(request_id="dup", **dict(RECORD_KW, session="chatA"))
        m.record(request_id="dup", **dict(RECORD_KW, session="chatA"))
        for scope in (None, "chatA", "chatB", ""):
            s = m.summary() if scope is None else m.summary(session=scope)
            assert s["durability"]["duplicate_suppressed"] == 1, scope
            assert s["durability"]["write_failures"] == 0, scope
            assert s["durability"]["rejected_ts"] == 0, scope
        # rejected_ts was already counted but never surfaced anywhere; it is the same
        # class of invisible drop and now rides in the same block.
        with pytest.raises(ValueError):
            m.record(request_id="ms_units", ts=1700000000000.0, **RECORD_KW)
        assert m.summary()["durability"]["rejected_ts"] == 1


# ===========================================================================
# THE MEASUREMENT CONTRACT -- summary()["measurement"] and summary()["freshness"]
# ===========================================================================
#
# WHAT THESE TESTS ARE ABOUT, stated once so no assertion below has to carry it:
#
# The product published SAVED $12.34 / SAVINGS 86.4% under a headline that reads as
# MEASURED, from a store in which `usage_source` is NULL on every one of 94 rows. NULL
# does not mean the arithmetic is wrong; it means nobody ever confirmed those token
# counts against a provider response. Four rows carried the entire figure and the other
# 90 were probes that produced no output at all -- which is also why the Logs tab showed
# $0.00 on every visible row while Reports showed $12.34, a contradiction in which both
# surfaces were arithmetically right and neither could say why.
#
# None of these tests changes a cent of that arithmetic. They pin the LABELS that say
# what population it came from.

# 2026-08-20 is the date the other dollar fixtures in this file price at, so these rows
# resolve against catalog rates the suite already exercises.
OWNER_TS = datetime(2026, 8, 20, 12, 0, tzinfo=timezone.utc).timestamp()

# The INPUT-token counts of the owner's synthetic probes, measured directly off
# ~/.cheaper/metrics.db rather than invented: 90 of its 94 rows carry between 2 and 13
# input tokens and ZERO output tokens. Both ends of that observed range appear here.
OWNER_PROBE_IN_TOKENS = (2, 13, 7, 2, 9, 13, 3, 11, 2)


def seed_owner_shaped(path, *, ts=OWNER_TS, probe_usage=None, money_usage=None,
                      session="c"):
    """The owner's live store, in miniature and in its real SHAPES.

    Measured against ~/.cheaper/metrics.db, not imagined:

      * 94 rows, ``usage_source`` NULL on EVERY ONE. The gateway's measured path had
        never fired against that database, so not one call carried provider-reported
        usage. Both ``usage`` parameters default to None to reproduce exactly that.
      * 90 rows are synthetic probes: 2-13 INPUT tokens, ZERO output. They are NOT
        zero-TOKEN rows, which is why the contract's ``zero_token_calls`` is 0 on that
        store while ``zero_output_calls`` is 90. Getting this wrong is the easiest way
        to write a green test that describes a population which does not exist.
      * 4 rows carry the entire $12.34; the heaviest is 1,200,000 in / 900,000 out.
      * 63 of 94 rows sit at a tier other than the priciest, which is the whole of what
        ``downgrade_rate`` (67.0%) measures.

    PROPORTIONS are preserved rather than volume: 9 probes to 2 output-bearing rows.
    One output-bearing row is a genuine downgrade (opus requested, sonnet served) and
    one is not (opus requested, opus served) -- mirroring the owner's 2-of-4 -- so the
    honest rate and the published one are FORCED apart instead of coinciding by luck.
    """
    for i, n_in in enumerate(OWNER_PROBE_IN_TOKENS):
        insert_row(path, ts=ts, tzo=0, tier="haiku",
                   served="claude-haiku-4-5", base="claude-opus-5",
                   in_tok=n_in, out_tok=0, usage_source=probe_usage,
                   session=session, request_id="probe%d" % i)
    # The row that carries the money, and the only downgrade that produced a completion.
    insert_row(path, ts=ts, tzo=0, tier="sonnet",
               served="claude-sonnet-5", base="claude-opus-5",
               in_tok=1_200_000, out_tok=900_000, usage_source=money_usage,
               session=session, request_id="heavy")
    # Output-bearing, priced, and NOT a downgrade: served == requested, so it moves the
    # denominator without moving the numerator.
    insert_row(path, ts=ts, tzo=0, tier="opus",
               served="claude-opus-5", base="claude-opus-5",
               in_tok=200_000, out_tok=80_000, usage_source=money_usage,
               session=session, request_id="kept")


def test_a_store_nobody_ever_measured_publishes_its_dollars_as_unmeasured():
    """THE HEADLINE DEFECT, pinned.

    Every row NULL -> `dollars_basis` must be "unmeasured", and the ONE key a renderer
    may print as a measured saving must be None. The figure is still published, under a
    name that cannot be rendered without saying what it is.
    """
    with tempfile.TemporaryDirectory() as d:
        path = os.path.join(d, "m.db")
        m = Metrics(db_path=path)
        seed_owner_shaped(path)
        s = m.summary(session="c")

        mm = s["measurement"]
        assert mm["dollars_basis"] == "unmeasured", mm
        assert mm["measured_calls"] == 0, mm
        assert mm["unmeasured_calls"] == 11, mm
        assert mm["priced_calls"] == 11, mm

        # THE ARITHMETIC IS UNTOUCHED. If this ever fails, the labelling turned into a
        # re-computation and the contract was broken in the other direction.
        assert s["dollars"]["saved"] > 1.0, s["dollars"]

        h = mm["headline"]
        # The lazy path renders nothing, which is correct for this population.
        assert h["saved"] is None, h
        # The figure is available, under a name a renderer has to type on purpose.
        assert h["unsubstantiated_saved"] == s["dollars"]["saved"], h
        assert h["withheld_reason"] == "unmeasured_usage", h
        assert "did not MEASURE" in h["acknowledgement"], h
        assert "provider-reported usage" in h["acknowledgement"], h


def test_one_confirmed_row_among_unconfirmed_ones_is_mixed_never_measured():
    """A population that is PART measured cannot be described as measured. The two
    halves are not split apart either -- doing so would re-run the dollar arithmetic
    rather than label it -- so the mixed case withholds the headline exactly like the
    unmeasured one and says which it is."""
    with tempfile.TemporaryDirectory() as d:
        path = os.path.join(d, "m.db")
        m = Metrics(db_path=path)
        # The nine probes confirmed, the two money rows not: the money is precisely the
        # part nobody measured, which is the shape that matters.
        seed_owner_shaped(path, probe_usage="body", money_usage=None)
        s = m.summary(session="c")

        mm = s["measurement"]
        assert mm["dollars_basis"] == "mixed", mm
        assert mm["measured_calls"] == 9, mm
        assert mm["unmeasured_calls"] == 2, mm
        assert mm["headline"]["saved"] is None, mm["headline"]
        assert mm["headline"]["withheld_reason"] == "mixed_usage", mm["headline"]
        assert "9 priced call(s)" in mm["headline"]["acknowledgement"]
        assert "with 2 that did not" in mm["headline"]["acknowledgement"]


def test_a_store_in_which_every_priced_row_was_confirmed_is_measured():
    """The positive control. Without it, an implementation that answered "unmeasured"
    unconditionally would satisfy every other test in this section."""
    with tempfile.TemporaryDirectory() as d:
        path = os.path.join(d, "m.db")
        m = Metrics(db_path=path)
        seed_owner_shaped(path, probe_usage="body", money_usage="body")
        s = m.summary(session="c")

        mm = s["measurement"]
        assert mm["dollars_basis"] == "measured", mm
        assert mm["measured_calls"] == 11 and mm["unmeasured_calls"] == 0, mm
        h = mm["headline"]
        # NOW the headline is publishable, and it is the same number `dollars` carries.
        assert h["saved"] == s["dollars"]["saved"], h
        assert h["unsubstantiated_saved"] is None, h
        assert h["withheld_reason"] == "" and h["acknowledgement"] == "", h


def test_an_estimated_row_is_unmeasured_even_though_it_never_reaches_the_dollars():
    """The contract counts 'estimate' as unmeasured alongside NULL. Those rows are
    already refused by `row_is_priceable`, so they can never move `dollars_basis` on
    their own -- but they are rows, they are examined, and a census that skipped them
    would stop partitioning `counts.examined`."""
    with tempfile.TemporaryDirectory() as d:
        path = os.path.join(d, "m.db")
        m = Metrics(db_path=path)
        insert_row(path, ts=OWNER_TS, tzo=0, request_id="b1", usage_source="body")
        insert_row(path, ts=OWNER_TS, tzo=0, request_id="e1", usage_source="estimate")
        s = m.summary(session="c")

        mm = s["measurement"]
        assert mm["measured_calls"] == 1 and mm["unmeasured_calls"] == 1, mm
        assert mm["measured_calls"] + mm["unmeasured_calls"] == s["counts"]["examined"]
        # The estimated row contributed no dollar, so the priced population is entirely
        # measured and the headline is publishable.
        assert s["counts"]["unpriced"]["estimated_usage"] == 1
        assert mm["priced_calls"] == 1, mm
        assert mm["dollars_basis"] == "measured", mm


@pytest.mark.parametrize("rows,label", [
    (0, "an empty store"),
    (1, "a store in which every row was refused"),
])
def test_dollars_basis_is_none_only_when_no_row_put_a_dollar_in(rows, label):
    """"none" is reserved for "there is no dollar figure to describe" and must never be
    used for "we have dollars but did not measure them" -- the two read identically to a
    consumer that only checks `!= "measured"`, and completely differently to one that
    hides the panel on "none"."""
    with tempfile.TemporaryDirectory() as d:
        path = os.path.join(d, "m.db")
        m = Metrics(db_path=path)
        for i in range(rows):
            # 529 overloaded: recorded, counted, never priced.
            insert_row(path, ts=OWNER_TS, tzo=0, status=529, request_id="n%d" % i)
        s = m.summary(session="c")

        mm = s["measurement"]
        assert mm["priced_calls"] == 0, (label, mm)
        assert mm["dollars_basis"] == "none", (label, mm)
        assert s["dollars"]["saved"] == 0.0, (label, s["dollars"])
        h = mm["headline"]
        # NOT 0.0. "we measured a saving of $0.00" and "nothing here could be priced"
        # are different claims, and only one of them is true.
        assert h["saved"] is None, (label, h)
        assert h["unsubstantiated_saved"] is None, (label, h)
        assert h["withheld_reason"] == "no_priced_calls", (label, h)
        assert "not the same claim as a saving of $0.00" in h["acknowledgement"]


def test_the_legacy_tier_weight_estimate_is_labelled_unmeasured_not_none(monkeypatch):
    """Without the catalog, `dollars` degrades to the legacy tier-weight ESTIMATE over
    `by_tier` -- a real, non-zero, published figure resting on no priced row at all.
    Calling that "none" would let a consumer read "no claim is being made" with a claim
    sitting right beside it."""
    with tempfile.TemporaryDirectory() as d:
        path = os.path.join(d, "m.db")
        m = Metrics(db_path=path)
        seed_owner_shaped(path)
        monkeypatch.setattr(metrics_mod, "_PRICING", False)
        s = m.summary(session="c")

        assert s["catalog"]["priced"] is False
        assert s["dollars"]["saved"] > 0.0, s["dollars"]
        mm = s["measurement"]
        assert mm["dollars_basis"] == "unmeasured", mm
        assert mm["priced_calls"] == 0, mm
        # The census does NOT live inside the pricing loop, so the labels survive the
        # configuration in which they matter most.
        assert mm["measured_calls"] == 0 and mm["unmeasured_calls"] == 11, mm
        assert mm["zero_output_calls"] == 9, mm
        h = mm["headline"]
        assert h["saved"] is None, h
        # ...and the sentence describes where the figure actually came from rather than
        # claiming "arithmetic over 0 priced call(s)".
        assert "legacy TIER-WEIGHT ESTIMATE" in h["acknowledgement"], h


def test_zero_token_calls_counts_rows_with_no_tokens_at_all_not_the_probes():
    """THE CONTRACT'S KEY, and the distinction that makes it useful.

    `zero_token_calls` is in+out == 0. On the owner's store that is ZERO rows: the 90
    probes each carry 2-13 INPUT tokens. Asserting 90 here would have been the natural
    mistake and would have described a population that does not exist.
    """
    with tempfile.TemporaryDirectory() as d:
        path = os.path.join(d, "m.db")
        m = Metrics(db_path=path)
        seed_owner_shaped(path)
        mm = m.summary(session="c")["measurement"]
        assert mm["zero_token_calls"] == 0, mm
        assert mm["zero_output_calls"] == 9, mm

    # ...and a row that really does carry nothing IS counted, so the key is not simply
    # stuck at zero.
    with tempfile.TemporaryDirectory() as d:
        path = os.path.join(d, "m.db")
        m = Metrics(db_path=path)
        seed_owner_shaped(path)
        insert_row(path, ts=OWNER_TS, tzo=0, in_tok=0, out_tok=0, request_id="empty",
                   tier="haiku", served="claude-haiku-4-5")
        mm = m.summary(session="c")["measurement"]
        assert mm["zero_token_calls"] == 1, mm
        # A zero-TOKEN row is also a zero-OUTPUT row. The two counts overlap on purpose;
        # they are not a partition of anything and must not be added.
        assert mm["zero_output_calls"] == 10, mm
        assert mm["zero_output_calls"] + mm["output_bearing_calls"] == 12, mm


def test_the_logs_and_reports_contradiction_is_explained_by_a_published_count():
    """WHY ONE SCREEN SHOWS $0.00 ON EVERY ROW WHILE ANOTHER SHOWS $12.34.

    Both are arithmetically right. 90 of 94 rows produced no output tokens, so each
    costs a few input tokens and renders as $0.00; the 4 that did produce output carry
    the whole figure. Nothing here changes either number -- what is asserted is that the
    counts a renderer needs to SAY that are now on the payload, and that they really do
    describe the split.
    """
    with tempfile.TemporaryDirectory() as d:
        # The probes ALONE. Their entire combined saving is under one cent, which is
        # exactly why every one of them renders as $0.00.
        path = os.path.join(d, "probes.db")
        probes_only = Metrics(db_path=path)
        for i, n_in in enumerate(OWNER_PROBE_IN_TOKENS):
            insert_row(path, ts=OWNER_TS, tzo=0, tier="haiku",
                       served="claude-haiku-4-5", base="claude-opus-5",
                       in_tok=n_in, out_tok=0, usage_source=None,
                       request_id="probe%d" % i)
        probes = probes_only.summary(session="c")
        assert probes["counts"]["priced"] == 9
        assert round(probes["dollars"]["saved"], 2) == 0.0, probes["dollars"]

    with tempfile.TemporaryDirectory() as d:
        path = os.path.join(d, "m.db")
        m = Metrics(db_path=path)
        seed_owner_shaped(path)
        s = m.summary(session="c")

        mm = s["measurement"]
        # 9 of 11 rows returned no output tokens -- the sentence the Logs/Reports
        # contradiction needs, now backed by figures on the payload.
        assert mm["zero_output_calls"] == 9, mm
        assert mm["output_bearing_calls"] == 2, mm
        assert mm["examined_calls"] == s["counts"]["examined"] == 11, mm
        assert mm["zero_output_calls"] + mm["output_bearing_calls"] == mm["examined_calls"]
        # ...and the two output-bearing rows really do carry essentially all of it.
        assert s["dollars"]["saved"] > 1.0, s["dollars"]
        assert probes["dollars"]["saved"] < 0.01, probes["dollars"]


def test_the_downgrade_rate_gets_a_denominator_that_is_not_mostly_empty_probes():
    """DOWNGRADE RATE read 67.0% and MODELS CHANGED read 62, both dominated by rows that
    moved a model but produced no completion and no money.

    POSITION: publish the rate over rows that actually produced output, WITH its
    denominator, beside the existing figure rather than restating it. The existing key
    is compared across runtimes by the parity gates; silently redefining it here would
    make the two halves disagree about a number neither of them got wrong.
    """
    with tempfile.TemporaryDirectory() as d:
        path = os.path.join(d, "m.db")
        m = Metrics(db_path=path)
        seed_owner_shaped(path)
        s = m.summary(session="c")

        # UNCHANGED, to the tenth: 10 of 11 rows sit below the priciest tier.
        assert s["downgrade_rate"] == round(10 / 11 * 100, 1), s["downgrade_rate"]
        assert s["counts"]["models_changed"] == 10, s["counts"]

        mm = s["measurement"]
        # Of the two rows that produced a completion, exactly one was downgraded.
        assert mm["output_bearing_calls"] == 2, mm
        assert mm["downgraded_output_bearing"] == 1, mm
        assert mm["downgrade_rate_output_bearing"] == 50.0, mm
        # THE TWO RATES MUST DIFFER, or this test proves nothing about the complaint.
        assert mm["downgrade_rate_output_bearing"] != s["downgrade_rate"]
        # A subset by construction: it is incremented inside the branch that increments
        # models_changed and can never exceed it.
        assert mm["downgraded_output_bearing"] <= s["counts"]["models_changed"]


def test_a_rate_with_no_denominator_is_None_never_zero():
    """0.0 would assert "we routed these calls and downgraded none of them" about a
    population that does not exist. Same rule `tokens.priced` follows."""
    with tempfile.TemporaryDirectory() as d:
        path = os.path.join(d, "m.db")
        m = Metrics(db_path=path)
        for i, n_in in enumerate(OWNER_PROBE_IN_TOKENS):
            insert_row(path, ts=OWNER_TS, tzo=0, tier="haiku",
                       served="claude-haiku-4-5", base="claude-opus-5",
                       in_tok=n_in, out_tok=0, request_id="probe%d" % i)
        mm = m.summary(session="c")["measurement"]
        assert mm["output_bearing_calls"] == 0, mm
        assert mm["downgrade_rate_output_bearing"] is None, mm
        # ...while the legacy figure happily reports 100% over the same empty probes.
        assert m.summary(session="c")["downgrade_rate"] == 100.0


def test_the_measurement_census_partitions_exactly_the_examined_rows():
    """`measured_calls + unmeasured_calls == counts.examined`, for every provenance mix
    and under the `max_rows` cap. A census over a different population than the counts
    block would be a third denominator nobody announced."""
    with tempfile.TemporaryDirectory() as d:
        path = os.path.join(d, "m.db")
        m = Metrics(db_path=path)
        seed_owner_shaped(path, probe_usage="body", money_usage="estimate")
        for cap in (11, 5, 1):
            s = m.summary(session="c", max_rows=cap)
            mm = s["measurement"]
            assert s["counts"]["examined"] == min(11, cap), (cap, s["counts"])
            assert mm["examined_calls"] == s["counts"]["examined"], (cap, mm)
            assert mm["measured_calls"] + mm["unmeasured_calls"] == mm["examined_calls"], \
                (cap, mm)
            assert mm["zero_output_calls"] + mm["output_bearing_calls"] == \
                mm["examined_calls"], (cap, mm)
            # The dollar population is counted at the accumulator, so it agrees with the
            # subtraction `counts.priced` performs -- two derivations, one answer.
            assert mm["priced_calls"] == s["counts"]["priced"], (cap, mm)


# --- freshness -------------------------------------------------------------

def test_freshness_is_about_the_data_never_about_a_socket():
    """29 HOURS OLD IS NOT LIVE.

    The Monitor's green dot was read off /ws being connected. /ws only pushes when a
    request is ROUTED, so an idle gateway produced an open, healthy, silent socket that
    rendered identically to a busy one -- and the owner's newest row was 29 hours old
    while the dot said live. `freshness.live` answers the question the dot was read as
    answering, and it answers it from the DATA.
    """
    stale_age = 29 * 3600.0
    with tempfile.TemporaryDirectory() as d:
        path = os.path.join(d, "m.db")
        m = Metrics(db_path=path)
        newest = time.time() - stale_age
        insert_row(path, ts=newest - 3600, tzo=0, request_id="older")
        insert_row(path, ts=newest, tzo=0, request_id="newest")
        f = m.summary(session="c")["freshness"]

        assert f["live"] is False, f
        assert f["newest_ts"] == pytest.approx(newest, abs=1e-6), f
        # The NEWEST row, not the oldest and not the last one inserted.
        assert f["age_seconds"] == pytest.approx(stale_age, abs=30), f
        assert f["window_seconds"] == metrics_mod.LIVE_WINDOW_S

    with tempfile.TemporaryDirectory() as d:
        path = os.path.join(d, "m.db")
        m = Metrics(db_path=path)
        # A call that landed a moment ago, with 29-hour-old history behind it: the flag
        # tracks the NEWEST row, so history cannot drag a live gateway to false.
        insert_row(path, ts=time.time() - stale_age, tzo=0, request_id="old")
        insert_row(path, ts=time.time(), tzo=0, request_id="now")
        f = m.summary(session="c")["freshness"]
        assert f["live"] is True, f
        assert f["age_seconds"] < 5.0, f


@pytest.mark.parametrize("offset,expected", [
    (-5.0, True),           # a clock a few seconds ahead is still live traffic
    (0.0, True),
    (metrics_mod.LIVE_WINDOW_S - 5, True),
    (metrics_mod.LIVE_WINDOW_S + 5, False),
    (600.0, False),
])
def test_the_live_window_is_the_published_one_and_is_symmetric(offset, expected):
    """`live` is derived from the ROUNDED, PUBLISHED age, so a consumer re-deriving
    `age_seconds <= window_seconds` from this payload lands on the same answer.

    SYMMETRIC: a machine whose clock runs a few seconds ahead writes rows dated in the
    future and those rows are genuinely live. An unbounded future is not, and the signed
    `age_seconds` is what lets a reader tell the two apart.
    """
    with tempfile.TemporaryDirectory() as d:
        path = os.path.join(d, "m.db")
        m = Metrics(db_path=path)
        insert_row(path, ts=time.time() - offset, tzo=0, request_id="only")
        f = m.summary(session="c")["freshness"]
        assert f["live"] is expected, (offset, f)
        # The published pair must agree with the published flag.
        assert (abs(f["age_seconds"]) <= f["window_seconds"]) is f["live"], f


def test_a_clock_running_ahead_publishes_a_negative_age_never_a_clamped_zero():
    """`age_seconds` is SIGNED and UNCLAMPED.

    A row dated in the future means this machine's clock is behind the writer's.
    `max(0.0, ...)` would erase the only signal that says so and leave a skewed store
    byte-indistinguishable from one that took a call this instant -- the same
    "plausible number in place of a real state" substitution the `tzo` column exists to
    prevent, one block down.
    """
    with tempfile.TemporaryDirectory() as d:
        path = os.path.join(d, "m.db")
        m = Metrics(db_path=path)
        insert_row(path, ts=time.time() + 45.0, tzo=0, request_id="ahead")
        f = m.summary(session="c")["freshness"]
        assert f["age_seconds"] < -40.0, f
        # ...and the skew is DISCLOSED without calling a live gateway dead: 45 seconds
        # ahead is still inside the window.
        assert f["live"] is True, f


def test_an_empty_store_is_not_live_and_says_so_with_None_not_zero():
    """An age of 0 would say "a row arrived this instant". There is no row."""
    with tempfile.TemporaryDirectory() as d:
        m = Metrics(db_path=os.path.join(d, "m.db"))
        f = m.summary()["freshness"]
        assert f["newest_ts"] is None and f["age_seconds"] is None, f
        assert f["live"] is False, f


def test_freshness_is_scoped_by_session_like_every_other_figure_here():
    """A per-chat summary answers about THAT chat's rows. Reading the whole ledger's
    newest row into a scoped summary would report a chat as live because some other
    chat is busy."""
    with tempfile.TemporaryDirectory() as d:
        path = os.path.join(d, "m.db")
        m = Metrics(db_path=path)
        insert_row(path, ts=time.time(), tzo=0, session="busy", request_id="a")
        insert_row(path, ts=time.time() - 29 * 3600, tzo=0, session="idle",
                   request_id="b")
        assert m.summary(session="busy")["freshness"]["live"] is True
        assert m.summary(session="idle")["freshness"]["live"] is False
        # Unscoped, the ledger as a whole IS live -- one busy chat is traffic.
        assert m.summary()["freshness"]["live"] is True


def test_freshness_is_not_read_off_the_capped_detail_page():
    """`MAX(ts)` is asked of SQLite DIRECTLY rather than taken from `detail[0]`.

    `detail` is `ORDER BY ts DESC LIMIT max_rows`, so `detail[0]` happens to be the
    newest row for every cap ABOVE zero -- which is exactly what makes the shortcut
    tempting and exactly why the boundary has to be pinned. At `max_rows=0` the page is
    empty while the store is not, and a freshness block sourced from that page would
    report "no rows, not live" about a gateway taking traffic this second. It is also an
    ordering detail nothing states: SQLite's NULL placement under DESC is what makes
    `detail[0]` the newest, and `MAX()` ignores NULLs by definition.
    """
    with tempfile.TemporaryDirectory() as d:
        path = os.path.join(d, "m.db")
        m = Metrics(db_path=path)
        newest = time.time()
        insert_row(path, ts=newest, tzo=0, request_id="newest")
        for i in range(5):
            insert_row(path, ts=newest - 29 * 3600 - i, tzo=0,
                       request_id="old%d" % i)

        # Truncated, but the newest row is still examined.
        s = m.summary(session="c", max_rows=2)
        assert s["counts"]["examined"] == 2 and s["counts"]["truncated"] is True
        assert s["freshness"]["newest_ts"] == pytest.approx(newest, abs=1e-6)
        assert s["freshness"]["live"] is True

        # ...and the boundary the shortcut cannot survive: NOTHING is examined, six
        # rows are in the store, and the newest of them arrived a moment ago.
        s0 = m.summary(session="c", max_rows=0)
        assert s0["counts"]["examined"] == 0 and s0["total"] == 6
        assert s0["freshness"]["newest_ts"] == pytest.approx(newest, abs=1e-6), s0
        assert s0["freshness"]["live"] is True, s0["freshness"]


def test_timeseries_publishes_the_clock_but_never_a_zero_filled_bucket():
    """``timeseries.now`` exists so a renderer can END ITS AXIS AT THE PRESENT.

    ``points`` is samples-only: a bucket is created the first time a row lands in it and
    nothing is emitted for the buckets between. That is correct and must stay that way --
    a bucket with no calls carries no measurement, and emitting ``saved: 0.0`` for it
    would manufacture exactly the confident zero the ``usage_source`` ladder exists to
    refuse.

    But it leaves the series unable to say how much time has passed, and a consumer with
    no upper anchor can only end its axis at the last row that happens to exist -- which
    renders a gateway nothing is pointed at identically to a busy one, forever. That was
    a live defect on the dashboard's "Savings over time" panel.

    So the clock is published BESIDE the samples, never mixed into them. This test pins
    both halves at once, because the tempting "fix" is the one that must not happen: fill
    the hole with zeros and the axis anchors itself.
    """
    with tempfile.TemporaryDirectory() as d:
        path = os.path.join(d, "m.db")
        m = Metrics(db_path=path)
        # Two rows, FIVE hours apart: four whole hourly buckets separate them and not one
        # of them recorded a call.
        newest = time.time() - 3600
        oldest = newest - 5 * 3600
        insert_row(path, ts=oldest, tzo=0, request_id="a")
        insert_row(path, ts=newest, tzo=0, request_id="b")

        before = time.time()
        s = m.summary(session="c")
        after = time.time()
        ts = s["timeseries"]

        assert ts["bucket_seconds"] == 3600

        # THE CLOCK. This process's own, the same one every `ts` above was stamped with --
        # not the caller's, and not a row-derived value that would freeze when traffic did.
        assert "now" in ts, ("timeseries publishes no clock, so a renderer has no upper "
                             "anchor and its axis must end at the newest row")
        # The field is rounded to milliseconds, so it can land a fraction BELOW the
        # instant sampled just before the call. The tolerance is that rounding, not slop.
        assert before - 0.001 <= ts["now"] <= after + 0.001, (ts["now"], before, after)
        # It runs AHEAD of the newest sample, which is the whole point: the distance
        # between them is the silence a chart has to be able to draw.
        assert ts["now"] > max(p["t"] for p in ts["points"])

        # THE SAMPLES. Still exactly two, still only the buckets that received a row. The
        # four empty hours between them are ABSENT, not zero-valued.
        assert len(ts["points"]) == 2, ts["points"]
        starts = sorted(p["t"] for p in ts["points"])
        assert starts[1] - starts[0] == 5 * 3600, starts
        assert all(p["calls"] > 0 for p in ts["points"]), (
            "a bucket that recorded no call was emitted; `saved: 0.0` for an hour nobody "
            "was watching is a fabricated measurement, not a zero")

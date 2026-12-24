"""Tests for attribution_value: the one valuation function (design 7.1) and the R8 invariant against the real ledger."""
from __future__ import annotations

import datetime as dt
import importlib
import importlib.util
import json
import math
import os
import re
import sqlite3
import sys

import pytest

import pricing


def _load(name):
    """The module under test: the shipped one, or the mutated copy the mutation driver points at."""
    path = os.environ.get("CHEAPER_UNDER_TEST_" + name.upper())
    if not path:
        return importlib.import_module(name)
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


def _identity(mod, name):
    want = os.environ.get("CHEAPER_UNDER_TEST_" + name.upper())
    if want:
        assert os.path.samefile(mod.__file__, want)
    else:
        assert os.path.basename(mod.__file__) == name + ".py"


av = _load("attribution_value")


def test_module_under_test_is_the_expected_file():
    _identity(av, "attribution_value")


DAY = "2026-12-01"
OPUS = "claude-opus-5"        # pricing.py's own self-check: in 5, out 25, cache read 0.5, 5m write 6.25, 1h write 10 per million


def _entry(**kw):
    base = {"id": "zz-test-model", "in": 1.0, "out": 5.0, "cacheRead": 0.1, "cacheWrite": 1.25, "cacheWrite1h": 2.0,
            "aliases": []}
    base.update(kw)
    return base


@pytest.fixture
def synthetic():
    """Two synthetic catalog entries for the length of one test: a promotional window and a long-context sheet."""
    added = [
        _entry(id="zz-test-windowed", window={"from": "2026-01-01", "until": "2026-06-30", "in": 0.5, "out": 2.5,
                                              "cacheRead": 0.05, "cacheWrite": 0.6, "cacheWrite1h": 1.0}),
        _entry(id="zz-test-longctx", longContext={"over": 200000, "in": 2.0, "out": 10.0, "cacheRead": 0.2}),
    ]
    pricing.CATALOG.extend(added)
    pricing.invalidate_catalog_cache()
    try:
        yield added
    finally:
        for e in added:
            pricing.CATALOG.remove(e)
        pricing.invalidate_catalog_cache()


def test_known_answers_by_hand_for_opus_5():
    assert av.value_interval(OPUS, DAY, "in_tok", 1e6) == {"lo": 0.5, "hi": 10.0, "status": "ok"}
    assert av.value_interval(OPUS, DAY, "out_tok", 1e6) == {"lo": 25.0, "hi": 25.0, "status": "ok"}
    assert av.value_interval(OPUS, DAY, "output", 1e6) == {"lo": 25.0, "hi": 25.0, "status": "ok"}
    assert av.value_interval(OPUS, DAY, "cache_read", 1e6) == {"lo": 0.5, "hi": 0.5, "status": "ok"}
    assert av.value_interval(OPUS, DAY, "in_tok", 0) == {"lo": 0.0, "hi": 0.0, "status": "ok"}
    iv = av.value_interval(OPUS, DAY, "in_tok", 2_000_000)
    assert iv["lo"] == 1.0 and iv["hi"] == 20.0 and iv["lo"] <= iv["hi"]


def test_interval_matches_the_ledgers_own_arithmetic_for_every_single_sheet_model():
    n = 0
    for e in pricing.CATALOG:
        if e.get("longContext"):
            continue
        d = "2026-12-21"
        iv = av.value_interval(e["id"], d, "in_tok", 123457)
        lo = pricing.cost_of_model(e["id"], at=d, cache_read=123457)
        hi = max(pricing.cost_of_model(e["id"], at=d, in_tok=123457),
                 pricing.cost_of_model(e["id"], at=d, cache_create_5m=123457),
                 pricing.cost_of_model(e["id"], at=d, cache_create_1h=123457))
        assert abs(iv["lo"] - min(lo, pricing.cost_of_model(e["id"], at=d, in_tok=123457))) < 1e-12, e["id"]
        assert abs(iv["hi"] - hi) < 1e-12, e["id"]
        n += 1
    assert n >= 50


@pytest.mark.parametrize("model,day,est", [
    ("llama-4-maverick", DAY, 1000), ("totally-unknown", DAY, 1000), (None, DAY, 1000), (5, DAY, 1000), ("", DAY, 1000),
    (OPUS, None, 1000), (OPUS, "", 1000), (OPUS, "today", 1000), (OPUS, "2026-13-45", 1000), (OPUS, "2026-2-3", 1000),
    (OPUS, 20261201, 1000), (OPUS, DAY, None), (OPUS, DAY, True), (OPUS, DAY, "1000"), (OPUS, DAY, float("nan")),
    (OPUS, DAY, float("inf")), (OPUS, DAY, -1), (OPUS, DAY, [1]), (OPUS, DAY, 10 ** 400)])
def test_a_missing_rate_or_an_unusable_input_is_unpriceable_never_zero(model, day, est):
    for cls in ("in_tok", "out_tok", "cache_read", None, "weird"):
        assert av.value_interval(model, day, cls, est) == {"lo": None, "hi": None, "status": "unpriceable"}


def test_a_bad_day_is_never_silently_priced_at_today():
    assert av.value_interval(OPUS, "not-a-day", "in_tok", 1000)["status"] == "unpriceable"
    assert av.value_interval(OPUS, pricing.today_utc(), "in_tok", 1000)["status"] == "ok"


def test_stored_dollar_basis_reads_the_layers_own_figure():
    assert av.value_interval("anything", DAY, "in_tok", None, 12.5, "cliff_counterfactual") == \
        {"lo": 12.5, "hi": 12.5, "status": "ok"}
    assert av.value_interval(OPUS, DAY, "in_tok", 1e6, 0.0, "cliff_counterfactual")["hi"] == 0.0
    for bad in (None, -1.0, float("nan"), float("inf"), "3", True, [], {}):
        assert av.value_interval(OPUS, DAY, "in_tok", 1e6, bad, "cliff_counterfactual")["status"] == "unpriceable", bad
    assert av.value_interval(OPUS, DAY, "in_tok", 1e6, 99.0, "net_cache_estimate") == av.value_interval(OPUS, DAY, "in_tok", 1e6)


def test_stored_dollar_basis_names_are_tied_to_the_layer_stage():
    import more_layers
    assert av.STORED_DOLLAR_BASES == (more_layers.BASIS_RESIZE,)


def test_token_class_mapping_mirrors_the_ledger_writer():
    assert [av.normalize_class(c) for c in ("cache_read", "out_tok", "output", "in_tok", "x", None, 3)] == \
        ["cache_read", "out_tok", "out_tok", "in_tok", "in_tok", "in_tok", "in_tok"]
    src = open(os.path.join(os.path.dirname(pricing.__file__), "metrics.py"), encoding="utf-8").read()
    assert 'if token_class == "cache_read":' in src and 'token_class in ("out_tok", "output")' in src
    assert 'kw = {"in_tok": avoided}' in src


def test_window_and_long_context_sheets_are_read_for_the_right_day(synthetic):
    inside = av.value_interval("zz-test-windowed", "2026-06-30", "in_tok", 2e6)
    after = av.value_interval("zz-test-windowed", "2026-07-01", "in_tok", 2e6)
    assert (inside["lo"], inside["hi"]) == (0.1, 2.0) and (after["lo"], after["hi"]) == (0.2, 4.0)
    assert av.value_interval("zz-test-windowed", "2026-06-30", "out_tok", 2e6)["lo"] == 5.0
    lc = av.value_interval("zz-test-longctx", DAY, "in_tok", 1e6)
    assert (lc["lo"], lc["hi"]) == (0.1, 4.0)                               # hi reaches the long-context 1h write rate
    assert av.value_interval("zz-test-longctx", DAY, "out_tok", 1e6) == {"lo": 5.0, "hi": 10.0, "status": "ok"}
    assert av.value_interval("zz-test-longctx", DAY, "cache_read", 1e6) == {"lo": 0.1, "hi": 0.2, "status": "ok"}
    stored_big = pricing.cost_of_model("zz-test-longctx", at=DAY, in_tok=1e6)     # over the threshold: long-context sheet
    assert stored_big == 2.0 and av.invariant_ok("zz-test-longctx", DAY, "in_tok", 1e6, stored_big)
    assert av.invariant_ok("zz-test-longctx", DAY, "cache_read", 1e6, pricing.cost_of_model(
        "zz-test-longctx", at=DAY, cache_read=1e6))


def test_r8_invariant_holds_for_every_catalog_model_day_class_and_size():
    days = ("2026-06-01", "2026-12-21", "2026-12-31", "2027-01-01")
    checked = exact = bracketed = 0
    for e in pricing.CATALOG:
        lc = e.get("longContext")
        sizes = [1, 1000, 123457, 5_000_000] + ([lc["over"] + 1, lc["over"] * 3] if lc else [])
        for d in days:
            sheets = av.rate_sheets(e["id"], d)
            assert sheets, (e["id"], d)
            for est in sizes:
                for cls in ("in_tok", "cache_read", "out_tok"):
                    stored = pricing.cost_of_model(e["id"], at=d, **{cls: est})
                    assert av.invariant_ok(e["id"], d, cls, est, stored), (e["id"], d, cls, est, stored)
                    iv = av.value_interval(e["id"], d, cls, est)
                    assert iv["status"] == "ok" and iv["lo"] <= iv["hi"]
                    checked += 1
                    if cls != "in_tok":
                        exact, bracketed = (exact + 1, bracketed) if len(sheets) == 1 else (exact, bracketed + 1)
    assert checked >= 3000 and len(pricing.CATALOG) >= 50
    assert exact > 500 and bracketed > 100, (exact, bracketed)      # both branches of the check really ran


def test_invariant_negative_controls_go_false_on_a_planted_defect():
    iv = av.value_interval(OPUS, DAY, "in_tok", 1e6)
    assert av.invariant_ok(OPUS, DAY, "in_tok", 1e6, 5.0)                      # the fresh input rate: inside
    assert not av.invariant_ok(OPUS, DAY, "in_tok", 1e6, iv["hi"] * 1.01)     # above the most generous rate
    assert not av.invariant_ok(OPUS, DAY, "in_tok", 1e6, iv["lo"] * 0.99)      # below the cache-read rate
    assert not av.invariant_ok(OPUS, DAY, "out_tok", 1e6, 24.0)                # an exact class must be exact
    assert not av.invariant_ok(OPUS, DAY, "in_tok", 1e6, None)                 # ledger unpriced, interval priced
    assert not av.invariant_ok("unknown-model", DAY, "in_tok", 1e6, 5.0)       # ledger priced, interval not
    assert av.invariant_ok("unknown-model", DAY, "in_tok", 1e6, None)          # both unknown: they agree
    assert av.invariant_ok("x", DAY, "in_tok", 1, 7.5, "cliff_counterfactual")
    assert not av.invariant_ok("x", DAY, "in_tok", 1, 7.5, None)


def test_r8_against_rows_the_real_ledger_wrote(tmp_path):
    import more_layers
    from metrics import Metrics
    db = str(tmp_path / "metrics.db")
    m = Metrics(db)
    cases = [(OPUS, "2026-12-01", "in_tok", 123457), (OPUS, "2026-12-01", "cache_read", 5_000_000),
             (OPUS, "2026-12-01", "out_tok", 99999), (OPUS, "2026-12-01", "output", 1000),
             ("claude-haiku-5-5", "2026-06-01", "cache_read", 300000), ("claude-sonnet-5", "2026-12-21", "in_tok", 7)]
    for i, (model, day, cls, est) in enumerate(cases):
        noon = dt.datetime.strptime(day + " 12:00", "%Y-%m-%d %H:%M").timestamp()
        m.record_layer_event("probe_layer", tokens_avoided=est, model=model, token_class=cls, request_id="rid%d" % i,
                             ts=noon, basis="probe")
    m.record_layer_event("resize", tokens_avoided=1000, dollars_avoided=12.5, model=OPUS, token_class="in_tok",
                         request_id="rid-resize", ts=dt.datetime(2026, 12, 1, 12).timestamp(),
                         basis=more_layers.BASIS_RESIZE)
    rows = sqlite3.connect(db).execute(
        "SELECT request_id, dollars_avoided FROM layer_events ORDER BY request_id").fetchall()
    stored = dict(rows)
    assert len(stored) == len(cases) + 1 and all(v is not None for v in stored.values())
    for i, (model, day, cls, est) in enumerate(cases):
        assert av.invariant_ok(model, day, cls, est, stored["rid%d" % i]), (model, day, cls, est, stored["rid%d" % i])
    assert av.invariant_ok(OPUS, "2026-12-01", "in_tok", 1000, stored["rid-resize"], more_layers.BASIS_RESIZE)
    assert stored["rid-resize"] == 12.5


def test_sum_intervals_counts_the_unpriced_instead_of_hiding_them():
    a, b = av.value_interval(OPUS, DAY, "in_tok", 1e6), av.value_interval(OPUS, DAY, "cache_read", 1e6)
    u = av.value_interval("unknown-model", DAY, "in_tok", 1e6)
    assert av.sum_intervals([a, b]) == {"lo": 1.0, "hi": 10.5, "unpriced": 0}
    assert av.sum_intervals([a, u, b, None, "x"]) == {"lo": 1.0, "hi": 10.5, "unpriced": 3}
    assert av.sum_intervals([u]) == {"lo": None, "hi": None, "unpriced": 1}
    assert av.sum_intervals([]) == {"lo": None, "hi": None, "unpriced": 0} and av.sum_intervals(None)["lo"] is None


def test_spend_fraction_is_unknown_when_anything_is_unknown_and_never_divides_by_zero():
    assert av.spend_fraction({"lo": 1.0, "hi": 10.0}, 100.0) == {"lo": 0.01, "hi": 0.1}
    assert av.spend_fraction((2.0, 4.0), 8.0) == {"lo": 0.25, "hi": 0.5}
    assert av.spend_fraction({"lo": 1.0, "hi": 10.0}, 0) == {"lo": None, "hi": None}
    assert av.spend_fraction({"lo": 1.0, "hi": 10.0}, None) == {"lo": None, "hi": None}
    assert av.spend_fraction({"lo": None, "hi": 5.0}, 10.0) == {"lo": None, "hi": 0.5}
    assert av.spend_fraction(None, 10.0) == {"lo": None, "hi": None}
    assert av.spend_fraction({"lo": 50.0, "hi": 60.0}, 10.0) == {"lo": 5.0, "hi": 6.0}      # may exceed 1
    for bad in (float("nan"), float("inf"), -3, True, "9", []):
        assert av.spend_fraction({"lo": 1.0, "hi": 2.0}, bad) == {"lo": None, "hi": None}


def test_value_interval_is_total_over_garbage():
    junk = [None, float("nan"), float("inf"), -1, 0, 10 ** 400, "x", True, [], {}, object(), b"y"]
    seen_ok = seen_bad = 0
    for m in junk + [OPUS]:
        for d in junk + [DAY]:
            for c in junk[:6] + ["in_tok", "cache_read"]:
                for e in junk + [1000]:
                    for s in (None, 3.0, float("nan")):
                        for b in (None, "cliff_counterfactual", 7):
                            r = av.value_interval(m, d, c, e, s, b)
                            assert set(r) == {"lo", "hi", "status"} and r["status"] in ("ok", "unpriceable")
                            assert (r["status"] == "ok") == (r["lo"] is not None and r["hi"] is not None)
                            assert r["lo"] is None or (math.isfinite(r["lo"]) and r["lo"] <= r["hi"])
                            seen_ok, seen_bad = (seen_ok + 1, seen_bad) if r["status"] == "ok" else (seen_ok, seen_bad + 1)
    assert seen_ok + seen_bad == 158184 and seen_ok > 100 and seen_bad > 100000       # the loop really ran, both outcomes
    json.dumps(av.value_interval(OPUS, DAY, "in_tok", 1000))


def test_module_is_pure_and_never_builds_a_home_path():
    src = open(av.__file__, encoding="utf-8").read()
    assert not re.search(r"Path\.home\(\)|expanduser\(\s*[\"']~|[\"']\.cheaper[\"']|/\.cheaper|os\.environ|open\(", src)
    assert "import pricing" in src and "import metrics" not in src and "import app" not in src

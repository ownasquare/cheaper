"""The features payload over a seeded ledger: known answers, reconciliation with /api/v1/layers, no totals (design 9)."""
import os
import sqlite3
import sys
import time
import uuid

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "app"))

import pytest  # noqa: E402

import attribution_codec as codec  # noqa: E402
import attribution_report as rep  # noqa: E402
import features  # noqa: E402
import pricing  # noqa: E402
from metrics import Metrics  # noqa: E402

MODEL = "claude-sonnet-4-5"
DAY = 86400
NOW = 1_800_000_000.0           # a fixed "now"; calls land in the four local days before it
IDS = ("budget", "delta", "hoist")


def _seed(m, n_calls=320, days=4, applied=150):
    """320 calls over 4 days in 24 chats (the verdict policy needs 20 eligible chats before it stops saying "collecting").
    budget: ran and found nothing on every call. delta: shadow, stood down no_session on every
    call. hoist: on, applied (est 100, booked) on `applied` calls, nothing to do on the rest."""
    with sqlite3.connect(m.db_path) as c:
        for i in range(n_calls):
            ts = NOW - DAY * (days - 1 - i % days) - 3600 + i
            rid = "req_seed_%d" % i
            entries = [("budget", "o", "N", None, None, None, None),
                       ("delta", "s", "S", "no_session", None, None, None)]
            if i < applied:
                entries.append(("hoist", "o", "A", None, 100, 0.2, "$"))
            else:
                entries.append(("hoist", "o", "N", None, None, 0.1, None))
            text, _ = codec.encode(entries)
            c.execute("INSERT INTO call_attr (gw_req, request_id, ts, tzo, api, status, harness, harness_src, chat, "
                      "model_req, model_srv, usage_source, in_tok, out_tok, cache_read, cache_c5, cache_c1, "
                      "effort_raw, effort, layers, nlayers, v) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                      (uuid.uuid4().hex[:16], rid, ts, 0, "anthropic", 200, "claude-code", "ua_rule:claude",
                       "chat%08d" % (i % 24), MODEL, MODEL, "body", 1000, 100, 0, 0, 0, "high", "high", text, 3, 1))
            c.commit()                  # the ledger row below is written on ANOTHER connection: this one must not hold the lock
            if i < applied:
                m.record_layer_event("hoist", tokens_avoided=100, model=MODEL, request_id=rid,
                                     token_class="in_tok", basis="net_cache_estimate", ts=ts)
    return NOW


@pytest.fixture()
def m(tmp_path):
    mm = Metrics(str(tmp_path / "rep.db"))
    _seed(mm)
    return mm


def by_id(payload, fid):
    return next(r for r in payload["features"] + payload["unregistered"] if r["id"] == fid)


def test_the_known_ids_are_registered_features():
    reg = {f.id for f in features.FEATURES}
    assert set(IDS) <= reg, "the seed names features that must exist in the registry"


def test_exposure_action_and_verdict_for_a_feature_that_ran_and_found_nothing(m):
    p = rep.features_payload(m, now=NOW)
    h = by_id(p, "budget")
    assert (h["exposure"]["seen_on"], h["exposure"]["seen_shadow"], h["exposure"]["eligible"]) == (320, 0, 320)
    assert (h["action"]["applied"], h["action"]["no_change"]) == (0, 320)
    assert h["exposure"]["days_observed"] == 4 and h["exposure"]["chats"] == 24
    assert h["verdict"]["code"] == "silent_inert" and h["verdict"]["action"] == "turn_off"
    assert h["action"]["zero_upper95"] is not None and h["action"]["fire_rate"]["point"] == 0.0
    assert h["verdict"]["sunset_candidate"] is False and "min_days" in h["verdict"]["sunset_blockers"], \
        "four days of history can never be a sunset candidate"


def test_a_feature_stopped_by_a_plumbing_reason_is_blocked_not_useless(m):
    d = by_id(rep.features_payload(m, now=NOW), "delta")
    assert (d["exposure"]["seen_shadow"], d["action"]["skipped"]["plumbing"]) == (320, 320)
    assert d["verdict"]["code"] == "blocked_plumbing" and d["verdict"]["family"] == "fix_first"
    assert d["verdict"]["sunset_candidate"] is False
    assert d["action"]["skip_top"][0] == {"reason": "no_session", "class": "plumbing", "n": 320}


def test_value_is_an_interval_and_the_stored_figure_sits_inside_it(m):
    b = by_id(rep.features_payload(m, now=NOW), "hoist")
    assert b["action"]["applied"] == 150 and b["effect"]["booked_rows"] == 150
    est = 150 * 100
    entry = pricing.resolve_model(MODEL, "2027-01-15")
    rate_lo = entry["cacheRead"] / 1e6
    rate_hi = max(entry["in"], entry["cacheWrite"], entry["cacheWrite1h"]) / 1e6
    v = b["effect"]["value_usd"]
    # the per-day price can differ across the four seeded days only if the catalog has a dated promo; compare loosely
    assert v["lo"] > 0 and v["lo"] <= v["stored"] <= v["hi"] + 1e-9, v
    assert abs(v["lo"] - est * rate_lo) < est * rate_lo * 0.5 + 1e-9, "lower bound is the cache-read rate"
    assert v["hi"] >= est * rate_hi * 0.5, "upper bound is the most generous rate"
    assert b["grade"]["value"] == "estimated" and b["effect"]["confidence"] == "estimate"


def test_the_ledger_numbers_reconcile_with_layer_summary_exactly(m):
    p = rep.features_payload(m, now=NOW)
    ref = m.layer_summary()["layers"]["hoist"]
    b = by_id(p, "hoist")["effect"]
    assert b["booked_rows"] == ref["events"] and b["net_tokens"] == ref["tokens_avoided"] - ref["tokens_spent"]
    assert [c for c in p["reconcile"]["identity_checks"] if c["id"] == "R1"][0]["ok"] is True
    assert [c for c in p["reconcile"]["identity_checks"] if c["id"] == "R9"][0]["ok"] is True


def test_no_total_key_exists_anywhere_and_the_scanner_can_fail(m):
    p = rep.features_payload(m, now=NOW)
    assert p["no_total"] is True and rep.has_total_key(p) is False
    assert rep.has_total_key({"a": [{"grand_total": 1}]}) is True and rep.has_total_key({"sum": 1}) is True


def test_filters_and_the_state_selector_narrow_the_rows(m):
    p = rep.features_payload(m, now=NOW, state="fix_first", harness="claude-code")
    assert [r["id"] for r in p["features"]] == ["delta"]
    assert rep.features_payload(m, now=NOW, harness="no-such-harness")["features"][0]["exposure"]["seen_on"] == 0
    only_shadow = rep.features_payload(m, now=NOW, mode="shadow")
    assert by_id(only_shadow, "budget")["exposure"]["seen_on"] == 0
    assert by_id(only_shadow, "delta")["exposure"]["seen_shadow"] == 320


def test_limit_and_the_rank_by_lens_which_never_changes_state(m):
    assert len(rep.features_payload(m, now=NOW, limit=5)["features"]) == 5
    r = rep.features_payload(m, now=NOW, rank_by="speed")["ranking"]
    assert r["rank_by"] == "speed" and r["changes_state"] is False and "profile" not in r
    assert rep.features_payload(m, now=NOW, rank_by="bogus")["ranking"]["rank_by"] == "value"
    assert rep.features_payload(m, now=NOW, rank_by="low_risk")["ranking"]["rank_by"] == "low_risk"
    assert rep.RANK_BY == {"value": "balanced", "speed": "speed", "cost": "cost", "low_risk": "quality"}


def test_the_two_effort_vocabularies_are_separate_filters_and_their_difference_is_published(m):
    p = rep.features_payload(m, now=NOW)
    ev = p["coverage"]["effort_vocabulary"]
    assert ev["calls_with_both"] == 320 and ev["differ"] == 0 and ev["share"] == 0.0
    with sqlite3.connect(m.db_path) as c:                       # the router ignores output_config.effort: fold differs
        c.execute("UPDATE call_attr SET effort_raw = 'xhigh', effort = 'none' WHERE rowid IN "
                  "(SELECT rowid FROM call_attr LIMIT 32)")
    p = rep.features_payload(m, now=NOW)
    assert p["coverage"]["effort_vocabulary"]["differ"] == 32
    assert by_id(rep.features_payload(m, now=NOW, effort="none"), "budget")["exposure"]["seen_on"] == 32
    assert by_id(rep.features_payload(m, now=NOW, effort_raw="xhigh"), "budget")["exposure"]["seen_on"] == 32
    assert by_id(rep.features_payload(m, now=NOW, effort="high"), "budget")["exposure"]["seen_on"] == 288


def test_detail_slices_add_up_to_the_feature_totals_and_name_the_remainder(m):
    d = rep.feature_detail(m, "hoist", by="day", now=NOW)
    rows = d["slices"]["rows"]
    assert len(rows) == 4 and sum(r["seen"] for r in rows) == d["feature"]["exposure"]["seen_on"] == 320
    assert sum(r["applied"] for r in rows) == 150
    assert d["slices"]["unattributed"] == {"ledger_rows_without_call": 0}
    by_h = rep.feature_detail(m, "hoist", by="harness", now=NOW)["slices"]["rows"]
    assert [r["key"] for r in by_h] == ["claude-code"] and by_h[0]["seen"] == 320
    assert rep.feature_detail(m, "no_such_feature_xyz", now=NOW) is None


def test_a_ledger_row_with_no_call_record_is_named_not_dropped(m):
    m.record_layer_event("hoist", tokens_avoided=7, model=MODEL, request_id=None, token_class="in_tok", ts=NOW - 100)
    d = rep.feature_detail(m, "hoist", now=NOW)
    assert d["slices"]["unattributed"]["ledger_rows_without_call"] == 1


def test_a_corrupt_layers_string_never_reads_as_a_quiet_feature(m):
    with sqlite3.connect(m.db_path) as c:
        c.execute("UPDATE call_attr SET layers = 'not a record' WHERE rowid IN (SELECT rowid FROM call_attr LIMIT 20)")
    p = rep.features_payload(m, now=NOW)
    assert by_id(p, "budget")["exposure"]["seen_on"] == 300, "20 corrupt calls are excluded from every feature"


def test_the_window_grammar():
    f, t = rep.window_bounds("7d", None, None, None, NOW)
    assert t is None and NOW - 7 * DAY - DAY < f <= NOW
    assert rep.window_bounds("all", None, None, None, NOW) == (None, None)
    assert rep.parse_bound("not a date") is None and rep.parse_bound("1700000000") == 1700000000.0
    a, b = rep.parse_bound("2026-12-01"), rep.parse_bound("2026-12-01", end=True)
    assert b - a in (86400.0, 86400.0 + 3600, 86400.0 - 3600), "exclusive end is the next local midnight"


# ---- the producer and its consumers agree on the shape (a stub looser than the real thing tests the stub) ----------------
def test_every_key_the_cli_fixture_shows_exists_in_the_real_payload(m):
    """The CLI and the dashboard are tested against `cli/test/fixtures/attribution-features.json`. If the real producer
    ever drops or renames a key the fixture still shows, both consumers stay green over a payload that no longer exists."""
    import json
    path = os.path.join(os.path.dirname(__file__), "..", "..", "..", "test", "fixtures", "attribution-features.json")
    fx = json.load(open(path, encoding="utf-8"))
    real = rep.features_payload(m, now=NOW)
    missing = [k for k in fx if k not in real]
    assert not missing, "envelope keys the fixture shows but the producer lacks: %s" % missing
    for sec in ("coverage", "scope", "ranking"):
        gone = [k for k in fx[sec] if k not in real[sec]]
        assert not gone, "%s keys missing from the producer: %s" % (sec, gone)
    frow = next(r for r in fx["features"] if r["id"] == "hoist")
    rrow = by_id(real, "hoist")
    assert [k for k in frow if k not in rrow] == [], "top-level row keys missing from the producer"
    for sec in ("verdict", "grade", "exposure", "action", "effect", "cost"):
        assert isinstance(rrow.get(sec), dict), "the seeded feature must populate %s, or this check proves nothing" % sec
        gone = [k for k in frow[sec] if k not in rrow[sec]]
        assert not gone, "%s keys the fixture shows but the producer lacks: %s" % (sec, gone)
    assert [k for k in frow["effect"]["value_usd"] if k not in rrow["effect"]["value_usd"]] == []
    assert [k for k in frow["action"]["fire_rate"] if k not in rrow["action"]["fire_rate"]] == []

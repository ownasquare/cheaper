"""stage_breakdown (specs/002-feature-evaluation, T011): a planted 300 ms wait appears in the right part, and in no
other. Sandbox gateway and strict stand-in on loopback only."""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import stage_breakdown as B  # noqa: E402

PLANT = 300.0
NEAR = 270.0                     # a sleep never returns early; the margin is for a slower run without the plant
KW = dict(requests=3, tokens=8_000)
WATCHED = (B.IMPORT, B.PARSE, B.DISCOVERY, "features")


def parts(run: dict, at: int) -> dict:
    return B.summarise([run["rows"][at]])["parts"]


def rose(plain: dict, planted: dict) -> list:
    """The watched parts that grew by about the planted wait."""
    return [n for n in WATCHED if planted.get(n, 0.0) - plain.get(n, 0.0) >= NEAR]


@pytest.fixture(scope="module")
def plain():
    return B.run_once("shadow", **KW)


def test_every_request_is_split_and_accounted_for(plain):
    assert len(plain["rows"]) == KW["requests"] and plain["shadow_features"] > 300
    first, later = B.summarise(plain["rows"][:1]), B.summarise(plain["rows"][1:])
    for group in (first, later):
        assert group["accounted"] >= 0.9, group["parts"]
        assert group["features_run_median"] > 100
        assert abs(sum(group["parts"].values()) - group["mean_ms"]) <= 0.02 * group["mean_ms"]
    # The switched-on and watching features are imported at start (spec 002 T019), so the first request imports none:
    # before that it imported 369 modules.
    assert later["modules_imported_mean"] <= first["modules_imported_mean"] < 100
    assert not {"query_rewrite", "cache_prefix", "ws_norm", "b4_context"} & set(plain["rows"][0]["imported"])
    assert first["parts"][B.IMPORT] > 0 and first["parts"]["features"] > 0


def test_a_slow_model_list_holds_only_the_first_request_and_briefly():
    """It is asked off the request path (spec 002 T018): one ask, under 50 ms of it on the first request, which shows
    under model discovery, and nothing on the others."""
    planted = B.run_once("shadow", get_delay_ms=PLANT, key_login=True, **KW)
    assert planted["model_lists"] == 1
    assert 30 <= parts(planted, 0)[B.DISCOVERY] < NEAR
    for at in range(1, KW["requests"]):
        assert parts(planted, at).get(B.DISCOVERY, 0.0) < 30


@pytest.mark.parametrize("plant, part, requests", [
    ("feature:rewrite", "features", (0, 1, 2)),
    ("parse", B.PARSE, (1, 2)),
    ("import:anyio._backends._asyncio", B.IMPORT, (0,)),       # still loaded by the first request; no feature is
])
def test_a_planted_wait_appears_in_its_own_part(plain, plant, part, requests):
    planted = B.run_once("shadow", plant="%s=%d" % (plant, PLANT), **KW)
    for at in requests:
        assert rose(parts(plain, at), parts(planted, at)) == [part]
    if plant == "feature:rewrite":
        assert B.summarise(planted["rows"])["features"]["rewrite"] >= NEAR


def test_off_runs_no_feature_and_an_answered_model_list_is_asked_once():
    off = B.run_once("off", key_login=True, **KW)
    assert off["shadow_features"] == 0 and [r["features"] for r in off["rows"]] == [0, 0, 0]
    assert off["model_lists"] == 1        # a refusal is remembered (T018)
    assert B.run_once("shadow_discovery_ok", **KW)["model_lists"] == 1


def test_nested_parts_are_counted_once():
    import collections
    row = {"parts": collections.defaultdict(float), "top_ms": 0.0}
    token = B._ROW.set(row)
    try:
        with B.span("outer"):
            with B.span("inner"):
                B.time.sleep(0.05)
    finally:
        B._ROW.reset(token)
    assert row["parts"]["inner"] >= 45 and row["parts"]["outer"] < 10
    assert row["top_ms"] >= row["parts"]["inner"]


def test_totals_add_up_from_the_client_side():
    row = B.complete({"parts": {"a": 40.0}, "wall_ms": 100.0, "app_ms": 90.0})
    assert row["total_ms"] == 100.0 and row["parts"][B.OUTSIDE] == 10.0 and row["parts"][B.OTHER] == 50.0
    with pytest.raises(B.BreakdownError):
        B.summarise([])
    assert B.p95(range(1, 101)) == 95 and B.p95([7.0]) == 7.0

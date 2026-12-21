"""One chat's layer savings, read by provider request id: `Metrics.layer_summary_for_requests`
and `POST /api/v1/layers/lookup`.

Why request ids and not `session`: `layer_events.session` is empty for any client that does not
send `x-session-id`, and Claude Code does not. The chat's transcript carries the provider's own
request id on every call and the gateway stores it as `request_id`, so that is the join key. The
tagline (`cli/src/peek/tagline.js`) posts a chat's ids here to print its layer savings.

What these tests pin:
  * only the named requests are read (an unnamed row never leaks into a chat's total);
  * a repeated id is not a repeated saving, and an id list longer than one SQL chunk loses
    nothing across the chunk boundary;
  * a cut list says so (`truncated`), because a total over part of a chat must not read as the
    whole chat;
  * the lookup and `layer_summary` agree on the same rows (one aggregate, two readers);
  * unknown dollars stay unknown, and `bases` names how each layer's figure was reached, which is
    what lets a caller label an estimate as an estimate;
  * the route is token-gated, answered locally (never proxied upstream), and rejects a body that
    is not `{"request_ids": [...]}` with a 400 and not a 500.
"""

import os
import sys
from datetime import datetime, timezone

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "app"))

import httpx  # noqa: E402
import pytest  # noqa: E402

from metrics import Metrics  # noqa: E402

TS = datetime(2026, 12, 1, 12, 0, 0, tzinfo=timezone.utc).timestamp()
MODEL = "claude-opus-4-8"          # in the price catalog: dollars are known
UNPRICED = "no-such-model-9"       # outside the catalog: dollars stay NULL


@pytest.fixture()
def m(tmp_path):
    return Metrics(str(tmp_path / "metrics.db"))


def _row(m, layer, rid, avoided, *, spent=0, model=MODEL, basis="gross_cache_read", session=""):
    assert m.record_layer_event(layer, tokens_avoided=avoided, tokens_spent=spent, model=model,
                                request_id=rid, session=session, basis=basis, ts=TS) is True


# ---- Metrics.layer_summary_for_requests --------------------------------------------------

def test_only_the_named_requests_are_read(m):
    _row(m, "trim", "req_a", 1000)
    _row(m, "trim", "req_b", 2000)
    _row(m, "trim", "req_not_asked", 9_000_000)          # another chat's row
    out = m.layer_summary_for_requests(["req_a", "req_b"])
    assert out["layers"]["trim"]["events"] == 2
    assert out["layers"]["trim"]["tokens_avoided"] == 3000
    assert out["requests_asked"] == 2 and out["requests_read"] == 2 and out["truncated"] is False


def test_a_repeated_id_is_one_saving_not_two(m):
    _row(m, "trim", "req_a", 1000)
    out = m.layer_summary_for_requests(["req_a", "req_a", "req_a"])
    assert out["layers"]["trim"]["events"] == 1 and out["layers"]["trim"]["tokens_avoided"] == 1000
    assert out["requests_asked"] == 1


def test_nothing_is_lost_across_the_sql_chunk_boundary(m):
    # 1,100 ids spans three chunks of 500. The three real rows sit in different chunks.
    ids = [f"req_{i:05d}" for i in range(1100)]
    for i in (0, 650, 1099):
        _row(m, "hoist", ids[i], 100, basis="net_cache_estimate")
    out = m.layer_summary_for_requests(ids)
    assert out["layers"]["hoist"]["events"] == 3 and out["layers"]["hoist"]["tokens_avoided"] == 300
    assert out["requests_asked"] == 1100 and out["requests_read"] == 1100


def test_a_cut_list_says_so_and_counts_only_what_it_read(m):
    for rid in ("req_1", "req_2", "req_3"):
        _row(m, "trim", rid, 10)
    out = m.layer_summary_for_requests(["req_1", "req_2", "req_3"], max_ids=2)
    assert out["truncated"] is True and out["requests_asked"] == 3 and out["requests_read"] == 2
    assert out["layers"]["trim"]["events"] == 2, "the third id must not be read"


def test_ids_that_are_not_non_empty_strings_are_ignored(m):
    _row(m, "trim", "req_a", 10)
    out = m.layer_summary_for_requests([None, "", 7, ["req_a"], {"x": 1}, "req_a"])
    assert out["requests_asked"] == 1 and out["layers"]["trim"]["events"] == 1


def test_an_empty_or_missing_list_is_an_empty_answer_not_the_whole_ledger(m):
    _row(m, "trim", "req_a", 10)
    for empty in ([], None, ()):
        out = m.layer_summary_for_requests(empty)
        assert out == {"layers": {}, "requests_asked": 0, "requests_read": 0, "truncated": False}


def test_it_agrees_with_layer_summary_on_the_same_rows(m):
    _row(m, "trim", "req_a", 1000)
    _row(m, "hoist", "req_b", 500, spent=40, basis="net_cache_estimate")
    _row(m, "hoist", "req_c", 700, model=UNPRICED, basis="net_cache_estimate")
    whole = m.layer_summary()["layers"]
    chat = m.layer_summary_for_requests(["req_a", "req_b", "req_c"])["layers"]
    assert chat == whole, "one aggregate, two readers: they cannot disagree on identical rows"


def test_unknown_dollars_stay_unknown_and_are_counted(m):
    _row(m, "hoist", "req_a", 500, basis="net_cache_estimate")
    _row(m, "hoist", "req_b", 700, model=UNPRICED, basis="net_cache_estimate")
    h = m.layer_summary_for_requests(["req_a", "req_b"])["layers"]["hoist"]
    assert h["events_unpriced"] == 1
    assert h["dollars_avoided"] is not None and h["dollars_avoided"] > 0
    only_unpriced = m.layer_summary_for_requests(["req_b"])["layers"]["hoist"]
    assert only_unpriced["dollars_avoided"] is None, "unknown is stored and reported as unknown"


def test_bases_name_how_each_figure_was_reached(m):
    _row(m, "trim", "req_a", 10, basis="gross_cache_read")
    _row(m, "hoist", "req_b", 10, basis="net_cache_estimate")
    out = m.layer_summary_for_requests(["req_a", "req_b"])["layers"]
    assert out["trim"]["bases"] == ["gross_cache_read"]
    assert out["hoist"]["bases"] == ["net_cache_estimate"]
    assert m.layer_summary()["layers"]["trim"]["bases"] == ["gross_cache_read"]


def test_an_unlabelled_event_is_reported_not_dropped_so_a_mixed_layer_is_never_one_known_basis(m):
    # A layer with some unlabelled events and some labelled ones must report BOTH, or a client that
    # trusts "exactly one basis" would label the unlabelled events' tokens (and dollars) as gross.
    _row(m, "hoist", "req_a", 10, basis="gross_cache_read")
    _row(m, "hoist", "req_b", 10, basis="")
    _row(m, "delta", "req_c", 10, basis="")
    _row(m, "trim", "req_d", 10, basis="gross_cache_read")
    _row(m, "trim", "req_e", 10, basis="net_cache_estimate")
    out = m.layer_summary_for_requests(["req_a", "req_b", "req_c", "req_d", "req_e"])["layers"]
    assert out["hoist"]["bases"] == ["", "gross_cache_read"]
    assert out["delta"]["bases"] == [""], "an all-unlabelled layer still reports that it is unlabelled"
    assert out["trim"]["bases"] == ["gross_cache_read", "net_cache_estimate"]
    # The whole-ledger reader and the per-chat reader agree on it.
    assert m.layer_summary()["layers"]["hoist"]["bases"] == ["", "gross_cache_read"]
    # Merged across SQL chunks too: the two hoist rows land in different chunks of 500.
    ids = ["req_a"] + [f"pad_{i}" for i in range(600)] + ["req_b"]
    assert m.layer_summary_for_requests(ids)["layers"]["hoist"]["bases"] == ["", "gross_cache_read"]


def test_spent_tokens_are_reported_so_a_caller_can_net_them(m):
    _row(m, "hoist", "req_a", 0, spent=300, basis="net_cache_estimate")
    h = m.layer_summary_for_requests(["req_a"])["layers"]["hoist"]
    assert h["tokens_avoided"] == 0 and h["tokens_spent"] == 300


def test_the_metrics_summary_advertises_the_lookup_even_for_a_chat_with_no_rows(m):
    # The tagline reads this from the `/metrics?session=` answer it already fetched and posts
    # to the lookup route only when it is true: on an older gateway the path would fall into the
    # catch-all proxy and the request ids would leave the machine.
    assert m.summary(session="a-chat-with-no-rows")["capabilities"] == {"layer_lookup": True}
    assert m.summary()["capabilities"] == {"layer_lookup": True}


# ---- POST /api/v1/layers/lookup ----------------------------------------------------------

class Rig:
    pass


@pytest.fixture()
def rig(monkeypatch, auth_headers, gw_token):
    import app as app_module
    from fastapi.testclient import TestClient

    r = Rig()
    r.hits = []

    def handler(request):
        r.hits.append(str(request.url))
        return httpx.Response(200, json={"proxied": True})

    monkeypatch.setattr(app_module, "_client", httpx.AsyncClient(transport=httpx.MockTransport(handler)))
    r.client, r.app = TestClient(app_module.app), app_module
    r.post = lambda body, **kw: r.client.post("/api/v1/layers/lookup", json=body,
                                              headers=auth_headers, **kw)
    r.token = gw_token
    return r


def test_the_route_is_token_gated(rig, auth_headers):
    assert rig.client.post("/api/v1/layers/lookup", json={"request_ids": []}).status_code == 401
    assert rig.client.post("/api/v1/layers/lookup", json={"request_ids": []},
                           headers={"x-cheaper-token": "0" * 64}).status_code == 401
    assert rig.post({"request_ids": []}).status_code == 200
    assert rig.client.post("/api/v1/layers/lookup", json={"request_ids": []},
                           params={"token": rig.token}).status_code == 200


def test_it_is_answered_locally_and_never_proxied_upstream(rig):
    assert rig.post({"request_ids": ["req_x"]}).status_code == 200
    assert rig.hits == [], "the catch-all must not see this route"


def test_the_body_shape(rig):
    j = rig.post({"request_ids": ["req_none"]}).json()
    assert set(j) == {"layers", "requests_asked", "requests_read", "truncated", "estimated_layers"}
    assert j["layers"] == {} and j["requests_asked"] == 1 and j["truncated"] is False
    assert "delta" in j["estimated_layers"] and "hoist" in j["estimated_layers"]


def test_it_returns_the_named_chats_rows_and_no_others(rig):
    mine = "req_lookup_route_mine"
    rig.app.METRICS.record_layer_event("trim", tokens_avoided=4321, model=MODEL, request_id=mine,
                                       basis="gross_cache_read", ts=TS)
    rig.app.METRICS.record_layer_event("trim", tokens_avoided=999_999, model=MODEL,
                                       request_id="req_lookup_route_other", basis="gross_cache_read", ts=TS)
    t = rig.post({"request_ids": [mine]}).json()["layers"]["trim"]
    assert t["tokens_avoided"] == 4321 and t["events"] == 1 and t["bases"] == ["gross_cache_read"]


@pytest.mark.parametrize("body", [{"request_ids": "req_a"}, {"request_ids": None}, {}, [], "x", 5])
def test_a_body_that_is_not_a_list_of_ids_is_a_400_not_a_500(rig, body):
    r = rig.post(body)
    assert r.status_code == 400 and "request_ids" in r.json()["error"]


def test_a_body_that_is_not_json_is_a_400(rig, auth_headers):
    r = rig.client.post("/api/v1/layers/lookup", content=b"{not json", headers=auth_headers)
    assert r.status_code == 400 and "JSON" in r.json()["error"]


def test_the_response_carries_no_credential(rig, auth_headers):
    assert auth_headers["x-cheaper-token"] not in rig.post({"request_ids": ["req_a"]}).text

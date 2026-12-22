"""The real-world baseline runner (scripts/baseline), self-tested with a LOCAL FAKE PROVIDER: no model call, no spend.

What it proves, by name: the fake provider's cache split and determinism; seeded fixtures with deterministic graders; the offline
positive control (T-replay) through the gateway's own `apply_more`; the manifest hash and its refusal when changed; Latin-square arm
order from the seed; the sandbox environment; every spend fence (non-loopback refused with NO socket opened, flags, cap at 80%,
ceilings); and one short end-to-end run per arm kind through a sandbox gateway whose upstream is the fake provider.
`BASELINE_SCRIPTS_DIR` points the imports at a mutated copy (scripts/baseline/baseline_mutation_check.py: red-green-red).
Doc: docs/attribution/baseline-protocol.md and docs/attribution/2026-12-21-baseline-harness.md.
"""
from __future__ import annotations

import hashlib
import http.client
import json
import math
import os
import socket
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[4]
SCRIPTS = Path(os.environ.get("BASELINE_SCRIPTS_DIR") or REPO / "scripts" / "baseline")
APP_DIR = Path(__file__).resolve().parents[1] / "app"
sys.path.insert(0, str(SCRIPTS))
import baseline_cost_estimate as C  # noqa: E402
import baseline_driver as D  # noqa: E402
import baseline_exec as E  # noqa: E402
import baseline_fences as F  # noqa: E402
import baseline_fixtures as X  # noqa: E402
import baseline_manifest as M  # noqa: E402
import baseline_plan as P  # noqa: E402
import baseline_prices as PR  # noqa: E402
import baseline_replay as R  # noqa: E402
import baseline_runner as RUN  # noqa: E402
import baseline_sandbox as S  # noqa: E402
import fake_provider as FP  # noqa: E402

MODEL = "claude-haiku-5-5"
CPT_CANON = lambda obj: json.dumps(obj, sort_keys=True, separators=(",", ":"))  # noqa: E731


def post(url: str, body: dict, path="/v1/messages"):
    sp = url.split("//")[1]
    c = http.client.HTTPConnection(sp.split(":")[0], int(sp.split(":")[1]), timeout=20)
    c.request("POST", path, body=json.dumps(body), headers={"content-type": "application/json"})
    r = c.getresponse()
    return r.status, r.getheader("request-id"), r.read()


def cached_body(text: str, ttl=None) -> dict:
    cc = {"type": "ephemeral", **({"ttl": ttl} if ttl else {})}
    return {"model": MODEL, "max_tokens": 16, "system": [{"type": "text", "text": text, "cache_control": cc}],
            "messages": [{"role": "user", "content": "[task:none] hi"}]}


@pytest.fixture()
def fake():
    p = FP.FakeProvider(model=MODEL, min_cache_tokens=100).start()
    yield p
    p.stop()


def test_scripts_dir_is_the_intended_copy():
    for mod in (FP, X, M, P, F, D, R, S, E, C, RUN, PR):
        assert str(Path(mod.__file__).resolve()).startswith(str(SCRIPTS.resolve())), mod.__name__


def test_fake_provider_binds_loopback_only():
    with pytest.raises(ValueError):
        FP.FakeProvider(host="0.0.0.0")
    with FP.FakeProvider() as p:
        assert p.url.startswith("http://127.0.0.1:")


def test_fake_provider_cache_split_known_answer(fake):
    text = "x" * 800
    block_tokens = -(-len(CPT_CANON({"type": "text", "text": text})) // 4)          # 825 characters -> 207 tokens, by hand
    assert block_tokens == 207
    total = block_tokens + FP.tok(CPT_CANON({"role": "user", "type": "text", "text": "[task:none] hi"}))
    s1, rid1, raw1 = post(fake.url, cached_body(text))
    u1 = json.loads(raw1)["usage"]
    assert s1 == 200 and rid1.startswith("req_fake_")
    assert (u1["cache_creation_input_tokens"], u1["cache_read_input_tokens"], u1["input_tokens"]) == (207, 0, total - 207)
    assert u1["cache_creation"] == {"ephemeral_5m_input_tokens": 207, "ephemeral_1h_input_tokens": 0}
    u2 = json.loads(post(fake.url, cached_body(text))[2])["usage"]
    assert (u2["cache_creation_input_tokens"], u2["cache_read_input_tokens"], u2["input_tokens"]) == (0, 207, total - 207)
    u3 = json.loads(post(fake.url, cached_body(text, ttl="1h"))[2])["usage"]
    assert u3["cache_read_input_tokens"] == 207                                     # a read needs no new write


def test_fake_provider_one_hour_write_and_min_cacheable_length(fake):
    u = json.loads(post(fake.url, cached_body("y" * 800, ttl="1h"))[2])["usage"]
    assert u["cache_creation"] == {"ephemeral_5m_input_tokens": 0, "ephemeral_1h_input_tokens": 207}
    small = json.loads(post(fake.url, cached_body("z" * 40))[2])["usage"]
    assert small["cache_creation_input_tokens"] == 0 and small["cache_read_input_tokens"] == 0     # under the minimum: nothing cached


def test_fake_provider_stream_usage_equals_non_stream(fake):
    body = cached_body("s" * 800)
    plain = json.loads(post(fake.url, body)[2])["usage"]
    with FP.FakeProvider(model=MODEL, min_cache_tokens=100) as other:
        _, _, raw = post(other.url, {**body, "stream": True})
    blocks, stop, usage, model = D.parse_sse(raw)
    assert D.tokens_from_usage(usage) == D.tokens_from_usage(plain)
    assert stop == "end_turn" and model == MODEL and blocks[0]["type"] == "text"


def test_fake_provider_is_deterministic_and_passes_or_fails_on_demand():
    fx = next(f for f in X.generate_fixtures(1) if f.task_id == "tr-dup-01")
    out = {}
    for fail in ((), ("tr-dup-01",)):
        with FP.FakeProvider(model=MODEL, responder=X.FixtureResponder([fx], fail)) as p:
            r = D.run_conversation(fx, D.HttpSender(p.url, {}), nonce="a" * 16, model=MODEL)
            r2 = D.run_conversation(fx, D.HttpSender(p.url, {}), nonce="a" * 16, model=MODEL)
        assert [c.tokens for c in r.calls] == [c.tokens for c in r2.calls] and r.state["texts"] == r2.state["texts"]
        out[bool(fail)] = r
    assert out[False].success and out[False].grader_exit == 0 and out[False].n_turns == 3
    assert not out[True].success and out[True].grader_exit == 1


def test_fake_provider_planted_latency():
    with FP.FakeProvider(model=MODEL, latency_ms=120) as p:
        r = D.HttpSender(p.url, {})({"model": MODEL, "max_tokens": 8, "messages": [{"role": "user", "content": "[task:none] hi"}]})
    assert r.t_first_ms >= 100


def test_fake_provider_log_is_content_free(tmp_path):
    log = tmp_path / "fake.jsonl"
    with FP.FakeProvider(model=MODEL, log_path=str(log)) as p:
        post(p.url, {"model": MODEL, "max_tokens": 8, "messages": [{"role": "user", "content": "[task:none] SENTINEL-PROMPT-TEXT"}]})
    rows = [json.loads(ln) for ln in log.read_text().splitlines()]
    assert len(rows) == 1 and "SENTINEL-PROMPT-TEXT" not in log.read_text() and set(rows[0]) >= {"request_id", "in", "out", "cache_read", "c5", "c1"}


# ------------------------------------------------------------------------------------------------ fixtures
def offline_run(fx, fail=False):
    responder = X.FixtureResponder([fx], [fx.task_id] if fail else [])

    def send(body):
        turn = sum(1 for m in body["messages"] if m["role"] == "assistant")
        r = responder(type("C", (), {"task_id": fx.task_id, "turn": turn})())
        return D.CallResult(content=r["content"], stop_reason=r["stop_reason"], request_id="offline")
    return D.run_conversation(fx, send, nonce="0" * 16, model=MODEL, max_turns=fx.max_turns)


def test_fixtures_are_seeded_versioned_and_unique():
    a, b, c = X.generate_fixtures(1), X.generate_fixtures(1), X.generate_fixtures(2)
    assert len(a) == 16 and 12 <= len(a) <= 20
    assert X.fixtures_sha(a) == X.fixtures_sha(b) and X.fixtures_sha(a) != X.fixtures_sha(c)
    assert len({f.task_id for f in a}) == 16 and {f.version for f in a} == {1}
    assert {f.family for f in a} == {"tool_result", "edit_loop", "long_document", "control"}
    assert all(not f.expected_features for f in a if f.family == "control") and sum(1 for f in a if f.family == "control") == 2


def test_expected_features_are_registry_ids():
    import features
    ids = {e for f in X.generate_fixtures(1) for e in f.expected_features}
    assert len(ids) >= 9
    assert all(i in features.BY_ID and features.BY_ID[i].wired for i in ids), sorted(i for i in ids if i not in features.BY_ID)


def test_graders_pass_on_the_pass_plan_and_fail_on_the_fail_plan():
    fxs = X.generate_fixtures(1)
    assert len(fxs) >= 12
    for fx in fxs:
        ok, bad = offline_run(fx), offline_run(fx, fail=True)
        assert ok.success and ok.grader_exit == 0, fx.task_id
        assert not bad.success and bad.grader_exit == 1, fx.task_id
    ed = next(f for f in fxs if f.family == "edit_loop")
    assert offline_run(ed, fail=True).state["tool_errors"] == 1 and offline_run(ed).state["tool_errors"] == 0


def test_edit_tool_needs_one_exact_match_and_never_executes_code():
    fx = next(f for f in X.generate_fixtures(1) if f.family == "edit_loop")
    st = X.new_state(fx)
    assert X.simulate_tool(fx, st, "run_tests", {})[0].startswith("FAIL")
    assert X.simulate_tool(fx, st, "edit_file", {"path": "mod.py", "old_string": "import", "new_string": "x"})[1] is True     # not unique
    assert X.simulate_tool(fx, st, "edit_file", {"path": "mod.py", "old_string": fx.must_not_contain[0], "new_string": fx.must_contain[0]}) == ("edit applied", False)
    assert X.simulate_tool(fx, st, "run_tests", {})[0].startswith("PASS") and X.grade(fx, {**st, "texts": []}) == 0
    assert X.grade(fx, X.new_state(fx)) == 1                                            # no edit, no success


def test_exact_answer_grader_is_exact():
    fx = next(f for f in X.generate_fixtures(1) if f.task_id == "ctl-01")
    want = fx.answers[0]
    for text, code in ((want, 0), (" %s. " % want, 0), (want + "0", 1), ("about " + want, 1), ("", 1)):
        assert X.grade(fx, {"texts": [text], "tool_errors": 0, "edits_ok": 0, "files": {}}) == code, text


def test_the_cold_nonce_opens_the_system_prompt_and_not_the_first_user_message():
    fx = X.generate_fixtures(1)[0]
    bodies = []
    def send(body):
        bodies.append(body)
        return D.CallResult(content=[{"type": "text", "text": "x"}], stop_reason="end_turn")
    D.run_conversation(fx, send, nonce="ab12" * 4, model=MODEL)
    first = bodies[0]["messages"][0]["content"]
    assert bodies[0]["system"].startswith("[run:" + "ab12" * 4 + "]\n" + fx.system[:20])        # before any system text
    assert first.startswith("[task:%s]\n" % fx.task_id) and "[run:" not in first                 # the first user message is NOT where the nonce goes
    assert E.nonce_for(1, "b000o00") != E.nonce_for(1, "b000o01") and E.nonce_for(1, "b000o00") == E.nonce_for(1, "b000o00")


def test_a_shared_system_head_would_be_read_by_a_later_run_unless_the_nonce_opens_it(fake):
    def body(nonce_in_system):
        sysx = ("[run:%s]\n" % nonce_in_system if nonce_in_system else "") + "S" * 800
        return {"model": MODEL, "max_tokens": 8, "system": [{"type": "text", "text": sysx, "cache_control": {"type": "ephemeral"}}],
                "messages": [{"role": "user", "content": "[run:%s]\n[task:none] hi" % nonce_in_system}]}
    warm = [json.loads(post(fake.url, body(None))[2])["usage"] for _ in range(2)]
    assert warm[1]["cache_read_input_tokens"] > 0                                       # the hazard is real in the fake
    cold = [json.loads(post(fake.url, body(n))[2])["usage"] for n in ("a" * 16, "b" * 16)]
    assert cold[1]["cache_read_input_tokens"] == 0 and cold[1]["cache_creation_input_tokens"] > 0


# ------------------------------------------------------------------------------------- positive control
def test_positive_control_every_designed_feature_fires_and_shadow_changes_no_byte():
    rep = R.run_replay(str(APP_DIR), 1, MODEL)
    assert rep["n_wired"] > 300 and len(rep["fixtures"]) == 16
    designed = [(t, f, d) for t, r in rep["fixtures"].items() for f, d in r["designed"].items()]
    assert len(designed) >= 25
    assert all(d["known"] and d["fires"] and d["shadow_byte_equal"] for _, _, d in designed), [t for t, _, d in designed if not d.get("fires")]
    assert all(r["fails_positive_control"] == [] for r in rep["fixtures"].values())
    edit = {f: d["prefix_edit"] for r in rep["fixtures"].values() for f, d in r["designed"].items()}
    assert edit["hoist"] == "system" and edit["url_short"] == "system" and edit["nonllm_compress"] == "none" and edit["comment_strip"] == "none"     # a prefix edit is judged on billed cost only
    controls = [r for r in rep["fixtures"].values() if r["family"] == "control"]
    assert len(controls) == 2 and all(r["control_fired"] == [] for r in controls)         # nothing fires with every wired layer on


def test_positive_control_reports_a_feature_that_does_not_fire():
    base = {f.task_id: f for f in X.generate_fixtures(1)}
    bad_a = X.Fixture(**{**base["tr-log-01"].to_dict(), "expected_features": ["comment_strip"]})     # a build log has no python fence
    bad_b = X.Fixture(**{**base["ctl-01"].to_dict(), "expected_features": ["no_such_feature"]})
    red_a, red_b = X.Fixture(**{**bad_a.to_dict(), "task_id": "red-a"}), X.Fixture(**{**bad_b.to_dict(), "task_id": "red-b"})
    rep = R.run_replay(str(APP_DIR), 1, MODEL, fixtures=[red_a, red_b, base["tr-log-01"]])
    assert rep["fixtures"]["red-a"]["fails_positive_control"] == ["comment_strip"]
    assert rep["fixtures"]["red-b"]["fails_positive_control"] == ["no_such_feature"]
    assert rep["fixtures"]["tr-log-01"]["fails_positive_control"] == []


# ------------------------------------------------------------------------------------- manifest and plan
def sample_manifest(**kw):
    arms = P.make_arms(["nonllm_compress"], [], None, [], harm=False)
    tasks = [{"task_id": "tr-log-01", "family": "tool_result", "grader": "exact_answer", "expected_features": ["nonllm_compress"], "fixture_sha": "ab"}]
    base = dict(features=[{"id": "nonllm_compress", "why": "w"}], tasks=tasks, arms=arms, repetitions=3, seed=1, model_id=MODEL, gateway_code_sha="c" * 40,
                catalog_sha="d" * 64, analysis_sha="e" * 40, cap_usd=1.0, max_runs=12, max_calls=40, max_turns=6, created_at="2026-12-22T00:00:00Z")
    return M.build_manifest(**{**base, **kw})


def test_manifest_hash_is_canonical_and_stable():
    assert M.canonical_json({"b": 1, "a": [1, 2]}) == '{"a":[1,2],"b":1}'
    m = sample_manifest()
    assert M.manifest_sha(m) == M.manifest_sha(json.loads(json.dumps(m, sort_keys=True))) == M.manifest_sha(dict(reversed(list(m.items()))))
    assert len(M.manifest_sha(m)) == 64 and M.manifest_sha(m) != M.manifest_sha(sample_manifest(seed=2))
    assert M.manifest_sha(m) != M.manifest_sha(sample_manifest(cap_usd=2.0)) != M.manifest_sha(sample_manifest(model_id="claude-sonnet-5-5"))


def test_a_changed_manifest_is_refused_and_the_frozen_one_is_untouched(tmp_path):
    m = sample_manifest()
    sha = M.freeze(tmp_path / "b", m)
    before = (tmp_path / "b" / "manifest.json").read_bytes()
    assert M.freeze(tmp_path / "b", m) == sha                                         # the same manifest resumes
    with pytest.raises(M.ManifestChanged):
        M.freeze(tmp_path / "b", sample_manifest(repetitions=4))
    assert (tmp_path / "b" / "manifest.json").read_bytes() == before
    (tmp_path / "b" / "runs.jsonl").write_text(json.dumps({"manifest_sha": "0" * 64}) + "\n")
    with pytest.raises(M.ManifestChanged):
        M.load_frozen(tmp_path / "b")                                                 # a run row naming another manifest


def test_manifest_validation_catches_bad_manifests():
    pricing = PR.load_pricing(APP_DIR)
    assert M.validate_manifest(sample_manifest(), pricing.is_priceable) == []
    assert M.validate_manifest({}, None)
    assert any("catalog" in e for e in M.validate_manifest(sample_manifest(model_id="claude-invented-9"), pricing.is_priceable))
    assert any("cap_usd" in e for e in M.validate_manifest(sample_manifest(cap_usd=0)))
    bad = sample_manifest()
    bad["arms"][1]["kind"] = "mystery"
    assert any("arm kind" in e for e in M.validate_manifest(bad))


def test_arm_order_is_reproducible_from_the_seed_and_a_latin_square():
    names = [a["arm"] for a in P.make_arms(list("abcdefgh"), ["a", "b"], "prefetch", ["a", "b", "c"])]
    assert len(names) == 16 == 8 + 8                                                  # K + 8 arms, K = 8
    o1, o2, o3 = P.arm_orders(7, names, 32), P.arm_orders(7, names, 32), P.arm_orders(8, names, 32)
    assert o1 == o2 and o1 != o3
    for pos in range(16):
        assert sorted(o[pos] for o in o1[:16]) == sorted(names)                       # each arm takes each position once per 16 blocks
    specs = P.schedule(7, P.make_arms(["a"], [], None, [], harm=False), ["t1", "t2", "t3"], 2)
    assert specs == P.schedule(7, P.make_arms(["a"], [], None, [], harm=False), ["t1", "t2", "t3"], 2)
    assert len({s["run_id"] for s in specs}) == len(specs) == 24
    for b in range(6):
        assert sorted(s["arm"] for s in specs if s["block"] == b) == ["A0", "A1", "A2", "F_a"]


def test_pilot_sizing_matches_the_spec_arithmetic():
    z = P.pairs_needed(sd_d=0.15, delta=0.10, m=8)
    assert abs(z["z_alpha"] - 2.7344) < 1e-3 and abs(z["z_power"] - 0.8416) < 1e-3 and z["n_pairs"] == 29 and abs(z["n_pairs_raw"] - 28.77) < 0.02


def test_known_answer_dollars_through_the_catalog():
    pricing = PR.load_pricing(APP_DIR)
    assert PR.cheapest_claude(pricing)["id"] == MODEL
    assert pricing.cost_of_model(MODEL, in_tok=1000, out_tok=100) == pytest.approx(0.1 * 1000 / 1e6 + 0.5 * 100 / 1e6)     # $0.00015 by hand
    ctl = [f for f in X.generate_fixtures(1) if f.task_id == "ctl-01"]
    arms = P.make_arms([], [], None, [], harm=True)
    specs = [{"run_id": "b000o0%d" % i, "block": 0, "order": i, "arm": a["arm"], "task_id": "ctl-01", "rep": 1} for i, a in enumerate(arms)]
    est = C.estimate(specs, arms, ctl, pricing, MODEL, pad_chars=4000)
    extra = est["by_arm"]["H"]["usd"] - est["by_arm"]["A1"]["usd"]
    assert extra == pytest.approx(math.ceil(4000 / 3.5) * 0.1 / 1e6, abs=2e-6)         # 1,143 pad tokens at $0.10 per million, one call
    assert est["by_arm"]["A0"]["usd"] == est["by_arm"]["A1"]["usd"] and est["calls"] == 4 and est["proposed_cap_usd"] >= 0.05


# ------------------------------------------------------------------------------------------- sandbox
def test_sandbox_env_never_contains_the_real_home_or_an_ambient_cheaper_variable(tmp_path, monkeypatch):
    monkeypatch.setenv("CHEAPER_LAYER_HOIST", "on")
    monkeypatch.setenv("CHEAPER_DB", "/ambient/metrics.db")
    monkeypatch.setenv("ANTHROPIC_API_KEY", "ambient-key-value")
    env = S.sandbox_env(tmp_path, 4321, "http://127.0.0.1:1", MODEL, features_on=["schema_delta"], features_shadow=["delta"])
    real = str(Path.home())
    leaks = {k: v for k, v in env.items() if real in v and k not in S.DEPENDENCY_VARS}
    assert leaks == {} and env["HOME"] == str(tmp_path / "home") and env["CHEAPER_DB"] == str(tmp_path / "metrics.db")
    for k in S.STORE_VARS:
        assert env[k].startswith(str(tmp_path)), k
    assert env["CHEAPER_LAYER_SCHEMA_DELTA"] == "on" and env["CHEAPER_LAYER_DELTA"] == "shadow" and "CHEAPER_LAYER_HOIST" not in env
    assert "ANTHROPIC_API_KEY" not in env and env["CHEAPER_CATALOG_DISABLE_REFRESH"] == "true" and env["ANTHROPIC_UPSTREAM_URL"] == "http://127.0.0.1:1"
    assert {env["ROUTER_MODEL_HAIKU"], env["ROUTER_MODEL_SONNET"], env["ROUTER_MODEL_OPUS"]} == {MODEL} and env["CHEAPER_PORT"] == "4321"
    assert S.sandbox_env(tmp_path, 1, "http://127.0.0.1:1", MODEL)["CHEAPER_PORT"] == "1" and not any(k.startswith("CHEAPER_LAYER_") for k in S.sandbox_env(tmp_path, 1, "u", MODEL))


# ------------------------------------------------------------------------------------------ the fences
@pytest.fixture()
def no_sockets(monkeypatch):
    """Any attempt to open a socket fails the test: a refusal must happen BEFORE a socket exists."""
    opened = []

    def boom(*a, **k):
        opened.append(a)
        raise AssertionError("a socket was opened")
    for name in ("socket", "create_connection", "getaddrinfo"):
        monkeypatch.setattr(socket, name, boom)
    return opened


LOOPBACK_URLS = ("http://127.0.0.1:8787", "http://localhost:9", "http://[::1]:9")
REMOTE_URLS = ("https://api.anthropic.com", "http://127.0.0.1.evil.com", "http://localhost.evil.com", "http://127.0.0.2:9",
               "http://127.0.0.1@evil.com/", "https://user@api.anthropic.com", "http://0.0.0.0:9", "ftp://127.0.0.1")


def test_check_upstream_refuses_non_loopback_unless_flags_and_explicit():
    for u in LOOPBACK_URLS:
        assert F.check_upstream(u, confirm_spend=False, cap_usd=None, explicit=False) is False
    for u in REMOTE_URLS:
        with pytest.raises(F.Refused):
            F.check_upstream(u, confirm_spend=False, cap_usd=None, explicit=True)
        with pytest.raises(F.Refused):
            F.check_upstream(u, confirm_spend=True, cap_usd=None, explicit=True)
        with pytest.raises(F.Refused):
            F.check_upstream(u, confirm_spend=False, cap_usd=1.0, explicit=True)
        with pytest.raises(F.Refused):
            F.check_upstream(u, confirm_spend=True, cap_usd=1.0, explicit=False)
    assert F.check_upstream("https://api.anthropic.com", confirm_spend=True, cap_usd=1.0, explicit=True) is True


def test_connection_for_opens_no_socket_for_a_non_loopback_host(no_sockets):
    for u in REMOTE_URLS[:6]:
        with pytest.raises(F.Refused):
            F.connection_for(u, allow_remote=False)
    with pytest.raises(F.Refused):
        D.HttpSender("https://api.anthropic.com", {})({"model": MODEL, "messages": []})
    assert no_sockets == []
    assert F.connection_for("http://127.0.0.1:9", allow_remote=False) is not None      # loopback is allowed (no connect happens yet)


def test_cap_guard_trips_at_80_percent():
    g = F.CapGuard(1.0)
    g.add(0.79)
    assert not g.tripped
    g.add(0.01)
    assert g.tripped and F.ABORT_FRACTION == 0.8


def cli(tmp_path, *args):
    d = tmp_path / "bundle"
    return RUN.main([*args, "--bundle-dir", str(d)]), d


def test_cli_without_the_spend_flags_exits_2_and_writes_nothing(tmp_path, no_sockets):
    cases = (["--tier", "smoke", "--execute", "--fake"], ["--tier", "smoke", "--execute", "--fake", "--confirm-spend"],
             ["--tier", "smoke", "--execute", "--fake", "--cap-usd", "5"], ["--tier", "smoke", "--execute", "--confirm-spend", "--cap-usd", "5"],
             ["--tier", "smoke", "--execute", "--fake", "--confirm-spend", "--cap-usd", "0"],
             ["--tier", "smoke", "--execute", "--fake", "--upstream", "http://127.0.0.1:9", "--confirm-spend", "--cap-usd", "5"],
             ["--tier", "smoke", "--dry-run", "--execute", "--fake", "--confirm-spend", "--cap-usd", "5"])
    for args in cases:
        rc, d = cli(tmp_path, *args)
        assert rc == 2 and not d.exists(), args
    assert no_sockets == []


def test_cli_refuses_a_non_loopback_upstream_and_opens_no_socket(tmp_path, no_sockets, monkeypatch):
    monkeypatch.setenv("BASELINE_TEST_KEY", "sk-test-not-a-real-key")
    monkeypatch.delenv("BASELINE_UNSET_KEY", raising=False)
    execute = ["--execute", "--confirm-spend", "--cap-usd", "1"]
    for u in ("https://api.anthropic.com", "http://127.0.0.1.evil.com", "http://localhost.evil.com"):
        for extra in ([], ["--confirm-spend"], ["--cap-usd", "1"],                  # even a dry run needs both flags for a real host
                      execute,                                                      # no key variable named
                      execute + ["--api-key-env", "BASELINE_UNSET_KEY", "--analysis-sha", "a" * 40, "--created-at", "t"],     # the named variable is not set
                      execute + ["--api-key-env", "BASELINE_TEST_KEY", "--created-at", "t"],                                   # no analysis sha
                      execute + ["--api-key-env", "BASELINE_TEST_KEY", "--analysis-sha", "a" * 40]):                           # no explicit created-at
            rc, d = cli(tmp_path, "--tier", "smoke", "--upstream", u, *extra)
            assert rc == 2 and not d.exists(), (u, extra)
    assert no_sockets == []


def test_ceilings_refuse_a_plan_that_exceeds_them(tmp_path):
    for flag, n in (("--max-runs", "3"), ("--max-calls", "3")):
        rc, d = cli(tmp_path, "--tier", "smoke", flag, n)
        assert rc == 2 and not d.exists(), flag


def test_the_call_ceiling_stops_before_the_extra_call(tmp_path):
    fxs = [f for f in X.generate_fixtures(1) if f.task_id in ("qa-json-01", "ctl-01", "tr-dup-01")]
    arms = P.make_arms([], [], None, [], harm=False)
    m = {"seed": 1, "model_id": MODEL, "max_turns": 6, "harness_version": "1", "arms": arms}
    pricing = PR.load_pricing(APP_DIR)
    with FP.FakeProvider(model=MODEL, responder=X.FixtureResponder(fxs)) as p:
        ex = E.Executor(bundle=tmp_path, manifest=m, msha="m", fixtures=fxs, pricing=pricing, upstream=p.url, allow_remote=False, api_key="dummy",
                        app_dir=APP_DIR, cap=F.CapGuard(5.0), max_calls=3)
        aborts = []
        for i, fx in enumerate(fxs):
            row, calls, abort = ex.run_one({"run_id": "b000o0%d" % i, "block": 0, "order": i, "arm": "A0", "task_id": fx.task_id, "rep": 1})
            aborts.append((row["exit_status"], abort.code if abort else None, len(calls)))
            if abort:
                break
        assert len(p.calls) == 3                                                       # exactly max_calls calls reached the provider, never a 4th
    assert aborts[-1][1] == F.EXIT_CEILING and aborts[-1][0] == "aborted_cap" and ex.calls_made == 3


# ----------------------------------------------------------- end to end: one short run per arm kind, sandbox gateway -> fake provider
SENTINEL_KEY = "sk-ant-test-SENTINEL-KEY-0001"
RUN_KEYS = {"run_id", "manifest_sha", "arm", "task_id", "rep", "block", "order", "seed", "started_at", "ended_at", "gateway_sha", "harness_version", "model_id",
            "served_model_id", "n_calls", "n_turns", "n_tool_errors", "stop_reason", "success", "grader_exit", "wall_ms", "ttft_ms_median", "tokens",
            "gateway_tokens", "feature_est_tokens", "routing_neutral_frac", "cold_nonce", "exit_status", "attempt", "infra_code"}
CALL_KEYS = {"run_id", "call_idx", "request_id", "ts", "status", "tokens", "t_first_ms", "t_total_ms", "stop_reason"}
SMOKE_ARGS = ["--tier", "smoke", "--cap-usd", "5", "--created-at", "2026-12-22T00:00:00Z"]
SMOKE_ARMS = ("A0", "A1", "A2", "F_schema_delta", "S_schema_delta", "N", "B", "H")


def arm_key_args():
    return [x for arm in SMOKE_ARMS for x in ("--arm-key-env", "%s=BASELINE_KEY_%s" % (arm, arm))]


def read_bundle(d):
    jl = lambda p: [json.loads(ln) for ln in Path(p).read_text().splitlines() if ln.strip()]  # noqa: E731
    fake_log = Path(str(d) + ".fake_provider.jsonl")
    return {"rows": jl(d / "runs.jsonl"), "calls": jl(d / "calls.jsonl"), "fake": jl(fake_log) if fake_log.exists() else []}


@pytest.fixture(scope="module")
def smoke(tmp_path_factory):
    d = tmp_path_factory.mktemp("smoke") / "bundle"
    mp = pytest.MonkeyPatch()
    for arm in SMOKE_ARMS:
        mp.setenv("BASELINE_KEY_" + arm, SENTINEL_KEY + arm)
    try:
        rc = RUN.main([*SMOKE_ARGS, "--execute", "--fake", "--confirm-spend", *arm_key_args(), "--bundle-dir", str(d)])
    finally:
        mp.undo()
    b = read_bundle(d)
    return {"rc": rc, "dir": d, "by_arm": {r["arm"]: r for r in b["rows"]}, **b}


def test_smoke_runs_one_short_run_per_arm_kind(smoke):
    assert smoke["rc"] == 0 and len(smoke["rows"]) == 8
    man = json.loads((smoke["dir"] / "manifest.json").read_text())
    assert {a["kind"] for a in man["arms"]} == set(M.ARM_KINDS) and {r["arm"] for r in smoke["rows"]} == {a["arm"] for a in man["arms"]}
    assert all(r["success"] and r["exit_status"] == "ok" and r["n_calls"] == 1 and r["grader_exit"] == 0 for r in smoke["rows"])


def test_the_bundle_matches_schema_v1_and_holds_no_content(smoke):
    d = smoke["dir"]
    assert {p.name for p in d.iterdir()} == {"manifest.json", "runs.jsonl", "calls.jsonl", "plan.json"}
    assert all(set(r) == RUN_KEYS for r in smoke["rows"]) and all(set(c) == CALL_KEYS for c in smoke["calls"])
    assert set(M.REQUIRED) <= set(json.loads((d / "manifest.json").read_text()))
    text = "\n".join(p.read_text() for p in d.iterdir()) + Path(str(d) + ".fake_provider.jsonl").read_text()
    for sentinel in (SENTINEL_KEY, "Table of rows follows", "[task:", "sk-ant", "usd_per_run", "[run:"):
        assert sentinel not in text, sentinel
    assert not any(k for r in smoke["rows"] for k in r if "usd" in k or "cost" in k)          # dollars are priced at analysis time
    sha = M.manifest_sha(json.loads((d / "manifest.json").read_text()))
    assert {r["manifest_sha"] for r in smoke["rows"]} == {sha} and len({r["cold_nonce"] for r in smoke["rows"]}) == 8


def test_tokens_by_arm_the_effect_and_the_planted_harm(smoke):
    a = smoke["by_arm"]
    base = a["A1"]["tokens"]["in"]
    assert base > 500 and {a[x]["tokens"]["in"] for x in ("A0", "A1", "A2", "N", "S_schema_delta")} == {base}      # arms that change nothing cost the same
    assert a["F_schema_delta"]["tokens"]["in"] < base and a["B"]["tokens"]["in"] == a["F_schema_delta"]["tokens"]["in"]
    assert a["H"]["tokens"]["in"] - base >= 4000 // 4 - 20                                                          # the pad: right sign, planted size
    assert a["A0"]["gateway_tokens"] is None and a["A0"]["feature_est_tokens"] is None and a["A0"]["routing_neutral_frac"] is None
    for x in ("A1", "A2", "N", "S_schema_delta", "F_schema_delta", "B", "H"):
        assert a[x]["gateway_tokens"] == a[x]["tokens"] and a[x]["routing_neutral_frac"] == 1.0 and a[x]["served_model_id"] == MODEL
    assert a["F_schema_delta"]["feature_est_tokens"]["schema_delta"]["in_tok"] > 0 and a["A1"]["feature_est_tokens"] == {}


def test_s_k_body_is_byte_equal_to_a1_and_f_k_differs(smoke):
    rid = {c["run_id"]: c["request_id"] for c in smoke["calls"]}
    sha = {r["arm"]: next(f["body_sha"] for f in smoke["fake"] if f["request_id"] == rid[r["run_id"]]) for r in smoke["rows"]}
    assert len({sha[x] for x in ("A0", "A1", "A2", "N", "S_schema_delta")}) == 1                  # shadow and a counters-only layer change no byte
    assert sha["F_schema_delta"] != sha["A1"] and sha["B"] == sha["F_schema_delta"] and sha["H"] != sha["A1"]


def test_the_dry_run_hash_is_the_frozen_hash_and_a_rerun_resumes(smoke, tmp_path, monkeypatch):
    rc, d = cli(tmp_path, *SMOKE_ARGS)
    plan = json.loads((d / "plan.json").read_text())
    assert rc == 0 and plan["manifest_sha"] == smoke["rows"][0]["manifest_sha"] and plan["dry_run"] is True and "ESTIMATE" in plan["labels"]
    before = (smoke["dir"] / "runs.jsonl").read_text()
    for arm in SMOKE_ARMS:
        monkeypatch.setenv("BASELINE_KEY_" + arm, SENTINEL_KEY + arm)
    rc2 = RUN.main([*SMOKE_ARGS, "--execute", "--fake", "--confirm-spend", *arm_key_args(), "--bundle-dir", str(smoke["dir"])])
    assert rc2 == 0 and (smoke["dir"] / "runs.jsonl").read_text() == before
    rc3 = RUN.main([*SMOKE_ARGS[:-2], "--created-at", "2099-01-01T00:00:00Z", "--execute", "--fake", "--confirm-spend", "--bundle-dir", str(smoke["dir"])])
    assert rc3 == 2 and (smoke["dir"] / "runs.jsonl").read_text() == before                  # a changed manifest is refused and nothing is added


def test_a_changed_manifest_exits_2_and_adds_nothing_to_the_bundle(smoke):
    before = {p.name: p.read_bytes() for p in smoke["dir"].iterdir()}
    rc = RUN.main(["--tier", "smoke", "--seed", "2", "--cap-usd", "5", "--created-at", "2026-12-22T00:00:00Z", "--execute", "--fake", "--confirm-spend",
                   "--bundle-dir", str(smoke["dir"])])
    assert rc == 2 and {p.name: p.read_bytes() for p in smoke["dir"].iterdir()} == before


def test_stateful_layers_fire_through_a_sandbox_gateway_and_runs_stay_cold(tmp_path):
    fx = [f for f in X.generate_fixtures(1) if f.task_id == "qa-doc-01"]
    arms = P.make_arms(["hoist"], [], None, [], harm=False)
    m = {"seed": 1, "model_id": MODEL, "max_turns": 6, "harness_version": "1", "arms": arms}
    with FP.FakeProvider(model=MODEL, responder=X.FixtureResponder(fx), min_cache_tokens=512) as p:
        ex = E.Executor(bundle=tmp_path, manifest=m, msha="m", fixtures=fx, pricing=PR.load_pricing(APP_DIR), upstream=p.url, allow_remote=False,
                        api_key="dummy", app_dir=APP_DIR, cap=F.CapGuard(5.0), max_calls=100)
        r1, c1, _ = ex.run_one({"run_id": "b000o00", "block": 0, "order": 0, "arm": "F_hoist", "task_id": "qa-doc-01", "rep": 1})
        r2, c2, _ = ex.run_one({"run_id": "b001o00", "block": 1, "order": 0, "arm": "F_hoist", "task_id": "qa-doc-01", "rep": 2})
    assert r1["tokens"]["cache_c5"] > 0 and r1["tokens"]["cache_read"] > 0 and r1["success"]          # a real cache split, written then read, inside one run
    assert r1["feature_est_tokens"] and r1["gateway_tokens"]["cache_read"] == r1["tokens"]["cache_read"]
    assert c2[1]["tokens"]["cache_read"] == 0 and c2[1]["tokens"]["cache_c5"] > 0                    # the second run does not read the first run's head


def test_the_cap_aborts_at_80_percent_and_a_rerun_sends_nothing(tmp_path, monkeypatch):
    d, cap = tmp_path / "bundle", 0.0008
    args = ["--tier", "smoke", "--cap-usd", str(cap), "--created-at", "t", "--execute", "--fake", "--confirm-spend", "--bundle-dir", str(d)]
    assert RUN.main(args) == 3
    b = read_bundle(d)
    pricing = PR.load_pricing(APP_DIR)
    costs = [PR.call_usd(pricing, MODEL, c["tokens"]) for c in b["calls"]]
    assert 0 < len(b["rows"]) < 8 and b["rows"][-1]["exit_status"] == "aborted_cap"
    assert sum(costs) >= 0.8 * cap and sum(costs[:-1]) < 0.8 * cap                                 # stopped at the FIRST call that crossed 80%
    fake_before = Path(str(d) + ".fake_provider.jsonl").read_text()
    assert RUN.main(args) == 3 and read_bundle(d)["rows"] == b["rows"] and Path(str(d) + ".fake_provider.jsonl").read_text() == fake_before


def test_the_dry_run_makes_no_network_call_and_writes_only_plan_json(tmp_path, no_sockets):
    rc, d = cli(tmp_path, "--tier", "pilot", "--created-at", "t")
    plan = json.loads((d / "plan.json").read_text())
    assert rc == 0 and [p.name for p in d.iterdir()] == ["plan.json"] and no_sockets == []
    assert plan["runs"] == 48 == 4 * 4 * 3 and plan["calls_planned"] == sum(plan["per_arm_task"][a][t["task_id"]]["calls_per_run"] * plan["per_arm_task"][a][t["task_id"]]["runs"]
                                                                              for a in plan["per_arm_task"] for t in plan["tasks"])
    assert len(plan["tasks"]) == 4 and sorted(plan["per_arm"]) == ["A0", "A1", "A2", "F_" + plan["ranking_usd_est"][0][0]]
    assert plan["model_id"] == MODEL and plan["labels"].startswith("every token and dollar figure here is an ESTIMATE") and plan["fails_positive_control"] == []
    assert 0 < plan["usd_est_planned"] < plan["usd_est_worst_case"] and plan["proposed_cap_usd"] >= plan["cap_1_5x_planned_usd"] >= 1.5 * plan["usd_est_planned"] - 0.01
    assert "<NAME-OF-ENV-VAR-FOR-A0>" in plan["start_command_template"] and "--confirm-spend" in plan["start_command_template"]


def test_stream_and_non_stream_runs_report_the_same_usage():
    fx = next(f for f in X.generate_fixtures(1) if f.task_id == "tr-dup-01")
    out = []
    for stream in (False, True):
        with FP.FakeProvider(model=MODEL, responder=X.FixtureResponder([fx])) as p:
            r = D.run_conversation(fx, D.HttpSender(p.url, {}), nonce="c" * 16, model=MODEL, stream=stream)
        out.append(([c.tokens for c in r.calls], r.state["texts"], r.success))
    assert out[0] == out[1] and out[0][2] is True and len(out[0][0]) == 3


# ------------------------------------------------------------------ the design critic's changes (protocol section of critic-changes.md)
import shutil  # noqa: E402
import subprocess  # noqa: E402

import baseline_register as REG  # noqa: E402
import baseline_summary as SUM  # noqa: E402


def row(arm, block, status="ok", fresh=100, read=0, w5=0, w1=0, run_id=None, code=None, attempt=1):
    return {"run_id": run_id or "b%03d%s" % (block, arm), "arm": arm, "block": block, "exit_status": status, "n_calls": 1, "stop_reason": "end_turn",
            "attempt": attempt, "infra_code": code,
            "tokens": {"in": fresh, "out": 5, "cache_read": read, "cache_c5": w5, "cache_c1": w1}}


def test_the_report_gives_cache_read_write_and_fresh_input_per_arm_known_answer():
    rows = [row("A1", 0, fresh=100, read=300, w5=50, w1=50), row("A1", 1, fresh=100, read=100), row("A2", 0, fresh=200, read=400)]
    s = SUM.arm_cache_summary(rows)
    assert s["A1"] == {"runs": 2, "calls": 2, "fresh_in": 200, "cache_read": 400, "cache_write": 100, "out": 10, "cache_read_share": round(400 / 700, 6)}
    assert s["A2"]["cache_read_share"] == round(400 / 600, 6)


def test_the_a1_a2_cache_read_share_check_marks_the_instrument_invalid():
    same = [row("A1", 0, fresh=100, read=300), row("A2", 0, fresh=100, read=300)]
    assert SUM.instrument_check(same)["instrument_invalid"] is False
    skew = [row("A1", 0, fresh=100, read=300), row("A2", 0, fresh=300, read=100)]
    res = SUM.instrument_check(skew, tol=0.05)
    assert res["instrument_invalid"] is True and res["diff"] == pytest.approx(0.5)
    assert SUM.instrument_check([row("A1", 0)])["instrument_invalid"] is True              # an arm with no runs cannot pass


def test_intention_to_treat_keeps_every_started_run_and_drops_an_incomplete_block_whole():
    arms = ["A0", "A1"]
    rows = [row("A0", 0), row("A1", 0), row("A0", 1), row("A1", 1, status="aborted_cap"), row("A0", 2)]
    assert SUM.complete_blocks(rows, arms) == [0]                                          # block 1 has an aborted arm, block 2 a missing one
    c = SUM.itt_counts(rows + [row("A1", 2, status="error", run_id="b002A1.r1", attempt=2)])
    assert c["started"] == 6 and c["aborted_cap"] == 1 and c["error"] == 1 and c["ok"] == 4 and c["rerun_rows"] == 1
    again = [row("A0", 0), row("A1", 0, status="error", code="infra_connection"), row("A1", 0, run_id="b000A1.r1", attempt=2)]
    assert SUM.complete_blocks(again, arms) == [0] and SUM.complete_blocks(again[:2], arms) == []        # the LAST attempt of an arm decides


def test_a_rerun_is_allowed_only_for_a_listed_infrastructure_code():
    for code in SUM.RERUN_CODES:
        assert SUM.rerun_allowed(row("A1", 0, status="error", code=code)) is True
    assert SUM.rerun_allowed(row("A1", 0)) is False and SUM.rerun_allowed(row("A1", 0, status="aborted_cap", code="infra_connection")) is False
    assert SUM.rerun_allowed(row("A1", 0, status="ok", code="infra_connection")) is False
    assert SUM.rerun_allowed(row("A1", 0, status="error", code=None)) is False and SUM.rerun_allowed(row("A1", 0, status="error", code="KeyError")) is False


def test_a_rerun_appends_a_new_row_and_the_original_stays(smoke, tmp_path, monkeypatch):
    d = tmp_path / "bundle"
    shutil.copytree(smoke["dir"], d)
    runs = [json.loads(ln) for ln in (d / "runs.jsonl").read_text().splitlines()]
    runs[0].update({"exit_status": "error", "stop_reason": "error:infra_connection", "infra_code": "infra_connection"})
    runs[1].update({"exit_status": "error", "stop_reason": "error:KeyError", "infra_code": None})
    (d / "runs.jsonl").write_text("".join(json.dumps(r, sort_keys=True) + "\n" for r in runs))
    for arm in SMOKE_ARMS:
        monkeypatch.setenv("BASELINE_KEY_" + arm, SENTINEL_KEY + arm)
    base = [*SMOKE_ARGS, "--execute", "--fake", "--confirm-spend", *arm_key_args(), "--bundle-dir", str(d)]
    before = (d / "runs.jsonl").read_text()
    assert RUN.main([*base, "--rerun", runs[1]["run_id"]]) == 2 and (d / "runs.jsonl").read_text() == before        # an unlisted code
    assert RUN.main([*base, "--rerun", runs[5]["run_id"]]) == 2 and (d / "runs.jsonl").read_text() == before        # an ok run
    assert RUN.main([*base, "--rerun", runs[0]["run_id"]]) == 0
    after = [json.loads(ln) for ln in (d / "runs.jsonl").read_text().splitlines()]
    assert len(after) == 9 and after[:8] == runs and after[8]["run_id"] == runs[0]["run_id"] + ".r1" and after[8]["exit_status"] == "ok"
    assert after[8]["attempt"] == 2 and after[8]["infra_code"] is None and runs[0]["attempt"] == 1 and runs[0]["infra_code"] == "infra_connection"
    assert RUN.main([*base, "--rerun", runs[0]["run_id"]]) == 2                                                   # the original is no longer the last attempt
    assert json.loads((d / "manifest.json").read_text())["infra_rerun_codes"] == list(SUM.RERUN_CODES)
    assert (after[8]["arm"], after[8]["task_id"], after[8]["rep"], after[8]["block"], after[8]["seed"]) == (runs[0]["arm"], runs[0]["task_id"], runs[0]["rep"], runs[0]["block"], runs[0]["seed"])


def git_repo(tmp_path, manifests, commit=True):
    repo = tmp_path / "repo"
    (repo / "docs").mkdir(parents=True)
    reg = repo / "docs" / "baseline-manifests.json"
    reg.write_text(json.dumps({"schema": 1, "manifests": manifests}))
    subprocess.run(["git", "init", "-q", str(repo)], check=True)
    if commit:
        subprocess.run(["git", "-C", str(repo), "add", "docs/baseline-manifests.json"], check=True)
        subprocess.run(["git", "-C", str(repo), "-c", "user.email=t@example.invalid", "-c", "user.name=t", "commit", "-q", "-m", "register"], check=True)
    return reg


def test_a_register_entry_carries_what_the_analysis_reads():
    e = REG.entry_from_plan({"manifest_sha": "ab" * 32, "tier": "pilot", "model_id": MODEL, "proposed_cap_usd": 0.05, "runs": 48}, now=1797900000.5)
    assert (e["manifest_sha"], e["registered_at"], e["status"], e["spend_usd"]) == ("ab" * 32, 1797900000.5, "registered", None) and "pilot" in e["label"]


def test_the_manifest_catalog_sha_is_the_pricing_digest_the_analysis_compares_with(smoke):
    man = json.loads((smoke["dir"] / "manifest.json").read_text())
    digest = PR.load_pricing(APP_DIR).catalog_status()["digest"].replace("sha256:", "")
    assert man["catalog_sha"] == digest == PR.catalog_sha(APP_DIR) and man["infra_rerun_codes"] == list(SUM.RERUN_CODES)
    assert all(f["prefix_edit"] in ("none", "tools", "system") for f in man["features"]) and next(f for f in man["features"] if f["id"] == "prefetch")["risk_class"] == "observer"


def test_the_register_is_verified_with_git_not_trusted(tmp_path):
    sha = "ab" * 32
    reg = git_repo(tmp_path, [{"manifest_sha": sha}])
    REG.check_register(sha, reg)                                                      # committed, listed, unchanged: accepted
    with pytest.raises(F.Refused):
        REG.check_register("cd" * 32, reg)                                            # not listed
    with pytest.raises(F.Refused):
        REG.check_register("not-a-sha", reg)
    other = "ef" * 32
    reg.write_text(json.dumps({"schema": 1, "manifests": [{"manifest_sha": sha}, {"manifest_sha": other}]}))
    with pytest.raises(F.Refused):
        REG.check_register(other, reg)                                                # listed only in an UNCOMMITTED edit
    with pytest.raises(F.Refused):
        REG.check_register(sha, tmp_path / "missing.json")
    loose = tmp_path / "loose" / "baseline-manifests.json"
    loose.parent.mkdir()
    loose.write_text(json.dumps({"manifests": [{"manifest_sha": sha}]}))
    with pytest.raises(F.Refused):
        REG.check_register(sha, loose)                                                # not in a git repository
    untracked = git_repo(tmp_path / "u", [{"manifest_sha": sha}], commit=False)
    with pytest.raises(F.Refused):
        REG.check_register(sha, untracked)                                            # in a repository but never committed


def test_a_real_run_is_refused_without_a_committed_register_entry_and_opens_no_socket(tmp_path, no_sockets, monkeypatch):
    reg = git_repo(tmp_path, [])
    for arm in SMOKE_ARMS:
        monkeypatch.setenv("BASELINE_KEY_" + arm, "sk-test-not-real-" + arm)
    d = tmp_path / "bundle"
    args = ["--tier", "smoke", "--cap-usd", "1", "--created-at", "t", "--execute", "--confirm-spend", "--upstream", "https://upstream.invalid", *arm_key_args(),
            "--analysis-sha", "a" * 40, "--register", str(reg), "--bundle-dir", str(d)]
    assert RUN.main(args) == 2 and not d.exists() and no_sockets == []


def test_a_real_run_needs_one_distinct_key_per_arm(tmp_path, no_sockets, monkeypatch):
    for arm in SMOKE_ARMS:
        monkeypatch.setenv("BASELINE_KEY_" + arm, "sk-test-not-real-" + arm)
    monkeypatch.setenv("BASELINE_SHARED", "sk-test-not-real-A0")
    real = ["--tier", "smoke", "--cap-usd", "1", "--created-at", "t", "--execute", "--confirm-spend", "--upstream", "https://upstream.invalid",
            "--analysis-sha", "a" * 40]
    cases = (["--api-key-env", "BASELINE_KEY_A0"],                                                   # one shared key is not allowed for a real upstream
             ["--arm-key-env", "A0=BASELINE_KEY_A0"],                                                 # only one arm named
             [x for arm in SMOKE_ARMS for x in ("--arm-key-env", "%s=BASELINE_KEY_A0" % arm)],        # one variable for every arm
             arm_key_args()[:-2] + ["--arm-key-env", "H=BASELINE_SHARED"],                           # a distinct name but the same key value as A0
             arm_key_args()[:-2] + ["--arm-key-env", "H=BASELINE_NOT_SET_ANYWHERE"])
    monkeypatch.delenv("BASELINE_NOT_SET_ANYWHERE", raising=False)
    for extra in cases:
        d = tmp_path / ("b%d" % len(extra))
        assert RUN.main([*real, *extra, "--bundle-dir", str(d)]) == 2 and not d.exists(), extra
    assert no_sockets == []


def test_one_provider_key_per_arm_end_to_end(smoke):
    rid = {c["run_id"]: c["request_id"] for c in smoke["calls"]}
    kid = {r["arm"]: next(f["key_id"] for f in smoke["fake"] if f["request_id"] == rid[r["run_id"]]) for r in smoke["rows"]}
    assert len(set(kid.values())) == 8 and hashlib.sha256(b"").hexdigest()[:8] not in kid.values() and kid["A0"] != kid["A1"]                      # each arm reached the provider under its own key


def test_the_meter_fails_closed_on_an_unknown_rate():
    pricing = PR.load_pricing(APP_DIR)
    tok = {"in": 1000, "out": 100, "cache_read": 0, "cache_c5": 0, "cache_c1": 0}
    known, unknown_flag = PR.meter_usd(pricing, MODEL, MODEL, tok)
    assert unknown_flag is False and known == pytest.approx(0.1 * 1000 / 1e6 + 0.5 * 100 / 1e6)
    usd, flag = PR.meter_usd(pricing, MODEL, "claude-not-in-the-catalog-9", tok)
    top = PR.max_known_rates(pricing)
    assert flag is True and usd > 100 * known and usd >= (10 * 1000 + 50 * 100) / 1e6                          # at least claude-fable-5's 10 and 50 per million
    assert usd == pytest.approx((1000 * top["in"] + 100 * top["out"]) / 1e6) and top["in"] >= 10 and top["out"] >= 50


def test_an_answer_with_no_usage_aborts_the_plan_instead_of_costing_zero(tmp_path):
    fx = [f for f in X.generate_fixtures(1) if f.task_id == "ctl-01"]
    m = {"seed": 1, "model_id": MODEL, "max_turns": 6, "harness_version": "1", "arms": P.make_arms([], [], None, [], harm=False)}
    with FP.FakeProvider(model=MODEL, responder=X.FixtureResponder(fx), omit_usage=True) as p:
        ex = E.Executor(bundle=tmp_path, manifest=m, msha="m", fixtures=fx, pricing=PR.load_pricing(APP_DIR), upstream=p.url, allow_remote=False,
                        api_key="dummy", app_dir=APP_DIR, cap=F.CapGuard(5.0), max_calls=10)
        _, _, abort = ex.run_one({"run_id": "b000o00", "block": 0, "order": 0, "arm": "A0", "task_id": "ctl-01", "rep": 1})
    assert abort is not None and abort.why == "unmetered" and abort.code == F.EXIT_CAP


def run_with_limits(tmp_path, latency_ms=0.0, **limits):
    fx = [f for f in X.generate_fixtures(1) if f.task_id == "tr-dup-01"]
    m = {"seed": 1, "model_id": MODEL, "max_turns": 6, "harness_version": "1", "arms": P.make_arms([], [], None, [], harm=False)}
    with FP.FakeProvider(model=MODEL, responder=X.FixtureResponder(fx), latency_ms=latency_ms) as p:
        ex = E.Executor(bundle=tmp_path, manifest=m, msha="m", fixtures=fx, pricing=PR.load_pricing(APP_DIR), upstream=p.url, allow_remote=False,
                        api_key="dummy", app_dir=APP_DIR, cap=F.CapGuard(5.0), max_calls=100, **limits)
        first = ex.run_one({"run_id": "b000o00", "block": 0, "order": 0, "arm": "A0", "task_id": "tr-dup-01", "rep": 1})
        ex.max_run_usd, ex.max_run_seconds = 1e9, 1e9
        second = ex.run_one({"run_id": "b001o00", "block": 1, "order": 0, "arm": "A0", "task_id": "tr-dup-01", "rep": 1})
    return first, second


def test_a_run_is_killed_on_projected_spend_and_the_plan_goes_on(tmp_path):
    (row1, calls1, abort1), (row2, _, _) = run_with_limits(tmp_path, max_run_usd=1e-9)
    assert abort1 is None and row1["exit_status"] == "aborted_cap" and row1["stop_reason"] == "killed_projected_spend" and len(calls1) == 1
    assert row2["exit_status"] == "ok" and row2["success"] and row2["n_calls"] == 3


def test_a_run_is_killed_on_wall_clock_before_the_next_call(tmp_path):
    (row1, calls1, abort1), (row2, _, _) = run_with_limits(tmp_path, latency_ms=300, max_run_seconds=0.4)
    assert abort1 is None and row1["stop_reason"] == "killed_wall_clock" and row1["exit_status"] == "aborted_cap" and len(calls1) == 2
    assert row2["exit_status"] == "ok" and row2["n_calls"] == 3

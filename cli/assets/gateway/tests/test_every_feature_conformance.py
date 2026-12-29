"""One common run of every connected feature through the real gateway (spec 005, T010, FR-008).

For each feature the registry calls connected (`wired`), the same made-up conversation goes through the real
`app` into the strict stand-in provider (`scripts/scorecard/strict_provider.py`, used as it is) with the feature
off, in shadow and on (only the states the feature has):

  off, shadow  the bytes and headers that leave the gateway are those of a run with every layer killed;
  on           every turn is accepted: no refusal, nothing that had to arrive as sent changed, no thinking block
               silently dropped; or the feature stood down, or had nothing to do.

A gateway layer that raises is caught and the request goes on unchanged, which looks exactly like "nothing to do",
so the gateway's own fault counters are read for every run and any fault is a failure.

A feature that did nothing for the common conversation has proved nothing, so `fixtures/conformance_variants.json`
holds more made-up conversations, each laid over the common one and run only for the features it names, with the same
checks against its own run without layers. A feature acted if any conversation made it act.

The whole run happens once, in its own process, so the state hundreds of features leave behind (memos, counters,
learned tables) cannot reach the other tests.

Run as a script to write the report: `python3 test_every_feature_conformance.py --write <file.md>`.
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[3]
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent / "app"))
sys.path.insert(0, str(ROOT / "scripts" / "scorecard"))

import conftest  # noqa: E402,F401  (redirects every store away from ~/.cheaper before app is imported)

import httpx  # noqa: E402
import pytest  # noqa: E402

import conversation_plan  # noqa: E402
import features  # noqa: E402
import layer_catalog  # noqa: E402
import layer_kit  # noqa: E402
import request_scope  # noqa: E402
import strict_provider as SP  # noqa: E402

CONVERSATION = json.loads((HERE / "fixtures" / "conformance_conversation.json").read_text(encoding="utf-8"))
EXTRA = json.loads((HERE / "fixtures" / "conformance_variants.json").read_text(encoding="utf-8"))
VARIANT_LIST = EXTRA["variants"]
CONNECTED = [f.id for f in features.FEATURES if f.wired and f.id not in features.CLIENT_SIDE]
VARIANTS = ("thinking", "plain")          # as Claude Code sends it; and streamed without thinking
ROUTE_ONLY = ("grok_effort", "meta_fallback")          # they act on one route, so they get their own run
FAULT_KEYS = ("more.error", "more.layer_import_error", "more.layer_shape_error", "more.layer_budget_skip",
              "more.record_error", "own_fault", "trim.error", "shadow.error")
# These report outside the generic stage's sink, so "no sign of it" means the run did not reach them.
MUST_SHOW = ("array_trunc", "pattern", "success_bias", "terminate_shadow", "tool_diet")
_ERROR = re.compile(r"(^|[:_ ])error($|[:_ ])")          # not `error_template`'s own name
_SIGNATURE = re.compile(rb"sig_[0-9a-f]{64}")
_NOTHING = re.compile(r"^(skip:none(: none)?|none)$")     # the layer read the request and found nothing to rewrite

# Failures found by this run that are real and not yet fixed: {feature id: what goes wrong}. Each is a strict
# xfail, so a fix turns the test red until the line is removed. See docs/release/feature-conformance.md.
KNOWN_FAILURES: dict = {}


def conversation(variant: dict | None) -> dict:
    """The common conversation with a variant laid over it; `first_extra` adds text blocks to the opening turn."""
    if variant is None:
        return CONVERSATION
    over = {k: v for k, v in variant.items() if k not in ("name", "for", "first_extra")}
    out = {**CONVERSATION, **over}
    out["first"] = out["first"] + [{"type": "text", "text": t} for t in variant.get("first_extra", ())]
    return out


class Lab:
    """The real gateway wired to the strict provider, with what left the gateway and what it counted."""

    def __init__(self, mp: pytest.MonkeyPatch, tmp: Path):
        import app
        import attribution
        import layers
        import meta_gateway
        import more_layers
        import fingerprints_meta
        from fastapi.testclient import TestClient

        self.mp, self.app, self.layers, self.more = mp, app, layers, more_layers
        conversation_plan.reset()             # an earlier lab's plans are keyed by the same session ids
        self.conv, self._baselines = CONVERSATION, {}
        for name in [k for k in os.environ if k.startswith("CHEAPER_LAYER")]:
            mp.delenv(name)
        mp.setenv("CHEAPER_FEATURES_FILE", str(tmp / "no-features.json"))
        mp.setenv("CHEAPER_LAYER_BREAKER", "off")         # a slow machine must not turn a layer off mid-run

        self.provider = SP.StrictProvider(responder=self._respond).start()
        self.sent: list = []
        self.events: list = []
        self._bridge = httpx.Client(timeout=30.0)
        # With the hook the product's client has: without it no request ever "leaves", so every second turn reads as
        # having gone round Cheaper and the conversation's plan stops every edit (conversation_plan.py).
        mp.setattr(app, "_client", httpx.AsyncClient(
            transport=httpx.MockTransport(self._forward),
            event_hooks={"request": [request_scope.on_provider_request]}))
        url = self.provider.url
        mp.setattr(app, "UPSTREAM", url)
        mp.setattr(app, "ANTHROPIC_MSG_URL", url + "/v1/messages")
        mp.setattr(app, "OPENAI_UPSTREAM", url)
        mp.setattr(app, "OPENAI_CHAT_URL", url + "/v1/chat/completions")
        app._MODEL_AVAILABILITY.clear()

        record = more_layers._Sink.record

        def _record(sink, ev):
            skipped = ev.detail.get("skipped")
            self.events.append((ev.layer, ev.action, ev.reason, tuple(sorted(skipped)) if isinstance(skipped, dict) else ()))
            return record(sink, ev)
        mp.setattr(more_layers._Sink, "record", _record)
        note_skip = attribution.note_skip

        def _note_skip(names, reason, ctx=None):
            self.events.extend((n, "skip", str(reason), ()) for n in names)
            return note_skip(names, reason, ctx)
        mp.setattr(attribution, "note_skip", _note_skip)
        ledger = app.METRICS.record_layer_event

        def _ledger(layer, *a, **kw):
            self.events.append((layer, "ledger row", "", ()))
            return ledger(layer, *a, **kw)
        mp.setattr(app.METRICS, "record_layer_event", _ledger)

        self.meta_gateway = meta_gateway
        upstream = {"url": url, "api": meta_gateway.API_ANTHROPIC, "key_env": "CONFORMANCE_META_KEY",
                    "models": {m: "lab-" + m for m in fingerprints_meta.route_target_ids()}}
        meta_env = {"ROUTER_META_UPSTREAMS": json.dumps({p: upstream for p in meta_gateway.known_provider_ids()}),
                    "ROUTER_META_FALLBACK_MIN_RETRY_AFTER_S": "0",
                    "CONFORMANCE_META_KEY": "lab-not-a-key"}
        self.meta_env = meta_env
        self.client = TestClient(app.app)
        self._n = 0

    def close(self):
        conversation_plan.reset()
        self.provider.stop()
        self._bridge.close()

    # ---- plumbing --------------------------------------------------------------------------------
    def _forward(self, request: httpx.Request) -> httpx.Response:
        assert request.url.host == "127.0.0.1", "the run must never leave this machine"
        if request.method == "POST":
            headers = sorted((k, v) for k, v in request.headers.items()
                             if k not in ("host", "content-length", "connection", "accept-encoding"))
            self.sent.append((request.url.path, _SIGNATURE.sub(b"sig_X", request.content), headers))
        got = self._bridge.request(request.method, str(request.url), content=request.content,
                                   headers=request.headers)
        keep = {k: v for k, v in got.headers.items()
                if k.lower() not in ("content-length", "connection", "transfer-encoding")}
        return httpx.Response(got.status_code, headers=keep, stream=httpx.ByteStream(got.content))

    def _respond(self, ctx):
        scripts = self.conv["assistant"]
        return scripts[min(ctx.turn, len(scripts) - 1)]

    def _counters(self) -> dict:
        import pattern_cache
        import success_bias
        out = dict(self.layers.COUNTERS.snapshot())
        out.update(self.more.COUNTERS.snapshot())
        out.update({"success_bias." + k: v for k, v in success_bias.COUNTERS.items()})
        out.update({"pattern." + k: v for k, v in pattern_cache._TABLE.counters.snapshot().items()})
        out.update({"terminate_shadow." + k[len("shadow."):]: v for k, v in list(out.items()) if k.startswith("shadow.")})
        return out

    # ---- the three conversations -----------------------------------------------------------------
    def _anthropic(self, variant: str, hdrs: dict, statuses: list, quota_first: bool = False):
        c = self.conv
        hdrs = {**hdrs, **c.get("headers", {})}
        messages = [{"role": "user", "content": c["first"]}]
        for turn in range(len(c["assistant"])):
            body = {"model": c["model"], "max_tokens": 4096, "system": c["system"], "tools": c["tools"],
                    "messages": messages, "metadata": {"user_id": "lab-user"}}
            if variant == "thinking":
                body["thinking"] = {"type": "enabled", "budget_tokens": 1024}
            else:
                body["stream"] = True
                if c.get("thinking_off"):
                    body["thinking"] = {"type": "disabled"}
            self.provider.expect(body, hdrs)
            if quota_first:
                self.provider.fail_next(429)
            r = self.client.post("/v1/messages", content=json.dumps(body), headers=hdrs)
            statuses.append(r.status_code)
            if r.status_code != 200 or turn == len(c["followups"]):
                return
            reply = r.json()["content"] if variant == "thinking" else c["assistant"][turn]["content"]
            messages = messages + [{"role": "assistant", "content": reply},
                                   {"role": "user", "content": c["followups"][turn]}]

    def _chat(self, hdrs: dict, statuses: list):
        messages = []
        for text in ("whats 2+2", "thanks, and 3+3?", "one more: 4+4"):
            messages = messages + [{"role": "user", "content": text}]
            r = self.client.post("/v1/chat/completions", headers=hdrs,
                                 content=json.dumps({"model": "grok-4.5", "messages": messages}))
            statuses.append(r.status_code)
            if r.status_code != 200:
                return
            messages = messages + [{"role": "assistant", "content": "OK"}]

    def baseline(self, scenario: str, variant: dict | None = None) -> dict:
        """The run with every layer killed, once per conversation and scenario."""
        key = (scenario, variant["name"] if variant else "")
        if key not in self._baselines:
            self._baselines[key] = self.run(scenario, None, "off", variant)
        return self._baselines[key]

    def run(self, scenario: str, fid: str | None, mode: str, variant: dict | None = None) -> dict:
        """One conversation with `fid` in `mode` (fid None: every layer killed)."""
        import layer_timing
        app, mp = self.app, self.mp
        self.conv = conversation(variant)
        with mp.context() as m:
            layer_timing.TIMING.reset()
            self._n += 1
            hdrs = {"content-type": "application/json", "x-api-key": "lab-not-a-key",
                    "anthropic-version": "2023-06-01", "x-session-id": "conformance-%d" % self._n}
            f = features.BY_ID.get(fid) if fid else None
            if fid is None:
                m.setenv("CHEAPER_LAYERS_DISABLE", "1")
            else:
                m.setenv(f.env, mode)
            if fid == "array_trunc":                      # it admits no tool until the operator names one
                m.setenv("CHEAPER_ARRAY_TRUNC_TOOLS", "Bash")
            trim = {"CHEAPER_LAYER_TRIM": "1"} if (fid, mode) == ("trim", "on") else {}
            m.setattr(app, "LAYER_TRIM_CFG", self.layers.trim_config_from_env(trim))
            sentinel = {"CHEAPER_LAYER_TERMINATE_SHADOW": "1"} if (fid, mode) == ("terminate_shadow", "on") else {}
            m.setattr(self.layers, "SHADOW_CFG", self.layers.shadow_config_from_env(sentinel))
            landed = True
            if f is not None and f.live:
                landed = layer_kit.layer_mode(fid, None, features.effective_env()) == mode

            if scenario == "grok":
                m.setattr(app, "OPENAI_COMPAT_FAMILY", "xai")
                m.setattr(app, "OPENAI_MODELS", {"haiku": "grok-4.5", "sonnet": "grok-4.5", "opus": "grok-4.5"})
                m.setattr(app, "OPENAI_PINNED", set(("haiku", "sonnet", "opus")))
                m.setattr(app, "GROK_EFFORT_ROUTING", (fid, mode) == ("grok_effort", "on"))
            if scenario == "meta":
                env = dict(self.meta_env)
                env["ROUTER_META_FALLBACK"] = "true" if (fid, mode) == ("meta_fallback", "on") else "false"
                gateway = self.meta_gateway.from_env(env)[0]
                m.setattr(app, "META_GW", gateway)

            p = self.provider
            marks = (len(p.refusals), len(p.differences), len(p.dropped_blocks), len(self.sent), len(self.events))
            before = self._counters()
            statuses: list = []
            if scenario == "grok":
                self._chat(hdrs, statuses)
            elif scenario == "meta":
                self._anthropic("plain", hdrs, statuses, quota_first=True)
                p._failures.clear()
            else:
                self._anthropic(scenario, hdrs, statuses)
            after = self._counters()

        differences = [d["what"] for d in p.differences[marks[1]:]]
        sent = self.sent[marks[3]:]
        return {
            "landed": landed, "statuses": statuses, "sent": sent,
            "refusals": [r["part"] for r in p.refusals[marks[0]:]],
            "differences": differences,
            "dropped": len(p.dropped_blocks) - marks[2],
            "delta": {k: after[k] - before.get(k, 0) for k in after if after[k] != before.get(k, 0)},
            "events": self.events[marks[4]:],
        }


# ---- judging one feature -------------------------------------------------------------------------
def _added_betas_only(a: list, b: list) -> bool:
    def betas(sent):
        return [set((dict(h).get("anthropic-beta") or "").split(",")) - {""} for _, _, h in sent]
    return len(a) == len(b) and all(x <= y for x, y in zip(betas(a), betas(b)))


def _check(lab: Lab, fid: str, scenario: str, variant: dict | None, failures: list, reasons: set) -> bool:
    """`fid` off, in shadow and on over one conversation, against the same conversation without layers.
    True when `on` changed what left the gateway."""
    f = features.BY_ID[fid]
    base = lab.baseline(scenario, variant)
    where = scenario if variant is None else variant["name"] + "/" + scenario
    changed = False
    if variant is not None and (base["statuses"] != [200] * len(base["statuses"]) or not base["statuses"]
                                or base["refusals"] or base["differences"] or base["dropped"]):
        failures.append(where + ": the conversation is not accepted without any layer")
    for mode in f.states:
        r = lab.run(scenario, fid, mode, variant)
        tag = "%s/%s" % (where, mode)
        if not r["landed"]:
            failures.append(tag + ": the switch did not land")
        for key, n in sorted(r["delta"].items()):
            if key in FAULT_KEYS or (key.startswith(fid + ".") and _ERROR.search(key[len(fid) + 1:])):
                failures.append("%s: gateway fault counter %s +%d" % (tag, key, n))
        same = r["sent"] == base["sent"]
        if mode in ("off", "shadow"):
            if not same:
                failures.append(tag + ": changed what left the gateway")
            if r["statuses"] != base["statuses"]:
                failures.append(tag + ": status differs from the run without layers")
        else:
            if any(s != 200 for s in r["statuses"]) or not r["statuses"]:
                failures.append("%s: not accepted (statuses %s)" % (tag, r["statuses"]))
            if r["refusals"]:
                failures.append("%s: provider refused, %s changed" % (tag, "/".join(sorted(set(r["refusals"])))))
            bad = set(r["differences"])
            if "anthropic_beta" in bad and _added_betas_only(base["sent"], r["sent"]):
                bad.discard("anthropic_beta")
            if bad:
                failures.append("%s: did not arrive as sent: %s" % (tag, ", ".join(sorted(bad))))
            if r["dropped"] and fid != "meta_fallback":
                failures.append("%s: provider dropped %d thinking blocks" % (tag, r["dropped"]))
            changed = changed or not same
        for layer, action, why, skipped in r["events"]:
            if layer == fid and (_ERROR.search(action) or _ERROR.search(why) or "error" in skipped):
                failures.append(tag + ": the layer's own rewrite failed")
        if mode == f.states[-1]:
            found = set()
            for layer, action, why, skipped in r["events"]:
                if layer == fid:
                    found.add(action + (": " + why if why and why not in action else ""))
                    found.update("left alone: " + k for k in skipped)
            found.update(k[len(fid) + 1:] for k in r["delta"] if k.startswith(fid + "."))
            reasons.update(x for x in found if not _NOTHING.match(x))
    return changed


def _by_design(fid: str) -> str:
    """Why a feature can never change a request, or "" when it can."""
    kind = {r["id"]: r for r in layer_catalog.ROWS + layer_catalog.NEW_ROWS}.get(fid, {}).get("kind")
    if "on" not in features.BY_ID[fid].states:
        return "watch-only, it has no `on`"
    if kind == "advise":
        return "advisory, it never edits a request"
    if kind == "plan":
        return "planner, it writes nothing without the write gate"
    return ""


def judge(lab: Lab, fid: str, variants: list | None = None) -> dict:
    """{"status", "base_status": "acted" | "stood down" | "nothing to do", "reason": str, "failures": [str]}

    `status` counts the common conversation and every variant that names `fid`; `base_status` the common one only."""
    if variants is None:
        variants = [v for v in VARIANT_LIST if fid in v["for"]]
    special = {"grok_effort": ("grok",), "meta_fallback": ("meta",)}.get(fid)
    failures, reasons = [], set()
    changed = [s for s in special or VARIANTS if _check(lab, fid, s, None, failures, reasons)]
    base_status = "acted" if changed else "stood down" if reasons else "nothing to do"
    if not changed and not reasons and fid in MUST_SHOW:
        failures.append("not exercised: the run shows no sign that it was reached")
    for v in () if special else variants:
        hits = [s for s in VARIANTS if _check(lab, fid, s, v, failures, reasons)]
        changed += ["%s in variant %s" % (s, v["name"]) for s in hits]
    if changed:
        status, reason = "acted", "changed the request (%s)" % ", ".join(changed[:3])
    else:
        status = "stood down" if reasons else "nothing to do"
        note = EXTRA["why_not"].get(fid, "")
        parts = list(dict.fromkeys([_by_design(fid), note])) + sorted(reasons)[:4]
        reason = "; ".join(p for p in parts if p)
    return {"status": status, "base_status": base_status, "reason": reason,
            "plain_only": bool(changed) and all(c.startswith("plain") for c in changed),
            "failures": list(dict.fromkeys(failures))}


def baselines_for(lab: Lab) -> dict:
    return {s: lab.baseline(s) for s in VARIANTS + ("grok", "meta")}


def _summary(base: dict) -> dict:
    """What the tests need to know about the runs without layers, as plain data."""
    last = json.loads(base["thinking"]["sent"][-1][1])
    return {"thinking_blocks_checked": sum(1 for m in last["messages"] if m["role"] == "assistant"
                                           for b in m["content"] if b["type"] == "thinking"),
            "runs": {n: {"sent": len(r["sent"]), "statuses": r["statuses"],
                         "problems": r["refusals"] + r["differences"] + ["dropped"] * r["dropped"]}
                     for n, r in base.items()}}


def run_matrix(ids=CONNECTED) -> tuple:
    """(baselines, {id: judgement}) over the whole conversation set."""
    with pytest.MonkeyPatch.context() as mp, tempfile.TemporaryDirectory() as tmp:
        lab = Lab(mp, Path(tmp))
        try:
            base = baselines_for(lab)
            return base, {fid: judge(lab, fid) for fid in ids}
        finally:
            lab.close()


# ---- the tests -----------------------------------------------------------------------------------
@pytest.fixture(scope="module")
def matrix(tmp_path_factory):
    out = tmp_path_factory.mktemp("conformance") / "results.json"
    # Without this session's store paths, so the run's own conftest makes fresh ones and nothing it writes is read here.
    env = {k: v for k, v in os.environ.items() if not k.startswith(("CHEAPER_", "ROUTER_"))}
    done = subprocess.run([sys.executable, str(Path(__file__).resolve()), "--json", str(out)],
                          capture_output=True, text=True, timeout=1200, env=env)
    assert done.returncode == 0, done.stderr[-4000:]
    data = json.loads(out.read_text(encoding="utf-8"))
    return data["without_layers"], data["features"]


@pytest.fixture()
def lab(monkeypatch, tmp_path):
    bench = Lab(monkeypatch, tmp_path)
    yield bench
    bench.close()


def test_the_count_checked_is_the_registry_connected_count(matrix):
    _, results = matrix
    listed = features.describe({"CHEAPER_FEATURES_FILE": os.path.join(tempfile.gettempdir(), "absent.json")})
    connected = {f["id"] for f in listed["features"] if f["wired"]} - features.CLIENT_SIDE
    assert connected, "an empty registry would pass every check below"
    assert set(results) == connected


def test_the_conversation_without_layers_is_accepted_and_has_thinking_to_check(matrix):
    base, _ = matrix
    assert set(base["runs"]) == set(VARIANTS) | {"grok", "meta"}
    for name, run in base["runs"].items():
        assert run["sent"], name
        if name != "meta":                              # meta: a quota answer is provoked, so it is a 429
            assert run["statuses"] == [200, 200, 200], name
        assert not run["problems"], name
    assert base["thinking_blocks_checked"] == 2, "without earlier thinking to verify, the provider cannot refuse"


@pytest.mark.parametrize("fid", [
    pytest.param(i, marks=pytest.mark.xfail(strict=True, reason=KNOWN_FAILURES[i])) if i in KNOWN_FAILURES else i
    for i in CONNECTED])
def test_feature_conforms(matrix, fid):
    _, results = matrix
    assert results[fid]["failures"] == []


# ---- planted features: the run must catch each ---------------------------------------------------
PLANT_AT = layer_catalog.CODE_NAMES[0]          # a connected layer of the generic stage; its module is replaced


def _plant(monkeypatch, pre_forward):
    plant = type(sys)("conformance_plant")
    plant.pre_forward = pre_forward
    real = layer_catalog.load
    monkeypatch.setattr(layer_catalog, "load", lambda name: plant if name == PLANT_AT else real(name))


def _judged_plant(lab, monkeypatch, pre_forward) -> str:
    _plant(monkeypatch, pre_forward)
    failures = judge(lab, PLANT_AT, [])["failures"]
    return "\n".join(failures)


def _edited(body: dict, text: str) -> dict:
    first = body["messages"][0]
    content = [{**first["content"][0], "text": first["content"][0]["text"] + text}] + first["content"][1:]
    return {**body, "messages": [{**first, "content": content}] + body["messages"][1:]}


def test_an_unplanted_layer_passes(lab):
    assert judge(lab, PLANT_AT, [])["failures"] == []


def test_a_planted_byte_change_in_shadow_is_caught(lab, monkeypatch):
    found = _judged_plant(lab, monkeypatch, lambda body, **kw: (_edited(body, " ."), None))
    assert "thinking/shadow: changed what left the gateway" in found
    assert "plain/shadow: changed what left the gateway" in found


def test_a_planted_fault_is_caught(lab, monkeypatch):
    def boom(body, **kw):
        raise RuntimeError("planted")
    found = _judged_plant(lab, monkeypatch, boom)
    assert "gateway fault counter more.error" in found


def test_a_planted_edit_of_an_earlier_turn_is_refused(lab, monkeypatch):
    calls = []

    def drift(body, **kw):
        calls.append(1)
        return _edited(body, " %d" % len(calls)), None          # a different earlier turn on every request
    found = _judged_plant(lab, monkeypatch, drift)
    assert "thinking/on: provider refused, messages changed" in found


def test_a_planted_loss_of_a_tool_call_is_caught(lab, monkeypatch):
    def cut(body, **kw):
        return {**body, "messages": body["messages"][-1:]}, None
    found = _judged_plant(lab, monkeypatch, cut)
    assert "did not arrive as sent: tool_use_ids" in found


def test_a_planted_rewrite_that_raises_inside_the_shared_engine_is_caught(lab, monkeypatch):
    """`CodeLayer` catches a raising transform itself, counts no gateway fault and reports `skip:none`."""
    import code_layer

    def broken(src):
        raise RuntimeError("planted")
    found = _judged_plant(lab, monkeypatch, code_layer.CodeLayer(PLANT_AT, broken).pre_forward)
    assert "thinking/on: the layer's own rewrite failed" in found


MARK = "# planted-only-here"
PLANT_VARIANT = {"name": "planted", "for": [PLANT_AT],
                 "first_extra": ["```python\n%s\nplanted = 1\n```" % MARK]}


def test_a_planted_feature_that_acts_only_on_a_variant_is_reported_as_acted(lab, monkeypatch):
    import code_layer

    def strip(src):
        return src.replace(MARK + "\n", ""), int(MARK in src), {}
    _plant(monkeypatch, code_layer.CodeLayer(PLANT_AT, strip).pre_forward)
    assert judge(lab, PLANT_AT, [])["status"] != "acted"          # the control: the common conversation alone
    got = judge(lab, PLANT_AT, [PLANT_VARIANT])
    assert got["failures"] == []
    assert got["base_status"] != "acted" and got["status"] == "acted"
    assert "in variant planted" in got["reason"]


def test_a_planted_damage_that_only_a_variant_shows_is_caught(lab, monkeypatch):
    def cut(body, **kw):
        if MARK not in json.dumps(body):
            return body, None
        return {**body, "messages": body["messages"][-1:]}, None
    _plant(monkeypatch, cut)
    failures = judge(lab, PLANT_AT, [PLANT_VARIANT])["failures"]
    assert "planted/thinking/on: did not arrive as sent: tool_use_ids" in failures
    assert all(f.startswith("planted/") for f in failures)


def test_every_variant_has_earlier_turns_and_tool_calls_to_lose(lab):
    """Without them "earlier turns and tool calls kept" would pass over nothing."""
    assert VARIANT_LIST
    names = [v["name"] for v in VARIANT_LIST]
    assert len(names) == len(set(names))
    for v in VARIANT_LIST:
        assert v["for"] and set(v["for"]) <= set(CONNECTED), v["name"]
        run = lab.baseline("thinking", v)
        assert not (run["refusals"] or run["differences"] or run["dropped"]), v["name"]
        sent = conversation(v)
        requests = min(len(sent["assistant"]), len(sent["followups"]) + 1)
        assert requests >= 3 and run["statuses"] == [200] * requests, v["name"]
        messages = json.loads(run["sent"][-1][1])["messages"]
        kinds = {b["type"] for m in messages if isinstance(m["content"], list) for b in m["content"]}
        assert len(messages) == 2 * requests - 1 and "thinking" in kinds, v["name"]
        if sent["assistant"][0]["stop_reason"] == "tool_use":
            assert {"tool_use", "tool_result"} <= kinds, v["name"]


# ---- the report ----------------------------------------------------------------------------------
def report(results: dict) -> str:
    outcomes = ("acted", "stood down", "nothing to do")
    counts = {s: sum(1 for r in results.values() if r["status"] == s and not r["failures"]) for s in outcomes}
    before = {s: sum(1 for r in results.values() if r["base_status"] == s) for s in outcomes}
    failed = sorted(i for i, r in results.items() if r["failures"])
    lines = [
        "# Feature conformance through the whole gateway", "",
        "Generated by `cli/assets/gateway/tests/test_every_feature_conformance.py --write` (spec 005, T010, FR-008).",
        "Do not edit by hand.", "",
        "Why: the features were unit-tested one by one, and none had been run through the whole gateway. The test",
        "checks each on every gateway run, so a feature added later is covered without an edit; regenerate this page",
        "with `--write` when one is. It reads the gateway and changes nothing in it.", "",
        "## What was run", "",
        "Each connected feature got one common made-up three-turn conversation (Python code, repeated tool results, a system",
        "prompt, tools) through the real gateway into the strict stand-in provider, off, in shadow and on, twice: with",
        "thinking as Claude Code sends it, and streamed without thinking. `grok_effort` and `meta_fallback` act on one",
        "route only and got a run on that route. `array_trunc` admits no tool by default, so it was run with `Bash`",
        "named. No real provider was called.", "",
        "A feature that did nothing for that conversation then got the made-up variants in",
        "`tests/fixtures/conformance_variants.json` that name it: a code or prose sample holding what its module looks for,",
        "or a conversation of another shape (repeated and re-read tool results, no tools, another model). The same checks",
        "ran on each variant, against that variant without layers.", "",
        "\"Nothing to do\" means the feature recorded nothing for any conversation it got. It is not a pass of its",
        "behaviour.",
        "\"Acted\" means it changed the request and the stand-in accepted it. Whether the answer is as good was not",
        "measured, and the stand-in does not check the whole request schema of a real provider.", "",
        "%d features acted only streamed without thinking. There the stand-in has no thinking block to verify, so an edit"
        % sum(1 for r in results.values() if r["plain_only"] and not r["failures"]),
        "of an earlier turn is not refused: they changed the request, were accepted and kept their tool calls, no more.",
        "",
        "A feature that did not act says why. Advisory, planner, watch-only, measure-only and shadow-only ones cannot",
        "change a request. The others need a condition no conversation here created: their rewrite is not exercised.", "",
        "## Counts", "",
        "| Outcome | Common conversation only | With the variants |", "|---|---|---|",
        "| Connected and checked | %d | %d |" % (len(results), len(results)),
        "| Acted | %d | %d |" % (before["acted"], counts["acted"]),
        "| Stood down | %d | %d |" % (before["stood down"], counts["stood down"]),
        "| Nothing to do | %d | %d |" % (before["nothing to do"], counts["nothing to do"]),
        "| Failed (any conversation) | | %d |" % len(failed), "",
        "## Follow-ups: one line per failure", ""]
    if failed:
        lines += ["- [ ] `%s`: %s" % (i, "; ".join(results[i]["failures"])) for i in failed]
    else:
        lines.append("None.")
    lines += ["", "## Every connected feature", "", "| Feature | Outcome | Reason |", "|---|---|---|"]
    for i in sorted(results):
        r = results[i]
        status = "FAILED" if r["failures"] else r["status"]
        reason = "see follow-ups" if r["failures"] else r["reason"]
        lines.append("| `%s` | %s | %s |" % (i, status, reason.replace("|", "\\|")))
    return "\n".join(lines) + "\n"


if __name__ == "__main__":
    if len(sys.argv) != 3 or sys.argv[1] not in ("--write", "--json"):
        raise SystemExit("usage: test_every_feature_conformance.py --write <file.md> | --json <file.json>")
    base, found = run_matrix()
    target = Path(sys.argv[2])
    target.parent.mkdir(parents=True, exist_ok=True)
    if sys.argv[1] == "--json":
        target.write_text(json.dumps({"without_layers": _summary(base), "features": found}), encoding="utf-8")
    else:
        text = report(found)
        target.write_text(text, encoding="utf-8")
        print(text.split("## Every connected feature")[0])

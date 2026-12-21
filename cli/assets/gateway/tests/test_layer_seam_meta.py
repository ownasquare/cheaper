"""The seam must not carry the layer's Anthropic-only edit into the Meta quota fallback.

Found in review by the decide-path owner (`local_10d3b300`), reproduced here from their probe.
`messages()` hands `body` to `_meta_fallback_for(request, body, ...)`. If the seam REBINDS `body`
to the edited copy, a quota-exhausted Anthropic answer overflows to a Meta provider carrying
`context_management`, a field only the Anthropic API defines. The seam therefore gives the edited
body its own name (`up_body`) and never rebinds `body`.

What this proves, against a FAKE upstream: the bytes each upstream receives. It does not prove what a
real Meta provider does with an unknown field (unverified), only that Cheaper does not send it.

Two properties, each with its control:
* the Anthropic call DOES carry the edit and the beta header (the layer really ran), so a pass on
  the Meta side cannot be an artefact of the layer being off;
* the Meta call carries neither, and was actually made (the fallback really fired).
"""

import os
import sys

sys.path.insert(0, os.path.dirname(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "app"))

import layers  # noqa: E402
import meta_gateway as MG  # noqa: E402
from test_app_meta_wiring import (  # noqa: E402,F401  (env is a fixture, imported by name)
    HARD, META_HOSTS, MSG_HEADERS, env, make_gw, msgs, quota,
)

TOOLS = [{"name": "Read", "input_schema": {"type": "object"}}]


def _overflow(env, monkeypatch, trim_on):
    app_module, client, up, _ = env
    monkeypatch.setattr(app_module, "META_GW", make_gw(api=MG.API_ANTHROPIC, fallback=True))
    monkeypatch.setattr(app_module, "LAYER_TRIM_CFG", layers.TrimConfig(enabled=trim_on))
    up.plan["api.anthropic.com"] = [quota(402)]
    body = msgs("claude-opus-5", HARD)
    body["tools"] = TOOLS
    r = client.post("/v1/messages", json=body, headers=MSG_HEADERS)
    anthropic = [c for c in up.calls if c["host"] == "api.anthropic.com"][-1]
    meta = up.calls[-1]
    return r, anthropic, meta


def test_the_meta_fallback_receives_neither_the_edit_nor_the_beta(env, monkeypatch):
    r, anthropic, meta = _overflow(env, monkeypatch, trim_on=True)
    # controls: the layer ran on the Anthropic call, and the fallback really reached Meta
    assert "context_management" in anthropic["body"], "control: the layer must have run"
    assert anthropic["headers"].get("anthropic-beta") == layers.BETA_CONTEXT_MANAGEMENT
    assert meta["host"] in META_HOSTS, "control: the fallback must have fired"
    assert r.status_code == 200
    # the property
    assert "context_management" not in meta["body"], "Anthropic-only field leaked to Meta"
    assert "anthropic-beta" not in meta["headers"]


def test_with_the_layer_off_neither_call_carries_the_edit(env, monkeypatch):
    r, anthropic, meta = _overflow(env, monkeypatch, trim_on=False)
    assert meta["host"] in META_HOSTS and r.status_code == 200
    assert "context_management" not in anthropic["body"]
    assert "context_management" not in meta["body"]

"""The "more" seam must not carry its Anthropic-shaped edit into the Meta quota fallback.

The same review finding as `test_layer_seam_meta.py`, for this seam: `messages()` hands `body` to
`_meta_fallback_for`. If the call rebinds `body` to the edited copy, a quota-exhausted Anthropic answer
overflows to a Meta provider carrying our brevity hint. The edit has its own name, `up_body`.

Against a FAKE upstream: this proves the bytes each upstream receives, not what a real Meta provider
does with them. Each property has its control: the Anthropic call really carried the hint, and the
fallback really reached a Meta host.
"""

import json
import os
import sys

sys.path.insert(0, os.path.dirname(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "app"))

import layers  # noqa: E402
import meta_gateway as MG  # noqa: E402
from test_app_meta_wiring import (  # noqa: E402,F401  (env is a fixture, imported by name)
    HARD, META_HOSTS, MSG_HEADERS, env, make_gw, msgs, quota,
)

HINT = "Keep your answer concise"


def _overflow(env, monkeypatch, on):
    app_module, client, up, _ = env
    # The two tests post one conversation with the switch on and then off; a plan would keep it on (spec 002 T019).
    monkeypatch.setattr(app_module.conversation_plan, "begin", lambda *a: None)
    monkeypatch.setattr(app_module, "META_GW", make_gw(api=MG.API_ANTHROPIC, fallback=True))
    monkeypatch.setattr(app_module, "LAYER_TRIM_CFG", layers.TrimConfig(enabled=False))
    if on:
        monkeypatch.setenv("CHEAPER_LAYER_BUDGET", "on")
    else:
        monkeypatch.delenv("CHEAPER_LAYER_BUDGET", raising=False)
    up.plan["api.anthropic.com"] = [quota(402)]
    body = msgs("claude-opus-5", HARD + " Please summarize your answer.")
    body["max_tokens"] = 4096
    body["thinking"] = {"type": "disabled"}        # or `budget` stands down on a model that can think unasked
    r = client.post("/v1/messages", json=body, headers=MSG_HEADERS)
    anthropic = [c for c in up.calls if c["host"] == "api.anthropic.com"][-1]
    return r, anthropic, up.calls[-1]


def test_the_meta_fallback_never_receives_the_hint(env, monkeypatch):
    r, anthropic, meta = _overflow(env, monkeypatch, on=True)
    assert HINT in json.dumps(anthropic["body"]), "control: the layer must have run on the Anthropic call"
    assert meta["host"] in META_HOSTS, "control: the fallback must have fired"
    assert r.status_code == 200
    assert HINT not in json.dumps(meta["body"]), "the hint leaked to the Meta provider"


def test_with_the_layer_off_neither_call_carries_a_hint(env, monkeypatch):
    r, anthropic, meta = _overflow(env, monkeypatch, on=False)
    assert meta["host"] in META_HOSTS and r.status_code == 200
    assert HINT not in json.dumps(anthropic["body"]) and HINT not in json.dumps(meta["body"])

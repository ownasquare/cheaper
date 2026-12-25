#!/usr/bin/env python3
"""Can `hoist` and `delta` act on the lab's conversations? (specs/002-feature-evaluation, T013)

Each shape of `workloads.py` is sent through a sandbox gateway (`baseline_sandbox.GatewayProc`: own home and stores, no
inherited key) with both features on, to the strict stand-in provider. Every request gets exactly one outcome per
feature: `acted`, the feature's own reason for not acting, `trim_active` (the stage stood both down) or
`not_run_on_route` (the route never calls the stage). A request with no such outcome stops the run.

Arms:
  today             the requests as the lab makes them; no session id is added
  session           CHEAPER_CLAUDE_SESSION_KEY=1; the two shapes with no id of their own get a made-up `x-session-id`
  today_no_edits    LAB ONLY: as `today`, without the body's `context_management`
  session_no_edits  LAB ONLY: as `session`, without the body's `context_management`

    python3 scripts/scorecard/reach_probe.py [--full] [--seed N] [--json PATH]

Notes and results: docs/scorecard/2026-12-24-hoist-delta-reach.md.
"""
from __future__ import annotations

import argparse
import collections
import contextvars
import importlib.util
import json
import os
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
GATEWAY_APP = HERE.parents[1] / "cli" / "assets" / "gateway" / "app"
for _p in (str(HERE), str(HERE.parent / "baseline")):
    if _p not in sys.path:
        sys.path.append(_p)
import baseline_sandbox as sandbox  # noqa: E402
import strict_provider  # noqa: E402
import workloads  # noqa: E402

FEATURES = ("hoist", "delta")
ARMS = ("today", "session", "today_no_edits", "session_no_edits")
ACTED, ROUTE, TRIM = "acted", "not_run_on_route", "trim_active"
PLANTS = {"never": "planted_never"}
_ROUTES = ("/v1/messages", "/v1/chat/completions")
_SHIM = "import sys\nsys.path.insert(0, %r)\nimport reach_probe\napp = reach_probe.load_gateway()\n"


class ProbeError(RuntimeError):
    """The count cannot be trusted."""


# ---- inside the sandbox gateway ----------------------------------------------------------------
def load_gateway():
    """The real gateway app, with one JSON line written per model request. Changes no request and no decision."""
    sys.path.insert(0, str(GATEWAY_APP))
    spec = importlib.util.spec_from_file_location("gateway_under_probe", GATEWAY_APP / "app.py")
    gateway = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = gateway
    spec.loader.exec_module(gateway)
    import cache_prefix
    import layers
    import more_layers

    current: contextvars.ContextVar = contextvars.ContextVar("reach_probe", default=None)
    plain_pre, plain_more = cache_prefix.CacheLayer.pre_forward, more_layers.apply_more

    def pre_forward(layer, body, **kw):
        new_body, ctx = plain_pre(layer, body, **kw)
        row = current.get()
        if row is not None:
            row["own"][layer.LAYER] = None if ctx is None else (ACTED if ctx.applied else ctx.reason)
        return new_body, ctx

    def apply_more(*a, **kw):
        row = current.get()
        before = more_layers.COUNTERS.snapshot()
        out = plain_more(*a, **kw)
        if row is not None:
            after = more_layers.COUNTERS.snapshot()
            row["stage"] = True
            row["trim_active"] = after.get("more.cache_skipped_trim_active", 0) > before.get(
                "more.cache_skipped_trim_active", 0)
            row["errors"] += after.get("more.error", 0) - before.get("more.error", 0)
        return out

    cache_prefix.CacheLayer.pre_forward, more_layers.apply_more = pre_forward, apply_more

    if os.environ.get("REACH_PROBE_PLANT") == "never":          # the test's own planted feature, in hoist's place
        import hoist

        class Never(cache_prefix.CacheLayer):
            LAYER = "hoist"

            def decide(self, an, cb, prev, session, now):
                return {"reason": PLANTS["never"]}

        hoist._DEFAULT = Never()

    log = os.environ["REACH_PROBE_LOG"]

    async def probed(scope, receive, send):
        if scope["type"] != "http" or scope["method"] != "POST" or scope["path"] not in _ROUTES:
            return await gateway.app(scope, receive, send)
        row = {"path": scope["path"], "stage": False, "trim_active": False, "errors": 0, "own": {}}
        faults = layers.COUNTERS.snapshot().get("own_fault", 0)
        token = current.set(row)
        try:
            await gateway.app(scope, receive, send)
        finally:
            current.reset(token)
            row["errors"] += layers.COUNTERS.snapshot().get("own_fault", 0) - faults
            with open(log, "a", encoding="utf-8") as fh:
                fh.write(json.dumps(row) + "\n")

    return probed


# ---- outside -----------------------------------------------------------------------------------
def outcome(row: dict, feature: str) -> str:
    """The one outcome of one request for one feature."""
    if row["errors"]:
        raise ProbeError("the gateway reported a fault of its own on %s" % row["path"])
    if feature in row["own"]:
        if row["own"][feature] is None:
            raise ProbeError("%s is switched off in the sandbox" % feature)
        return row["own"][feature]
    if not row["stage"]:
        return ROUTE
    if row["trim_active"]:
        return TRIM
    raise ProbeError("no outcome for %s on %s" % (feature, row["path"]))


def adapt(request: dict, arm: str, session: str) -> dict:
    """The request as this arm sends it. The caller's own request is not changed."""
    headers, body = dict(request["headers"]), request["body"]
    if arm.startswith("session") and "x-claude-code-session-id" not in headers:
        headers["x-session-id"] = session
    if arm.endswith("_no_edits"):
        body = {k: v for k, v in body.items() if k != "context_management"}
    return {"path": request["path"], "headers": headers, "body": body}


def _send(chat, url: str, arm: str, session: str) -> int:
    sent, request = 0, next(chat)
    while True:
        answer = workloads.post(url, adapt(request, arm, session))
        sent += 1
        try:
            request = chat.send(answer)
        except StopIteration:
            return sent


def run_shape(shape: str, arm: str, *, seed=1, turns=workloads.TURNS, tokens=workloads.TOKENS, plant="") -> dict:
    """One chat through a fresh gateway and provider: {"requests": n, "hoist": Counter, "delta": Counter}."""
    if arm not in ARMS:
        raise ValueError("arm is one of %s" % ", ".join(ARMS))
    with tempfile.TemporaryDirectory(prefix="cheaper-reach-") as root, \
            strict_provider.StrictProvider(responder=workloads.responder) as provider:
        root = Path(root)
        shim = root / "shim"
        shim.mkdir()
        (shim / "app.py").write_text(_SHIM % str(HERE), encoding="utf-8")
        log = root / "requests.jsonl"
        port = sandbox.free_port()
        env = sandbox.sandbox_env(root, port, provider.url, "unused", features_on=FEATURES)
        for name in [n for n in env if n.startswith("ROUTER_")]:
            del env[name]                                       # the product's own routing defaults
        env.update({"OPENAI_UPSTREAM_URL": provider.url, "REACH_PROBE_LOG": str(log), "REACH_PROBE_PLANT": plant})
        if arm.startswith("session"):
            env["CHEAPER_CLAUDE_SESSION_KEY"] = "1"
        gateway = sandbox.GatewayProc(shim, root, port, env)
        try:
            gateway.start()
            sent = _send(workloads.make(shape, seed, turns, tokens), gateway.url, arm, "lab-%s-%d" % (shape, seed))
        finally:
            gateway.stop()
        rows = [json.loads(line) for line in log.read_text(encoding="utf-8").splitlines()]
        if not sent == len(rows) == len(provider.calls) or provider.refusals:
            raise ProbeError("%s/%s: sent %d, seen %d, reached the provider %d, refused %d" % (
                shape, arm, sent, len(rows), len(provider.calls), len(provider.refusals)))
        out = {"requests": sent}
        for feature in FEATURES:
            out[feature] = collections.Counter(outcome(row, feature) for row in rows)
        return out


def probe(shapes=workloads.SHAPES, arms=ARMS, **kw) -> dict:
    """{arm: {shape: {"requests": n, "hoist": {reason: n}, "delta": {reason: n}}}}"""
    return {arm: {shape: run_shape(shape, arm, **kw) for shape in shapes} for arm in arms}


def table(result: dict) -> str:
    """One Markdown table per arm."""
    out = []
    for arm, shapes in result.items():
        out += ["", "### `%s`" % arm, "", "| Shape | Requests | hoist | delta |", "|---|---|---|---|"]
        for shape, row in shapes.items():
            cells = [", ".join("%s %d" % (reason, n) for reason, n in sorted(row[f].items())) for f in FEATURES]
            out.append("| `%s` | %d | %s | %s |" % (shape, row["requests"], cells[0], cells[1]))
        totals = [sum((row[f] for row in shapes.values()), collections.Counter()) for f in FEATURES]
        out.append("| all | %d | %s | %s |" % (sum(row["requests"] for row in shapes.values()), *[
            ", ".join("%s %d" % (reason, n) for reason, n in sorted(total.items())) for total in totals]))
    return "\n".join(out) + "\n"


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Count why hoist and delta do not act, per shape.")
    parser.add_argument("--full", action="store_true", help="%d turns at %d tokens" % (
        workloads.FULL_TURNS, workloads.FULL_TOKENS))
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--json", help="also write the counts here")
    args = parser.parse_args(argv)
    turns, tokens = (workloads.FULL_TURNS, workloads.FULL_TOKENS) if args.full else (workloads.TURNS, workloads.TOKENS)
    result = probe(seed=args.seed, turns=turns, tokens=tokens)
    print(table(result))
    if args.json:
        Path(args.json).write_text(json.dumps(result, indent=1, sort_keys=True) + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())

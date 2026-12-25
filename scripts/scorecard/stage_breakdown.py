#!/usr/bin/env python3
"""Where does one request's time go in the gateway? (specs/002-feature-evaluation, T011, "Explain the 1.2 seconds")

A sandbox gateway (`baseline_sandbox.GatewayProc`: own home and stores, no inherited key) gets a made-up chat of
`workloads.py` against the strict stand-in provider. Timers are put around the gateway's own seams from outside, so no
product file changes. Every millisecond of a request goes to exactly one part (a part inside another is taken out of
it): importing modules, parsing and writing JSON, model discovery, each feature, the other named steps, the time
outside the app, and `everything else`, which is what no timer covered.

Arms (all with the latency breaker off unless the name says otherwise, so every request does the same work):
  shadow               every feature that allows it in shadow; the login is not a key, so no model list is asked
  shadow_discovery_ok  the same; model discovery is answered at once
  off                  every feature off; no model list is asked
  shadow_breaker       as `shadow`, with the product's own latency breaker left on
  shadow_bare          as `shadow`, with no timers at all: what the timers themselves cost

    python3 scripts/scorecard/stage_breakdown.py [--arms a,b] [--requests 50] [--repeats 3] [--tokens 32000]
                                                 [--shape claude_main] [--json PATH] [--commit SHA]

Notes and results: docs/machine-cost/2026-12-24-stage-breakdown.md.
"""
from __future__ import annotations

import argparse
import collections
import contextvars
import functools
import importlib
import importlib.util
import json
import os
import platform
import statistics
import subprocess
import sys
import tempfile
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
GATEWAY_APP = HERE.parents[1] / "cli" / "assets" / "gateway" / "app"
for _p in (str(HERE), str(HERE.parent / "baseline")):
    if _p not in sys.path:
        sys.path.append(_p)
import baseline_sandbox as sandbox  # noqa: E402
import strict_provider  # noqa: E402
import workloads  # noqa: E402

ARMS = ("shadow", "shadow_discovery_ok", "off", "shadow_breaker", "shadow_bare")
_API_KEY = "sk-ant-" + "api03-" + "made-up-key"       # made up; only its form matters
DEFAULT_ARMS = ARMS
FEATURE = "feature:"
OTHER, OUTSIDE = "everything else", "outside the gateway app"
IMPORT, PARSE, DISCOVERY, PROVIDER = "import", "parse and write", "model discovery", "provider answer"
BOOKKEEPING, SWITCHES, EVIDENCE = "feature stage bookkeeping", "switch lookups", "evidence records"
FRAMEWORK, RELAY = "web framework before the handler", "relaying the answer"
_MESSAGES = "/v1/messages"
_SHIM = "import sys\nsys.path.insert(0, %r)\nimport stage_breakdown\napp = stage_breakdown.load_gateway()\n"
# (module, attribute, layer id): the features `more_layers` calls by name rather than through the catalog
_DIRECT = (("marginal_resize", "pre_forward", "resize"), ("tool_subset", "pre_forward", "tool_subset"),
           ("importance_prune", "pre_forward", "prune"), ("nonllm_compress", "pre_forward", "nonllm_compress"),
           ("output_budget", "pre_forward", "budget"), ("quota_scheduler", "pre_forward", "quota"),
           ("prefetch", "pre_forward", "prefetch"), ("session_tool_share", "pre_forward", "session_tool_share"),
           ("midstream_cap", "pre_forward", "midstream_cap"), ("constrained_decode", "plan", "constrain"))


class BreakdownError(RuntimeError):
    """The figures cannot be trusted."""


# ---- inside the sandbox gateway ----------------------------------------------------------------
_ROW: contextvars.ContextVar = contextvars.ContextVar("stage_row", default=None)
_FRAME: contextvars.ContextVar = contextvars.ContextVar("stage_frame", default=None)


class span:
    """Time one part. Exclusive: what a nested span takes is not counted again. No row, no timing."""

    def __init__(self, name: str):
        self.name, self.child = name, 0.0

    def __enter__(self):
        self.row = _ROW.get()
        if self.row is None:
            return self
        self.parent = _FRAME.get()
        self.token = _FRAME.set(self)
        self.start = time.perf_counter()
        return self

    def __exit__(self, *exc):
        if self.row is None:
            return False
        ms = (time.perf_counter() - self.start) * 1000.0
        _FRAME.reset(self.token)
        self.row["parts"][self.name] += max(0.0, ms - self.child)
        if self.parent is None:
            self.row["top_ms"] += ms
        else:
            self.parent.child += ms
        return False


def _inside_feature() -> bool:
    frame = _FRAME.get()
    while frame is not None:
        if frame.name.startswith(FEATURE):
            return True
        frame = getattr(frame, "parent", None)
    return False


def _timed(obj, attr: str, name: str, *, outside_features: bool = False) -> None:
    """Replace `obj.attr` with a timed one. A missing attribute is an error: a silent gap would read as zero."""
    real = getattr(obj, attr)

    @functools.wraps(real)
    def wrapper(*a, **kw):
        if outside_features and _inside_feature():
            return real(*a, **kw)
        with span(name):
            return real(*a, **kw)

    setattr(obj, attr, wrapper)


def _timed_async(obj, attr: str, name: str) -> None:
    real = getattr(obj, attr)

    @functools.wraps(real)
    async def wrapper(*a, **kw):
        with span(name):
            return await real(*a, **kw)

    setattr(obj, attr, wrapper)


def _sleeping(real, ms: float, when=lambda *a: True):
    @functools.wraps(real)
    def wrapper(*a, **kw):
        if when(*a):
            time.sleep(ms / 1000.0)
        return real(*a, **kw)

    return wrapper


class _Json:
    """The `json` of app.py, with `loads` and `dumps` timed."""

    def __init__(self, real, plant_ms: float):
        self._real = real
        self._loads = _sleeping(real.loads, plant_ms, lambda s, *a: len(s) > 2000) if plant_ms else real.loads

    def __getattr__(self, name):
        return getattr(self._real, name)

    def loads(self, *a, **kw):
        if _FRAME.get() is not None:
            return self._loads(*a, **kw)
        with span(PARSE):
            return self._loads(*a, **kw)

    def dumps(self, *a, **kw):
        if _FRAME.get() is not None:
            return self._real.dumps(*a, **kw)
        with span(PARSE):
            return self._real.dumps(*a, **kw)


def _plant() -> tuple:
    """STAGE_PLANT is `<where>=<ms>`: parse, import:<module> or feature:<layer id>. For the tests."""
    raw = os.environ.get("STAGE_PLANT", "")
    if not raw:
        return "", "", 0.0
    where, ms = raw.rsplit("=", 1)
    kind, _, name = where.partition(":")
    return kind, name, float(ms)


def load_gateway():
    """The real gateway app, with one JSON line written per model request. Changes no request and no decision."""
    sys.path.insert(0, str(GATEWAY_APP))
    spec = importlib.util.spec_from_file_location("gateway_under_timing", GATEWAY_APP / "app.py")
    gateway = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = gateway
    spec.loader.exec_module(gateway)
    if os.environ.get("STAGE_BARE"):
        return gateway.app
    instrument(gateway, os.environ["STAGE_LOG"])
    return instrumented_app(gateway, os.environ["STAGE_LOG"])


def instrument(gateway, log: str) -> None:
    import attribution
    import cache_prefix
    import layer_catalog
    import layer_kit
    import more_layers

    kind, target, plant_ms = _plant()

    # import: every module that is not loaded yet goes through this one function, `import x` and import_module alike
    bootstrap = importlib._bootstrap
    real_load = bootstrap._find_and_load
    if kind == "import":
        real_load = _sleeping(real_load, plant_ms, lambda name, *a: name == target)

    def find_and_load(name, import_):
        row = _ROW.get()
        if row is None or name in sys.modules:        # import_module comes here for a loaded module too
            return real_load(name, import_)
        row["imported"].append(name)
        with span(IMPORT):
            return real_load(name, import_)

    bootstrap._find_and_load = find_and_load

    # features from the catalog: `load` gives the module of an id, `call_layer` runs it
    ids: dict = {}
    plain_load, plain_call, plain_post = layer_catalog.load, layer_catalog.call_layer, layer_catalog.call_post

    def load(name):
        mod = plain_load(name)
        if mod is not None:
            ids[id(mod)] = name
        return mod

    def named(mod):
        return FEATURE + ids.get(id(mod), str(getattr(mod, "__name__", "unknown")))

    def call_layer(mod, body, **kw):
        row = _ROW.get()
        if row is not None:
            row["ran"].add(named(mod))
        with span(named(mod)):
            return plain_call(mod, body, **kw)

    def call_post(mod, ctx, usage, **kw):
        with span(named(mod)):
            return plain_post(mod, ctx, usage, **kw)

    if kind == "feature":
        planted = plain_load(target)
        planted.pre_forward = _sleeping(planted.pre_forward, plant_ms)
    layer_catalog.load, layer_catalog.call_layer, layer_catalog.call_post = load, call_layer, call_post

    # features called by name
    for module, attr, layer in _DIRECT:
        mod = importlib.import_module(module)
        real = getattr(mod, attr)

        def direct(*a, _real=real, _name=FEATURE + layer, **kw):
            row = _ROW.get()
            if row is not None and _name != FEATURE + "constrain":   # app.py calls this one even when it is off
                row["ran"].add(_name)
            with span(_name):
                return _real(*a, **kw)

        setattr(mod, attr, functools.wraps(real)(direct))

    plain_pre = cache_prefix.CacheLayer.pre_forward

    def pre_forward(layer, body, **kw):
        row = _ROW.get()
        if row is not None:
            row["ran"].add(FEATURE + layer.LAYER)
        with span(FEATURE + layer.LAYER):
            return plain_pre(layer, body, **kw)

    cache_prefix.CacheLayer.pre_forward = pre_forward
    _timed(cache_prefix, "run_cache_layers", "cache layers, shared part")

    # the two stages app.py calls, and the work each leaves for after the answer
    for module, attr, name in ((gateway.layers, "apply_request", FEATURE + "trim"),
                               (more_layers, "apply_more", BOOKKEEPING)):
        real = getattr(module, attr)

        def stage(*a, _real=real, _name=name, **kw):
            with span(_name):
                body, headers, done = _real(*a, **kw)

            def after(usage):
                with span("feature work after the answer" if _name == BOOKKEEPING else _name):
                    return done(usage)

            return body, headers, after

        setattr(module, attr, functools.wraps(real)(stage))

    real_mode = layer_kit.layer_mode

    def layer_mode(*a, **kw):
        frame = _FRAME.get()
        if frame is None or frame.name != BOOKKEEPING:
            return real_mode(*a, **kw)
        with span(SWITCHES):
            return real_mode(*a, **kw)

    layer_kit.layer_mode = layer_mode

    for attr in ("stage_begin", "stage_end", "note_modes", "note_skip", "note_error", "_begin", "_on_send", "_finish"):
        _timed(attribution, attr, EVIDENCE, outside_features=True)
    for attr in ("record", "record_layer_event"):
        _timed(gateway.METRICS, attr, EVIDENCE, outside_features=True)

    gateway.json = _Json(json, plant_ms if kind == "parse" else 0.0)
    _timed_async(gateway, "_account_model_map", DISCOVERY)
    _timed(gateway.conversation_plan, "begin", "conversation plan")
    _timed(gateway.success_bias, "seam", "route decision")
    _timed(gateway.learning_store, "observe_request", "learning record")
    _timed_async(gateway, "_forward", "forwarding to the provider")

    real_send = gateway._client.send

    async def send(request, **kw):
        frame = _FRAME.get()
        if frame is not None and frame.name == DISCOVERY:     # the model list is discovery's own wait
            return await real_send(request, **kw)
        row = _ROW.get()
        if row is not None and row["waiting_ms"] is None and request.method == "POST":
            row["waiting_ms"] = (time.perf_counter() - row["start"]) * 1000.0
        with span(PROVIDER):
            return await real_send(request, **kw)

    gateway._client.send = send

    real_routed = gateway._routed_messages

    async def routed(request):
        row = _ROW.get()
        if row is not None:
            row["parts"][FRAMEWORK] += max(0.0, (time.perf_counter() - row["start"]) * 1000.0 - row["top_ms"])
        return await real_routed(request)

    gateway._routed_messages = routed


def instrumented_app(gateway, log: str):
    import layer_timing

    async def timed(scope, receive, send):
        if scope["type"] != "http" or scope["method"] != "POST" or scope["path"] != _MESSAGES:
            return await gateway.app(scope, receive, send)
        row = {"parts": collections.defaultdict(float), "ran": set(), "imported": [], "waiting_ms": None,
               "top_ms": 0.0, "start": time.perf_counter()}
        answering = {}

        async def marked(message):
            if message["type"] == "http.response.start" and not answering:
                answering.update(at=time.perf_counter(), top=row["top_ms"])
            await send(message)

        token = _ROW.set(row)
        try:
            await gateway.app(scope, receive, marked)
        finally:
            end = time.perf_counter()
            _ROW.reset(token)
            app_ms = (end - row["start"]) * 1000.0
            if answering:
                row["parts"][RELAY] += max(0.0, (end - answering["at"]) * 1000.0 - (row["top_ms"] - answering["top"]))
            budget = layer_timing.budget_ms()
            out = {"app_ms": app_ms, "waiting_ms": row["waiting_ms"], "imported": row["imported"],
                   "features": len(row["ran"]), "parts": row["parts"],
                   "over_budget": sum(1 for k, v in row["parts"].items() if k.startswith(FEATURE) and v > budget)}
            with open(log, "a", encoding="utf-8") as fh:
                fh.write(json.dumps(out) + "\n")

    return timed


# ---- outside -----------------------------------------------------------------------------------
def feature_env(arm: str) -> dict:
    """{environment name: state} for every feature of the registry, as this arm wants it."""
    if str(GATEWAY_APP) not in sys.path:
        sys.path.append(str(GATEWAY_APP))
    import features
    if arm == "off":
        return {f.env: "off" for f in features.FEATURES}
    env = {f.env: "shadow" for f in features.FEATURES if f.wired and f.live and "shadow" in f.states}
    if not env:
        raise BreakdownError("the registry lists no feature that can be put in shadow")
    return env


def _provider(discovery_ok: bool, delay_ms: float, seen: collections.Counter):
    """The strict stand-in. Its model list is answered at once or refused; every model list request is counted."""
    provider = strict_provider.StrictProvider(responder=workloads.responder)
    base = provider.httpd.RequestHandlerClass

    class Handler(base):
        def do_GET(self):
            seen["model_lists"] += 1
            if delay_ms:
                time.sleep(delay_ms / 1000.0)
            if discovery_ok and self.path.split("?")[0] == "/v1/models":
                ids = (workloads.OPUS, workloads.SONNET, workloads.HAIKU)
                return provider._send(self, 200, {"data": [{"id": i, "type": "model"} for i in ids],
                                                  "has_more": False}, self._rid())
            # What the stand-in of the 1.2 s replay did: it answered only POST.
            self.send_response(501)
            self.send_header("content-length", "0")
            self.end_headers()

    provider.httpd.RequestHandlerClass = Handler
    return provider


def run_once(arm: str, *, shape="claude_main", seed=1, requests=50, tokens=workloads.TOKENS, plant="",
             get_delay_ms=0.0, key_login=None) -> dict:
    """One fresh gateway, one chat. {"rows": one per request, "model_lists": n, "shadow_features": n}.

    The gateway asks for a model list only with a login in the form of an API key (spec 002 T018). `key_login` gives
    the chat one; left alone, only `shadow_discovery_ok` has it."""
    if arm not in ARMS:
        raise ValueError("arm is one of %s" % ", ".join(ARMS))
    seen: collections.Counter = collections.Counter()
    with tempfile.TemporaryDirectory(prefix="cheaper-stages-") as root, \
            _provider(arm == "shadow_discovery_ok", get_delay_ms, seen) as provider:
        root = Path(root)
        shim = root / "shim"
        shim.mkdir()
        (shim / "app.py").write_text(_SHIM % str(HERE), encoding="utf-8")
        log = root / "requests.jsonl"
        port = sandbox.free_port()
        env = sandbox.sandbox_env(root, port, provider.url, "unused")
        for name in [n for n in env if n.startswith("ROUTER_")]:
            del env[name]                                       # the product's own routing defaults
        switches = feature_env(arm)
        env.update(switches)
        env.update({"OPENAI_UPSTREAM_URL": provider.url, "STAGE_LOG": str(log), "STAGE_PLANT": plant})
        if arm != "shadow_breaker":
            env["CHEAPER_LAYER_BREAKER"] = "off"
        if arm == "shadow_bare":
            env["STAGE_BARE"] = "1"
        gateway = sandbox.GatewayProc(shim, root, port, env)
        walls = []
        try:
            gateway.start(timeout=120.0)
            chat = workloads.make(shape, seed, requests, tokens)
            request = next(chat)
            while True:
                if key_login or (key_login is None and arm == "shadow_discovery_ok"):
                    request["headers"]["x-api-key"] = _API_KEY
                size = len(workloads.wire(request))
                start = time.perf_counter()
                answer = workloads.post(gateway.url, request, timeout=600.0)
                walls.append(((time.perf_counter() - start) * 1000.0, size))
                try:
                    request = chat.send(answer)
                except StopIteration:
                    break
        finally:
            gateway.stop()
        rows = [] if arm == "shadow_bare" else [json.loads(l) for l in log.read_text(encoding="utf-8").splitlines()]
        if len(provider.calls) != len(walls) or provider.refusals or (arm != "shadow_bare" and len(rows) != len(walls)):
            raise BreakdownError("%s: sent %d, timed %d, reached the provider %d, refused %d" % (
                arm, len(walls), len(rows), len(provider.calls), len(provider.refusals)))
        if arm == "shadow_bare":
            rows = [{"parts": {}} for _ in walls]
        for row, (wall, size) in zip(rows, walls):
            row["wall_ms"], row["body_bytes"] = wall, size
            complete(row)
        if arm.startswith("shadow") and arm != "shadow_bare" and not any(r["features"] for r in rows):
            raise BreakdownError("%s: no feature ran" % arm)
        return {"rows": rows, "model_lists": seen["model_lists"],
                "shadow_features": sum(1 for v in switches.values() if v == "shadow")}


def complete(row: dict) -> dict:
    """The total of a request, and the two parts only the client side can know."""
    parts = row["parts"]
    total = max(row["wall_ms"], row.get("app_ms") or 0.0)
    if row.get("app_ms") is not None:
        parts[OUTSIDE] = max(0.0, total - row["app_ms"])
        parts[OTHER] = max(0.0, total - sum(v for k, v in parts.items() if k != OTHER))
    row["total_ms"] = total
    return row


def p95(values) -> float:
    ordered = sorted(values)
    return ordered[max(0, -(-95 * len(ordered) // 100) - 1)]


def summarise(rows: list) -> dict:
    """Figures of one group of requests: times, then the mean milliseconds of every part."""
    if not rows:
        raise BreakdownError("an empty group of requests")
    totals = [r["total_ms"] for r in rows]
    out = {"requests": len(rows), "mean_ms": statistics.fmean(totals), "median_ms": statistics.median(totals),
           "p95_ms": p95(totals), "min_ms": min(totals), "max_ms": max(totals),
           "body_bytes_median": statistics.median(r["body_bytes"] for r in rows)}
    names = sorted({k for r in rows for k in r["parts"]})
    if not names:
        return out
    parts = {n: statistics.fmean(r["parts"].get(n, 0.0) for r in rows) for n in names}
    features = {n[len(FEATURE):]: v for n, v in parts.items() if n.startswith(FEATURE)}
    stages = {n: v for n, v in parts.items() if not n.startswith(FEATURE)}
    stages["features"] = sum(features.values())
    waits = [r["waiting_ms"] for r in rows if r["waiting_ms"] is not None]
    out.update({"parts": stages, "features": features,
                "accounted": 1.0 - parts.get(OTHER, 0.0) / out["mean_ms"],
                "features_run_median": statistics.median(r["features"] for r in rows),
                "modules_imported_mean": statistics.fmean(len(r["imported"]) for r in rows),
                # asked for and not loaded, in every request of the group: an import that fails is tried again each time
                "imported_every_time": sorted(set.intersection(*(set(r["imported"]) for r in rows))),
                "over_budget_calls": sum(r["over_budget"] for r in rows),
                "waiting_median_ms": statistics.median(waits), "waiting_p95_ms": p95(waits)})
    return out


def measure(arms=DEFAULT_ARMS, repeats=3, **kw) -> dict:
    """{arm: {"first": summary, "later": summary, "runs": [per run], ...}}. Each repeat is a fresh gateway."""
    out = {}
    for arm in arms:
        runs = [run_once(arm, **kw) for _ in range(repeats)]
        out[arm] = {
            "first": summarise([r["rows"][0] for r in runs]),
            "later": summarise([row for r in runs for row in r["rows"][1:]]),
            "runs": [{"first_ms": r["rows"][0]["total_ms"],
                      "later_median_ms": statistics.median(x["total_ms"] for x in r["rows"][1:])} for r in runs],
            "model_lists": [r["model_lists"] for r in runs], "shadow_features": runs[0]["shadow_features"],
            "last_body_bytes": runs[0]["rows"][-1]["body_bytes"]}
        print("done %s" % arm, file=sys.stderr, flush=True)
    return out


def machine() -> dict:
    out = {"system": "%s %s" % (platform.system(), platform.release()), "arch": platform.machine(),
           "cores": os.cpu_count(), "python": platform.python_version()}
    for key, name in (("cpu", "machdep.cpu.brand_string"), ("memory_bytes", "hw.memsize")):
        try:
            out[key] = subprocess.run(["/usr/sbin/sysctl", "-n", name], capture_output=True, text=True,
                                      timeout=5).stdout.strip()
        except (OSError, subprocess.SubprocessError):
            out[key] = "unknown"
    return out


def table(result: dict, top: int = 15) -> str:
    """Markdown: the totals, every part by arm, and the slowest features."""
    out = ["| Arm | Requests | Which | Mean ms | Median ms | p95 ms | Waiting p95 ms | Accounted |", "|---|" + "---|" * 7]
    for arm, data in result.items():
        for which in ("first", "later"):
            s = data[which]
            out.append("| `%s` | %d | %s | %.1f | %.1f | %.1f | %s | %s |" % (
                arm, s["requests"], which, s["mean_ms"], s["median_ms"], s["p95_ms"],
                "%.1f" % s["waiting_p95_ms"] if "parts" in s else "not timed",
                "%.1f%%" % (100 * s["accounted"]) if "parts" in s else "not timed"))
    columns = [(a, w) for a, d in result.items() for w in ("first", "later") if "parts" in d[w]]
    if not columns:
        return "\n".join(out) + "\n"
    names = sorted({n for a, w in columns for n in result[a][w]["parts"]},
                   key=lambda n: -max(result[a][w]["parts"].get(n, 0.0) for a, w in columns))
    out += ["", "Mean milliseconds by part (share of the mean total):", "",
            "| Part | " + " | ".join("`%s` %s" % c for c in columns) + " |", "|---|" + "---|" * len(columns)]
    for name in names:
        out.append("| %s | %s |" % (name, " | ".join("%.1f (%.0f%%)" % (
            result[a][w]["parts"].get(name, 0.0),
            100 * result[a][w]["parts"].get(name, 0.0) / result[a][w]["mean_ms"]) for a, w in columns)))
    for arm, data in result.items():
        features = data["later"].get("features")
        if not features:
            continue
        ranked = sorted(features.items(), key=lambda kv: -kv[1])
        total = sum(features.values())
        out += ["", "`%s`, later requests: %d features timed, %.1f ms in all, the %d slowest %.1f ms." % (
            arm, len(features), total, min(top, len(ranked)), sum(v for _, v in ranked[:top])),
            "", ", ".join("`%s` %.1f" % kv for kv in ranked[:top])]
    return "\n".join(out) + "\n"


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Split the gateway's time per request into parts.")
    parser.add_argument("--arms", default=",".join(DEFAULT_ARMS))
    parser.add_argument("--requests", type=int, default=50)
    parser.add_argument("--repeats", type=int, default=3)
    parser.add_argument("--tokens", type=int, default=workloads.TOKENS, help="rough size of the last request")
    parser.add_argument("--shape", default="claude_main", choices=("claude_main", "claude_agent", "claude_late",
                                                                   "anthropic_plain"))
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--commit", default="unknown", help="the commit being measured, for the record")
    parser.add_argument("--json", help="also write every figure here")
    args = parser.parse_args(argv)
    if args.requests < 2:
        parser.error("--requests is 2 or more: the first and the later ones are reported apart")
    result = measure(tuple(args.arms.split(",")), repeats=args.repeats, requests=args.requests,
                     tokens=args.tokens, shape=args.shape, seed=args.seed)
    head = {"commit": args.commit, "machine": machine(), "shape": args.shape, "tokens": args.tokens,
            "seed": args.seed, "requests": args.requests, "repeats": args.repeats}
    print(json.dumps(head))
    for arm, data in result.items():
        print("%s: model list requests per run %s, features in shadow %d, last body %d bytes, runs %s" % (
            arm, data["model_lists"], data["shadow_features"], data["last_body_bytes"],
            ["first %.0f ms, later median %.1f ms" % (r["first_ms"], r["later_median_ms"]) for r in data["runs"]]))
        for which in ("first", "later"):
            s = data[which]
            if "parts" in s:
                print("  %s: features run %.0f, modules imported %.1f, calls over budget %d" % (
                    which, s["features_run_median"], s["modules_imported_mean"], s["over_budget_calls"]))
                if which == "later":
                    print("  imported again on every later request: %s" % (", ".join(s["imported_every_time"]) or "none"))
    print(table(result))
    if args.json:
        Path(args.json).write_text(json.dumps({"head": head, "arms": result}, indent=1, sort_keys=True) + "\n",
                                   encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())

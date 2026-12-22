"""Executes a frozen plan: one sandbox per gateway run, the scripted driver, provider-reported usage, a content-free bundle.

Arms: A0 goes straight to the upstream; every other arm goes through its own sandbox gateway (arm H through the pad proxy
first). After EVERY call the provider-reported usage is priced through `pricing.cost_of_model`; the plan aborts at 80% of
the cap, or at `--max-calls`/`--max-runs`. Rows are appended as each run ends, so a stopped bundle is still valid.
"""
from __future__ import annotations

import hashlib
import http.client
import json
import shutil
import statistics
import tempfile
import time
from pathlib import Path

import baseline_driver as D
import baseline_fences as F
import baseline_prices as PR
import baseline_sandbox as S
import baseline_summary as SUM


class PlanAbort(Exception):
    """Stops the whole plan: the 80% cap, an unmetered call, or the call ceiling."""
    def __init__(self, why: str, code: int):
        super().__init__(why)
        self.why, self.code = why, code


class RunKill(Exception):
    """Stops ONE run (projected spend or wall clock); the run stays in the bundle as aborted and the plan goes on."""
    def __init__(self, why: str):
        super().__init__(why)
        self.why = why


def error_code(exc: Exception) -> str:
    """A recorded error code. Only the infra_* codes may be re-run (baseline_summary.RERUN_CODES); anything else is the exception's name."""
    if isinstance(exc, RuntimeError):
        return "infra_gateway_start"
    if isinstance(exc, (OSError, http.client.HTTPException)):
        return "infra_connection"
    return type(exc).__name__


def nonce_for(seed, run_id: str) -> str:
    """Unique per run (so no run warms another's prefix) and independent of the arm's treatment."""
    return hashlib.sha256(("%s|%s" % (seed, run_id)).encode()).hexdigest()[:16]


def _sum_tokens(rows: list) -> dict:
    return {k: sum(int(r[k] or 0) for r in rows) for k in D.KEYS}


def _gateway_view(db_path, calls) -> tuple:
    rows = S.read_gateway_rows(db_path, len(calls))
    dec = [r for r in rows["decisions"] if r["status"] == 200]
    gt = _sum_tokens([{"in": r["in"], "out": r["out"], "cache_read": r["cache_read"], "cache_c5": r["cache_c5"], "cache_c1": r["cache_c1"]} for r in dec]) if dec else None
    est: dict = {}
    for e in rows["layer_events"]:
        d = est.setdefault(e["layer"], {"in_tok": 0, "out_tok": 0, "cache_read": 0})
        d["in_tok"] += int(e["tokens_avoided"] or 0) - int(e["tokens_spent"] or 0)
    return gt, est


class Executor:
    def __init__(self, *, bundle, manifest, msha, fixtures, pricing, upstream, allow_remote, api_key, app_dir, cap, max_calls, stream=False,
                 pad_chars=4000, gateway_sha="unknown", keys=None, max_run_usd=None, max_run_seconds=None):
        self.bundle, self.m, self.msha, self.fx = Path(bundle), manifest, msha, {f.task_id: f for f in fixtures}
        self.pricing, self.upstream, self.allow_remote, self.key = pricing, upstream, allow_remote, api_key
        self.keys = dict(keys or {})                          # one provider key per arm (provider-side totals); `api_key` is the fallback for a fake
        self.max_run_usd = max_run_usd if max_run_usd is not None else manifest.get("max_run_usd", 1e9)
        self.max_run_seconds = max_run_seconds if max_run_seconds is not None else manifest.get("max_run_seconds", 1e9)
        self.unknown_rate_calls, self._run = 0, {"spent": 0.0, "t0": 0.0, "turns": 0, "last": 0.0, "max_turns": 1}
        self.app_dir, self.cap, self.max_calls, self.stream, self.pad = app_dir, cap, max_calls, stream, pad_chars
        self.gateway_sha, self.calls_made, self.arms = gateway_sha, 0, {a["arm"]: a for a in manifest["arms"]}

    def seed_from_bundle(self) -> None:
        """A resumed plan keeps its spend: provider-reported usage already in calls.jsonl counts against the cap and the call ceiling."""
        path = self.bundle / "calls.jsonl"
        if not path.exists():
            return
        for ln in path.read_text().splitlines():
            if ln.strip():
                self.calls_made += 1
                self.cap.add(PR.meter_usd(self.pricing, self.m["model_id"], "", json.loads(ln)["tokens"])[0])

    def _on_call(self, res) -> None:
        """The spend meter, after EVERY call. It fails closed: an unpriced served model is priced at the maximum known rate, and a 200
        answer with no usage block (nothing to meter) aborts the plan."""
        self.calls_made += 1
        usd, unknown = PR.meter_usd(self.pricing, self.m["model_id"], res.served_model, res.tokens)
        self.unknown_rate_calls += 1 if unknown else 0
        self.cap.add(usd)
        r = self._run
        r["spent"], r["last"], r["turns"] = r["spent"] + usd, usd, r["turns"] + 1
        if res.status == 200 and not res.usage_present:
            raise PlanAbort("unmetered", F.EXIT_CAP)
        if self.cap.tripped:
            raise PlanAbort("cap", F.EXIT_CAP)

    def _guard(self, sender):
        """Before a call: the call ceiling (a plan never makes call number max_calls + 1), then the per-run kills: projected spend (what
        this run has spent plus its last call's cost for every turn it may still take) and wall clock."""
        def send(body):
            if self.calls_made >= self.max_calls:
                raise PlanAbort("ceiling", F.EXIT_CEILING)
            r = self._run
            if time.time() - r["t0"] > self.max_run_seconds:
                raise RunKill("wall_clock")
            if r["spent"] + r["last"] * max(0, r["max_turns"] - r["turns"]) > self.max_run_usd:
                raise RunKill("projected_spend")
            return sender(body)
        return send

    def run_one(self, spec: dict) -> tuple:
        arm, fx = self.arms[spec["arm"]], self.fx[spec["task_id"]]
        nonce = nonce_for(self.m["seed"], spec["run_id"])
        headers = {"x-api-key": self.keys.get(spec["arm"], self.key), "anthropic-version": "2023-06-01", "user-agent": "cheaper-baseline-driver/1"}
        root = proxy = gw = None
        started, abort, status_note, infra_code = time.time(), None, "ok", None
        self._run = {"spent": 0.0, "t0": started, "turns": 0, "last": 0.0, "max_turns": min(self.m["max_turns"], fx.max_turns)}
        try:
            if arm["kind"] == "direct":
                sender = D.HttpSender(self.upstream, headers, allow_remote=self.allow_remote)
            else:
                root = tempfile.mkdtemp(prefix="baseline-sbx-")
                port = S.free_port()
                env = S.sandbox_env(root, port, self.upstream, self.m["model_id"], arm["features_on"], arm["features_shadow"])
                gw = S.GatewayProc(self.app_dir, root, port, env).start()
                base = gw.url
                if arm["kind"] == "known_harm":
                    proxy = S.PadProxy(gw.url, self.pad).start()
                    base = proxy.url
                sender = D.HttpSender(base, {**headers, "x-session-id": "baseline-" + nonce})
            seen: list = []
            try:
                res = D.run_conversation(fx, self._guard(sender), nonce=nonce, model=self.m["model_id"], stream=self.stream, max_turns=self.m["max_turns"],
                                         on_call=self._on_call, calls=seen)
            except PlanAbort as e:
                abort = e
                res = D.RunResult(seen, len(seen), "aborted_" + e.why, {"tool_errors": 0, "texts": []}, 1)
            except RunKill as e:
                status_note = "aborted_cap"
                res = D.RunResult(seen, len(seen), "killed_" + e.why, {"tool_errors": 0, "texts": []}, 1)
            if res.stop_reason == "error" and res.calls:        # the provider answered with an error status
                st = res.calls[-1].status
                res.stop_reason, status_note = ("error:infra_provider_5xx" if st >= 500 else "error:http_%d" % st), "error"
                infra_code = "infra_provider_5xx" if st >= 500 else None
            gt = est = None
            if gw is not None:
                gt, est = _gateway_view(root + "/metrics.db", res.calls)
        except F.Refused:
            raise
        except Exception as exc:                       # a run that errors is recorded, never fatal to the plan on its own
            code = error_code(exc)
            infra_code = code if code in SUM.RERUN_CODES else None
            res, gt, est, status_note = D.RunResult([], 0, "error:" + code, {"tool_errors": 0, "texts": []}, 1), None, None, "error"
        finally:
            for x in (proxy, gw):
                if x is not None:
                    x.stop()
            if root:
                shutil.rmtree(root, ignore_errors=True)
        ended = time.time()
        gw_calls = [c for c in res.calls if c.router_model]
        row = {"run_id": spec["run_id"], "manifest_sha": self.msha, "arm": spec["arm"], "task_id": spec["task_id"], "rep": spec["rep"], "block": spec["block"],
               "order": spec["order"], "seed": self.m["seed"], "started_at": round(started, 3), "ended_at": round(ended, 3), "gateway_sha": self.gateway_sha,
               "harness_version": self.m["harness_version"], "model_id": self.m["model_id"], "served_model_id": res.calls[-1].served_model if res.calls else "",
               "n_calls": len(res.calls), "n_turns": res.n_turns, "n_tool_errors": res.state.get("tool_errors", 0), "stop_reason": res.stop_reason,
               "success": res.success, "grader_exit": res.grader_exit, "wall_ms": round((ended - started) * 1000), "ttft_ms_median": round(statistics.median([c.t_first_ms for c in res.calls]), 2) if res.calls else None,
               "tokens": _sum_tokens([c.tokens for c in res.calls]) if res.calls else D.zero_tokens(), "gateway_tokens": gt, "feature_est_tokens": est,
               "routing_neutral_frac": (sum(1 for c in gw_calls if c.router_model == c.router_original) / len(gw_calls)) if gw_calls else None,
               "cold_nonce": nonce, "exit_status": "aborted_cap" if abort else status_note, "attempt": spec.get("attempt", 1), "infra_code": infra_code}
        calls = [{"run_id": spec["run_id"], "call_idx": i, "request_id": c.request_id, "ts": round(c.ts, 3), "status": c.status, "tokens": c.tokens,
                  "t_first_ms": round(c.t_first_ms, 2), "t_total_ms": round(c.t_total_ms, 2), "stop_reason": c.stop_reason} for i, c in enumerate(res.calls)]
        return row, calls, abort

    def append(self, row: dict, calls: list) -> None:
        with open(self.bundle / "runs.jsonl", "a", encoding="utf-8") as fh:
            fh.write(json.dumps(row, sort_keys=True) + "\n")
        with open(self.bundle / "calls.jsonl", "a", encoding="utf-8") as fh:
            for c in calls:
                fh.write(json.dumps(c, sort_keys=True) + "\n")

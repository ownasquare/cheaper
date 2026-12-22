#!/usr/bin/env python3
"""T-replay, offline and free: replay every fixture's request bodies through the gateway's own `more_layers.apply_more`.

It answers three questions with no model call and no network: (1) does each DESIGNED feature fire on the fixture it was
designed for (a positive control: a feature that does not is reported `fails_positive_control` and is never carried to
T-paired); (2) does `shadow` change no byte (the S_k arm's offline proof); (3) is a control task quiet when every wired
layer is on at once (a negative control). The check runs in a SUBPROCESS with a sandbox HOME so importing the gateway can
never touch the real ~/.cheaper. Environment variable names come from `layer_kit.ENV_PREFIX`, read at run time.

  python3 baseline_replay.py worker --app-dir <gateway app dir> --seed 1 --model <catalog id>
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import baseline_driver as D  # noqa: E402
import baseline_fixtures as X  # noqa: E402

SANDBOX_VARS = {"CHEAPER_DB": "metrics.db", "CHEAPER_TOKEN_FILE": "dash.token", "CHEAPER_EVENTS_DIR": "events", "CHEAPER_LEGACY_FILE": "legacy.json",
                "CHEAPER_PEEK_HOME": "peek", "CHEAPER_CLUSTER_DB": "clusters.db", "CHEAPER_MEMORY_DB": "memory.db", "CHEAPER_LEARNING_DB": "learning.db",
                "CHEAPER_REWRITE_MEMO": "rewrite_memo", "CHEAPER_FEATURES_FILE": "features.json", "CHEAPER_CATALOG_FILE": "catalog/current.json"}


def rollout_bodies(fx, nonce: str, model: str) -> list:
    """The request bodies the driver sends on the PASS plan, built offline (no socket)."""
    bodies, responder = [], X.FixtureResponder([fx])

    def send(body):
        bodies.append(json.loads(json.dumps(body)))
        turn = sum(1 for m in body["messages"] if m["role"] == "assistant")
        r = responder(type("C", (), {"task_id": fx.task_id, "turn": turn})())
        return D.CallResult(content=r["content"], stop_reason=r["stop_reason"], request_id="offline")

    D.run_conversation(fx, send, nonce=nonce, model=model, max_turns=fx.max_turns)
    return bodies


def _sandbox_env(root: str) -> dict:
    env = {k: os.path.join(root, v) for k, v in SANDBOX_VARS.items()}
    env.update({"HOME": root, "CHEAPER_CATALOG_DISABLE_REFRESH": "true", "PATH": os.environ.get("PATH", ""),
                "PYTHONPATH": os.pathsep.join(p for p in sys.path if "-packages" in p), "PYTHONDONTWRITEBYTECODE": "1"})
    return env


def run_replay(app_dir: str, seed: int, model: str, fixtures=None) -> dict:
    """Spawn the worker in a sandbox and return its JSON report. `fixtures` overrides the seeded set (for a red control)."""
    with tempfile.TemporaryDirectory(prefix="baseline-replay-") as root:
        cmd = [sys.executable, str(HERE / "baseline_replay.py"), "worker", "--app-dir", app_dir, "--seed", str(seed), "--model", model]
        if fixtures is not None:
            fx_path = os.path.join(root, "fixtures.json")
            with open(fx_path, "w") as fh:
                json.dump([f.to_dict() for f in fixtures], fh)
            cmd += ["--fixtures-json", fx_path]
        cp = subprocess.run(cmd, env=_sandbox_env(root), capture_output=True, text=True, timeout=600, cwd=root)
    if cp.returncode != 0:
        raise RuntimeError("replay worker failed: " + cp.stderr[-400:])
    return json.loads(cp.stdout)


def _apply(more_layers, lk, body, env, session, model):
    before = more_layers.COUNTERS.snapshot()
    orig = json.dumps(body, sort_keys=True)
    nb, _h, _done = more_layers.apply_more(json.loads(orig), {}, req_headers={}, session=session, model=model,
                                           record_event=lambda *a, **k: None, env=env)
    after = more_layers.COUNTERS.snapshot()
    applied = sorted({k.rsplit(".", 1)[0] for k in after if k.endswith(".apply") and after[k] != before.get(k, 0)})
    new = json.dumps(nb, sort_keys=True)
    return orig, new, applied


def worker(app_dir: str, seed: int, model: str, fixtures_json=None) -> dict:
    sys.path.insert(0, app_dir)
    import features
    import layer_kit as lk
    import more_layers
    wired = sorted(f.id for f in features.FEATURES if f.wired and f.id in lk.LAYERS)
    report = {"n_wired": len(wired), "fixtures": {}}
    fxs = [X.Fixture(**d) for d in json.load(open(fixtures_json))] if fixtures_json else X.generate_fixtures(seed)
    for fx in fxs:
        bodies = rollout_bodies(fx, "0" * 16, model)
        rec = {"family": fx.family, "n_bodies": len(bodies), "designed": {}, "fails_positive_control": [], "control_fired": []}
        for fid in fx.expected_features:
            if fid not in wired:
                rec["fails_positive_control"].append(fid)
                rec["designed"][fid] = {"known": False}
                continue
            res = {"known": True, "turns_fired": [], "chars_removed": 0, "shadow_byte_equal": True, "prefix_edit": "none"}
            for mode in ("on", "shadow"):
                env = {lk.ENV_PREFIX + fid.upper(): mode}
                for t, b in enumerate(bodies):
                    orig, new, applied = _apply(more_layers, lk, b, env, "replay-%s-%s-%s" % (fx.task_id, fid, mode), model)
                    if mode == "on" and (new != orig or fid in applied):
                        res["turns_fired"].append(t)
                        res["chars_removed"] += len(orig) - len(new)
                        o, n = json.loads(orig), json.loads(new)
                        if o.get("tools") != n.get("tools"):
                            res["prefix_edit"] = "tools"
                        elif o.get("system") != n.get("system") and res["prefix_edit"] == "none":
                            res["prefix_edit"] = "system"
                    if mode == "shadow" and new != orig:
                        res["shadow_byte_equal"] = False
            res["fires"] = bool(res["turns_fired"])
            if not res["fires"]:
                rec["fails_positive_control"].append(fid)
            rec["designed"][fid] = res
        if not fx.expected_features:
            env = {lk.ENV_PREFIX + w.upper(): "on" for w in wired}
            for t, b in enumerate(bodies):
                orig, new, applied = _apply(more_layers, lk, b, env, "replay-%s-all" % fx.task_id, model)
                rec["control_fired"] = sorted(set(rec["control_fired"]) | set(applied) | ({"<body-changed>"} if new != orig else set()))
        report["fixtures"][fx.task_id] = rec
    return report


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("cmd", choices=["worker"])
    ap.add_argument("--app-dir", required=True)
    ap.add_argument("--seed", type=int, default=1)
    ap.add_argument("--model", required=True)
    ap.add_argument("--fixtures-json")
    a = ap.parse_args(argv)
    json.dump(worker(a.app_dir, a.seed, a.model, a.fixtures_json), sys.stdout, sort_keys=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

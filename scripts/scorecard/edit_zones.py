#!/usr/bin/env python3
"""Which part of a request each wired feature edits, and whether it remembers (specs/002-feature-evaluation, T015).

Writes `EditZone` rows (data-model.md) to cli/assets/gateway/app/edit_zones.json. Each feature runs alone, `on`
(`shadow` when that is all it has), in its own process with its own home and stores, over the requests of every shape of
`workloads.py` and of the made-up conformance conversations (the common one, and the variants that name the feature),
through the gateway's two body stages: `layers.apply_request` and `more_layers.apply_more`. What comes out is compared
with what went in, part by part. No provider, key or transcript is involved.

A feature that never edited anything gets NO row, so a reader treats it as byte-changing. It is listed in the document.

    python3 scripts/scorecard/edit_zones.py --run <id> --out cli/assets/gateway/app/edit_zones.json \
        --doc docs/scorecard/edit-zones.md [--only hoist,delta] [--jobs 4]

Notes: docs/scorecard/edit-zones.md.
"""
from __future__ import annotations

import argparse
import collections
import concurrent.futures
import copy
import difflib
import hashlib
import importlib.util
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
GATEWAY_APP = HERE.parents[1] / "cli" / "assets" / "gateway" / "app"
for _p in (str(HERE), str(HERE.parent / "baseline"), str(GATEWAY_APP)):
    if _p not in sys.path:
        sys.path.append(_p)
import baseline_sandbox as sandbox  # noqa: E402
import fake_provider  # noqa: E402
import static_facts  # noqa: E402
import strict_provider  # noqa: E402
import workloads  # noqa: E402

ZONES = ("system", "tools", "history", "newest", "params", "cache_marks")
# The stages `more_layers._apply_more` runs by name, ahead of or beside the catalog's RUN_NAMES.
HAND_STAGES = ("hoist", "delta", "nonllm_compress", "budget", "prefetch", "tool_subset", "resize", "midstream_cap",
               "quota", "session_tool_share", "prune")
TRIM_SEAM = ("trim",)                           # run by `layers.apply_request`; `terminate_shadow` watches the response
CHAT_ROUTE = "/v1/chat/completions"             # app.py calls neither stage on it
FAULTS = ("more.error", "more.layer_import_error", "more.layer_shape_error", "trim.error", "shadow.error")
BUDGET_SKIP = "more.layer_budget_skip"          # the latency breaker left a call out: the machine was too slow
FIXTURES = GATEWAY_APP.parent / "tests" / "fixtures"          # the conformance run's made-up conversations (spec 005)
CONFORMANCE = HERE.parents[1] / "docs" / "release" / "feature-conformance.md"
_PART_ORDER = {z: i for i, z in enumerate(ZONES)}


class LabError(RuntimeError):
    """The measurement cannot be trusted."""


# ---- comparing one request ---------------------------------------------------------------------
def _canon(obj) -> str:
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def _markers(body: dict) -> list:
    """Every `cache_control`, with the part and position it sits in."""
    found: list = []

    def walk(obj, where):
        if isinstance(obj, dict):
            if "cache_control" in obj:
                found.append((where, _canon(obj["cache_control"])))
            for k, v in obj.items():
                if k != "cache_control":
                    walk(v, where)
        elif isinstance(obj, list):
            for v in obj:
                walk(v, where)

    for part in ("system", "tools", "messages"):
        value = body.get(part)
        for i, item in enumerate(value if isinstance(value, list) else [value]):
            walk(item, "%s:%d" % (part, i))
    if "cache_control" in body:
        found.append(("body", _canon(body["cache_control"])))
    return found


def diff_zones(sent: dict, got: dict, sent_beta: str = "", got_beta: str = "") -> set:
    """The zones in which `got` (what the provider would receive) differs from `sent` (what the client sent).
    `history` is any message but the newest, `params` any other body field or the `anthropic-beta` header. Text is
    compared as the provider's preserved-thinking check compares it: `cache_control` apart, and a string equal to
    its one text block."""
    a, b = strict_provider.part_digests(sent), strict_provider.part_digests(got)
    zones = {part for part in ("system", "tools") if a[part] != b[part]}
    old, new = a["messages"], b["messages"]
    last = len(old) - 1
    for tag, i1, i2, _j1, _j2 in difflib.SequenceMatcher(None, old, new, autojunk=False).get_opcodes():
        if tag == "equal":
            continue
        if tag == "insert":
            zones.add("newest" if i1 > last else "history")
            continue
        if i2 > last:
            zones.add("newest")
        if i1 < last:
            zones.add("history")
    skip = ("system", "tools", "messages", "cache_control")
    if sent_beta != got_beta or any((k in sent) != (k in got) or sent.get(k) != got.get(k)
                                    for k in set(sent) | set(got) if k not in skip):
        zones.add("params")
    if _markers(sent) != _markers(got):
        zones.add("cache_marks")
    return zones


def ordered(zones) -> list:
    return sorted(set(zones), key=_PART_ORDER.__getitem__)


# ---- inside one feature's process --------------------------------------------------------------
def _load_plant(spec: str):
    """`<file>:<function>`: the test's own planted feature, run after the real stages. `fn(body, state) -> body`."""
    path, name = spec.rsplit(":", 1)
    module_spec = importlib.util.spec_from_file_location("edit_zones_plant", path)
    module = importlib.util.module_from_spec(module_spec)
    module_spec.loader.exec_module(module)
    return getattr(module, name)


def child(job_path: str, out_path: str) -> int:
    """Run the requests of `job_path` through the two stages, in this order, and write one result per request."""
    job = json.loads(Path(job_path).read_text(encoding="utf-8"))
    sys.path.insert(0, str(GATEWAY_APP))
    import attribution
    import layer_kit
    import layers
    import more_layers

    plant = _load_plant(os.environ["EDIT_ZONES_PLANT"]) if os.environ.get("EDIT_ZONES_PLANT") else None
    fid, state = job["feature"], job["state"]
    cfg = layers.trim_config_from_env()
    if fid and fid not in TRIM_SEAM and layer_kit.layer_mode(fid) != state:
        raise LabError("%s did not resolve to %s" % (fid, state))
    cache = fake_provider.FakeProvider()            # only its simulated prompt cache: nothing is served
    events: collections.Counter = collections.Counter()

    def record_event(layer, *_a, **_k):
        events[layer] += 1

    plant_state: dict = {}
    results = []
    for n, request in enumerate(job["requests"]):
        headers = dict(request["headers"])
        session = attribution.session_key(headers)
        body = copy.deepcopy(request["body"])
        model = body.get("model") or ""
        up, up_headers, done_trim = layers.apply_request(
            body, dict(headers), cfg=cfg, family="anthropic", session=session, model=model,
            record_event=record_event)
        up, up_headers, done_more = more_layers.apply_more(
            up, up_headers, req_headers=headers, family="anthropic", session=session, model=model,
            record_event=record_event)
        if plant is not None:
            up = plant(copy.deepcopy(up), plant_state)
        sent = request["body"]
        results.append({"zones": ordered(diff_zones(sent, up, headers.get("anthropic-beta", ""),
                                                    up_headers.get("anthropic-beta", ""))),
                        "out": hashlib.sha256(_canon([up, up_headers.get("anthropic-beta", "")]).encode()).hexdigest()})
        # What a successful provider call reports: features that learn from the answer must see one.
        split = cache.cache_split(up)
        usage = {"status": 200, "usage_source": "body", "request_id": "req_lab_%06d" % n,
                 "message_id": "msg_lab_%06d" % n, "input_tokens": split["input"], "output_tokens": 50,
                 "cache_read": split["cache_read"], "cache_create_5m": split["c5"], "cache_create_1h": split["c1"]}
        done_trim(usage)
        done_more(usage)
    counters = {**layers.COUNTERS.snapshot(), **more_layers.COUNTERS.snapshot()}
    Path(out_path).write_text(json.dumps({"results": results, "counters": counters, "events": dict(events)}),
                              encoding="utf-8")
    return 0


# ---- outside -----------------------------------------------------------------------------------
def record(shape: str, *, seed=1, turns=workloads.TURNS, tokens=workloads.TOKENS) -> list:
    """The requests a client sends in one chat with no gateway between. The chat route's requests are left out."""
    sent: list = []
    with strict_provider.StrictProvider(responder=workloads.responder) as provider:
        chat = workloads.make(shape, seed, turns, tokens)
        request = next(chat)
        while True:
            answer = workloads.post(provider.url, request)
            if request["path"] != CHAT_ROUTE:
                headers = dict(request["headers"])
                if "x-claude-code-session-id" not in headers:
                    headers["x-session-id"] = "lab-%s-%d" % (shape, seed)
                sent.append({"path": request["path"], "headers": headers, "body": request["body"]})
            try:
                request = chat.send(answer)
            except StopIteration:
                break
    return sent


def conversations() -> dict:
    """{name: (conversation, the ids it is for, or None for all)} from the conformance run's own two files."""
    base = json.loads((FIXTURES / "conformance_conversation.json").read_text(encoding="utf-8"))
    extra = json.loads((FIXTURES / "conformance_variants.json").read_text(encoding="utf-8"))
    out = {"common": (base, None)}
    for v in extra["variants"]:
        conv = {**base, **{k: x for k, x in v.items() if k not in ("name", "for", "first_extra")}}
        conv["first"] = conv["first"] + [{"type": "text", "text": t} for t in v.get("first_extra", ())]
        out[v["name"]] = (conv, frozenset(v["for"]))
    return out


def record_conversation(name: str, conv: dict, thinking: bool) -> list:
    """The requests of one conformance conversation, as that run sends them: with thinking and earlier thinking
    blocks, or streamed without."""
    headers = {"content-type": "application/json", "x-api-key": "lab-not-a-key", "anthropic-version": "2023-06-01",
               "x-session-id": "lab-%s-%s" % (name, "thinking" if thinking else "plain"), **conv.get("headers", {})}
    scripts = conv["assistant"]
    sent, messages = [], [{"role": "user", "content": conv["first"]}]
    with strict_provider.StrictProvider(responder=lambda ctx: scripts[min(ctx.turn, len(scripts) - 1)]) as provider:
        for turn in range(len(scripts)):
            body = {"model": conv["model"], "max_tokens": 4096, "system": conv["system"], "tools": conv["tools"],
                    "messages": messages, "metadata": {"user_id": "lab-user"}}
            if thinking:
                body["thinking"] = {"type": "enabled", "budget_tokens": 1024}
            elif conv.get("thinking_off"):
                body["thinking"] = {"type": "disabled"}
            answer = workloads.post(provider.url, {"path": "/v1/messages", "headers": headers, "body": body})
            # `stream` is set on what the stages see, not on the recording: the reply is the script either way.
            sent.append({"path": "/v1/messages", "headers": headers,
                         "body": body if thinking else {**body, "stream": True}})
            if turn == len(conv["followups"]):
                break
            reply = answer["content"] if thinking else scripts[turn]["content"]
            messages = messages + [{"role": "assistant", "content": reply},
                                   {"role": "user", "content": conv["followups"][turn]}]
    return sent


def variant_traffic(only=None) -> dict:
    """{"<name>/<thinking or plain>": (the ids it is for, or None for all, requests)}."""
    return {"%s/%s" % (name, "thinking" if thinking else "plain"): (ids, record_conversation(name, conv, thinking))
            for name, (conv, ids) in conversations().items() if only is None or ids is None or ids & set(only)
            for thinking in (True, False)}


def _run_child(feature: str, state: str, env_name: str, requests: list, plant: str) -> dict:
    import layer_catalog

    with tempfile.TemporaryDirectory(prefix="cheaper-zones-") as root:
        root = Path(root)
        env = sandbox.sandbox_env(root, 0, "http://127.0.0.1:9", "unused")
        env["CHEAPER_CLAUDE_SESSION_KEY"] = "1"
        for other in layer_catalog.DEFAULTS:                # nothing but the feature under test
            env[layer_catalog.env_name(other)] = "off"
        if env_name:
            env[env_name] = state
        env["CHEAPER_LAYER_BREAKER"] = "off"                # a slow machine must not turn the feature off mid-run
        if feature == "array_trunc":                        # it admits no tool until the operator names one
            env["CHEAPER_ARRAY_TRUNC_TOOLS"] = "Bash"
        if plant:
            env["EDIT_ZONES_PLANT"] = plant
        (root / "home").mkdir()
        job, out = root / "job.json", root / "out.json"
        job.write_text(json.dumps({"feature": feature, "state": state, "requests": requests}), encoding="utf-8")
        done = subprocess.run([sys.executable, str(HERE / "edit_zones.py"), "--child", str(job), str(out)],
                              env=env, cwd=str(root), capture_output=True, text=True, timeout=600)
        if done.returncode or not out.is_file():
            raise LabError("%s: the run failed: %s" % (feature or "control", done.stderr.strip()[-400:]))
        result = json.loads(out.read_text(encoding="utf-8"))
    if len(result["results"]) != len(requests):
        raise LabError("%s: %d requests, %d results" % (feature, len(requests), len(result["results"])))
    return result


def measure(feature: str, state: str, env_name: str, shapes: dict, *, plant: str = "") -> dict:
    """{"zones", "stateful", "edited", "requests", "said", "not_measured"} for one feature.

    `shapes` is {shape: [requests]}. Every shape's chat goes through one process, in order. Then, if anything was
    edited, the last request of each chat and the last edited one go alone through a fresh process each: another
    output means the feature remembers."""
    flat = [r for requests in shapes.values() for r in requests]
    run = _run_child(feature, state, env_name, flat, plant)
    results, counters = run["results"], run["counters"]
    said = {k[len(feature) + 1:]: v for k, v in counters.items() if feature and k.startswith(feature + ".")}
    faults = sorted(k for k in FAULTS if counters.get(k))
    if counters.get(BUDGET_SKIP):
        faults.append(BUDGET_SKIP)
    zones = ordered(z for r in results for z in r["zones"])
    out = {"zones": zones, "stateful": False, "edited": sum(bool(r["zones"]) for r in results),
           "requests": len(results), "said": said, "not_measured": ", ".join(faults)}
    if faults or not zones:
        return out
    again, start = [], 0
    for requests in shapes.values():
        span = range(start, start + len(requests))
        start += len(requests)
        edited = [i for i in span if results[i]["zones"]]
        again += sorted({span[-1], *edited[-1:]}, reverse=True) if span else []
    for i in again:
        alone = _run_child(feature, state, env_name, [flat[i]], plant)["results"][0]
        if alone["out"] != results[i]["out"]:
            out["stateful"] = True
            break
    return out


def control(shapes: dict) -> None:
    """With every feature off, nothing may differ. Anything else is the instrument's own doing."""
    result = measure("", "off", "", shapes)
    if result["zones"] or result["not_measured"]:
        raise LabError("with every feature off the stages changed %s %s" % (result["zones"], result["not_measured"]))


def registry() -> list:
    """Every wired feature: id, the state it is measured in, its switch, its module and that module's hash."""
    import conversation_plan
    import features
    import layer_catalog
    driven = set(HAND_STAGES) | set(TRIM_SEAM) | set(layer_catalog.RUN_NAMES)
    rows = []
    for f in features.FEATURES:
        if not f.wired:
            continue
        module = static_facts.module_of(f.id, layer_catalog)      # the name conversation_plan.py digests too
        sha = conversation_plan._module_sha(f.id)                  # its digest, so the two cannot differ
        rows.append({"id": f.id, "state": "on" if "on" in f.states else "shadow", "env": f.env,
                     "module": module if sha else None,
                     "module_sha": sha, "driven": f.id in driven})
    return rows


def run_all(rows: list, shapes: dict, *, variants: dict | None = None, jobs: int = 4, progress=None) -> dict:
    """{id: measurement} for the rows this instrument can drive. Each gets `shapes` and those of `variants`
    (`variant_traffic`) that are for it."""
    variants = variants or {}
    control({**shapes, **{k: requests for k, (_ids, requests) in variants.items()}})

    def traffic(fid):
        return {**shapes, **{k: requests for k, (ids, requests) in variants.items() if ids is None or fid in ids}}

    def one(row):
        try:
            return row["id"], measure(row["id"], row["state"], row["env"], traffic(row["id"]))
        except (LabError, subprocess.TimeoutExpired) as exc:
            return row["id"], {"zones": [], "stateful": False, "edited": 0, "requests": 0, "said": {},
                               "not_measured": str(exc)[-300:]}

    out = {}
    driven = [r for r in rows if r["driven"]]
    with concurrent.futures.ThreadPoolExecutor(max_workers=max(1, jobs)) as pool:
        for fid, result in pool.map(one, driven):
            out[fid] = result
            if progress:
                progress(len(out), len(driven), fid, result)
    return out


def zone_file(rows: list, measured: dict, run: str) -> dict:
    """The `edit_zones.json` content: a row only for a feature that was seen to edit and whose module is known."""
    out = {}
    for row in rows:
        got = measured.get(row["id"])
        if got and got["zones"] and not got["not_measured"] and row["module_sha"]:
            out[row["id"]] = {"zones": got["zones"], "stateful": got["stateful"], "module_sha": row["module_sha"],
                              "run": run}
    return dict(sorted(out.items()))


def buckets(rows: list, measured: dict, table: dict) -> dict:
    """Every wired feature in exactly one of: `rows`, `never`, `not_run` (another seam), `not_measured`."""
    out: dict = {"rows": [], "never": [], "not_run": [], "not_measured": []}
    for row in rows:
        fid = row["id"]
        got = measured.get(fid)
        if fid in table:
            out["rows"].append(fid)
        elif not row["driven"]:
            out["not_run"].append(fid)
        elif got is None or got["not_measured"] or got["zones"]:
            out["not_measured"].append(fid)
        else:
            out["never"].append(fid)
    return {k: sorted(v) for k, v in out.items()}


def _said(counts: dict) -> str:
    """The three commonest things the feature counted about itself; the reader's only hint why it did not act."""
    top = sorted(counts.items(), key=lambda kv: (-kv[1], kv[0]))[:3]
    return ", ".join("`%s` %d" % kv for kv in top) or "nothing"


def acted_in_conformance(path: Path = CONFORMANCE) -> set:
    """The features the whole-gateway run (spec 005, T010) saw change what left it."""
    try:
        text = path.read_text(encoding="utf-8")
    except OSError:
        return set()
    return {line.split("`")[1] for line in text.splitlines() if line.startswith("| `") and "| acted |" in line}


def stated_reason(fid: str, why_not: dict) -> str:
    """Why a feature has no edit to show: its registry row where that settles it, the conformance fixtures' note, and
    failing both only what is known."""
    import features
    import layer_catalog
    kind = {r["id"]: r for r in layer_catalog.ROWS + layer_catalog.NEW_ROWS}.get(fid, {}).get("kind")
    design = ("watch-only, it has no `on`" if "on" not in features.BY_ID[fid].states else
              "advisory, it never edits a request" if kind == "advise" else
              "planner, it writes nothing without the write gate" if kind == "plan" else "")
    said = "; ".join(x for x in (design, why_not.get(fid, "")) if x)
    return said or "not known: no conversation here made it edit"


def render(rows: list, measured: dict, table: dict, run: str, sizes: str) -> str:
    """The document."""
    b = buckets(rows, measured, table)
    skipped = [f for f in b["not_measured"] if measured.get(f)]
    why_not = json.loads((FIXTURES / "conformance_variants.json").read_text(encoding="utf-8"))["why_not"]
    harmless = [f for f in b["rows"] if set(table[f]["zones"]) <= {"params", "cache_marks"}]
    elsewhere = sorted(acted_in_conformance() - set(b["rows"]))
    lines = [
        "# Where each feature edits a request (spec 002, T015)", "",
        "Made by `scripts/scorecard/edit_zones.py`, which also writes `cli/assets/gateway/app/edit_zones.json`. Do not",
        "edit the tables by hand: run it again. Run `%s`, %s. Made-up conversations; no provider, key or" % (run, sizes),
        "transcript. Lab figures, not figures from anyone's use.", "",
        "## Why", "",
        "The conversation plan (T016) has to know whether a feature changes bytes the provider checks (research.md",
        "section 3) and whether it remembers between turns. The scorecard groups features by the parts they edit.", "",
        "## How it is measured", "",
        "- Each feature alone, `on` (`shadow` when that is all it has), in its own process with its own home and stores.",
        "  Every other switch is off, the Claude session id is passed on (`CHEAPER_CLAUDE_SESSION_KEY=1`), and shapes",
        "  with no id of their own get a made-up `x-session-id`.",
        "- The requests are recorded once from each shape against the strict stand-in with no gateway, then put through",
        "  `layers.apply_request` and `more_layers.apply_more`. The model is left as sent, so routing is not counted.",
        "- Each feature also gets the made-up conversations of the conformance run (spec 005, T010), read from",
        "  `cli/assets/gateway/tests/fixtures/`: the common one, and the variants whose `for` names it, each with",
        "  thinking and streamed without. So \"Requests edited\" is out of a different number for different features.",
        "  The breaker is off, and `array_trunc` is given `CHEAPER_ARRAY_TRUNC_TOOLS=Bash`, as in that run.",
        "- After each request the feature is told of a successful call: the token and cache figures are those of the",
        "  stand-in's simulated prompt cache (`fake_provider.cache_split`), the output is a made-up 50 tokens.",
        "- Zones: `system`, `tools`, `history` (any message but the newest), `newest`, `params` (any other body field or",
        "  the `anthropic-beta` header), `cache_marks`. Text is compared as the preserved-thinking check compares it.",
        "  A `role: system` reminder is often the newest message, so an edit of the tool result before it is `history`.",
        "- Stateful: the last request of each chat and the last edited one go alone through a fresh process each. Another",
        "  output means `stateful`. A feature that is random would read the same way.",
        "- With every feature off the same run must show no difference, or nothing is written.", "",
        "## Reading the file", "",
        "- A feature with no row is byte-changing (data-model.md, EditZone). So is one whose `module_sha` no longer",
        "  matches: 8 hex of the SHA-256 of `cli/assets/gateway/app/<module>.py` followed by each module of that folder",
        "  it imports itself (`conversation_plan._module_sha`, which this script calls), the module being the one",
        "  `static_facts.module_of` names for the id. So a change to a shared engine (`cache_prefix.py` for `hoist` and",
        "  `delta`, `code_layer.py` for the rewriters) stales the row. Imports of imports are not followed.",
        "- `run` starts with the UTC time, so a later run sorts after an earlier one.",
        "- No row means not proven harmless. A feature is never given an empty row.", "",
        "## Counts", "",
        "Wired features: %d. With a row: %d. Never edited anything in the lab: %d. Not run by this instrument: %d."
        " Not measured: %d." % (len(rows), len(b["rows"]), len(b["never"]), len(b["not_run"]), len(b["not_measured"])),
        "", "## Rows", "", "| Feature | Zones | Stateful | Requests edited |", "|---|---|---|---|",
    ]
    for fid in b["rows"]:
        got = measured[fid]
        lines.append("| `%s` | %s | %s | %d of %d |" % (
            fid, ", ".join(got["zones"]), "yes" if got["stateful"] else "no", got["edited"], got["requests"]))
    lines += ["", "## Rows the plan would not treat as byte-changing", "",
              "Seen to edit only `params` or `cache_marks`: " + (", ".join("`%s`" % f for f in harmless) or "none") + ".",
              "That is what these conversations showed, not a proof that the feature can never edit text.", "",
              "## Changed something in the whole gateway, no row here", "",
              "The conformance run saw these change what left the gateway (`docs/release/feature-conformance.md`); this",
              "instrument saw no edit by the two body stages or does not drive them, so they stay byte-changing: "
              + (", ".join("`%s`" % f for f in elsewhere) or "none") + "."]
    lines += ["", "## Never edited anything in the lab", "",
              "No row. The second column is why, from the feature's registry row or the conformance fixtures, and \"not",
              "known\" where neither says; the third is what the feature counted about itself.", "",
              "| Feature | Stated reason | What it counted |", "|---|---|---|"]
    lines += ["| `%s` | %s | %s |" % (fid, stated_reason(fid, why_not).replace("|", "\\|"), _said(measured[fid]["said"]))
              for fid in b["never"]]
    lines += ["", "## Not run by this instrument", "",
              "No row. These act outside the two body stages (another route, the model choice or the response), so the",
              "`done when` of T015 is not met for them: " + (", ".join("`%s`" % f for f in b["not_run"]) or "none") + ".",
              "", "## Not measured", "",
              ", ".join("`%s` (%s)" % (f, measured[f]["not_measured"] or "no module file") for f in skipped)
              or "None.", "",
              "## What this does not show", "",
              "- Requests of the chat completions route: the gateway runs neither stage there.",
              "- Code rewriters mostly read only python-tagged fenced blocks (`code_layer.py`). The nine shapes hold",
              "  none; only the conformance conversations do, and only for the features they name.",
              "- What a feature does on traffic unlike these, at another size, with a header that opts it in, or",
              "  with a second switch such as a write gate. Each feature is switched and nothing else.",
              "- Edits outside the stages: the router's model and effort changes, and response handling.", "",
              "## Tests", "",
              "`scripts/scorecard/tests/test_edit_zones.py`: one planted feature per zone and one that remembers go",
              "through the same process, comparison and fresh-process check as a real one; a feature that does nothing is",
              "listed, not given a row. A request with a fenced block shows that a real rewriter is seen to edit, and a",
              "rewriter that does nothing on the nine shapes gets a row from its variant. `test_conversation_plan.py` shows",
              "that a changed engine file stales the row.", "",
              "## What else it touches", "",
              "`cli/assets/gateway/app/conversation_plan.py` (T016) reads `edit_zones.json`. The script uses `workloads.py`, `strict_provider.py`,",
              "`static_facts.py` and `scripts/baseline/baseline_sandbox.py` as they are, and reads the two conformance",
              "fixtures. A change to them changes this table at the next run."]
    return "\n".join(lines) + "\n"


def main(argv=None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    if argv[:1] == ["--child"]:
        return child(argv[1], argv[2])
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--run", required=True, help="run id, UTC time first: 2026-12-24T1900Z-abc12345")
    parser.add_argument("--out")
    parser.add_argument("--doc")
    parser.add_argument("--only", help="comma-separated ids")
    parser.add_argument("--jobs", type=int, default=4)
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--turns", type=int, default=workloads.TURNS)
    parser.add_argument("--tokens", type=int, default=workloads.TOKENS)
    args = parser.parse_args(argv)
    rows = registry()
    if args.only:
        rows = [r for r in rows if r["id"] in args.only.split(",")]
    shapes = {s: record(s, seed=args.seed, turns=args.turns, tokens=args.tokens) for s in workloads.SHAPES}

    def progress(n, total, fid, result):
        print("%d/%d %s %s%s %s" % (n, total, fid, ",".join(result["zones"]) or "-",
                                    " stateful" if result["stateful"] else "", result["not_measured"]), flush=True)

    variants = variant_traffic({r["id"] for r in rows})
    measured = run_all(rows, shapes, variants=variants, jobs=args.jobs, progress=progress)
    table = zone_file(rows, measured, args.run)
    sizes = "seed %d, %d turns, %d tokens" % (args.seed, args.turns, args.tokens)
    if args.out:
        Path(args.out).write_text(json.dumps(table, indent=1) + "\n", encoding="utf-8")
    if args.doc:
        Path(args.doc).write_text(render(rows, measured, table, args.run, sizes), encoding="utf-8")
    print(json.dumps({k: len(v) for k, v in buckets(rows, measured, table).items()}))
    return 0


if __name__ == "__main__":
    sys.exit(main())

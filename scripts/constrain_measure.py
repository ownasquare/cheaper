#!/usr/bin/env python3
"""Step-zero ceiling for layer 2 (constrained decoding): how much output could it ever touch?

READ-ONLY. Reads the local per-call event store (``~/.cheaper/events``) through the same reader
as ``scripts/traffic_analysis.py`` and prints aggregates. It never writes, never calls a
provider, and prints no session id, path, prompt or model response: the store holds none of the
last two (``cli/src/peek/emit.js``, ``assertPrivacySafe``).

WHY THIS NUMBER. A constrained decoder can only remove OUTPUT tokens. Whatever it removes is a
subset of a call's output, so the dollars of output in the calls it could ever apply to are a
hard CEILING on its saving. The store has no request metadata, so it cannot say which calls
carried a grammar; this report therefore bounds the question from above instead of guessing:

    all calls              the absolute ceiling for any output-token layer
    calls with out <= K    the ceiling if structured answers are short (a label, a JSON object)

Both treat a call's WHOLE output as removable, which no real constraint achieves: filler is a
fraction of an answer, never all of it. Read every figure as "no more than".

Usage:
    python3 scripts/constrain_measure.py ledger [--events-dir DIR] [--since YYYY-MM-DD]
"""

from __future__ import annotations

import argparse
import collections
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "cli", "assets", "gateway", "app"))
sys.path.insert(0, HERE)

import store  # noqa: E402
import traffic_analysis as ta  # noqa: E402

# Upper edges (inclusive) of the output-size buckets, in tokens. The last bucket is open.
BUCKETS = (8, 32, 128, 512, 2048)


def _family(model):
    m = str(model or "").lower()
    for name in ("haiku", "sonnet", "opus"):
        if name in m:
            return name
    return "other"


def _bucket_label(edge, prev):
    """'0-8' for the first bucket (a call can report 0 output tokens), then '9-32', ..., '>2048'."""
    lo = 0 if prev == 0 else prev + 1
    return "%d-%d" % (lo, edge) if edge is not None else ">%d" % prev


def _bucket_of(out):
    prev = 0
    for edge in BUCKETS:
        if out <= edge:
            return _bucket_label(edge, prev)
        prev = edge
    return _bucket_label(None, prev)


def _ratio(n, d):
    return None if not d else round(n / d, 6)


def analyze_calls(calls):
    """Aggregate a list of ``traffic_analysis.Call`` objects. Pure; no I/O."""
    priced = [c for c in calls if c.cost is not None]
    total_spend = sum(sum(c.cost[:4]) for c in priced)
    out_spend = sum(c.cost[3] for c in priced)
    out_tokens = sum(c.out for c in calls)

    buckets = collections.OrderedDict()
    prev = 0
    for edge in BUCKETS + (None,):
        buckets[_bucket_label(edge, prev)] = {"calls": 0, "out_tokens": 0, "out_usd": 0.0}
        if edge is not None:
            prev = edge
    fam_small = collections.Counter()
    for c in calls:
        b = buckets[_bucket_of(c.out)]
        b["calls"] += 1
        b["out_tokens"] += c.out
        if c.cost is not None:
            b["out_usd"] += c.cost[3]
        if c.out <= 128:
            fam_small[_family(c.served)] += 1

    rows = []
    cum_usd = 0.0
    cum_calls = 0
    for label, b in buckets.items():
        cum_usd += b["out_usd"]
        cum_calls += b["calls"]
        rows.append({
            "out_tokens_per_call": label,
            "calls": b["calls"],
            "call_share": _ratio(b["calls"], len(calls)),
            "out_tokens": b["out_tokens"],
            "out_usd": round(b["out_usd"], 4),
            "spend_share": _ratio(b["out_usd"], total_spend),
            "cumulative_calls_share": _ratio(cum_calls, len(calls)),
            "cumulative_spend_share": _ratio(cum_usd, total_spend),
        })

    outs = sorted(c.out for c in calls)

    def pct(p):
        if not outs:
            return None
        return outs[max(0, min(len(outs) - 1, -(-int(p * len(outs)) // 100) - 1))]

    return {
        "population": {"calls": len(calls), "priced_calls": len(priced),
                       "unpriced_calls": len(calls) - len(priced)},
        "totals": {"out_tokens": out_tokens, "out_usd": round(out_spend, 2),
                   "spend_usd": round(total_spend, 2),
                   "output_share_of_spend": _ratio(out_spend, total_spend),
                   "mean_out_tokens_per_call": _ratio(out_tokens, len(calls)),
                   "median_out_tokens": pct(50), "p90_out_tokens": pct(90),
                   "p99_out_tokens": pct(99)},
        "by_output_size": rows,
        "small_output_calls_by_model_family": dict(fam_small),
        "subagent_calls": sum(1 for c in calls if c.sub),
        "reading": ("every spend_share is of TOTAL priced spend and counts a call's whole output "
                    "as removable; it is a ceiling, not an estimate"),
    }


def analyze(events_dir=None, since=None):
    directory = events_dir or store.events_dir()
    read_stats = {"segments": 0, "rows": 0, "bad": 0, "partial_tail": 0,
                  "future_schema": 0, "unreadable": 0, "corrupt": 0}
    folded = store.fold(ta._iter_rows(directory, read_stats))
    excluded = collections.Counter()
    calls = ta._build_calls(folded["rows"], since, excluded)
    res = analyze_calls(calls)
    res["source"] = {"raw_log_lines_read": read_stats["rows"],
                     "folded_rows": len(folded["rows"]), "excluded": dict(excluded),
                     "since": since}
    return res


# ---------------------------------------------------------------------------------------------
# transcripts: the filler a grammar could ever see, measured on real assistant turns
# ---------------------------------------------------------------------------------------------
#
# This mode reads the harness's own session transcripts, which are RAW SESSION HISTORY and can
# carry anything a tool printed. It is therefore built as a sanitizer in the sense of
# ~/.claude/rules/secret-safe-command-execution.md: it opens only ``assistant`` lines, keeps
# for each API response the ORDER and CHARACTER COUNT of its blocks (plus the text of text
# blocks until that one response is classified), and emits only counts. No block text, no
# tool input, no path, no session id and no model name ever reaches its output; the tests
# plant a sentinel string in every block kind and assert it is absent.
#
# What "filler" means here. A stream-side detector can only act on what it has already seen, so
# the text of a response splits around the grammar-valid span like this:
#
#     [ pre ]  [ valid span ]  [ post ]
#
#     pre   was generated and billed BEFORE the first valid token: detecting it saves nothing.
#     post  is generated after the last valid token: cancelling the stream at the end of the
#           valid span is the ONLY thing a local, watch-the-stream layer can save.
#
# The grammar-valid span is the tool_use blocks of a tool-call turn, or the first JSON value of
# a text-only turn. Both are upper bounds on "grammar-valid", so both overstate filler: prose
# around a JSON snippet is usually the answer the reader asked for, not filler.

_CHARS_PER_TOKEN = 4          # the same coarse estimate the shipped sentinel uses; never a measurement
_TOOL_KINDS = ("tool_use", "server_tool_use")
_MAX_TEXT_CHARS = 65536       # a longer response is classified on its first 64k characters only
_MAX_JSON_PROBES = 8          # candidate start positions tried per response; bounds the work

_decoder = json.JSONDecoder()


def find_json_span(text):
    """(start, end) of the first JSON object, or array of at least two items, found in ``text``
    by trying ``raw_decode`` at up to ``_MAX_JSON_PROBES`` candidate positions; None otherwise.
    A bare ``[1]`` in prose is not a grammar hit, so scalars and one-item arrays are refused."""
    probes = 0
    i = 0
    n = len(text)
    while i < n and probes < _MAX_JSON_PROBES:
        ch = text[i]
        if ch in "{[":
            probes += 1
            try:
                val, end = _decoder.raw_decode(text, i)
            except ValueError:
                val = None
            if isinstance(val, dict) and val:
                return (i, end)
            if isinstance(val, list) and len(val) >= 2:
                return (i, end)
        i += 1
    return None


def classify_response(blocks):
    """Classify one API response. ``blocks`` is a list of ``(kind, chars, text_or_None)`` in
    order. Returns counts only: ``cls`` and ``pre`` / ``post`` / ``between`` / ``valid`` in
    characters. Pure and deterministic."""
    tool_at = [i for i, (k, _, _) in enumerate(blocks) if k in _TOOL_KINDS]
    if tool_at:
        first, last = tool_at[0], tool_at[-1]
        return {
            "cls": "tool_call",
            "pre": sum(c for k, c, _ in blocks[:first] if k == "text"),
            "post": sum(c for k, c, _ in blocks[last + 1:] if k == "text"),
            "between": sum(c for k, c, _ in blocks[first + 1:last] if k == "text"),
            "valid": sum(c for k, c, _ in blocks[first:last + 1] if k in _TOOL_KINDS),
        }
    texts = [t for k, _, t in blocks if k == "text" and t]
    if not texts:
        return {"cls": "no_visible_text", "pre": 0, "post": 0, "between": 0, "valid": 0}
    full = "\n".join(texts)[:_MAX_TEXT_CHARS]
    span = find_json_span(full)
    if span is None:
        return {"cls": "prose", "pre": 0, "post": 0, "between": 0, "valid": 0}
    start, end = span
    whole = (start == 0 or not full[:start].strip()) and not full[end:].strip()
    return {"cls": "json_whole" if whole else "json_embedded",
            "pre": len(full[:start].strip()), "post": len(full[end:].strip()),
            "between": 0, "valid": end - start}


def _text_of(block):
    t = block.get("text")
    return t if isinstance(t, str) else ""


def read_responses(path, stats):
    """Yield ``(is_sidechain, out_tokens, blocks)`` per API response in one transcript file.

    Only ``assistant`` lines are used. One API response is spread over several lines that share
    ``message.id``; lines are merged in file order and finalised at end of file. The text of a
    text block is kept only until its response is classified by the caller."""
    open_resp = {}
    order = []
    try:
        fh = open(path, "rb")
    except OSError:
        stats["unreadable_files"] += 1
        return
    with fh:
        for raw in fh:
            if b'"type":"assistant"' not in raw:
                continue
            try:
                o = json.loads(raw)
            except ValueError:
                stats["bad_lines"] += 1
                continue
            if not isinstance(o, dict) or o.get("type") != "assistant":
                continue
            msg = o.get("message")
            if not isinstance(msg, dict):
                continue
            stats["assistant_lines"] += 1
            mid = msg.get("id") or ("line-%d" % stats["assistant_lines"])
            r = open_resp.get(mid)
            if r is None:
                r = open_resp[mid] = {"side": bool(o.get("isSidechain")), "out": 0, "blocks": []}
                order.append(mid)
            usage = msg.get("usage")
            if isinstance(usage, dict):
                ot = usage.get("output_tokens")
                if isinstance(ot, int) and not isinstance(ot, bool):
                    r["out"] = max(r["out"], ot)
            content = msg.get("content")
            if not isinstance(content, list):
                continue
            for b in content:
                if not isinstance(b, dict):
                    continue
                kind = b.get("type")
                if kind == "text":
                    t = _text_of(b)
                    r["blocks"].append(("text", len(t), t[:_MAX_TEXT_CHARS]))
                elif kind in _TOOL_KINDS:
                    try:
                        size = len(json.dumps(b.get("input"), separators=(",", ":")))
                    except (TypeError, ValueError):
                        size = 0
                    r["blocks"].append((kind, size, None))
                elif kind in ("thinking", "redacted_thinking"):
                    r["blocks"].append(("thinking", len(str(b.get("thinking") or "")), None))
                else:
                    r["blocks"].append(("other", 0, None))
    for mid in order:
        r = open_resp[mid]
        yield r["side"], r["out"], r["blocks"]


def _new_bucket():
    return {"responses": 0, "out_tokens": 0, "pre_chars": 0, "post_chars": 0,
            "between_chars": 0, "valid_chars": 0, "with_pre": 0, "with_post": 0}


def aggregate(responses):
    """Fold ``(is_sidechain, out_tokens, blocks)`` triples into per-class counts. Counts only."""
    by_cls = {}
    for side, out, blocks in responses:
        c = classify_response(blocks)
        for key in (c["cls"], "ALL", ("sub:" if side else "main:") + c["cls"]):
            b = by_cls.setdefault(key, _new_bucket())
            b["responses"] += 1
            b["out_tokens"] += out
            b["pre_chars"] += c["pre"]
            b["post_chars"] += c["post"]
            b["between_chars"] += c["between"]
            b["valid_chars"] += c["valid"]
            b["with_pre"] += 1 if c["pre"] else 0
            b["with_post"] += 1 if c["post"] else 0
    total_out = by_cls.get("ALL", _new_bucket())["out_tokens"]
    report = {}
    for key in sorted(by_cls):
        b = dict(by_cls[key])
        n = b["responses"]
        b["share_of_responses"] = _ratio(n, by_cls.get("ALL", _new_bucket())["responses"])
        b["share_with_pre"] = _ratio(b["with_pre"], n)
        b["share_with_post"] = _ratio(b["with_post"], n)
        b["pre_tokens_est"] = b["pre_chars"] // _CHARS_PER_TOKEN
        b["post_tokens_est"] = b["post_chars"] // _CHARS_PER_TOKEN
        b["pre_share_of_all_output"] = _ratio(b["pre_tokens_est"], total_out)
        b["post_share_of_all_output"] = _ratio(b["post_tokens_est"], total_out)
        report[key] = b
    return report


def list_transcripts(root, since_days, max_files, now=None):
    """Newest-first ``*.jsonl`` files under ``root`` (to depth 4), by modification time."""
    import time
    now = time.time() if now is None else now
    cutoff = now - since_days * 86400.0
    found = []
    base = os.path.realpath(root)
    for dirpath, dirnames, filenames in os.walk(base):
        depth = dirpath[len(base):].count(os.sep)
        if depth >= 4:
            dirnames[:] = []
        for fn in filenames:
            if fn.endswith(".jsonl"):
                p = os.path.join(dirpath, fn)
                try:
                    st = os.stat(p)
                except OSError:
                    continue
                if st.st_mtime >= cutoff:
                    found.append((st.st_mtime, st.st_size, p))
    found.sort(reverse=True)
    return found[:max_files]


def analyze_transcripts(root, since_days=14, max_files=300, max_bytes=3 << 30):
    stats = {"files": 0, "bytes": 0, "assistant_lines": 0, "bad_lines": 0,
             "unreadable_files": 0, "skipped_over_byte_cap": 0}
    chosen = list_transcripts(root, since_days, max_files)

    def gen():
        for _, size, path in chosen:
            if stats["bytes"] + size > max_bytes:
                stats["skipped_over_byte_cap"] += 1
                continue
            stats["files"] += 1
            stats["bytes"] += size
            for item in read_responses(path, stats):
                yield item

    report = aggregate(gen())
    return {
        "source": {"window_days": since_days, "max_files": max_files, **stats},
        "by_class": report,
        "reading": ("pre is generated before the first valid token, so no stream-side layer can "
                    "save it; post is the only part a stream-cancel could save. Token figures are "
                    "characters / 4, an estimate. Prose around a JSON snippet is usually the "
                    "answer, so json_embedded overstates filler."),
    }


# ---------------------------------------------------------------------------------------------
# requests: how many recorded calls carried a provider-enforced grammar field
# ---------------------------------------------------------------------------------------------
#
# The transcripts also hold one ``api-request`` line per call with a ``params`` object. Only a
# FIXED allowlist of API parameter names is ever reported, so a key the allowlist does not know
# is counted as one anonymous bucket and never printed. The recorded ``params`` is a subset of
# the request (``tools``, ``tool_choice`` and ``stop_sequences`` are not recorded in the files
# read), so a field that is never listed here is UNKNOWN, not absent from the wire.

_API_PARAM_NAMES = frozenset({
    "max_tokens", "messages", "model", "cache_control", "container", "diagnostics",
    "inference_geo", "metadata", "output_config", "service_tier", "speed", "stop_sequences",
    "stream", "system", "thinking", "tool_choice", "tools", "betas", "context_management",
    "temperature", "top_p", "top_k"})
_OUTPUT_CONFIG_KEYS = frozenset({"effort", "format", "task_budget"})


def read_request_params(path, stats):
    """Yield the ``params`` dict of every ``api-request`` line in one transcript file."""
    try:
        fh = open(path, "rb")
    except OSError:
        stats["unreadable_files"] += 1
        return
    with fh:
        for raw in fh:
            if b'"type":"api-request"' not in raw:
                continue
            try:
                o = json.loads(raw)
            except ValueError:
                stats["bad_lines"] += 1
                continue
            if isinstance(o, dict) and o.get("type") == "api-request":
                p = o.get("params")
                yield p if isinstance(p, dict) else {}


def aggregate_requests(params_iter):
    """Counts of recorded request fields. Names outside the allowlists are one anonymous bucket."""
    n = with_oc = with_format = with_tc = with_stop = 0
    keys = collections.Counter()
    oc_keys = collections.Counter()
    for p in params_iter:
        n += 1
        for k in p:
            keys[k if k in _API_PARAM_NAMES else "_other"] += 1
        oc = p.get("output_config")
        if isinstance(oc, dict):
            with_oc += 1
            for k in oc:
                oc_keys[k if k in _OUTPUT_CONFIG_KEYS else "_other"] += 1
            if "format" in oc:
                with_format += 1
        with_tc += 1 if "tool_choice" in p else 0
        with_stop += 1 if "stop_sequences" in p else 0
    return {"requests": n, "with_output_config": with_oc, "with_output_config_format": with_format,
            "with_tool_choice": with_tc, "with_stop_sequences": with_stop,
            "params_keys_recorded": dict(sorted(keys.items())),
            "output_config_keys": dict(sorted(oc_keys.items()))}


def analyze_requests(root, since_days=14, max_files=300, max_bytes=3 << 30):
    stats = {"files": 0, "bytes": 0, "bad_lines": 0, "unreadable_files": 0,
             "skipped_over_byte_cap": 0}
    chosen = list_transcripts(root, since_days, max_files)

    def gen():
        for _, size, path in chosen:
            if stats["bytes"] + size > max_bytes:
                stats["skipped_over_byte_cap"] += 1
                continue
            stats["files"] += 1
            stats["bytes"] += size
            for p in read_request_params(path, stats):
                yield p

    rep = aggregate_requests(gen())
    return {"source": {"window_days": since_days, "max_files": max_files, **stats}, **rep,
            "reading": ("only recorded params are counted; tools, tool_choice and stop_sequences "
                        "are not recorded in these files, so their absence here proves nothing")}


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    rq = sub.add_parser("requests", help="recorded request fields, names from a fixed allowlist")
    rq.add_argument("--root", default=os.path.expanduser("~/.claude/projects"))
    rq.add_argument("--since-days", type=int, default=14)
    rq.add_argument("--max-files", type=int, default=300)
    rq.add_argument("--max-bytes", type=int, default=3 << 30)
    lg = sub.add_parser("ledger", help="output-token ceiling from the local event store")
    lg.add_argument("--events-dir", default=None)
    lg.add_argument("--since", default=None, help="only calls on or after YYYY-MM-DD")
    tr = sub.add_parser("transcripts", help="filler around grammar-valid spans, counts only")
    tr.add_argument("--root", default=os.path.expanduser("~/.claude/projects"))
    tr.add_argument("--since-days", type=int, default=14)
    tr.add_argument("--max-files", type=int, default=300)
    tr.add_argument("--max-bytes", type=int, default=3 << 30)
    a = ap.parse_args(argv)
    if a.cmd == "ledger":
        print(json.dumps(analyze(a.events_dir, a.since), indent=2, sort_keys=True))
    elif a.cmd == "transcripts":
        print(json.dumps(analyze_transcripts(a.root, a.since_days, a.max_files, a.max_bytes),
                         indent=2, sort_keys=True))
    elif a.cmd == "requests":
        print(json.dumps(analyze_requests(a.root, a.since_days, a.max_files, a.max_bytes),
                         indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    sys.exit(main())

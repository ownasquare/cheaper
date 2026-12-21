#!/usr/bin/env python3
"""Measure what predictive field pruning could reach, from this repo's own sources only.

READ-ONLY. `capture` reads GitHub REST objects for ONE repository through `gh api` and writes them under a
directory you name (keep it outside the repo: the objects carry account logins and URLs). `measure` reads
that directory plus this repo's own written record and prints counts and byte shares. It never reads a
transcript, never calls a model, and prints no field value.

WHAT THE OBJECTS ARE. `gh api repos/<r>/pulls/<n>` returns the REST pull-request object, 48 top-level keys
and about 20 KB; a workflow run and a check-run list are the other shapes. These are the shapes a generic
HTTP tool or a REST-wrapping tool server returns as the text of a `tool_result`. Whether any particular
tool server trims them is NOT measured here.

WHAT THE "LATER ASSISTANT TEXT" IS. The repo's own record about each object: every line of `docs/**` and
every commit message on a ref that cites it (`#<n>`, its short SHA, its branch), a 200-character window
each. 404 of this repo's 527 commits carry a `Co-Authored-By: Claude` trailer, so the text is largely
assistant-written. It is a CITATION corpus: text written to summarize an object for a human. It
over-represents identity and state fields and cannot contain a field a reader used silently, so every
"unreferenced" share below is a ceiling for summary-style echo, and the replay's late-reference count is
a floor for the loss, not an estimate of it.

THREE SIZES, ALWAYS. `orig` (the text as sent), `reser` (the same object re-serialized compactly with
nothing removed) and `pruned`. Only reser minus pruned is a saving; orig minus reser is minification and
would be there with no pruning at all.
"""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from collections import defaultdict
from pathlib import Path
from typing import Callable, Optional

APP = Path(__file__).resolve().parents[1] / "cli" / "assets" / "gateway" / "app"
sys.path.insert(0, str(APP))

import field_prune as fp  # noqa: E402

WINDOW_CHARS = 200
MAX_CORPUS_CHARS = 60_000


class NameOnly(fp.RefText):
    def has_value(self, v):
        return False


class ValueOnly(fp.RefText):
    def has_name(self, key):
        return False


class Strict(fp.RefText):
    """A deliberately harder proxy: a name needs 5+ characters, a string 8+, a number 4+ digits."""

    def has_name(self, key):
        return len(key) >= 5 and super().has_name(key)

    def has_value(self, v):
        if isinstance(v, str):
            return len(v) >= 8 and super().has_value(v)
        if isinstance(v, (int, float)) and not isinstance(v, bool):
            return len(str(v)) >= 4 and super().has_value(v)
        return False


VARIANTS = {"name_or_value": fp.RefText, "name_only": NameOnly, "value_only": ValueOnly, "strict": Strict}

class Obj:
    def __init__(self, kind: str, name: str, text: str, obj: dict) -> None:
        self.kind, self.name, self.text, self.obj = kind, name, text, obj


# ------------------------------------------------------------------------------ capture


def gh_api(path: str) -> str:
    r = subprocess.run(["gh", "api", path], capture_output=True, text=True, timeout=90)
    if r.returncode != 0:
        raise RuntimeError(f"gh api {path.split('?')[0]} failed with exit {r.returncode}")
    return r.stdout


def capture(out: Path, repo: str, limit: int, runs: int, fetch: Callable[[str], str] = gh_api) -> dict:
    """Write pull-request objects 1..limit, `runs` workflow-run objects and the check-run lists of the
    first merged pull requests. Issues and missing numbers are skipped, not errors."""
    out.mkdir(parents=True, exist_ok=True)
    counts: dict = defaultdict(int)
    merged: list = []
    for n in range(1, limit + 1):
        try:
            text = fetch(f"repos/{repo}/pulls/{n}")
        except RuntimeError:
            continue
        (out / f"pr-{n}.json").write_text(text)
        counts["pr"] += 1
        sha = (json.loads(text) or {}).get("merge_commit_sha")
        if (json.loads(text) or {}).get("merged") and sha:
            merged.append(sha)
    try:
        for run in json.loads(fetch(f"repos/{repo}/actions/runs?per_page={runs}")).get("workflow_runs", [])[:runs]:
            (out / f"run-{run['id']}.json").write_text(fetch(f"repos/{repo}/actions/runs/{run['id']}"))
            counts["run"] += 1
    except RuntimeError:
        pass
    for sha in merged[:6]:
        try:
            (out / f"checks-{sha[:7]}.json").write_text(fetch(f"repos/{repo}/commits/{sha}/check-runs"))
            counts["checks"] += 1
        except RuntimeError:
            continue
    return dict(counts)


def load_dir(d: Path) -> list:
    objs = []
    for p in sorted(d.glob("*.json"), key=lambda q: (q.name.split("-")[0], int(re.sub(r"\D", "", q.stem) or 0))):
        parsed = fp.parse_result_object(p.read_text())
        if parsed is not None:
            objs.append(Obj(p.name.split("-")[0], p.stem, parsed[1], parsed[0]))
    return objs


# ------------------------------------------------------------------------------ citations


def repo_corpus(repo_dir: str, ref: str) -> str:
    """Every doc line and commit body on `ref`, as one text. Read from git objects, not the checkout."""
    docs = subprocess.run(["git", "-C", repo_dir, "grep", "-h", "-I", "-e", "", ref, "--", "docs"],
                          capture_output=True, text=True).stdout
    log = subprocess.run(["git", "-C", repo_dir, "log", ref, "--format=%B"], capture_output=True, text=True).stdout
    return docs + "\n" + log


def needles(o: Obj) -> list:
    """Patterns that cite one object. A bare number is never a needle; a short word is never a needle."""
    d, out = o.obj, []
    if o.kind == "pr":
        n = d.get("number")
        out += [rf"(?<![\w/])#{n}(?!\d)", rf"pull/{n}(?!\d)"]
        for sha in (d.get("merge_commit_sha"), (d.get("head") or {}).get("sha")):
            if isinstance(sha, str) and len(sha) >= 7:
                out.append(re.escape(sha[:7]))
        ref = (d.get("head") or {}).get("ref")
        if isinstance(ref, str) and len(ref) >= 8:
            out.append(re.escape(ref))
    elif o.kind == "run":
        if isinstance(d.get("id"), int):
            out.append(str(d["id"]))
        sha = d.get("head_sha")
        if isinstance(sha, str) and len(sha) >= 7:
            out.append(re.escape(sha[:7]))
    elif o.kind == "checks":
        out.append(re.escape(o.name.split("-")[1]))
    return out


def citation_text(o: Obj, corpus: str) -> str:
    spans: list = []
    for pat in needles(o):
        for m in re.finditer(pat, corpus):
            spans.append((max(0, m.start() - WINDOW_CHARS), min(len(corpus), m.end() + WINDOW_CHARS)))
    spans.sort()
    merged: list = []
    for a, b in spans:
        if merged and a <= merged[-1][1]:
            merged[-1] = (merged[-1][0], max(merged[-1][1], b))
        else:
            merged.append((a, b))
    return "\n".join(corpus[a:b] for a, b in merged)[:MAX_CORPUS_CHARS]


# ------------------------------------------------------------------------------ analysis


def unreferenced_bytes(info: dict, hit: set) -> int:
    """Bytes of the maximal unreferenced subtrees (dict keys only; an array element is never a unit)."""
    roots: set = set()
    total = 0
    for p in sorted(info, key=len):
        if p[-1] == "[]" or any(p[:i] in roots for i in range(1, len(p))):
            continue
        if p not in hit:
            roots.add(p)
            total += info[p].nbytes
    return total


def structural(info: dict) -> dict:
    """Leaf bytes by what the field IS, with no reference involved: url, identifier, flag or null, content."""
    out: dict = defaultdict(int)
    for p, pi in info.items():
        if not pi.leaf:
            continue
        key = next((s for s in reversed(p) if s != "[]"), "")
        v = pi.values[0] if pi.values else None
        if key == "url" or key.endswith("_url") or key.endswith("url") or (isinstance(v, str) and v.startswith("http")):
            out["url"] += pi.nbytes
        elif key in ("id", "node_id", "gravatar_id") or key.endswith("_id"):
            out["identifier"] += pi.nbytes
        elif v is None or isinstance(v, bool):
            out["flag_or_null"] += pi.nbytes
        else:
            out["content"] += pi.nbytes
    return dict(out)


def analyze(o: Obj, corpus: str) -> Optional[dict]:
    info = fp.flatten(o.obj)
    if info is None:
        return None
    cited = citation_text(o, corpus)
    res = {"kind": o.kind, "name": o.name, "orig": len(o.text.encode("utf-8")),
           "reser": len(json.dumps(o.obj, separators=(",", ":"), ensure_ascii=False).encode("utf-8")),
           "nodes": len(info), "cited_chars": len(cited), "structural": structural(info)}
    hits = {name: fp.referenced_paths(info, cls(cited)) if cited else None for name, cls in VARIANTS.items()}
    for name in VARIANTS:
        res[name] = unreferenced_bytes(info, hits[name]) if cited else None
    res["partial_quotes"] = partial_quote_misses(info, hits["name_or_value"], cited) if cited else None
    res["referenced_leaves"] = sum(1 for p in hits["name_or_value"] if info[p].leaf) if cited else None
    return res


_SHA7 = re.compile(r"[0-9a-f]{7}")
_ISO10 = re.compile(r"\d{4}-\d{2}-\d{2}")


def partial_quote_misses(info: dict, hit: set, cited: str) -> dict:
    """Unreferenced leaves the text DID quote in part: the first 7 characters of a hex string (a short SHA)
    or the date of an ISO timestamp. The proxy needs the whole value, so these are false negatives by
    construction. `sha7` and `iso_date` are counts of paths, `bytes` their size."""
    out = {"sha7": 0, "iso_date": 0, "bytes": 0}
    for p, pi in info.items():
        if not pi.leaf or p in hit:
            continue
        for v in pi.values:
            if not isinstance(v, str) or len(v) < 12:
                continue
            kind = "sha7" if _SHA7.fullmatch(v[:7]) and v[:7] in cited else \
                "iso_date" if _ISO10.fullmatch(v[:10]) and v[:10] in cited else ""
            if kind:
                out[kind] += 1
                out["bytes"] += pi.nbytes
                break
    return out

def session_body(steps: list, tool: str = "get_pull_request") -> dict:
    """The request a client would send after `len(steps)` results. The last result is in the last user
    message; each earlier result is followed by its reply. A tool input is a distinct word with no digit, so
    a later turn can neither match a leaf by accident nor repeat an earlier call."""
    msgs: list = [{"role": "user", "content": "check these objects"}]
    for i, (text, reply) in enumerate(steps):
        word = "obj-" + "".join(chr(ord("a") + int(d)) for d in str(i))
        msgs.append({"role": "assistant", "content": [
            {"type": "tool_use", "id": f"t{i}", "name": tool, "input": {"object": word}}]})
        msgs.append({"role": "user", "content": [{"type": "tool_result", "tool_use_id": f"t{i}", "content": text}]})
        if i < len(steps) - 1:
            msgs.append({"role": "assistant", "content": [{"type": "text", "text": reply}]})
    return {"model": "claude-opus-5-5", "messages": msgs}


def replay(objs: list, corpus: str, *, scan_turns: int, offset: int = 0) -> dict:
    """Drive the REAL FieldPruner over a session of same-tool results, one request per result, each result
    followed by the repo's own citation text about it. Counters are the library's own.

    `offset` is the negative control: result i is followed by the citations of object i+offset instead of
    its own. Text that is about a DIFFERENT object can only match through a common word or a shared value,
    so what it counts is the coincidence floor of the name-or-value proxy."""
    n = len(objs)
    steps = [(o.text, citation_text(objs[(i + offset) % n], corpus) or "ok") for i, o in enumerate(objs)]
    names: dict = {}
    for o in objs:
        for path in fp.flatten(o.obj) or {}:
            names.setdefault(fp.phash(path), fp.path_str(path))
    p = fp.FieldPruner(scan_turns=scan_turns, counters=fp.layers.Counters())
    late: dict = defaultdict(int)
    for k in range(1, len(steps) + 1):
        for hsh in p.observe(session_body(steps[:k]), session="measure", mode="shadow").late_hashes:
            late[hsh] += 1
    out = p.summary()
    out["requests"] = len(steps)
    out["late_ref_by_path"] = sorted(((names.get(h, "?"), n) for h, n in late.items()),
                                     key=lambda x: (-x[1], x[0]))[:25]
    return out


def _share(a: int, b: int) -> Optional[float]:
    return round(a / b, 4) if b else None


def summarize(rows: list) -> dict:
    import statistics
    out: dict = {}
    for kind in sorted({r["kind"] for r in rows}):
        rs = [r for r in rows if r["kind"] == kind]
        cited = [r for r in rs if r["cited_chars"]]
        reser_all, reser_cited = sum(r["reser"] for r in rs), sum(r["reser"] for r in cited)
        d = {"objects": len(rs), "cited": len(cited), "orig_bytes": sum(r["orig"] for r in rs),
             "reser_bytes": reser_all, "mean_nodes": round(sum(r["nodes"] for r in rs) / len(rs), 1)}
        for v in VARIANTS:
            d[v + "_share_bytes_weighted"] = _share(sum(r[v] for r in cited), reser_cited)
            sh = [r[v] / r["reser"] for r in cited if r["reser"]]
            d[v + "_share_median"] = round(statistics.median(sh), 4) if sh else None
        classes: dict = defaultdict(int)
        for r in rs:
            for k, b in r["structural"].items():
                classes[k] += b
        d["structural_share"] = {k: _share(b, reser_all) for k, b in sorted(classes.items())}
        pq = {k: sum(r["partial_quotes"][k] for r in cited) for k in ("sha7", "iso_date", "bytes")}
        pq["referenced_leaves"] = sum(r["referenced_leaves"] for r in cited)
        # A FLOOR on the proxy's false-negative rate for fields the text clearly used: short-SHA quotes it
        # missed over everything it counted as referenced (coincidences included, which only lowers the rate)
        # plus those misses. Dates are left out: one date is on most lines of the corpus.
        pq["sha7_floor_rate"] = _share(pq["sha7"], pq["referenced_leaves"] + pq["sha7"])
        d["partial_quote_misses"] = pq
        out[kind] = d
    return out


def run_measure(d: Path, repo_dir: str, ref: str) -> dict:
    objs = load_dir(d)
    corpus = repo_corpus(repo_dir, ref)
    rows = [r for r in (analyze(o, corpus) for o in objs) if r is not None]
    prs = sorted((o for o in objs if o.kind == "pr"), key=lambda o: o.obj.get("number", 0))
    return {"objects": len(objs), "corpus_chars": len(corpus), "by_kind": summarize(rows),
            "replay": {f"scan_turns_{n}": replay(prs, corpus, scan_turns=n) for n in (1, 4)} if prs else {},
            "replay_control": {f"scan_turns_{n}": replay(prs, corpus, scan_turns=n, offset=len(prs) // 2)
                               for n in (1, 4)} if len(prs) > 1 else {}}


def main(argv: Optional[list] = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("capture")
    c.add_argument("--out", required=True)
    c.add_argument("--repo", required=True)
    c.add_argument("--limit", type=int, default=60)
    c.add_argument("--runs", type=int, default=20)
    m = sub.add_parser("measure")
    m.add_argument("--in", dest="inp", required=True)
    m.add_argument("--repo-dir", default=".")
    m.add_argument("--ref", default="origin/dev")
    m.add_argument("--json", dest="json_out")
    a = ap.parse_args(argv)
    if a.cmd == "capture":
        print(json.dumps(capture(Path(a.out), a.repo, a.limit, a.runs)))
        return 0
    res = run_measure(Path(a.inp), a.repo_dir, a.ref)
    text = json.dumps(res, indent=2, sort_keys=True)
    if a.json_out:
        Path(a.json_out).write_text(text + "\n")
    print(text)
    return 0


if __name__ == "__main__":
    sys.exit(main())

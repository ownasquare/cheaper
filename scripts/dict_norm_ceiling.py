#!/usr/bin/env python3
"""``dict_norm`` step zero: how much could dict-literal normalization save? (READ-ONLY)

The spec (``docs/infra-savings/2026-12-21-dict-norm-set-spec.md``, section 1) asks for a layer
that removes duplicate dict keys (keeping the last), sorts the remaining keys, and skips any
dict under 6 keys. Before a layer is written this script measures, over a git ref of this repo,
how many literals the layer could touch and what it would save. It parses Python with stdlib
``ast`` and JSON with ``json`` (``object_pairs_hook``, which is the only way to see a duplicate
key). It prints COUNTS only: never a key, a value or a line of source.

What it reports, per kind of file (gateway app, tests, other Python, JSON):

  dicts / dicts_ge6        literals, and those with 6 or more keys (the spec's floor)
  dup_groups_*             keys written more than once in one literal (below and at the floor)
  dup_chars / _safe        characters a keep-last dedupe would drop; ``_safe`` keeps only the
                           cases a layer could apply without changing behavior (every dropped
                           value is side-effect free, the gaps between entries are plain, no ``**``)
  ge6_sorted / _reordered  literals whose keys are already sorted, and those a sort would reorder
  sort_chars_delta         characters gained by sorting, measured by REBUILDING each literal with
                           its entries permuted into the same slots (it is 0 by construction)
  cross_type_equal_keys    ``1``, ``True`` and ``1.0`` in one literal: one key to Python, three
                           spellings; never merged here, counted apart

Token figures use ``chars / 3.5 + 1`` (``layer_kit.est_tokens``, the only estimator in the tree;
there is no tokenizer). ``--history`` scans every distinct blob in the ref's history instead of
the tree: those are versions of the same files, so use them for "was one ever committed" and the
tree counts for any rate.

    python3 scripts/dict_norm_ceiling.py --repo . --ref origin/dev
    python3 scripts/dict_norm_ceiling.py --repo . --ref origin/dev --history
"""
from __future__ import annotations

import argparse
import ast
import json
import subprocess
import sys
from collections import Counter

MIN_KEYS = 6


def est_tokens(chars: int) -> int:
    """The gateway's own estimate (``layer_kit.est_tokens``); 0 chars is 0 tokens here."""
    return int(max(0, chars) / 3.5) + 1 if chars > 0 else 0


# ------------------------------------------------------------------------------ Python


def _pure(node: ast.AST) -> bool:
    """True when evaluating ``node`` has no side effect, so dropping it cannot skip one."""
    if isinstance(node, (ast.Constant, ast.Name)):
        return True
    if isinstance(node, (ast.Tuple, ast.List, ast.Set)):
        return all(_pure(e) for e in node.elts)
    if isinstance(node, ast.Dict):
        return all(k is not None and _pure(k) and _pure(v) for k, v in zip(node.keys, node.values))
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, (ast.USub, ast.UAdd, ast.Not)):
        return _pure(node.operand)
    return False


def _key_id(node: ast.AST):
    """A textual identity for a literal key, or None for anything that is not a plain literal.

    ``1``, ``1.0`` and ``True`` are one dict key to Python but three spellings, so identity is
    (type name, value): a cross-type equality is never merged into a duplicate."""
    if isinstance(node, ast.Constant) and isinstance(node.value, (str, bytes, int, float, bool, type(None))):
        return ("c", type(node.value).__name__, node.value)
    if isinstance(node, ast.Name):
        return ("n", node.id)
    return None


def scan_python(source: str) -> Counter:
    """Counts for one Python source. ``parse_errors`` is 1 (and nothing else) when it will not parse."""
    try:
        tree = ast.parse(source)
    except Exception:
        return Counter(parse_errors=1)
    raw = source.encode("utf-8")
    starts, pos = [0], 0
    for line in raw.splitlines(keepends=True):
        pos += len(line)
        starts.append(pos)

    def at(lineno: int, col: int) -> int:             # ast columns are UTF-8 byte offsets
        return starts[lineno - 1] + col

    def text(a: int, b: int) -> str:
        return raw[a:b].decode("utf-8", "replace")

    out: Counter = Counter()
    spans = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.Dict):
            continue
        out["dicts"] += 1
        pairs = [(k, v) for k, v in zip(node.keys, node.values) if k is not None]
        unpack = len(pairs) != len(node.keys)
        n = len(pairs)
        ids = [_key_id(k) for k, _ in pairs]
        if n < MIN_KEYS:
            out["dicts_lt6"] += 1
            out["dup_groups_lt6"] += sum(1 for c in Counter(i for i in ids if i is not None).values() if c > 1)
            continue
        out["dicts_ge6"] += 1
        out["ge6_unpack"] += 1 if unpack else 0
        spans.append((at(node.lineno, node.col_offset), at(node.end_lineno, node.end_col_offset)))
        segs = [(at(k.lineno, k.col_offset), at(v.end_lineno, v.end_col_offset)) for k, v in pairs]
        gaps = [raw[segs[i][1]:segs[i + 1][0]] for i in range(n - 1)]
        clean = all(g.count(b",") == 1 and g.replace(b",", b"").strip() == b"" for g in gaps)
        out["ge6_clean_gaps" if clean else "ge6_other_gaps"] += 1
        groups: dict = {}
        for i, kid in enumerate(ids):
            if kid is not None:
                groups.setdefault(kid, []).append(i)
        by_value: dict = {}
        for kid in groups:
            if kid[0] == "c" and kid[1] in ("int", "float", "bool"):
                by_value.setdefault(kid[2], set()).add(kid[1])
        out["cross_type_equal_keys"] += sum(1 for t in by_value.values() if len(t) > 1)
        for ix in (ix for ix in groups.values() if len(ix) > 1):
            dropped = ix[:-1]                          # keep the last occurrence
            chars = sum(len(text(*segs[i])) + 2 for i in dropped)
            out["dup_groups_ge6"] += 1
            out["dup_entries_dropped"] += len(dropped)
            out["dup_chars"] += chars
            if clean and not unpack and all(_pure(pairs[i][1]) for i in dropped):
                out["dup_chars_safe"] += chars
        if unpack or not all(isinstance(k, ast.Constant) and isinstance(k.value, str) for k, _ in pairs):
            continue
        keys = [k.value for k, _ in pairs]
        order = sorted(range(n), key=lambda i: keys[i])
        out["ge6_str_keys"] += 1
        out["ge6_sorted" if order == list(range(n)) else "ge6_reordered"] += 1
        if clean and len(set(keys)) == n:              # rebuild with the entries permuted into the same slots
            rebuilt = "".join(text(*segs[idx]) + (text(segs[slot][1], segs[slot + 1][0]) if slot < n - 1 else "")
                              for slot, idx in enumerate(order))
            out["sort_rebuilt"] += 1
            out["sort_chars_delta"] += len(rebuilt) - len(text(segs[0][0], segs[-1][1]))
    merged_spans, cur = [], None                       # union of the >=6 spans: nested dicts count once
    for s, e in sorted(spans):
        if cur is not None and s <= cur[1]:
            cur[1] = max(cur[1], e)
        else:
            if cur is not None:
                merged_spans.append(tuple(cur))
            cur = [s, e]
    if cur is not None:
        merged_spans.append(tuple(cur))
    out["chars_in_ge6"] = sum(len(text(a, b)) for a, b in merged_spans)
    out["chars_total"] = len(source)
    out["files"] = 1
    return out


# -------------------------------------------------------------------------------- JSON


def scan_json(text: str) -> Counter:
    """Counts for one JSON text. Dropped-entry size assumes ``": "`` and ``", "`` separators."""
    out: Counter = Counter()

    def hook(pairs):
        n = len(pairs)
        out["dicts"] += 1
        keys = [k for k, _ in pairs]
        counts = Counter(keys)
        if n < MIN_KEYS:
            out["dicts_lt6"] += 1
            out["dup_groups_lt6"] += sum(1 for c in counts.values() if c > 1)
            return dict(pairs)
        out["dicts_ge6"] += 1
        seen: Counter = Counter()
        for k, v in pairs:
            seen[k] += 1
            if counts[k] > 1 and seen[k] < counts[k]:
                out["dup_entries_dropped"] += 1
                chars = len(json.dumps(k)) + len(json.dumps(v)) + 4
                out["dup_chars"] += chars
                out["dup_chars_safe"] += chars          # JSON values are data: nothing to skip
        out["dup_groups_ge6"] += sum(1 for c in counts.values() if c > 1)
        if len(counts) == n:
            out["ge6_str_keys"] += 1
            out["ge6_sorted" if keys == sorted(keys) else "ge6_reordered"] += 1
        return dict(pairs)

    try:
        json.loads(text, object_pairs_hook=hook)
    except Exception:
        return Counter(parse_errors=1)
    out["chars_total"] = len(text)
    out["files"] = 1
    return out


# --------------------------------------------------------------------------------- git


def _git(repo: str, *args: str, inp: bytes | None = None) -> bytes:
    return subprocess.run(["git", "-C", repo, *args], input=inp, capture_output=True, check=True).stdout


def _group(path: str) -> str:
    if path.endswith(".json"):
        return "json"
    if path.startswith("cli/assets/gateway/tests/") or "/tests/" in path or path.startswith("tests/"):
        return "tests"
    return "gateway_app" if path.startswith("cli/assets/gateway/app/") else "other_python"


def sources(repo: str, ref: str, history: bool):
    """Yield (group, kind, text) for every .py and .json blob: the tree at ``ref``, or each distinct blob."""
    want: dict = {}
    if history:
        for ln in _git(repo, "rev-list", "--objects", ref).decode("utf-8", "replace").splitlines():
            sha, _, path = ln.partition(" ")
            if path.endswith((".py", ".json")):
                want.setdefault(sha, path)
    else:
        for rec in _git(repo, "ls-tree", "-r", "-z", ref).decode("utf-8", "replace").split("\0"):
            meta, _, path = rec.partition("\t")
            if path.endswith((".py", ".json")):
                want[meta.split()[2]] = path
    if not want:
        return
    shas = list(want)
    data = _git(repo, "cat-file", "--batch", inp=("\n".join(shas) + "\n").encode())
    pos = 0
    for sha in shas:
        nl = data.index(b"\n", pos)
        head = data[pos:nl].split()
        if head[1] == b"missing":
            pos = nl + 1
            continue
        size = int(head[2])
        body = data[nl + 1:nl + 1 + size]
        pos = nl + 1 + size + 1
        path = want[sha]
        yield _group(path), ("json" if path.endswith(".json") else "py"), body.decode("utf-8", "replace")


def measure(repo: str = ".", ref: str = "HEAD", history: bool = False) -> dict:
    groups: dict = {}
    n = 0
    for grp, kind, text in sources(repo, ref, history):
        n += 1
        groups.setdefault(grp, Counter()).update(scan_python(text) if kind == "py" else scan_json(text))
    return {"ref": ref, "history": history, "sources": n, "groups": groups}


def derived(result: dict) -> dict:
    """Totals across the groups, with the token figures the spec asks for."""
    g = result["groups"]
    total: Counter = Counter()
    for c in g.values():
        total.update(c)
    py = Counter()
    for k, c in g.items():
        if k != "json":
            py.update(c)
    return {
        "dicts": total["dicts"],
        "dicts_ge6": total["dicts_ge6"],
        "dup_groups_ge6": total["dup_groups_ge6"],
        "dup_groups_lt6": total["dup_groups_lt6"],
        "dup_chars": total["dup_chars"],
        "dup_est_tokens": est_tokens(total["dup_chars_safe"]),
        "sort_rebuilt": total["sort_rebuilt"],
        "sort_chars_delta": total["sort_chars_delta"],
        "ge6_sorted": total["ge6_sorted"],
        "ge6_reordered": total["ge6_reordered"],
        "python_chars_total": py["chars_total"],
        "python_chars_in_ge6": py["chars_in_ge6"],
        "parse_errors": total["parse_errors"],
    }


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--repo", default=".")
    ap.add_argument("--ref", default="HEAD")
    ap.add_argument("--history", action="store_true", help="every distinct blob in the ref's history")
    ap.add_argument("--json", action="store_true", help="print one JSON object instead of text")
    a = ap.parse_args(argv)
    r = measure(a.repo, a.ref, a.history)
    d = derived(r)
    if a.json:
        print(json.dumps({"ref": r["ref"], "history": r["history"], "sources": r["sources"],
                          "groups": {k: dict(v) for k, v in r["groups"].items()}, "derived": d},
                         sort_keys=True))
        return 0
    print(f"ref={r['ref']} history={r['history']} sources={r['sources']}")
    for grp in sorted(r["groups"]):
        print(f"[{grp}]")
        for k, v in sorted(r["groups"][grp].items()):
            print(f"  {k}: {v}")
    print("[derived]")
    for k, v in d.items():
        print(f"  {k}: {v}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

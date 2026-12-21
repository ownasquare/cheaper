#!/usr/bin/env python3
"""Counts and sizes only: how much `array_trunc` would remove from JSON files you name.

Usage: python3 scripts/array_trunc_measure.py FILE [FILE ...]      (prints one JSON object, no content)

Each file is read as if it were ONE tool result. `top_level` is what v1 does (the whole text is an array).
`any_depth` is the ceiling if every array inside a document were its own result, which v1 does NOT do. The
sweep shows how the saving falls as the floor on saved characters rises, which is how the floor was sized.
Never pass a transcript or a file with private content: this prints no text, but it reads what you give it.
"""

import argparse
import json
import os
import statistics
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "cli", "assets", "gateway", "app"))
import array_trunc as at  # noqa: E402

FLOORS = (1000, 2000, 4000, 8000)


def lists_in(x):
    stack = [x]
    while stack:
        v = stack.pop()
        if isinstance(v, list):
            yield v
            stack.extend(v)
        elif isinstance(v, dict):
            stack.extend(v.values())


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("files", nargs="+")
    args = ap.parse_args(argv)
    out = {"marker_chars_example": len(at._marker_json(94, 100)), "files": [], "any_depth_sweep": {}}
    sizes, by_floor = [], {f: {"arrays": 0, "chars": 0, "saved": 0} for f in FLOORS}
    for path in args.files:
        with open(path, encoding="utf-8") as fh:
            text = fh.read()
        top = at.truncate_array_text(text)
        row = {"file": path, "chars": len(text), "top_level_changed": top.changed, "top_level_reason": top.reason,
               "top_level_total": top.total, "top_level_saved": top.chars_before - top.chars_after}
        try:
            doc = json.loads(text)
        except ValueError:
            out["files"].append({**row, "any_depth_arrays_ge_12": None})
            continue
        n12 = 0
        for sub in lists_in(doc):
            if len(sub) < 12:
                continue
            n12 += 1
            blob = json.dumps(sub, separators=(",", ":"))
            sizes.append(len(blob) / len(sub))
            for f in FLOORS:
                r = at.truncate_array_text(blob, at.Config(min_saved_chars=f))
                if r.changed:
                    by_floor[f]["arrays"] += 1
                    by_floor[f]["chars"] += r.chars_before
                    by_floor[f]["saved"] += r.chars_before - r.chars_after
        out["files"].append({**row, "any_depth_arrays_ge_12": n12})
    if sizes:
        out["element_chars"] = {"n_arrays": len(sizes), "median": round(statistics.median(sizes), 1),
                                "p90": round(sorted(sizes)[int(0.9 * (len(sizes) - 1))], 1), "max": round(max(sizes), 1)}
    out["any_depth_sweep"] = {str(f): v for f, v in by_floor.items()}
    print(json.dumps(out, indent=2))


if __name__ == "__main__":
    main()

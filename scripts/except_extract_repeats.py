"""Measure how often identical `except` handlers repeat in this repo's Python history.

Usage: python3 scripts/except_extract_repeats.py [--repo <path>] [--ref <ref>] [--min-body-chars N]
Reads git objects only (git log --raw, git cat-file --batch). Prints counts, sizes and
path:line examples. Prompt text is never read; the corpus is this repository's own history."""
import argparse, ast, json, os, re, subprocess, sys, hashlib, statistics

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "cli", "assets", "gateway", "app"))
import except_extract as ex  # noqa: E402

WT, REF, MINB = ".", "HEAD", 80     # set by main()


def git(*a, inp=None):
    return subprocess.run(["git", "-C", WT, *a], input=inp, capture_output=True, check=True).stdout


def versions():
    """Unique (path, blob) pairs for every .py version ever on REF, first-seen commit."""
    out = git("log", "--raw", "--no-abbrev", "--no-renames", "--format=C %H %ct", REF, "--", "*.py").decode()
    seen, commit = {}, None
    for ln in out.splitlines():
        if ln.startswith("C "):
            commit = ln.split()[1:3]
        elif ln.startswith(":"):
            meta, path = ln.split("\t", 1)
            new = meta.split()[3]
            if set(new) != {"0"}:
                seen.setdefault((path, new), commit)
    return seen


def blobs(shas):
    """Yield (sha, bytes) through one git cat-file --batch process."""
    p = subprocess.Popen(["git", "-C", WT, "cat-file", "--batch"], stdin=subprocess.PIPE,
                         stdout=subprocess.PIPE)
    for s in shas:
        p.stdin.write(s.encode() + b"\n"); p.stdin.flush()
        sha, typ, size = p.stdout.readline().split()
        data = p.stdout.read(int(size)); p.stdout.read(1)
        yield s, data
    p.stdin.close(); p.wait()


def analyze(path, data):
    """One file version: parse state and handler repeat counts. Never reads anything but the blob."""
    try:
        text = data.decode("utf-8")
        ast.parse(text)
    except Exception:
        return {"path": path, "parsed": False}
    hs = ex.find_handlers(text)
    p80 = ex.plan(text, min_body_chars=MINB)   # >=3 copies, body >= MINB chars
    p0 = ex.plan(text, min_body_chars=1)      # >=3 copies of any multi-line handler
    return {"path": path, "parsed": True, "chars": len(text), "handlers": len(hs),
            "g3_any": len(p0.groups), "maxg": max((g.body_chars for g in p0.groups), default=0), "g3_80": len(p80.groups), "edits": len(p80.edits),
            "saved": p80.chars_saved,
            "text_same": sum(g.text_same for g in p80.groups), "copies": sum(g.copies for g in p80.groups)}


def tip_handlers():
    """Every multi-line handler at the REF tip: (ident, path, line, chars)."""
    out = []
    names = git("ls-tree", "-r", "--name-only", REF).decode().splitlines()
    py = [n for n in names if n.endswith(".py")]
    sha = {}
    for ln in git("ls-tree", "-r", REF, "--", *py).decode().splitlines():
        meta, path = ln.split("\t", 1); sha[path] = meta.split()[2]
    for s, data in blobs(sorted(set(sha.values()))):
        try:
            hs = ex.find_handlers(data.decode("utf-8"))
        except Exception:
            continue
        for path, bs in sha.items():
            if bs == s:
                out += [(h.ident, path, h.line, h.body_chars) for h in hs]
    return out, len(py)


def summarize(rows):
    ok = [r for r in rows if r["parsed"]]
    withh = [r for r in ok if r["handlers"]]
    g80 = [r for r in ok if r["g3_80"]]
    saved = sum(r["saved"] for r in g80)
    chars = sum(r["chars"] for r in ok)
    return {
        "blobs": len(rows), "parsed": len(ok), "unparsed": len(rows) - len(ok),
        "min_body_chars": MINB, "largest_repeated_body_chars_in_one_blob": max((r["maxg"] for r in ok), default=0),
        "blobs_with_multiline_handler": len(withh),
        "blobs_with_3plus_identical_any_size": sum(1 for r in ok if r["g3_any"]),
        "blobs_with_3plus_identical_80plus": len(g80),
        "paths_with_3plus_identical_80plus": len({r["path"] for r in g80}),
        "chars_all_parsed": chars, "chars_saved_if_applied": saved,
        "saved_share_of_all_chars": round(saved / chars, 6) if chars else None,
        "saved_share_within_hit_blobs": round(saved / sum(r["chars"] for r in g80), 4) if g80 else None,
        "groups_text_identical_share": round(sum(r["text_same"] for r in g80) / max(1, sum(r["copies"] for r in g80)), 3),
        "hit_blob_saved_chars_p50_p95_max": [
            int(statistics.median([r["saved"] for r in g80])) if g80 else 0,
            sorted(r["saved"] for r in g80)[int(0.95 * (len(g80) - 1))] if g80 else 0,
            max((r["saved"] for r in g80), default=0)],
    }


def tip_report():
    hs, npy = tip_handlers()
    by = {}
    for ident, path, line, chars in hs:
        by.setdefault(ident, []).append((path, line, chars))
    rep = [(k, v) for k, v in by.items() if len(v) >= 3]
    rep.sort(key=lambda kv: -sum(c for _, _, c in kv[1][1:]))
    same_file = sum(1 for k, v in rep if max(sum(1 for p, _, _ in v if p == q) for q in {p for p, _, _ in v}) >= 3)
    return {"py_files_at_tip": npy, "multiline_handlers_at_tip": len(hs),
            "identities_3plus_across_repo": len(rep), "identities_3plus_in_one_file": same_file,
            "top": [{"copies": len(v), "body_chars": v[0][2], "at": [f"{p}:{l}" for p, l, _ in v[:3]]}
                    for _, v in rep[:8]]}


_EXC = re.compile(r"^(\s*)except\b(.*?):\s*(#.*)?$")


def lex_handlers(lines):
    """Handlers in post-image hunk lines, found by indentation (a hunk is not parseable Python).
    A body cut off by the hunk edge is kept as is, so two cut copies can match: noted in the doc."""
    out = []
    for i, l in enumerate(lines):
        m = _EXC.match(l)
        if not m:
            continue
        ind, j, body = len(m.group(1)), i + 1, []
        while j < len(lines) and (not lines[j].strip() or len(lines[j]) - len(lines[j].lstrip()) > ind):
            body.append(lines[j]); j += 1
        while body and not body[-1].strip():
            body.pop()
        if not body:
            continue
        hdr = m.group(2).strip()
        nm = re.search(r"\bas\s+(\w+)\s*$", hdr)
        text = "\n".join(b[ind:] for b in body)
        if nm:
            text = re.sub(r"\b%s\b" % re.escape(nm.group(1)), "_e", text)
            hdr = hdr[:nm.start()].strip()
        out.append((hdr, text))
    return out


def patch_stream():
    """Yield (commit, [hunk line lists]) from git log -p over every .py change on REF."""
    p = subprocess.Popen(["git", "-C", WT, "log", "-p", "--no-renames", "--format=C %H", REF, "--", "*.py"],
                         stdout=subprocess.PIPE, text=True, errors="replace")
    commit, hunks, cur = None, [], None
    for ln in p.stdout:
        ln = ln.rstrip("\n")
        if ln.startswith("C ") and len(ln) == 42:
            if commit:
                yield commit, hunks
            commit, hunks, cur = ln[2:], [], None
        elif ln.startswith("diff --git"):
            cur = None
        elif ln.startswith("@@"):
            cur = []; hunks.append(cur)
        elif cur is not None and ln[:1] in (" ", "+"):
            cur.append(ln[1:])
    if commit:
        yield commit, hunks
    p.wait()


def patch_report(min_chars=None):
    min_chars = MINB if min_chars is None else min_chars
    n = hit_c = hit_h = 0
    saved = patch_chars = 0
    for commit, hunks in patch_stream():
        n += 1
        patch_chars += sum(len(l) + 1 for h in hunks for l in h)
        allc, hunk_hit = {}, False
        for h in hunks:
            hc = {}
            for key in lex_handlers(h):
                if len(key[1]) >= min_chars:
                    hc[key] = hc.get(key, 0) + 1
                    allc[key] = allc.get(key, 0) + 1
            hunk_hit = hunk_hit or any(c >= 3 for c in hc.values())
        reps = [(k, c) for k, c in allc.items() if c >= 3]
        if reps:
            hit_c += 1
            saved += sum((c - 1) * len(k[1]) - c * 60 for k, c in reps if (c - 1) * len(k[1]) > c * 60)
        hit_h += hunk_hit
    return {"commits_touching_py": n, "commits_with_3plus_identical_80plus": hit_c,
            "commits_with_3plus_in_one_hunk": hit_h, "patch_chars_post_image": patch_chars,
            "est_chars_saved_if_applied": saved}


_FIX = '''
def f(a):
    try:
        a.go()
    except ValueError as e:
        log.warning("step failed: %s", e)
        metrics.bump("step_failed", reason=str(e))
        return {"ok": False, "error": str(e), "retry": True}
    try:
        a.stop()
    except ValueError as err:
        log.warning("step failed: %s", err)
        metrics.bump("step_failed", reason=str(err))
        return {"ok": False, "error": str(err), "retry": True}
    try:
        a.done()
    except ValueError as exc:
        log.warning("step failed: %s", exc)
        metrics.bump("step_failed", reason=str(exc))
        return {"ok": False, "error": str(exc), "retry": True}
'''


def selfcheck():
    """Both instruments must find the known positive, or the zero below means nothing."""
    a = ex.plan(_FIX)
    assert len(a.groups) == 1 and a.groups[0].copies == 3 and len(a.edits) == 2, a
    lx = {}
    for k in lex_handlers(_FIX.splitlines()):
        lx[k] = lx.get(k, 0) + 1
    assert sorted(lx.values()) == [3], lx
    assert not ex.plan(_FIX.replace("retry", "r", 1).replace("step_failed", "x", 1)).edits


def _measure():
    selfcheck()
    vs = versions()
    path_of = {}
    for (p, b) in vs:
        path_of.setdefault(b, p)
    rows = [analyze(path_of[s], d) for s, d in blobs(sorted(path_of))]
    res = {"ref": REF, "head": git("rev-parse", REF).decode().strip(),
           "commits_on_ref": int(git("rev-list", "--count", REF)),
           "path_blob_versions": len(vs), "unique_blobs": len(path_of),
           "files": summarize(rows), "tip": tip_report(), "patches": patch_report()}
    return res


def main(argv=None):
    global WT, REF, MINB
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--repo", default=".")
    ap.add_argument("--ref", default="HEAD")
    ap.add_argument("--min-body-chars", type=int, default=80)
    a = ap.parse_args(argv)
    WT, REF, MINB = a.repo, a.ref, a.min_body_chars
    return _measure()


if __name__ == "__main__":
    print(json.dumps(main(), indent=1))

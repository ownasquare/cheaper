# import_prune: boundary doc and measured ceiling (no code)

Written 2026-12-20 (Pacific) on `origin/dev`, after `96dd963`. Spec: `2026-12-21-import-prune-set-spec.md` section 1.
Survey: `2026-12-21-import-prune-set-survey.md` sections 1 and 4. **observed** means I read or ran it in this
session; **inferred** means I did not check it.

## Result

No `import_prune.py` is built. Section 1 of the spec is a strict duplicate of the import half of the AST set's
`dead_code`, and nothing is left over for this lane to build. The measured ceiling is also close to nothing. The
deliverable is this doc, a board row, and `LANE DONE`. Nothing is wired, no `Feature` row is added, and no PR is
opened.

## 1. Boundary (observed)

| Spec 1 item | `dead_code` (AST spec section 4, and its step zero `5acfb32`) | Verdict |
|---|---|---|
| Local analysis; unused imports stripped | 4.2: "import usage, reachability ... Unused imports ... stripped". Step zero section 2: it removes "whole unused imports" | same mechanism |
| Test: an unused import goes, a used one stays | 4.3, word for word | same test |
| Skip blocks under 100 tokens | skips under 200 tokens; step zero section 5 asks at least 800 characters | theirs is stricter |
| Skip "code marked as needing full imports" | skips "code marked as needing full fidelity"; proposes `x-cheaper-literal`, read in `dead_code` only | same marker |
| Original "remains in the local cache" | the gateway cannot serve it. Step zero section 4: the file on disk is never touched, surviving lines keep their numbers, one marker line says lines were omitted, and a second Read of the same path is never stripped | their redefinition stands |
| Log each event with tokens saved | the same `layer_events` call | same |
| "AST or regex" | stdlib `ast`, Python only | agreed; regex is not an option (below) |

Two checks that no slice is left:

- **No analyzer has landed.** `git grep` over `cli/assets/gateway` on `origin/dev` for
  `import_prune|dead_code|import ast|ast.parse` matched only `tests/test_prefetch.py` (a test that parses source). That
  match is the positive control: the pattern works, and no layer module matches. Only docs name the two layers.
- **`dead_code` is at step zero.** `git log origin/dev..HEAD --stat` in `layer-dead-code-c6128b`, read only: one commit,
  `5acfb32`, a 75-line docs file, no code. It says GO, narrow: a Python-only library whose `on` mode touches only the
  `tool_result` of the first `Read` of a whole `.py` file, shadow first. It also says "NO-GO for any `on` recommendation
  until the ceiling is measured". This doc supplies that number for the import half.

Non-Python code is the only ground the spec words could still reach ("AST or regex-based"). I am not building it. A regex
cannot tell an unused import from a used one in JS or TS (re-exports, JSX, `import "x"` for side effects, names used
only in strings), and the tree has no JS parser (relayed from the AST survey). A parser is a new dependency, which is
an owner decision, so it is not this lane's to take.

The survey (section 3) already gives `import_prune` `dead_code`'s stage slot, so there is no separate stage to add.

## 2. Ceiling (observed; method and script in the appendix)

The question is how many tokens could import pruning remove at best. The analysis is deliberately conservative: a name
counts as used if it appears as any `ast.Name`, or as a word in any string constant (annotations as strings, `getattr`),
or in `__all__`. `from __future__`, `__init__.py`, `# noqa`, `TYPE_CHECKING`, `try/except ImportError`, star imports and
`import a.b` without an alias are never counted as strippable. Tokens are `layer_kit.est_tokens` (3.5 characters per
token, "deliberately high"). A 20-token marker per touched file is `dead_code`'s own figure (step zero section 7). The
corpus is this repo's own Python from git objects, never a transcript.

| Corpus | Python size (chars; est. tokens) | Import-statement chars | Provably unused (conservative) | Net of the marker |
|---|---|---|---|---|
| 102 tracked files at `96dd963` | 1,965,548; about 561,600 | 23,259 = 1.18%, 866 statements | **129 chars = 0.007%**, 9 statements in 9 files | **0 tokens; 0 files net-positive** |
| 297 distinct `.py` blobs in all of `origin/dev` history | 10,144,884; about 2,898,500 | 105,499 = 1.04%, 3,473 statements | 311 chars = 0.003%, 20 statements in 20 files | 0 tokens; 0 files net-positive |
| added `.py` lines in `git log -p` (44,084 lines) | n/a (fragments) | 936 lines = 2.12% of lines, 1.16% of chars | not provable in a fragment | n/a |

- **Per touched file** the saving is at most 7 estimated tokens (median 3), against a 20-token marker. No file reaches
  the break-even, which is about 70 characters of unused imports in one file.
- **Where the 9 are:** 7 in `tests/` (`json`, `Path`, `pytest`, `importlib`, `os`, `blk`/`tool`), 1 in
  `scripts/learning_report.py` (`Any`), 1 in `app/delta_context.py` (`import layer_kit as lk`). I checked five by
  grep in the files: `lk`, `pytest`, `os` and `Any` appear only on their import line, and `json` in `test_auth.py` appears only as a keyword
  argument `json=` and a method call `r.json()`, neither of which uses the imported module. `Optional` in the same `typing` line is used, and the analyzer left
  it alone.
- **Ceiling by construction:** even if every import line in a file could be stripped (it cannot), the share is 1.18% of
  characters. The provable share is under one hundredth of that.
- **Controls:** a fixture with known answers ran first (unused imports found, `sys` kept, `__all__`, `TYPE_CHECKING`,
  `try/ImportError` and dotted imports left alone). Counting a name inside any string as "not a use" gives 10
  statements and 145 chars instead of 9 and 129, so the conservative rule hides almost nothing.
- **Left alone, not counted:** 1,584 characters = 0.081% of the corpus. 44 of them are
  `from __future__ import annotations` lines (35 characters each, 1,540 in all); the other 44 are one
  `import fingerprints_kimi as K  # noqa: E402` in `test_app_kimi_upstream.py`. None is a candidate, so none is in the
  0.007%.

## 3. Survey section 4 checks for `import_prune`

- **Python only, by `ast`:** 102 of 102 files, and 297 of 297 historical blobs, parsed. Anything else is a no-op.
- **Unused is not provable:** handled by the exclusions above. A fragment cannot show a name is unused "in the block";
  the whole-file case (which `dead_code` restricts itself to) is the only provable one, and it is the best case this
  measurement used.
- **Exact-match edit hazard:** nothing here rewrites a block, so nothing is at risk. `dead_code`'s design (surviving
  line numbers kept, a marker, a second Read never stripped) is theirs and I add nothing. Net of that marker, a strip
  costs more than it saves on this corpus.
- **Prefix stability:** not applicable, no block is changed. Whether a changed `tool_result` moves the cached prefix is
  `dead_code`'s to show.

## 4. Recommendation (not applied, `dead_code`'s call)

Fold into `dead_code` and close this lane. The number belongs in its go/no-go: for this repo's Python the import half
is worth at most 7 tokens a file against a 20-token marker. If the import half is kept, gate it on a minimum saving per
file (about 70 characters of unused imports), or drop it and keep only the unreachable-statement half. I changed
nothing of theirs.

## 5. Not verified

- **Other people's code.** This is one repo of tested, pytest-run Python. Unused-import rates in code the
  gateway actually sees (other languages, unlinted projects) are unmeasured. The spec's premise that "code blocks
  frequently contain unused import statements" is not shown by this repo; it is not refuted for others.
- **Live traffic.** No shadow numbers: nothing is wired, and I read no session transcript.
- **Real tokens and dollars.** Tokens are the 3.5-characters-per-token estimate. Dollars, and what a stripped token is
  worth at the cache-read rate on later turns, were not measured.
- **The 20-token marker** is `dead_code`'s estimate, not a measurement, and their branch may change.

## Appendix: the measurement script

Stdlib only. Run as `python3 -I import_ceiling.py <repo> <ref>`; it prints the three tables above. It reads git
objects only.

```python
"""Ceiling for import pruning: how many characters sit in import lines, and how many of
those are provably unused by a deliberately conservative stdlib-ast analysis.

Reads only blobs from this repo's own git history (no transcripts). Usage:
    python3 -I import_ceiling.py <repo> <ref>
"""
import ast
import re
import subprocess
import sys
from collections import Counter

REPO, REF = sys.argv[1], sys.argv[2]
EST = 3.5          # chars per token, layer_kit.est_tokens (deliberately high)
MARKER_TOK = 20    # dead_code step zero: ~20-token "lines omitted" marker per stripped file
MIN_TOK = 100      # spec 1.3: skip blocks under 100 tokens


def git(*a, raw=False):
    r = subprocess.run(["git", "-C", REPO, *a], capture_output=True, check=True)
    return r.stdout if raw else r.stdout.decode("utf-8", "replace")


def analyse(src: str, path: str):
    """-> dict or None when the file does not parse."""
    try:
        tree = ast.parse(src)
    except (SyntaxError, ValueError, RecursionError):
        return None
    lines = src.splitlines(keepends=True)
    # every Name id, every Attribute base is a Name already; string constants are searched
    # for words so annotations-as-strings and getattr(mod, "x") count as a use.
    used = set()
    words = set()
    all_names = set()
    for n in ast.walk(tree):
        if isinstance(n, ast.Name):
            used.add(n.id)
        elif isinstance(n, ast.Constant) and isinstance(n.value, str):
            words.update(re.findall(r"[A-Za-z_][A-Za-z0-9_]*", n.value))
    for n in tree.body:
        if isinstance(n, (ast.Assign, ast.AnnAssign)):
            tg = n.targets if isinstance(n, ast.Assign) else [n.target]
            if any(isinstance(t, ast.Name) and t.id == "__all__" for t in tg) and n.value is not None:
                for e in ast.walk(n.value):
                    if isinstance(e, ast.Constant) and isinstance(e.value, str):
                        all_names.add(e.value)
    # imports that must never be called unused
    guarded = set()  # id() of nodes under TYPE_CHECKING or try/except ImportError
    for n in ast.walk(tree):
        if isinstance(n, ast.If) and "TYPE_CHECKING" in ast.dump(n.test):
            for c in ast.walk(n):
                guarded.add(id(c))
        if isinstance(n, ast.Try):
            for h in n.handlers:
                t = ast.dump(h.type) if h.type is not None else "bare"
                if h.type is None or "ImportError" in t or "ModuleNotFoundError" in t or "Exception" in t:
                    for c in ast.walk(n):
                        guarded.add(id(c))
    is_init = path.endswith("__init__.py")
    imp_chars = 0
    strip_chars = 0
    risky_chars = 0
    n_imports = n_strip = n_risky = 0
    seen_lines = set()
    for n in ast.walk(tree):
        if not isinstance(n, (ast.Import, ast.ImportFrom)):
            continue
        span = range(n.lineno, n.end_lineno + 1)
        stmt_chars = sum(len(lines[i - 1]) for i in span if i not in seen_lines)
        for i in span:
            seen_lines.add(i)
        imp_chars += stmt_chars
        n_imports += 1
        noqa = any("noqa" in lines[i - 1] for i in span)
        unused_alias = []
        risky_alias = []
        for a in n.names:
            if isinstance(n, ast.ImportFrom) and a.name == "*":
                risky_alias.append(a)
                continue
            bound = a.asname or a.name.split(".")[0]
            dotted_plain = isinstance(n, ast.Import) and "." in a.name and not a.asname
            is_unused = bound not in used and bound not in words and bound not in all_names
            if not is_unused:
                continue
            if (isinstance(n, ast.ImportFrom) and n.module == "__future__") or is_init or noqa \
                    or id(n) in guarded or dotted_plain:
                risky_alias.append(a)
            else:
                unused_alias.append(a)
        if unused_alias:
            n_strip += 1
            if len(unused_alias) == len(n.names):
                strip_chars += stmt_chars
            else:
                strip_chars += sum(len(a.name) + (len(a.asname) + 4 if a.asname else 0) + 2 for a in unused_alias)
        if risky_alias:
            n_risky += 1
            risky_chars += stmt_chars if len(risky_alias) == len(n.names) else sum(len(a.name) + 2 for a in risky_alias)
    return dict(chars=len(src), imp=imp_chars, strip=strip_chars, risky=risky_chars,
                n_imports=n_imports, n_strip=n_strip, n_risky=n_risky)


def summarise(label, rows):
    ok = [r for r in rows if r]
    tot = sum(r["chars"] for r in ok)
    imp = sum(r["imp"] for r in ok)
    strip = sum(r["strip"] for r in ok)
    risky = sum(r["risky"] for r in ok)
    elig = [r for r in ok if r["chars"] / EST >= MIN_TOK]
    net = sum(max(0.0, r["strip"] / EST - MARKER_TOK) for r in elig if r["strip"])
    gross_elig = sum(r["strip"] / EST for r in elig)
    files_hit = [r for r in elig if r["strip"] > 0]
    net_files = [r for r in elig if r["strip"] / EST > MARKER_TOK]
    print(f"== {label}")
    print(f"files parsed {len(ok)} of {len(rows)} ({len(rows) - len(ok)} failed to parse); "
          f"eligible (>= {MIN_TOK} est. tokens) {len(elig)}")
    print(f"total chars {tot}  (~{tot / EST:.0f} est. tokens)")
    print(f"import-statement chars {imp}  = {100 * imp / tot:.2f}% of all chars; "
          f"{sum(r['n_imports'] for r in ok)} import statements")
    print(f"conservatively-unused import chars {strip} = {100 * strip / tot:.3f}% of all chars "
          f"({sum(r['n_strip'] for r in ok)} statements, {len(files_hit)} files, "
          f"{100 * len(files_hit) / max(1, len(elig)):.1f}% of eligible files)")
    print(f"unused-but-risky (left alone: __future__, __init__, noqa, TYPE_CHECKING, try/ImportError, "
          f"star, bare dotted) chars {risky} = {100 * risky / tot:.3f}%")
    print(f"gross tokens in strippable imports, eligible files: {gross_elig:.0f} "
          f"= {100 * gross_elig / (tot / EST):.3f}% of the corpus")
    print(f"net after a {MARKER_TOK}-token marker per touched file: {net:.0f} tokens "
          f"= {100 * net / (tot / EST):.3f}%  ({len(net_files)} files are net-positive)")
    per = sorted((r["strip"] / EST for r in elig if r["strip"]), reverse=True)
    if per:
        print(f"per touched file, est. tokens: max {per[0]:.0f}, median {per[len(per) // 2]:.0f}, min {per[-1]:.0f}")


# --- positive and negative controls: the analyser must call a fixture right -------------------
FIX = '''
import os
import sys
import json as j
from typing import TYPE_CHECKING, List
from a import b, c
import x.y
if TYPE_CHECKING:
    from q import Q
try:
    import orjson
except ImportError:
    orjson = None
__all__ = ["c"]
print(sys.argv)
'''
fx = analyse(FIX, "m.py")
# os (unused), j (unused), b (unused), List (unused) are strippable; sys used; c in __all__;
# x.y plain dotted, Q TYPE_CHECKING, orjson guarded -> risky, never stripped.
assert fx and fx["n_strip"] >= 3 and fx["n_risky"] >= 2, fx
chk = analyse("import os\nimport sys\nprint(os.name)\n", "m.py")
assert chk and chk["strip"] > 0, chk  # sys unused -> found
neg = analyse("import os\nprint(os.name)\n", "m.py")
assert neg and neg["strip"] == 0, neg  # used import is not stripped
print("controls ok: fixture strippable statements =", fx["n_strip"], "risky =", fx["n_risky"])

# --- corpus 1: tracked .py at REF ---------------------------------------------------------
paths = [p for p in git("ls-tree", "-r", "--name-only", REF).splitlines() if p.endswith(".py")]
head_rows = []
for p in paths:
    src = git("show", f"{REF}:{p}", raw=True).decode("utf-8", "replace")
    head_rows.append(analyse(src, p))
summarise(f"{REF}: {len(paths)} tracked .py files", head_rows)
by_dir = Counter()
for p, r in zip(paths, head_rows):
    if r:
        by_dir[p.split("/")[2] if p.startswith("cli/assets/gateway/") else p.split("/")[0]] += r["strip"]
print("strippable chars by area:", dict(by_dir))

# --- corpus 2: every distinct .py blob ever on REF (realistic before/after versions) -----------
objs = git("rev-list", "--objects", REF).splitlines()
blobs = {}
for line in objs:
    parts = line.split(" ", 1)
    if len(parts) == 2 and parts[1].endswith(".py"):
        blobs[parts[0]] = parts[1]
rows = []
for sha, p in blobs.items():
    src = git("cat-file", "blob", sha, raw=True).decode("utf-8", "replace")
    rows.append(analyse(src, p))
summarise(f"{REF}: {len(blobs)} distinct .py blobs in history", rows)

# --- corpus 3: added lines in `git log -p` (a diff block is a fragment: unused is unprovable) ----
log = git("log", "-p", "--format=", REF, "--", "*.py")
added = [l[1:] for l in log.splitlines() if l.startswith("+") and not l.startswith("+++")]
imp_added = [l for l in added if re.match(r"\s*(import\s+\w|from\s+[\w.]+\s+import\s)", l)]
print("== git log -p added .py lines")
print(f"added lines {len(added)}; import lines {len(imp_added)} = {100 * len(imp_added) / max(1, len(added)):.2f}% of lines, "
      f"{100 * sum(len(l) + 1 for l in imp_added) / max(1, sum(len(l) + 1 for l in added)):.2f}% of chars")
```

# Layer `type_cache` (list-expand set, spec section 2): boundary doc and measured ceiling, no code

Written 2026-12-21 (board time) in worktree `layer-type-cache-450d51`, cut from `origin/dev`. The numbers were run at
`origin/dev` `5b0abb6`; the sibling states in section 4 were read at `f23a659`. Spec:
`2026-12-21-list-expand-set-spec.md` section 2. Survey: `2026-12-21-list-expand-set-survey.md` (sections 2 to 6 and 8).
**observed** = I ran or read it in this session, source named. **relayed** = a sibling doc, a PR body or the board says
it and I did not re-check it. **inferred** = reasoned, not checked. A grep that matched nothing is written "my grep did
not match". No session transcript and no harness history was read: every number is a ceiling on this repository's own
Python, never a measurement of traffic.

## 1. Result

**No layer code.** This is a boundary doc with its measuring script as the appendix. `type_cache.py`,
`test_type_cache.py`, a `Feature` row and a `LAYERS` name are not built.

Annotations are 0.81% of this repo's Python characters: 3,815 spans, 24,502 of 3,042,523 characters in 185 tracked
files at the tip (about 7,001 of 869,292 estimated tokens, `layer_kit.est_tokens`, 3.5 characters per token). What a
label could save, counted three ways, best case, each file read once as one block (observed, by the appendix script):

| Accounting | Per file (one Read) | Per directory as one request | Whole repo as ONE request |
|---|---|---|---|
| generous: label 3 chars, legend 12 tokens, no cost per label | 1,257 tok = 0.145%; 44 of 185 files net-positive | 2,623 = 0.302% | 2,697 = 0.310% |
| survey: label 4 chars, legend 20 tokens | 648 = 0.075%; 27 files | 2,045 = 0.235% | 2,126 = 0.245% |
| `substring_hoist`'s constants: pointer 4, definition 5, legend 60 tokens, 4.5 chars/token, at least 32 chars | **0**; no file promotes anything | **0** | **0** |

Percentages are of the corpus's estimated tokens. The same script over all 442 distinct `.py` blobs in history gives
0.171% and 0.094% per file for the first two rows (every stored version of a file counts, so that overstates), and for
the third row 0 per file and 299 tokens = 0.0087% per directory.

**Read the first two rows as upper bounds, not forecasts.**

* They charge one legend per block and nothing per distinct label, yet each label needs its own binding on the wire.
* They count characters, and the saving sits in short annotations. The largest single contributor is `Optional[str]`
  (13 characters, 29 uses in `router.py`, confirmed by a direct `grep -o -F | wc -l`), about 3 to 4 tokens, which a
  label of 3 to 4 tokens does not shorten (inferred: no tokenizer is in the tree).
* Only the third row uses costs that a sibling actually built, and that sibling (PR #54) is unmerged, so they may move.

**Long repeats barely exist.** Annotations of 32 characters or more are 19 spans (0.022% of characters) and 3 of them
repeat inside their file, each twice (`except_extract.py`, `prefetch.py`, `scripts/sig_cache_ceiling.py`). Under
`substring_hoist`'s constants a second use of a 36-character annotation gains 36 / 4.5 - 4 = 4 tokens and its definition
costs 5, so it nets -1; one such annotation would need 18 uses in one request before the 60-token legend pays on its
own (arithmetic from the constants, not a measurement). The commonest repeat in the repo is 29 uses of a 13-character
text.

## 2. Why this stops at a doc, in order

1. **Where the repeats sit.** 21,455 of the 24,502 annotation characters (87.6%) are in the 47 files of
   `cli/assets/gateway/app`; the 103 test files hold 603 (observed, the script's by-area line). A source file is what a
   model reads in order to edit it (inferred).
2. **The exact-match edit hazard.** A harness edits by exact string match on text the model copied from a result, and
   the gateway runs no tool loop, so "the full annotation remains in the local cache" (spec 2.2) gives the model nothing:
   it cannot ask for it. A label the model copies into an `old_string` no longer matches the file. A label it copies
   into new code is a name nothing defines: observed on Python 3.11, `def f(a: T1): pass` raises
   `NameError: name 'T1' is not defined` when the def runs; with `from __future__ import annotations` it does not raise,
   and the name is still undefined to any checker and any reader. Which tool results can be an edit basis is the
   `sig_cache` doc's section 5 table (Read, Grep, Bash, Edit and Write all deny); this layer inherits it and I did not
   re-derive it. The survey's default scope, user `text` and `system`, is the one zone left, and its Python share is
   unmeasured (section 8).
3. **"Session-level" cannot be built; only a rewrite inside one request can** (relayed, `sig_cache` doc 2.1 and 2.2). The
   harness resends the whole transcript with the original bytes, so a gateway-side "already sent" flag would shorten the
   first occurrence on the very next call, move the cached prefix and leave a pointer to text the model no longer holds.
   Rewriting history that was already sent also fails the provider's prefix check on thinking blocks, so flipping the
   mode, sending `x-cheaper-layers-off` on one request, changing the label text in a release, or a restart that loses
   memo state would each change bytes the provider saw before a thinking block. That doc read the provider pages; I did
   not re-read them.
4. **The wire form costs tokens.** Every label needs a definition in the same request, the legend's tokens count against
   the saving, a label must be a pure function of its block (memoize by hash) or the cached prefix moves, and a label
   defined inline means the first copy is rewritten too.
5. **The one slice the spec leaves this layer, annotation-aware keying, adds 0.** Keying by `ast.dump` instead of exact
   text merges 0 spellings that differ only in layout, inside one file, at the tip and across history (observed).

**Re-reads cap by construction.** A real request shows the same file several times (Read, then Grep, then a diff), and
then every annotation repeats. I built no fixture for it: whole-file re-reads are `ast_diff`'s (PR #44, relayed from the
`sig_cache` doc), and even if every annotation cost nothing the saving would be bounded by 0.81% of Python characters,
and by 0.139% for the annotations of 20 characters or more (143 + 19 spans, 4,228 characters).

## 3. Survey section 4 checks for `type_cache`

| Check | Result |
|---|---|
| Measure the token share in annotations and how often one repeats inside one request | Done, section 1, on this repo's sources and its history; fixtures for re-reads not built (section 2) |
| The sound form is inside one request, never across requests | Agreed; section 2 item 3 |
| A definition on the wire, its tokens counted | Counted in all three rows of section 1; the third row uses `substring_hoist`'s 5 per definition and 60 per request |
| The model copies the label into code it writes or edits | What Python does with a label left in code is observed (`NameError`, section 2 item 2); that a model copies one, and that an edit then fails, is argued from the exact-match contract and not tested |
| Python only, `ast` for node positions, exact-span replacement, never `ast.unparse` | The script reads node text with `ast.get_source_segment`; no rewrite exists to apply the rule to |
| Anthropic family only | Relayed (survey section 1: `apply_more` acts for `family == "anthropic"`); nothing here reaches the OpenAI-compatible route |
| A ceiling near zero is a result | It is; section 1 |

## 4. Boundary with the siblings (observed at `origin/dev` `f23a659`)

| Sibling | State | What it owns | My boundary |
|---|---|---|---|
| `type_strip` (code-and-text set, PR #67, head `e5e635e`) | open, unmerged; a shadow library, not wired | removes `: T` from `name: T = <literal>` when the literal implies it; its strict rule finds 0 sites in this repo's Python (relayed from its doc, read through the PR ref) | Annotations as text are theirs. A layer here would keep every annotation and shorten repeats, and run after theirs. Nothing built |
| `substring_hoist` (PR #54, head `2a6bfcf`) | open, unmerged; a library | the one reference-table mechanism: an inline online dictionary, pointer 4, definition 5, legend 60, at least 32 characters, default zone `text` | The table is theirs. An annotation is one more text unit for it; the third row of section 1 is its accounting applied to annotations, and nothing qualifies |
| `sig_cache` (array-truncation set, PR #62) | merged: boundary doc and ceiling script, no layer code | function heads repeated inside one request | Same verdict on a neighbour: at most 0.94% of a request on its friendliest fixture, 0 after the edit hazard (relayed). A head contains its annotations, so my slice lies inside its |
| `string_intern` (intern set, PR #31) | merged: boundary doc and ceiling script, no layer code (relayed, board row) | identical string literals in one block | Same family, no table of its own |
| `ast_diff` (PR #44, head `f20bca2`) | open, unmerged | whole-file re-reads | Not mine |

The states come from `gh pr view`. On `origin/dev` my `grep -F` over the listing of `cli/assets/gateway/app` did not
match `type_cache`, `type_strip`, `substring_hoist`, `sig_cache` or `ast_diff` (control: `hoist.py` matched once), and
the listing of `docs/infra-savings` holds no doc named `type-cache`. Nothing that tracks repeated text has landed as
code, so there is no tracker to import.

## 5. Decision

1. **No `type_cache` layer.** The library, its test file, the `Feature` row, the `LAYERS` name, the relaxed pins, the
   `apply_more` stage and the kill-switch tests do not exist, so the survey's collision rules (its section 3) never come
   into play.
2. **The mechanism is `substring_hoist`'s.** If the owner picks one repeated-text mechanism, an annotation is one more
   unit it may key on; nothing in this lane has to ship for that.
3. **What would reopen it:** a shadow count (counts and sizes only, never text) from `substring_hoist`, or a counter of
   about 20 lines in a shadow stage, that splits repeated annotation text in Python by zone and tool and shows it in an
   allowlisted zone at 1% of input tokens or more over at least 1,000 requests. The 1% is the `sig_cache` doc's proposal,
   not a rule; the owner may move it. The work is then small: `annotations` and `key_of` in the appendix are tested.
4. **Survey section 6 against this outcome.** Step-zero doc: yes. Tests that fail without the change: not applicable to
   a layer nobody built; the instrument has inline controls (section 7). Mutation check: of the instrument, section 7.
   Kill switches (env, header), p95 under `layer_kit.timed`, the prefix-stability byte test: not applicable, because
   no code rewrites a request. No `x-cheaper-literal` is proposed here.

## 6. Delivered, and what this touches

This doc, with the measuring script as its appendix: stdlib only, it reads git objects and writes nothing. No file
under `cli/assets/gateway/` or `scripts/` is added or edited, so no `app/` module, `layer_kit.LAYERS`, `features.py`,
pinned test, `apply_more`, `app.py`, `router.py`, `fingerprints_*`, `metrics.py`, tagline or dashboard file changes. To
reproduce section 1, save the appendix as `<PATH-TO-SCRIPT>`, run it once with `--controls-only`, then run it with the
repository path and `5b0abb6d96dc031c000bbc9270c6f3964309dfa6`; later commits move the file-based numbers.

## 7. Control and mutation record of the instrument

The script runs its controls first, with answers counted by hand: 12 uses of a 42-character annotation (a gain of
11 x 38 / 3.5 tokens, and 53.67 tokens under `substring_hoist`'s costs, which is under its 60-token legend, so 0), 120
uses of 3 to 4 character annotations (never pays), 40 uses of the long one (a net of 39 x (42 / 4.5 - 4) - 5 - 60),
a 31-character text that is never promoted, an unparsable file that gives `None`, every kind of annotation site once
(variable, positional-only, positional, `*args`, keyword-only, `**kwargs`, return, in an `async def`), and two layout
spellings that must share a key while two different annotations must not.

Then 16 single-line mutants of the script, each run against those controls (observed; inline asserts, **not pytest**,
and no test file exists). Unmutated: green. Every mutant: the control run went red (an `AssertionError`, or the
`SyntaxError` a mutant lets escape). Restored: green.

| Mutants (each a one-line edit) | Result |
|---|---|
| M1 to M3 `simple_net`: drop the `(n - 1)` factor, allow a negative net, a gate no annotation passes | red |
| M4 to M7 `hoist_net`: wrong chars per token, no 32-character gate, legend never charged, definition never charged | red |
| M8 to M13 `annotations`: drop returns, variable annotations, keyword-only, `*args` and `**kwargs`, positional-only, or async functions | red |
| M14 `annotations`: a parse error escapes | red |
| M15, M16 `key_of`: key by text instead of by tree, a parse error escapes | red |

**Not covered by any mutant:** `report()`, `area()`, the percentage arithmetic, the by-directory grouping and the corpus
loaders. Hand checks (observed): `Optional[str]` in `router.py` is 29 by `ast` and 29 by `grep -o -F | wc -l` (occurrences
at `5b0abb6`); `tuple[Any, Optional[PrefetchCtx]]` in `prefetch.py` is 2 by `ast` and 2 by `grep -c -F` (that counts
lines, which here equal occurrences). An earlier draft of the script ran on an older tip with different accounting; its
numbers are dropped and none appear here.

## 8. Not verified

* **Other code.** One repository of annotated, tested Python, 87.6% of whose annotation characters sit in the gateway
  app. Annotation habits elsewhere, and any language other than Python (no TypeScript parser is in the tree), are
  unmeasured.
* **Live traffic.** No transcript was read and no shadow counts exist: whether pasted Python in user `text` is common, and
  the Python share of `tool_result` tokens, are unknown.
* **Real tokens and dollars.** Every token figure is the 3.5 (or 4.5) characters-per-token estimate; `Optional[str]` as 3
  to 4 tokens is inferred. A removed token that would have been a cache read is worth far less than a full-price one
  (relayed: cache reads are 98.2% of input tokens and 76.3% of input spend); I applied no such discount, which
  overstates a saving.
* **Whether a model resolves a label correctly.** No model was run. Neither the `NameError` case nor an edit that fails
  because a label was copied was exercised against a real harness.
* **The provider's prefix check.** Relayed from the `sig_cache` doc; the pages were not re-read here.
* **The siblings' final form.** `substring_hoist`'s costs were read from PR #54's source and `type_strip`'s result from
  PR #67's doc; both are unmerged and may change, and so would my third row.
* **Re-read fixtures** (section 2) were not built.

## Appendix: the measuring script

Run `python3 -I <PATH-TO-SCRIPT> --controls-only` first; it prints `controls ok`. The script follows verbatim.

```python
"""type_cache step zero (list-expand set, layer 2): how many tokens sit in Python type annotations, and how
often one identical long annotation repeats inside ONE block (a file read) or ONE request (a directory).
Reads this repository's git objects only (no transcripts). Stdlib only.

    python3 -I type_cache_ceiling.py <repo> <ref>      # the tables in the doc
    python3 -I type_cache_ceiling.py --controls-only   # known-answer controls, no git
"""
import ast
import subprocess
import sys
from collections import Counter, defaultdict

ARGS = [a for a in sys.argv[1:] if not a.startswith("--")]
CONTROLS_ONLY = "--controls-only" in sys.argv
EST = 3.5  # layer_kit.est_tokens: chars per token, deliberately high
# Two round-number scenarios of mine (label chars, legend tokens) and substring_hoist's own constants (PR #54):
# a pointer costs 4 tokens, a definition 5, the legend 60 once per request, savings credited at 4.5 chars/token,
# and a text under 32 chars is never promoted.
SIMPLE = {"generous (label 3 chars, legend 12 tok)": (3, 12), "survey (label 4 chars, legend 20 tok)": (4, 20)}
PTR, DEF, LEGEND, CPT, MIN_LEN = 4, 5, 60, 4.5, 32


def annotations(src):
    """Source text of every parameter, return and variable annotation, or None if the file does not parse."""
    try:
        tree = ast.parse(src)
    except (SyntaxError, ValueError, RecursionError):
        return None
    out = []

    def add(node):
        if node is not None:
            seg = ast.get_source_segment(src, node)
            if seg:
                out.append(seg)

    for n in ast.walk(tree):
        if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)):
            a = n.args
            for arg in [*a.posonlyargs, *a.args, *a.kwonlyargs, a.vararg, a.kwarg]:
                if arg is not None:
                    add(arg.annotation)
            add(n.returns)
        elif isinstance(n, ast.AnnAssign):
            add(n.annotation)
    return out


def simple_net(texts, r_chars, k_tok):
    """First occurrence stays; each later identical one becomes a label of r_chars; one legend of k_tok tokens.
    -> (gross, net), tokens estimated at EST chars each."""
    gross = sum((n - 1) * (len(t) - r_chars) / EST for t, n in Counter(texts).items() if n > 1 and len(t) > r_chars)
    return gross, (gross - k_tok if gross > k_tok else 0.0)


def hoist_net(texts):
    """substring_hoist's accounting: a text of at least MIN_LEN chars seen n >= 2 times is written once with a
    definition (DEF) and pointed to afterwards (PTR each); the legend is paid once per request if anything was
    promoted. -> (gross, net, promoted)"""
    gross, promoted = 0.0, 0
    for t, n in Counter(texts).items():
        if n > 1 and len(t) >= MIN_LEN:
            g = (n - 1) * (len(t) / CPT - PTR) - DEF
            if g > 0:
                gross += g
                promoted += 1
    return gross, (gross - LEGEND if gross > LEGEND else 0.0), promoted


def key_of(text):
    """Layout-insensitive key of one annotation: the dump of its expression tree, or None if it will not parse."""
    try:
        return ast.dump(ast.parse("(" + text + ")", mode="eval").body)
    except (SyntaxError, ValueError, RecursionError):
        return None


# ---- controls: known answers counted by hand, positive and negative --------------------------------------
LONG = "Dict[str, List[Tuple[int, Optional[str]]]]"
tp = annotations("".join(f"def f{i}(a: {LONG}) -> {LONG}: ...\n" for i in range(6)))
tn = annotations("".join(f"def f{i}(a: int, b: str) -> bool: ...\n" for i in range(40)))
assert len(LONG) == 42 and tp.count(LONG) == 12
assert tn.count("int") == 40 and tn.count("str") == 40 and tn.count("bool") == 40
assert abs(simple_net(tp, 4, 20)[0] - 11 * 38 / 3.5) < 1e-9
assert abs(simple_net(tp, 4, 20)[1] - (11 * 38 / 3.5 - 20)) < 1e-9
assert simple_net(tn, 4, 20)[1] == 0  # 3 and 4 char annotations never pay
h = hoist_net(tp)  # 11 * (42 / 4.5 - 4) - 5 = 53.67 tokens, under the 60 token legend
assert abs(h[0] - (11 * (42 / 4.5 - 4) - 5)) < 1e-9 and h[1] == 0 and h[2] == 1
big = annotations("".join(f"def f{i}(a: {LONG}) -> {LONG}: ...\n" for i in range(20)))  # 40 uses
assert abs(hoist_net(big)[1] - (39 * (42 / 4.5 - 4) - 5 - 60)) < 1e-9
assert hoist_net(["x" * 31] * 50)[2] == 0  # under MIN_LEN: never promoted
assert annotations("def f(:\n") is None
every = annotations("x: List[int] = []\nasync def f(p: P, /, *a: Foo, k: Bar, **kw: Baz) -> R: ...\n")
assert sorted(every) == sorted(["List[int]", "P", "Foo", "Bar", "Baz", "R"]), every  # every kind of site, once
assert key_of("Optional[ str ]") == key_of("Optional[str]") != key_of("Optional[int]")  # layout, not meaning
assert key_of("Dict[str,\n  int]") == key_of("Dict[str, int]") and key_of("List[") is None
print("controls ok")
if CONTROLS_ONLY:
    sys.exit(0)

REPO, REF = ARGS[0], ARGS[1]


def git(*a, raw=False):
    r = subprocess.run(["git", "-C", REPO, *a], capture_output=True, check=True)
    return r.stdout if raw else r.stdout.decode("utf-8", "replace")


def area(p):
    if p.startswith("cli/assets/gateway/tests/"):
        return "gateway tests"
    if p.startswith("cli/assets/gateway/app/"):
        return "gateway app"
    if p.startswith(("scripts/", "cli/scripts/")):
        return "scripts"
    return "other"


paths = [p for p in git("ls-tree", "-r", "--name-only", REF).splitlines() if p.endswith(".py")]
blobs = {}
for line in git("rev-list", "--objects", REF).splitlines():
    parts = line.split(" ", 1)
    if len(parts) == 2 and parts[1].endswith(".py"):
        blobs[parts[0]] = parts[1]


def pct(x, tot):
    return f"{100 * x / (tot / EST):.4f}%"


def report(label, rows):
    parsed, failed = [], 0
    for p, src in rows:
        a = annotations(src)
        if a is None:
            failed += 1
        else:
            parsed.append((p, src, a))
    tot = sum(len(s) for _, s, _ in parsed)
    spans = [t for _, _, a in parsed for t in a]
    ac = sum(map(len, spans))
    print(f"\n== {label}: {len(rows)} blocks, {failed} unparsable")
    print(f"corpus {tot} chars (~{tot / EST:.0f} est. tok); annotation spans {len(spans)}, {ac} chars "
          f"= {100 * ac / tot:.2f}% of chars (~{ac / EST:.0f} tok)")
    for lo, hi in [(0, 10), (10, 20), (20, MIN_LEN), (MIN_LEN, 10 ** 6)]:
        cs = [len(t) for t in spans if lo <= len(t) < hi]
        print(f"  {lo}-{hi - 1 if hi < 10 ** 6 else 'inf'} chars: {len(cs)} spans, {sum(cs)} chars = {100 * sum(cs) / tot:.3f}%")
    pairs = [(t, n) for _, _, a in parsed for t, n in Counter(a).items() if len(t) >= MIN_LEN]
    print(f"annotations >= {MIN_LEN} chars: {sum(1 for t in spans if len(t) >= MIN_LEN)} spans; "
          f"{sum(1 for _, n in pairs if n > 1)} (file, text) pairs repeat inside their file")
    for p, _, a in parsed:
        for t, n in Counter(a).items():
            if len(t) >= MIN_LEN and n > 1:
                print(f"   repeat >= {MIN_LEN} chars: {n}x, {len(t)} chars, in {p}: {t[:60]!r}")
    rep = sum(any(len(t) >= 20 and n > 1 for t, n in Counter(a).items()) for _, _, a in parsed)
    print(f"blocks with a >=20-char annotation repeated inside the block: {rep} of {len(parsed)}")
    bydir = defaultdict(list)
    for p, _, a in parsed:
        bydir[p.rsplit("/", 1)[0] if "/" in p else "."].extend(a)
    for sc, (r, k) in SIMPLE.items():
        nets = sorted((simple_net(a, r, k)[1] for _, _, a in parsed), reverse=True)
        pos = [x for x in nets if x > 0]
        dn, wn = sum(simple_net(a, r, k)[1] for a in bydir.values()), simple_net(spans, r, k)[1]
        print(f"-- {sc}\n   per file: net {sum(nets):.0f} tok = {pct(sum(nets), tot)}; {len(pos)} files net-positive; "
              f"max {nets[0]:.0f}, median(positive) {pos[len(pos) // 2] if pos else 0:.0f}\n"
              f"   per directory as one request: net {dn:.0f} = {pct(dn, tot)}; whole corpus as ONE request "
              f"(unattainable): net {wn:.0f} = {pct(wn, tot)}")
    hn = [hoist_net(a) for _, _, a in parsed]
    hd, hw = sum(hoist_net(a)[1] for a in bydir.values()), hoist_net(spans)[1]
    print(f"-- substring_hoist constants (PTR {PTR}, DEF {DEF}, LEGEND {LEGEND}, {CPT} chars/tok, MIN_LEN {MIN_LEN})\n"
          f"   per file: net {sum(x[1] for x in hn):.0f} tok = {pct(sum(x[1] for x in hn), tot)}; "
          f"{sum(1 for x in hn if x[1] > 0)} files net-positive; {sum(1 for x in hn if x[2])} files promote anything\n"
          f"   per directory as one request: net {hd:.0f} = {pct(hd, tot)}; whole corpus as ONE request: "
          f"net {hw:.0f} = {pct(hw, tot)}")
    merged = sum(len(set(a)) - len({key_of(t) or t for t in a}) for _, _, a in parsed)
    print(f"AST keying merges {merged} annotation spellings that differ only in layout, inside one file "
          f"(extra repeats over exact text: {merged})")
    by = defaultdict(lambda: [0, 0, 0])
    for p, _, a in parsed:
        v = by[area(p)]
        v[0] += 1
        v[1] += sum(map(len, a))
        v[2] += simple_net(a, 3, 12)[1] > 0
    print("by area (files, annotation chars, files net-positive under 'generous'):", {k: tuple(v) for k, v in sorted(by.items())})
    ranked = sorted(((simple_net(a, 3, 12)[1], p, src, a) for p, src, a in parsed), reverse=True)[:3]
    print("top files under 'generous'; the annotation that contributes most, counted by ast and by a direct str.count:")
    for net, p, src, a in ranked:
        t, n = max(Counter(a).items(), key=lambda kv: (kv[1] - 1) * max(len(kv[0]) - 3, 0))
        print(f"   {net:6.0f} tok  {p}  {n}x, {len(t)} chars, {t[:50]!r}  (src.count={src.count(t)})")


report(f"{REF}: {len(paths)} tracked .py at the tip",
       [(p, git("show", f"{REF}:{p}", raw=True).decode("utf-8", "replace")) for p in paths])
report(f"{REF}: {len(blobs)} distinct .py blobs in history",
       [(p, git("cat-file", "blob", s, raw=True).decode("utf-8", "replace")) for s, p in blobs.items()])
```

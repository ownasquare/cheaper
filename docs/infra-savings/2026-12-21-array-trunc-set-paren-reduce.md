# paren_reduce: boundary doc and measured ceiling (no code)

Written 2026-12-21 on `origin/dev` `cb16da4`. Spec: `2026-12-21-array-trunc-set-spec.md` section 6. Survey:
`2026-12-21-array-trunc-set-survey.md` sections 1, 4 and 6. **observed** means I read or ran it in this session;
**relayed** means a sibling doc says it and I did not re-read it; **inferred** means not checked.

## 0. Result

No `paren_reduce.py` is built. The measured ceiling is close to nothing, and the only sound way to apply the edit
is the case the survey already marks as hazardous. The deliverable is this doc, a board row and `LANE DONE`. Nothing
is wired, no `Feature` row or `LAYERS` name is added, and no PR is opened.

- **Ceiling (observed).** Parenthesis pairs that can be removed with the AST unchanged are 0.039% of the characters
  of this repo's own Python (whole files), 0.039% of a stdlib sample and 0.018% of a site-packages sample. The pairs
  the spec describes ("do not change the evaluation order under standard operator precedence", section 6.2) are the
  grouping pairs, with no top-level comma: 0.014%, 0.020% and 0.009%. At most 25 such pairs in any one file.
- **Reach (observed).** Only 22.8% of 60-line windows of this repo's Python parse as they stand (23.5% after
  dedent). All 285 windows together hold 8 grouping pairs, 0.002% of their characters. Whole files parse 100% of the time, and a
  whole file is the block a harness copies an edit from.
- **One mistake costs more than the whole gain (inferred arithmetic).** The largest saving in any repo file is 16
  grouping pairs, at most 32 tokens. The average repo file is 19,270 characters, about 5,500 estimated tokens. One
  failed exact-match edit that makes the harness re-read a file costs about 170 times that best saving.

## 1. Boundary against the siblings (observed unless marked)

Commands: `git fetch`; `ls` of `cli/assets/gateway/app/` on `origin/dev` at `c3cf03a` (positive control: `layer_kit.py`
and `more_layers.py` are listed); `git grep -l -E 'import ast|import tokenize'` over that directory on `origin/dev`
at `b180b97` printed nothing; `git grep -i parenthes` over `docs/` on `cb16da4`. Sibling worktrees were not opened.

| Sibling | State | Parse-based edit | Result for me |
|---|---|---|---|
| `partial_eval` (layers-c) | unmerged, `wt/layer-partial-eval` `49cd6f1`, 611 lines (relayed by the `bool_simplify` doc) | integer literals; span edits plus an `ast.dump` equality gate | the analyzer to extend if paren removal is ever wanted; I do not copy from an unmerged branch |
| `const_fold`, `fmt_simplify`, `tool_compress`, `ternary_flat`, `bool_simplify` | boundary or step-zero docs on `origin/dev` (file names seen; I read only the head of `bool_simplify`, which lists `paren_reduce` as "specs only") | constant and boolean folding, format strings | `git grep -i parenthes` matches `ternary_flat` (a hazard note) and `bool_simplify`, not `const_fold`, `fmt_simplify` or `tool_compress`; I read no further |
| `regex_simplify` (dict-norm) | the dict-norm survey, line 49, names `paren_reduce` as one of the "shorter equivalent expression" family | none yet | same family, no module |
| any `import ast` module | none on `origin/dev` | none | I am not importing an analyzer because none has landed |

The survey says "import the first landed analyzer". None has landed, so the choice is to build a second parser for a
layer whose ceiling is below 0.04%, or not to build. I did not build.

## 2. Ceiling (observed; the script is in the appendix)

A pair is redundant when deleting it leaves an equal `ast.dump` of the whole file: a proof, not a precedence table. The
edit is at `tokenize` positions (never `ast.unparse`), and a space replaces `(` where deleting it would glue two words
(`return(x)`). Parentheses after a name, a string or a closing bracket are calls and are not tried. A pair with a
top-level comma is "tuple-like" (`for x in (a, b):`, `z = (1, 2)`): the AST proof accepts it, the spec's precedence
wording does not cover it. Percentages are removed characters (2 per pair) over all characters of the parsed blocks.

| Corpus | Chars | AST-redundant pairs, all | Grouping pairs only | Most in one file |
|---|---|---|---|---|
| this repo, 102 tracked `.py` files, whole, at `c3cf03a` | 1,965,548 | 384 = 0.039% | 139 = **0.014%** | 16 |
| stdlib sample, Python 3.11.0, 120 files under 60 KB, seed 7 | 2,133,029 | 411 = 0.039% | 213 = **0.020%** | 25 |
| site-packages sample (this Mac), 120 files under 60 KB, seed 7 | 1,033,030 | 91 = 0.018% | 48 = **0.009%** | 5 |
| this repo, 285 windows of 60 lines, as they stand | 787,568 | 65 parse (22.8%), 41 pairs | 8 = **0.002%** | 2 |
| the same windows after `textwrap.dedent` | 785,264 | 67 parse (23.5%), 41 pairs | 8 | 2 |

- **Tokens.** At `layer_kit.est_tokens` (3.5 characters per token) the repo is about 561,600 estimated tokens and all 384
  pairs are 219 of them. The upper bound at 2 tokens a pair is 768 tokens (0.14%) for all pairs and 278 (0.05%) for the
  grouping pairs. A real tokenizer was not available (`tiktoken` is not installed and Claude's is not public), so the
  per-pair saving is `unverified`: a parenthesis often shares a token with its neighbour, so it is 0 to 2.
- **Per file.** The median repo file has 0 grouping pairs, and no file in any corpus has 35 (70 characters). 72 of the
  102 repo files hold at least one AST-redundant pair, but 245 of the 384 (64%) are tuple-like, and the single largest
  shape is `in (...):` (145 of them).
- **Joint edit.** In one stdlib file, deleting every individually redundant pair at once no longer matched the AST. A
  layer would have to verify the joint result and fall back, which is a second parse.
- **Controls, run first.** A fixture with 11 non-call pairs: 8 are redundant and 3 are kept (a multi-line pair, a
  conditional expression, `a - (b - c)`); the edited text equals the expected text byte for byte; `return(x)` becomes
  `return x`; a needed pair is not redundant; fragments return no result. The script prints `controls ok` before any
  number is read. An earlier three-file version of the same code gave the same 384, 411 and 41-of-65.
- **Corpus.** No session transcript or harness history was read, and the store holds no tool content (relayed, step one).
  The samples are tested, human-written Python; LLM-authored code in a real transcript may differ (section 4).

## 3. Survey section 4 checks for `paren_reduce`

- **Python only, by `ast`.** 342 of 342 whole files parse. Fragments mostly do not: 22.8% of 60-line windows parse as they
  stand. The survey's "most snippets will not parse" holds for fragments, and fails for whole-file reads.
- **Redundant iff the AST is equal, edit at `tokenize` positions, syntax parentheses kept.** Done in the script and
  proved by its controls. Call parentheses are never tried, a multi-line pair, a conditional-expression pair and
  `a - (b - c)` are kept, and tuple-like pairs are counted apart so a layer could leave them alone.
- **Prefix stability.** Not applicable: no block is changed. If this is ever built, the edit is a pure function of the
  block's bytes, memoised by content hash, with the survey 4.1 test (the same growing transcript twice, shared prefix
  compared byte for byte).
- **Exact-match edit hazard (survey 4.2).** The only blocks that parse in full are file reads, and a harness edits by
  exact string match on text it copied from one. `(a and b) or c` shown as `a and b or c` is text the file does not
  contain. The gateway runs no tool loop, so spec 6.2's "the original remains in the local cache" gives the model
  nothing it can ask for (relayed, survey 4.2). Default-deny by tool leaves no population I can name: the results of
  tools that cannot be an edit's source (listings, search hits, test output) are fragments (inferred).
- **Net, not gross.** Best repo file: at most 32 tokens saved. One failed edit that re-reads an average file costs
  about 5,500 estimated tokens, so one failure in about 170 reads of that file erases it, and for the median file
  (0 grouping pairs) any failure is a net loss. The failure rate is not measured (section 5).
- **Latency (spec section 8, 200 ms).** The first run took 22.8 s of CPU for 4,701 candidate pairs, each proved by a full
  parse: about 5 ms a pair on this Mac. A block with 40 candidates costs 200 ms by that method. A layer would have to try
  all grouping pairs in one parse and fall back to a search, which this doc did not build or time.

## 4. Recommendation (not applied)

- **Close this lane as a boundary doc.** No `paren_reduce.py`, `LAYERS` name, `Feature` row, seam patch or PR.
- If the owner wants parenthesis reduction anyway, it is one more case in the first parse-based analyzer to land
  (`partial_eval` has span edits plus an `ast.dump` gate, relayed), for grouping pairs of whole-file results only. That
  is the hazardous population, so I recommend against it.
- **For the sibling layers that parse code blocks** (`partial_eval`, `const_fold`, `type_strip`, `cf_flatten`,
  `dead_code`): 22.8% of 60-line windows parse as they stand, so that is their reach unless they handle fragments.
  Whole files parse every time and are the edit-hazard case. The windows are synthetic (section 5). I changed nothing of
  theirs.

## 5. Not verified

- **Real traffic.** Nothing here is a transcript. How much of a request's tool-result text is Python, how many of
  those results are whole files, and how often a model copies a parenthesised line into an edit are all unmeasured.
- **LLM-authored code.** The samples are human-written and tested. Code a model wrote may carry more or fewer redundant
  pairs; the three samples differ by a factor of 2 in the all-pairs figure (0.018% to 0.039%).
- **Real tokens and dollars.** The saving per pair is bounded (0 to 2 tokens), not measured, and not priced at the
  cache-read rate.
- **Other languages.** Spec 6 says "expressions" with no language. A JS or TS parser is a new dependency (relayed, AST
  survey), which is the owner's decision, so none was tried.
- **Siblings.** State is as of `cb16da4`; a paren case may land in another analyzer later.

## Appendix: the measurement script

Stdlib only. Run `python3 paren_ceiling.py <repo_root>`; it prints `controls ok` and then one JSON object per
corpus. The block below is the file that produced the tables, byte for byte (compared with `diff` before commit).

```python
"""Ceiling for parenthesis reduction: how many characters sit in parenthesis pairs that can be
removed without changing the AST, over fixture corpora. Reads files only (no transcripts).
Usage: python3 paren_ceiling.py <repo_root>
"""
import ast, collections, io, json, keyword, os, random, subprocess, sys, sysconfig, textwrap, tokenize

# --- paren_reduce step-zero measurement, part A: find paren pairs, prove which are redundant.


def pairs(src):
    """[(open_off, close_off, prev_tok, next_tok)] for every `(` pair that could be redundant."""
    starts = [0]
    for ln in src.splitlines(True):
        starts.append(starts[-1] + len(ln))
    toks = [t for t in tokenize.generate_tokens(io.StringIO(src).readline)
            if t.type not in (tokenize.NL, tokenize.COMMENT, tokenize.INDENT, tokenize.DEDENT)]
    st, out, commas = [], [], {}
    for i, t in enumerate(toks):
        if t.type != tokenize.OP:
            continue
        if t.string in "([{":
            st.append(i)
        elif t.string == "," and st:
            commas[st[-1]] = True
        elif t.string in ")]}" and st:
            j = st.pop()
            if t.string == ")" and toks[j].string == "(":
                p = toks[j - 1] if j else None
                call = p is not None and (
                    (p.type == tokenize.NAME and not keyword.iskeyword(p.string))
                    or p.type == tokenize.STRING or p.string in (")", "]", "}"))
                if not call:
                    o = starts[toks[j].start[0] - 1] + toks[j].start[1]
                    c = starts[t.start[0] - 1] + t.start[1]
                    out.append((o, c, p.string if p else "^", toks[i + 1].string if i + 1 < len(toks) else "$",
                                commas.get(j, False)))
    return out


def drop(src, ps):
    """src without the given pairs; a space replaces `(` where deleting it would glue two words."""
    cut = {}
    for o, c, *_ in ps:
        left = src[o - 1] if o else " "
        right = src[o + 1] if o + 1 < len(src) else " "
        cut[o] = " " if (left.isalnum() or left == "_") and (right.isalnum() or right in "_'\"") else ""
        cut[c] = ""
    return "".join(cut.get(i, ch) for i, ch in enumerate(src))
# --- part B: run the measurement over fixture corpora. Usage: pm_b.py <repo_root>


def same(src, ps, base):
    try:
        return ast.dump(ast.parse(drop(src, ps))) == base
    except Exception:
        return False


def scan(src):
    """-> (pairs_considered, redundant pairs, joint_ok) or None when src does not parse."""
    try:
        base = ast.dump(ast.parse(src))
        ps = pairs(src)
    except Exception:
        return None
    ok = [p for p in ps if same(src, [p], base)]
    return len(ps), ok, (not ok) or same(src, ok, base)


def corpus(name, texts):
    s = dict(name=name, blocks=len(texts), chars=0, parsed=0, parsed_chars=0, cand=0, red=0,
             joint_bad=0, tuple_like=0, per=[], files_any=0, ge210=0, kinds=collections.Counter())
    for t in texts:
        s["chars"] += len(t)
        r = scan(t)
        if r is None:
            continue
        s["parsed"] += 1
        s["parsed_chars"] += len(t)
        s["cand"] += r[0]
        s["red"] += len(r[1])
        s["joint_bad"] += 0 if r[2] else 1
        s["files_any"] += 1 if r[1] else 0
        s["per"].append(sum(1 for p in r[1] if not p[4]))
        s["ge210"] += 1 if len(t) >= 210 else 0
        for p in r[1]:
            s["kinds"][(p[2], p[3])] += 1
            s["tuple_like"] += 1 if p[4] else 0
    s["pct_of_parsed_chars"] = round(100 * 2 * s["red"] / max(1, s["parsed_chars"]), 4)
    s["pct_of_all_chars"] = round(100 * 2 * s["red"] / max(1, s["chars"]), 4)
    s["kinds"] = [[list(k), v] for k, v in s["kinds"].most_common(10)]
    g, per = s["red"] - s["tuple_like"], sorted(s.pop("per"))
    s["group_pairs"], s["pct_group_only"] = g, round(100 * 2 * g / max(1, s["parsed_chars"]), 4)
    s["group_per_file"] = dict(median=per[len(per) // 2] if per else 0, max=per[-1] if per else 0,
                               files_ge35=sum(1 for n in per if n >= 35))
    return s
# --- part D: known-answer controls. The measurement is only read if every assert here holds.
FIX = ("def f(a, b):\n    return (a + b)\nx = (a * b) + c\ny = not (a == b)\nz = (1, 2)\nw = f((1))\n"
       "if (x):\n    pass\nv = (a +\n     b)\nu = (a,)\nq = (a if b else c) + 1\nr = (a - b) - c\n"
       "s = a - (b - c)\n")
EXPECT = ("def f(a, b):\n    return a + b\nx = a * b + c\ny = not a == b\nz = 1, 2\nw = f(1)\n"
          "if x:\n    pass\nv = (a +\n     b)\nu = a,\nq = (a if b else c) + 1\nr = a - b - c\n"
          "s = a - (b - c)\n")


def controls():
    r = scan(FIX)
    assert r and r[0] == 11 and len(r[1]) == 8 and r[2], r[:1]          # 11 non-call pairs, 8 redundant
    assert drop(FIX, r[1]) == EXPECT                                      # kept: multi-line, ifexp, s
    assert sum(1 for p in r[1] if p[4]) == 2                              # (1, 2) and (a,) are tuple-like
    g = "def g(x):\n    return(x)\n"
    assert drop(g, scan(g)[1]) == "def g(x):\n    return x\n"           # no glued `returnx`
    s = "s = a - (b - c)\n"
    assert not same(s, pairs(s), ast.dump(ast.parse(s)))                  # a needed pair is NOT redundant
    assert scan("x = (\n") is None and scan("    return (a)\n") is None  # fragments do not parse
    return "controls ok"
# --- part E: driver. Usage: python3 paren_ceiling.py <repo_root>   (stdlib only, reads files only)
print(controls(), "| python", sys.version.split()[0])
root = sys.argv[1]
rd = lambda p: open(p, encoding="utf-8", errors="replace").read()


def sample(paths, n=120):
    paths = [p for p in sorted(paths) if os.path.getsize(p) < 60000]
    random.Random(7).shuffle(paths)
    return [rd(p) for p in paths[:n]]


names = subprocess.run(["git", "-C", root, "ls-files", "*.py"], capture_output=True, text=True).stdout.split()
repo = [rd(os.path.join(root, n)) for n in names]
lib = sysconfig.get_paths()
std = sample(os.path.join(lib["stdlib"], f) for f in os.listdir(lib["stdlib"]) if f.endswith(".py"))
site = sample(os.path.join(d, f) for d, _, fs in os.walk(lib["purelib"]) for f in fs if f.endswith(".py"))
wins = []
for t in repo:
    ls = t.splitlines(True)
    for k in range(3 if len(ls) >= 80 else 0):
        s = random.Random(len(t) + k).randrange(0, len(ls) - 60)
        wins.append("".join(ls[s:s + 60]))
out = [corpus("repo_whole_files", repo), corpus("stdlib_sample_whole_files", std),
       corpus("site_packages_sample_whole_files", site),
       corpus("repo_60line_windows_raw", wins),
       corpus("repo_60line_windows_dedented", [textwrap.dedent(w) for w in wins])]
print(json.dumps(out, indent=1))
```

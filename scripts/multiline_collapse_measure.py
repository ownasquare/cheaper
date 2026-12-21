#!/usr/bin/env python3
"""multiline_collapse, step-zero corpus measurement. READ ONLY: reads git blobs, prints to stdout.

PROXY, NOT A TOKENIZER. `pre()` counts pre-tokens from the public cl100k_base split pattern (tiktoken). Each
pre-token is at least one BPE token, so this is a LOWER BOUND on cl100k tokens and says nothing exact about any
Claude tokenizer. It is used for direction and order of magnitude only.

usage: multiline_collapse_measure.py <rev> <repo-path>   (stdlib only; no args = self-test only)
The JSON goes to stdout, the self-test line to stderr.
"""
import ast, collections, io, json, re, subprocess, sys, tokenize

# stdlib `re` form of the pattern: \p{L} is [^\W\d_] and \p{N} is \d (they differ only for exotic digits such as superscripts)
_L = r"[^\W\d_]"
PAT = re.compile(r"(?i:'s|'t|'re|'ve|'m|'ll|'d)|(?:(?![\r\n\d])(?!" + _L + r")[\s\S])?" + _L + r"+|\d{1,3}"
                 r"| ?(?:(?!\s)(?!\d)(?!" + _L + r")[\s\S])+[\r\n]*|\s*[\r\n]+|\s+(?!\S)|\s+")
WRAP = re.compile(r"(?<=[^\s\\])[ \t]*\r?\n[ \t]*(?=\S)")      # newline between two content chars = a wrap point
TRAIL = re.compile(r"[ \t]+(?=\r?\n)")
BLANKS = re.compile(r"\n(?:[ \t]*\n)+")
SYM = re.compile(r"[{}\[\]<>=;|\\$@#]")
TESTP = re.compile(r"(^|/)(tests?|__tests__)/|(^|/)test_[^/]*$|\.test\.")


def pre(s):
    return len(PAT.findall(s))


def wrap_collapse(s):                 # reading B: a wrap point becomes one space
    return WRAP.sub(" ", s)


def blank_collapse(s):                # reading A: the whitespace-only-line half (ws_norm / tokenizer_norm own it)
    return BLANKS.sub("\n\n", TRAIL.sub("", s))


def kind(path, text, is_doc):
    if is_doc:
        return "docstring"
    if TESTP.search(path):
        return "test_fixture"
    lines = [l for l in text.splitlines() if l.strip()]
    sym = sum(len(SYM.findall(l)) for l in lines)
    return "prose_like" if lines and sym / len(lines) < 0.3 else "code_like"


def py_literals(src):
    """Triple-quoted string tokens that span lines; True when the token is a docstring."""
    tree = ast.parse(src)
    doc_rows = set()
    for n in ast.walk(tree):
        if isinstance(n, (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)) and n.body:
            b = n.body[0]
            if isinstance(b, ast.Expr) and isinstance(b.value, ast.Constant) and isinstance(b.value.value, str):
                doc_rows.add(b.lineno)
    out = []
    for t in tokenize.generate_tokens(io.StringIO(src).readline):
        if t.type == tokenize.STRING and t.start[0] != t.end[0] and ('"""' in t.string[:4] or "'''" in t.string[:4]):
            m = re.match(r"[A-Za-z]*('''|\"\"\")(.*)\1\Z", t.string, re.S)   # inner text only: the quotes are not content
            if m:
                out.append(([m.group(2)], t.start[0] in doc_rows, t.start[0]))
    return out


def ws_only(text):                    # the spec's own case: a literal that holds nothing but whitespace
    return text.strip() == ""


def _between(lines, a, b):
    (r1, c1), (r2, c2) = a, b
    if r1 == r2:
        return lines[r1 - 1][c1:c2]
    return lines[r1 - 1][c1:] + "".join(lines[r1:r2 - 1]) + lines[r2 - 1][:c2]


def py_other_forms(src):
    """Forms where the LANGUAGE ignores the line break (the survey's second reading): adjacent string literals joined
    across lines (implicit concatenation), whose break is code layout and not data, and single-quoted strings continued
    with a backslash (counted only). Returns (backslash_continued, adjacent_joins, pre_tokens_saved_by_one_space)."""
    lines = [l + "\n" for l in src.split("\n")]
    bs = joins = saved = 0
    prev = None
    for t in tokenize.generate_tokens(io.StringIO(src).readline):
        if t.type == tokenize.STRING:
            if t.start[0] != t.end[0] and not ('"""' in t.string[:4] or "'''" in t.string[:4]):
                bs += 1
            if prev is not None and prev.end[0] != t.start[0]:
                gap = _between(lines, prev.end, t.start)
                if gap.strip() == "":
                    joins += 1
                    saved += pre(gap) - pre(" ")
            prev = t
        elif t.type not in (tokenize.NL, tokenize.COMMENT):
            prev = None
    return bs, joins, saved


def js_templates(src):
    """Backtick literals whose static text spans lines, as lists of static chunks. Simplified scanner: skips
    comments and quoted strings, nests `${ }`; regex literals are not understood. Returns (literals, ok) where ok
    is False when the scan ended inside a template (desynced), and the file is then not counted."""
    res, i, n = [], 0, len(src)
    st = [["code", 0]]
    while i < n:
        top, c = st[-1], src[i]
        if top[0] == "code":
            two = src[i:i + 2]
            if two == "//":
                j = src.find("\n", i); i = n if j < 0 else j; continue
            if two == "/*":
                j = src.find("*/", i + 2); i = n if j < 0 else j + 2; continue
            if c in "'\"":
                j = i + 1
                while j < n and src[j] != c and src[j] != "\n":
                    j += 2 if src[j] == "\\" else 1
                i = j + 1; continue
            if c == "`":
                st.append(["tmpl", [], i + 1, src.count("\n", 0, i) + 1]); i += 1; continue
            if c == "{":
                top[1] += 1
            elif c == "}":
                if top[1] > 0:
                    top[1] -= 1
                elif len(st) > 1:
                    st.pop(); st[-1][2] = i + 1
            i += 1
        else:
            if c == "\\":
                i += 2; continue
            if c == "`":
                top[1].append(src[top[2]:i]); st.pop()
                if any("\n" in ch for ch in top[1]):
                    res.append((top[1], False, top[3]))
                i += 1; continue
            if c == "$" and src[i + 1:i + 2] == "{":
                top[1].append(src[top[2]:i]); st.append(["code", 0]); i += 2; continue
            i += 1
    return res, len(st) == 1


def selftest():
    s = 'x = """\n    alpha beta\n    gamma delta\n    epsilon\n"""\n'
    lit = py_literals(s)
    assert len(lit) == 1, lit
    body = lit[0][0][0]
    assert len(WRAP.findall(body)) == 2, WRAP.findall(body)          # two interior wraps; the edges are not wraps
    assert wrap_collapse(body).count("\n") == 2                       # opening and closing newline stay
    assert len(WRAP.findall("a\n\nb")) == 0                           # a paragraph break is not a wrap point
    assert len(WRAP.findall("a\\\nb")) == 0                           # an escaped newline is not data
    d = 'def f():\n    """doc\n    more"""\n    return 1\n'
    assert py_literals(d)[0][1] is True                               # docstring detected
    assert py_literals('y = """a\n   b"""\n')[0][1] is False          # an ordinary literal is not a docstring
    assert py_literals('z = "one line"\n') == []                      # single-line literal is not a candidate
    r, ok = js_templates("const a = `x\n  y ${ f(`p\nq`) } z\n w`;\nconst b = `one line`;\n")
    assert ok and len(r) == 2, r                                      # nested template and outer, single-line ignored
    r, ok = js_templates("const a = `unterminated\n x")
    assert not ok                                                     # desync is reported, not hidden
    # positive control for the blank-line / trailing-whitespace rule (reading A): it must be able to find something
    assert blank_collapse("a  \nb") == "a\nb" and blank_collapse("a\n\n\n\nb") == "a\n\nb"
    # the pre-token proxy is BLIND to reading A by construction (a whitespace run holding a newline is ONE pre-token
    # whatever its length), so reading A is counted in literals changed and characters removed, never in pre-tokens
    assert pre(blank_collapse("a  \n\n\n\nb")) == pre("a  \n\n\n\nb")
    assert len(blank_collapse("a  \n\n\n\nb")) < len("a  \n\n\n\nb")
    assert blank_collapse("a\n\nb") == "a\n\nb"                       # one blank line is kept
    # the spec's own case (a literal that is only whitespace) and the forms where the language ignores the break
    assert ws_only(py_literals('x = """\n   \n"""\n')[0][0][0]) and not ws_only("a\n b")
    bs, jn, sv = py_other_forms('x = ("abc"\n     "def")\ny = "p" "q"\nz = "a\\\nb"\n')
    assert (bs, jn) == (1, 1) and sv > 0, (bs, jn, sv)               # one continued string, one cross-line join
    assert py_other_forms('x = ("abc" # c\n     "def")\n')[1] == 0     # a comment between them is not a plain join
    assert py_other_forms('d = """a\nb"""\n') == (0, 0, 0)            # a triple-quoted literal is not a continued string
    # direction check of the proxy: a wrap with a 4-space indent costs more pre-tokens than one space
    assert pre("a\n    b") > pre("a b") and pre("a\nb") > pre("a b")
    print("selftest ok; pre('a\\n    b')=%d pre('a\\nb')=%d pre('a b')=%d" % (pre("a\n    b"), pre("a\nb"), pre("a b")), file=sys.stderr)


def git(repo, *a):
    return subprocess.run(["git", "-C", repo, *a], capture_output=True, check=True).stdout


def main(rev, repo):
    paths = git(repo, "ls-tree", "-r", "--name-only", rev).decode().split("\n")
    paths = [p for p in paths if p.endswith((".py", ".js"))]
    stats = collections.defaultdict(lambda: collections.Counter())
    top, corpus, files, bad = [], 0, 0, []
    other = collections.Counter()
    for p in paths:
        src = git(repo, "show", f"{rev}:{p}").decode("utf-8", "replace")
        try:
            lits, ok = (py_literals(src), True) if p.endswith(".py") else js_templates(src)
        except Exception as e:                                       # tokenize or ast failure: report, skip
            bad.append((p, type(e).__name__)); continue
        if not ok:
            bad.append((p, "js_scan_desync")); continue
        files += 1
        corpus += pre(src)
        if p.endswith(".py"):
            bs, jn, sv = py_other_forms(src)
            other["backslash_continued_literals"] += bs
            other["adjacent_literal_joins"] += jn
            other["adjacent_join_pre_saved"] += sv
        for chunks, is_doc, row in lits:
            text = "".join(chunks)
            k = kind(p, text, is_doc)
            before = sum(pre(c) for c in chunks)
            b_after = sum(pre(wrap_collapse(c)) for c in chunks)
            a_after = sum(pre(blank_collapse(c)) for c in chunks)
            wraps = sum(len(WRAP.findall(c)) for c in chunks)
            inner = text.split("\n")[1:-1]
            nblank = sum(1 for l in inner if not l.strip())
            for key in (k, f"{k}/{'py' if p.endswith('.py') else 'js'}"):
                s = stats[key]
                s["literals"] += 1; s["pre_tokens"] += before; s["wrap_points"] += wraps
                s["B_saved"] += before - b_after; s["A_saved"] += before - a_after
                s["chars"] += len(text); s["B_chars_saved"] += len(text) - sum(len(wrap_collapse(c)) for c in chunks)
                s["literals_with_wraps"] += 1 if wraps else 0
                s["with_blank_interior_line"] += 1 if nblank else 0
                s["strict_all_interior_blank"] += 1 if inner and nblank == len(inner) else 0
                s["whitespace_only_literal"] += 1 if ws_only(text) else 0
                s["A_chars_saved"] += len(text) - sum(len(blank_collapse(c)) for c in chunks)
                s["changed_by_blank_or_trailing_rule"] +=1 if any(blank_collapse(c) != c for c in chunks) else 0
            top.append((before - b_after, k, p, row, wraps))
    out = {"rev": rev, "files_measured": files, "files_skipped": bad, "corpus_pre_tokens": corpus,
           "by_kind": {k: dict(v) for k, v in sorted(stats.items())}, "py_other_forms": dict(other)}
    tot = collections.Counter()
    for k2, v in stats.items():
        if "/" not in k2:
            tot.update(v)
    out["total"] = dict(tot)
    nd = collections.Counter()
    for k, v in stats.items():
        if k in ("prose_like",):
            nd.update(v)
    out["prose_like_only"] = dict(nd)
    out["top_B_saved"] = sorted(top, reverse=True)[:8]
    print(json.dumps(out, indent=1))


if __name__ == "__main__":
    selftest()
    if len(sys.argv) == 3:
        main(sys.argv[1], sys.argv[2])

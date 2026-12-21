"""regex_simplify: shorter, provably equivalent Python `re` literals in a block of Python source.

A PURE LIBRARY. Nothing in the gateway imports it: it is not a request stage, it has no mode, no
kill switch, no counters and no `LAYERS` name, because its measured ceiling is near zero (see
`docs/infra-savings/2026-12-21-dict-norm-set-regex-simplify.md`) and a layer that can never log a
saving row has no business near the request path. It exists to prove, by test, which regex rewrites
are safe, and to measure what they are worth (`scripts/regex_simplify_measure.py`).

WHAT IT DOES, AND THE ONE CLAIM IT MAKES
----------------------------------------
It finds a string or bytes LITERAL that is the pattern argument of a `re.compile`, `re.search`,
`re.match`, `re.fullmatch`, `re.sub`, `re.subn`, `re.split`, `re.findall` or `re.finditer` call in a
block of Python (reached with `ast`, never with a guess), and shortens it by dropping text that
cannot change what the pattern matches: a `(?:...)` that groups nothing, and a backslash before a
character that is not special (`\\/`, `[\\w\\.\\-]`).

It claims ONLY Python's `re`. A regular expression is not one language: PCRE, JavaScript, RE2 and
POSIX each read the same text differently, and a rewrite that is right in one is wrong in another
(`a\\{2}` must keep its backslash everywhere; `[0-9]` is not `\\d` in Python for a `str` pattern,
because `\\d` matches every Unicode digit). So a regex it cannot prove is Python's is left as written.

Two rules, because two are all that fire. Over this repo's Python (the tree, and every `*.py` blob in
its history) and the standard library, a few hundred real patterns were read; the lexer proposed an
edit for a handful, and every proposal was one of these two. A quantifier shorthand (`{0,}` to `*`),
a one-member class and a single-character alternation were written, gate-proven and then cut: no
pattern in any corpus offered one, so they were code with no evidence behind it. The character-class
rewrite the spec names (`[0-9]` to `\\d`) is not safe and is not proposed; the gate would refuse it.

WHY IT CAN BE TRUSTED: THE PARSE-TREE GATE
------------------------------------------
The lexer only PROPOSES edits; it is allowed to be wrong, because no edit is kept unless `re`'s own
parser, run on the rewritten pattern with the call's own flags, returns a tree identical to the one it
returns for the original (same opcodes, group count, group names and flags). `re` compiles that tree
and nothing else, so an identical tree is an identical matcher, not "a corpus agreed". The tests also
check the claim the other way: a differential run (compile both, compare `search`, `fullmatch`,
`findall`, `split` and `sub` over a generated corpus with Unicode and newlines), and mutants the gate
must refuse. The gate uses `re._parser` (`sre_parse` before Python 3.11), a private module; if it
cannot be imported nothing is rewritten, which is the fail-closed direction.

WHAT IT REFUSES
---------------
* a pattern under 20 characters (spec 4.3);
* a pattern marked as needing its exact form: a comment on the literal's own line, or the line above
  it, containing `cheaper:exact` or `regex-exact`;
* flags it cannot read statically (`re.compile(p, FLAGS)`): `re.VERBOSE` changes how the text is read
  and a variable could hold it. Known flags (`re.I`, `re.IGNORECASE | re.X`, ...) go to the gate;
* an `re` that is not imported in the same block, or whose name is rebound anywhere in it;
* an f-string, an implicit concatenation, a non-raw literal containing a backslash, a literal
  `ast.parse` rejects, any block over 100,000 characters;
* a pattern bound to a name first (`PAT = r"..."; re.compile(PAT)`): only a literal in the call is read.

Source text outside the edited literals is returned byte for byte: the rewrite is an offset-based
span edit, not `ast.unparse`, so comments, layout and quoting survive. It then re-parses the result
and proves the two trees are equal once the new constants are put in.

WHAT A REQUEST STAGE WOULD HAVE TO DO (none is built; see the doc)
-------------------------------------------------------------------
Scope to `system` and user `text` blocks inside a fenced Python block, never a `tool_result` (a
harness edits a file by exact string match on text the model copied from a file view) or an assistant
turn; make the rewrite a pure function of one block's text so the client's re-sent history rewrites to
the same bytes every turn and the provider's cached prefix does not move; and treat switching it on
mid-session as one cache rewrite that nothing here nets out.
"""

from __future__ import annotations

import ast
import io
import re
import tokenize
from collections import Counter
from dataclasses import dataclass
from typing import Optional

try:                                    # Python 3.11+
    from re import _parser as _sre
except ImportError:                     # pragma: no cover - older interpreters
    try:
        import sre_parse as _sre
    except ImportError:
        _sre = None

MIN_PATTERN_CHARS = 20                  # spec 4.3
MAX_PATTERN_CHARS = 2000
MAX_SOURCE_CHARS = 100_000
MAX_LITERALS = 200
MAX_CANDIDATES = 200
EXACT_MARKERS = ("cheaper:exact", "regex-exact")
RULES = ("unescape", "group")

# Characters whose backslash is dropped. Outside a class: not `{ } ( ) [ ] . * + ? ^ $ | \` (all
# special), not `#` or space (special under re.VERBOSE), not a letter or digit (an escape). Inside a
# class: the metacharacters lose their meaning, but `[ ] \ ^ -` keep theirs and `& ~ |` are held back
# because a doubled one raises a FutureWarning (a reserved operator). Every one of these is also
# checked by the parse-tree gate, so a wrong entry would be refused there; the sets only keep the
# candidate count small.
_OUT_UNESC = frozenset("/\"':;,=!@%&~`<>-")
_IN_UNESC = frozenset("/\"':;,=!@%`<>.*+?(){}$")

# `__members__`, not iteration: iterating the enum yields only the long names, and `re.I` is an alias.
_FLAG_NAMES = {name: int(f) for name, f in re.RegexFlag.__members__.items()}
_RE_FUNCS = {
    # name: positional index of `flags`
    "compile": 1, "search": 2, "match": 2, "fullmatch": 2, "findall": 2, "finditer": 2,
    "split": 3, "sub": 4, "subn": 4,
}
_PREFIX = re.compile(r"^([rRbBuU]{0,2})('''|\"\"\"|'|\")", re.S)


# --------------------------------------------------------------------------- the gate


def _sig(pattern: str, flags: int, is_bytes: bool) -> tuple:
    """What `re` will compile: the parse tree, the group count and names, and the flags.
    Equal signatures mean one matcher. Raises on a pattern `re` rejects."""
    p = pattern.encode("ascii") if is_bytes else pattern
    t = _sre.parse(p, flags)
    st = t.state
    return (repr(t.data), st.flags, st.groups, tuple(sorted(st.groupdict.items())))


# --------------------------------------------------------------------------- the lexer
# Everything below only proposes. A wrong proposal is refused by the gate.


def _class_end(pat: str, i: int) -> int:
    """Index of the `]` that closes the class opening at `pat[i]`, or -1."""
    j = i + 1
    n = len(pat)
    if j < n and pat[j] == "^":
        j += 1
    if j < n and pat[j] == "]":          # a `]` first in the class is a literal
        j += 1
    while j < n:
        c = pat[j]
        if c == "\\":
            j += 2
            continue
        if c == "]":
            return j
        j += 1
    return -1


def _class_candidates(pat: str, i: int, j: int, delimiter: str, out: list) -> None:
    """Unescape candidates inside the class `pat[i:j+1]`."""
    k = i + 1
    if pat[k] == "^":
        k += 1
    first = k
    p = k
    while p < j:
        if pat[p] == "\\" and p + 1 < j:
            s, e = p, p + 2
            d = pat[p + 1]
            p += 2
            if d == delimiter:
                continue
            if d in _IN_UNESC:
                out.append(("unescape", ((s, e, d),)))
            elif d == "-" and (s == first or e == j):
                # A `-` first or last in a class is a literal either way; in the middle it is a range.
                out.append(("unescape", ((s, e, "-"),)))
        else:
            p += 1


def _candidates(pat: str, delimiter: str) -> list:
    """Every edit worth trying, as (rule, spans). Spans are in the ORIGINAL pattern's offsets."""
    cands: list = []
    n = len(pat)
    i = 0
    stack: list = []                     # (open index, is a plain `(?:` group)
    while i < n and len(cands) < MAX_CANDIDATES:
        c = pat[i]
        if c == "\\":
            if i + 1 < n:
                d = pat[i + 1]
                if d in _OUT_UNESC and d != delimiter:
                    cands.append(("unescape", ((i, i + 2, d),)))
            i += 2
            continue
        if c == "[":
            j = _class_end(pat, i)
            if j < 0:
                break
            _class_candidates(pat, i, j, delimiter, cands)
            i = j + 1
            continue
        if c == "(":
            stack.append((i, pat.startswith("(?:", i)))
            i += 1
            continue
        if c == ")":
            if stack:
                o, plain = stack.pop()
                if plain:
                    cands.append(("group", ((o, o + 3, ""), (i, i + 1, ""))))
            i += 1
            continue
        i += 1
    return cands[:MAX_CANDIDATES]


def _apply_spans(pat: str, spans) -> str:
    out = []
    pos = 0
    for s, e, r in sorted(spans):
        out.append(pat[pos:s])
        out.append(r)
        pos = e
    out.append(pat[pos:])
    return "".join(out)


def _overlaps(a, b) -> bool:
    return a[0] < b[1] and b[0] < a[1]


# ------------------------------------------------------------------------- one pattern


@dataclass(frozen=True)
class PatternResult:
    pattern: str                         # the (possibly shorter) pattern
    saved: int                           # characters removed
    rules: tuple                         # rule names applied, in order
    reason: str = ""                     # why nothing changed, when saved == 0


def simplify_pattern(pattern: str, flags: int = 0, *, is_bytes: bool = False, delimiter: str = "",
                     rules: tuple = RULES, stats: Optional[Counter] = None) -> PatternResult:
    """The shortest equivalent pattern this module can prove. Never raises; on any doubt it returns
    the input unchanged with a reason. `delimiter` is the quote character of the literal the pattern
    came from, which is never unescaped. `stats`, when given, is filled with `proposed.<rule>`,
    `accepted.<rule>` and `refused.<rule>` counts (a measurement aid; no pattern text)."""
    try:
        if _sre is None:
            return PatternResult(pattern, 0, (), "no_parser")
        if len(pattern) < MIN_PATTERN_CHARS:
            return PatternResult(pattern, 0, (), "short")
        if len(pattern) > MAX_PATTERN_CHARS:
            return PatternResult(pattern, 0, (), "long")
        try:
            ref = _sig(pattern, flags, is_bytes)
        except Exception:
            return PatternResult(pattern, 0, (), "unparseable")
        cands = [c for c in _candidates(pattern, delimiter) if c[0] in rules]
        cands.sort(key=lambda c: -(sum(e - s for s, e, _ in c[1]) - sum(len(r) for _, _, r in c[1])))
        accepted: list = []
        applied: list = []
        for rule, spans in cands:
            if stats is not None:
                stats["proposed." + rule] += 1
            if any(_overlaps(s, a) for s in spans for a in accepted):
                continue
            trial = _apply_spans(pattern, accepted + list(spans))
            try:
                same = _sig(trial, flags, is_bytes) == ref
            except Exception:
                same = False
            if not same:
                if stats is not None:
                    stats["refused." + rule] += 1
                continue
            accepted.extend(spans)
            applied.append(rule)
            if stats is not None:
                stats["accepted." + rule] += 1
        if not accepted:
            return PatternResult(pattern, 0, (), "no_candidate")
        new = _apply_spans(pattern, accepted)
        return PatternResult(new, len(pattern) - len(new), tuple(applied))
    except Exception:
        return PatternResult(pattern, 0, (), "error")


# -------------------------------------------------------------------------- one source


@dataclass(frozen=True)
class Edit:
    start: int                           # character offsets in the source it was found in
    end: int
    repl: str                            # the replacement literal text
    rules: tuple
    saved: int


@dataclass(frozen=True)
class SourceResult:
    text: str
    edits: tuple = ()
    saved_chars: int = 0
    literals: int = 0                    # regex literals seen
    skipped: tuple = ()                  # ((reason, count), ...)

    @property
    def changed(self) -> bool:
        return bool(self.edits)

    @property
    def est_tokens_saved(self) -> int:
        """Whole tokens at 3.5 characters each, rounded DOWN: a 2-character saving is 0, not 1.
        A punctuation-dense pattern costs more tokens per character than prose, so this undercounts;
        the repo has no tokenizer, so by how much is not measured."""
        return int(max(0, self.saved_chars) / 3.5)


def _unchanged(source: str, reason: str, literals: int = 0, extra: Optional[Counter] = None) -> SourceResult:
    c = Counter(extra or {})
    if reason:
        c[reason] += 1
    return SourceResult(source, (), 0, literals, tuple(sorted(c.items())))


def _line_starts(source: str) -> list:
    starts = [0]
    i = 0
    n = len(source)
    while i < n:
        c = source[i]
        if c == "\n":
            starts.append(i + 1)
        elif c == "\r":
            if i + 1 < n and source[i + 1] == "\n":
                i += 1
            starts.append(i + 1)
        i += 1
    return starts


def _char_offset(source: str, starts: list, line: int, byte_col: int) -> int:
    """Absolute character offset of an `ast` (line, utf-8 byte column) position."""
    base = starts[line - 1]
    if byte_col == 0:
        return base
    end = starts[line] if line < len(starts) else len(source)
    return base + len(source[base:end].encode("utf-8")[:byte_col].decode("utf-8", "ignore"))


def _re_aliases(tree: ast.AST) -> set:
    """Names bound to the `re` module by an `import re` in this block and bound to nothing else
    anywhere in it: not an assignment, a parameter, a def or class, a `for` or `with` target, an
    `except ... as`, a `match` capture, a `global`, a `from x import re`, or `import regex as re`."""
    names: set = set()
    other: set = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for a in node.names:
                bound = a.asname or a.name.split(".")[0]
                if a.name == "re":
                    names.add(bound)
                else:
                    other.add(bound)
        elif isinstance(node, ast.ImportFrom):
            for a in node.names:
                other.add(a.asname or a.name)
        elif isinstance(node, ast.Name) and isinstance(node.ctx, (ast.Store, ast.Del)):
            other.add(node.id)
        elif isinstance(node, ast.arg):
            other.add(node.arg)
        elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            other.add(node.name)
        elif isinstance(node, ast.ExceptHandler) and node.name:
            other.add(node.name)
        elif isinstance(node, (ast.Global, ast.Nonlocal)):
            other.update(node.names)
        elif type(node).__name__.startswith("Match"):
            for attr in ("name", "rest"):             # MatchAs, MatchStar, MatchMapping (3.10+)
                v = getattr(node, attr, None)
                if isinstance(v, str):
                    other.add(v)
    return names - other


def _static_flags(node: Optional[ast.AST], aliases: set) -> Optional[int]:
    """The integer value of a flags expression made only of `re.X` attributes joined by `|`, or 0
    when there is none, or None when it cannot be read statically."""
    if node is None:
        return 0
    if isinstance(node, ast.Constant):
        return node.value if isinstance(node.value, int) and not isinstance(node.value, bool) else None
    if isinstance(node, ast.Attribute) and isinstance(node.value, ast.Name) \
            and node.value.id in aliases and node.attr in _FLAG_NAMES:
        return _FLAG_NAMES[node.attr]
    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.BitOr):
        a = _static_flags(node.left, aliases)
        b = _static_flags(node.right, aliases)
        return None if a is None or b is None else a | b
    return None


def _pattern_arg(call: ast.Call) -> Optional[ast.AST]:
    if call.args:
        return call.args[0]
    for kw in call.keywords:
        if kw.arg == "pattern":
            return kw.value
    return None


def _flags_arg(call: ast.Call, idx: int) -> tuple:
    """(node or None, known) for the call's flags argument; `known` is False when the call passes
    arguments in a form this reader does not follow (`*args`, `**kw`)."""
    if any(isinstance(a, ast.Starred) for a in call.args) or any(k.arg is None for k in call.keywords):
        return None, False
    for kw in call.keywords:
        if kw.arg == "flags":
            return kw.value, True
    if len(call.args) > idx:
        return call.args[idx], True
    return None, True


def _single_string_token(seg: str) -> bool:
    """True when `seg` is exactly one string literal token (no implicit concatenation)."""
    try:
        toks = [t for t in tokenize.generate_tokens(io.StringIO(seg).readline)
                if t.type not in (tokenize.NEWLINE, tokenize.NL, tokenize.ENDMARKER,
                                  tokenize.INDENT, tokenize.DEDENT)]
    except Exception:
        return False
    return len(toks) == 1 and toks[0].type == tokenize.STRING


def _marked_exact(source: str, starts: list, first: int, last: int) -> bool:
    """A marker comment on the literal's own lines or the line above. A false positive (the marker
    inside a string) is the safe direction."""
    lo = starts[max(first - 2, 0)]
    hi = starts[last] if last < len(starts) else len(source)
    window = source[lo:hi].lower()
    return any(m in window for m in EXACT_MARKERS)


def simplify_source(source: str, *, max_chars: int = MAX_SOURCE_CHARS,
                    stats: Optional[Counter] = None) -> SourceResult:
    """Shorten the regex literals in one block of Python. The text outside the edited literals is
    returned byte for byte. Never raises; on any doubt the block comes back unchanged. `max_chars`
    and `stats` are for the measurement script."""
    try:
        if _sre is None:
            return _unchanged(source, "no_parser")
        if not isinstance(source, str) or len(source) > max_chars:
            return _unchanged(source, "too_large")
        if "re" not in source:
            return _unchanged(source, "no_re")
        try:
            tree = ast.parse(source)
        except Exception:
            return _unchanged(source, "parse_error")
        aliases = _re_aliases(tree)
        if not aliases:
            return _unchanged(source, "no_import_re")
        starts = _line_starts(source)
        skipped: Counter = Counter()
        edits: list = []
        subs: list = []                  # (Constant node, new value): proves nothing else changed
        seen = 0
        for node in ast.walk(tree):
            if not isinstance(node, ast.Call):
                continue
            f = node.func
            if not (isinstance(f, ast.Attribute) and isinstance(f.value, ast.Name)
                    and f.value.id in aliases and f.attr in _RE_FUNCS):
                continue
            arg = _pattern_arg(node)
            if not (isinstance(arg, ast.Constant) and isinstance(arg.value, (str, bytes))):
                skipped["not_a_literal"] += 1
                continue
            seen += 1
            if seen > MAX_LITERALS:
                skipped["too_many_literals"] += 1
                break
            fnode, known = _flags_arg(node, _RE_FUNCS[f.attr])
            flags = _static_flags(fnode, aliases) if known else None
            if flags is None:
                skipped["unknown_flags"] += 1
                continue
            is_bytes = isinstance(arg.value, bytes)
            a = _char_offset(source, starts, arg.lineno, arg.col_offset)
            b = _char_offset(source, starts, arg.end_lineno, arg.end_col_offset)
            seg = source[a:b]
            m = _PREFIX.match(seg)
            if not m:
                skipped["unreadable_literal"] += 1
                continue
            prefix, quote = m.group(1), m.group(2)
            if not seg.endswith(quote) or len(seg) < len(prefix) + 2 * len(quote) \
                    or not _single_string_token(seg):
                skipped["unreadable_literal"] += 1
                continue
            body = seg[len(prefix) + len(quote):len(seg) - len(quote)]
            raw = "r" in prefix.lower()
            if "\r" in body or (not raw and "\\" in body):
                skipped["escaped_literal"] += 1
                continue
            try:
                value = body.encode("ascii") if is_bytes else body
            except UnicodeEncodeError:
                skipped["unreadable_literal"] += 1
                continue
            if value != arg.value:
                skipped["unreadable_literal"] += 1
                continue
            if stats is not None:
                stats["literals_read"] += 1
                stats["literal_chars"] += len(body)
                if len(body) >= MIN_PATTERN_CHARS:
                    stats["literals_ge20"] += 1
            if len(body) < MIN_PATTERN_CHARS:
                skipped["short"] += 1
                continue
            if _marked_exact(source, starts, arg.lineno, arg.end_lineno):
                skipped["marked_exact"] += 1
                continue
            res = simplify_pattern(body, flags, is_bytes=is_bytes, delimiter=quote[0], stats=stats)
            if res.saved <= 0:
                skipped["nothing_to_do:" + res.reason if res.reason else "nothing_to_do"] += 1
                continue
            new_lit = prefix + quote + res.pattern + quote
            try:
                new_value = ast.literal_eval(new_lit)
            except Exception:
                skipped["verify_failed"] += 1
                continue
            want = res.pattern.encode("ascii") if is_bytes else res.pattern
            if new_value != want or not _single_string_token(new_lit):
                skipped["verify_failed"] += 1
                continue
            edits.append(Edit(a, b, new_lit, res.rules, len(seg) - len(new_lit)))
            subs.append((arg, want))
        if not edits:
            return _unchanged(source, "", seen, skipped)
        edits.sort(key=lambda e: e.start)
        out = []
        pos = 0
        for e in edits:
            out.append(source[pos:e.start])
            out.append(e.repl)
            pos = e.end
        out.append(source[pos:])
        new_text = "".join(out)
        # Prove the rewrite changed nothing but those constants: parse it, put the new values into
        # the old tree, and compare the two trees whole.
        try:
            new_tree = ast.parse(new_text)
            for n, v in subs:
                n.value = v
            if ast.dump(tree) != ast.dump(new_tree):
                return _unchanged(source, "verify_failed", seen, skipped)
        except Exception:
            return _unchanged(source, "verify_failed", seen, skipped)
        return SourceResult(new_text, tuple(edits), sum(e.saved for e in edits), seen,
                            tuple(sorted(skipped.items())))
    except Exception:
        return _unchanged(source, "error")

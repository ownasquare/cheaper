"""repeat_prose: the five rewrite functions and the layer table of template_specialize, boilerplate_extract, entity_coref,
url_short and synonym_compress (engine: repeat_text, doc 2026-12-21-repeat-text-engine.md).

Each rewrite takes the ORDERED list of request texts and returns `(edits_per_text, skipped)`. Only prose is read (never fenced
code, inline code or indented code). The first copy always stays in full; a later copy depends only on earlier text.
"""
from __future__ import annotations

import re

import repeat_text as rt

MIN_GAIN = 8                                   # characters a reference must save over the text it replaces


def _no_edits(texts):
    return [[] for _ in texts]


# ---- url_short -------------------------------------------------------------------------------------------------------
_URL = re.compile(r"https?://[^\s<>\"'`\]]+")
URL_MIN = 40


def _trim_url(u: str) -> str:
    while u and (u[-1] in ".,;:!?" or (u[-1] == ")" and u.count(")") > u.count("("))):
        u = u[:-1]
    return u


def url_short(texts):
    """A URL of 40+ chars seen in full before becomes `[=URL above "<unique head>..."]`. The head is the shortest prefix (24 to 64
    chars) that no other earlier URL starts with; with none, the copy stays in full."""
    edits, seen, skipped = _no_edits(texts), [], {}
    for ti, t in enumerate(texts):
        for a, b in rt.prose_spans(t):
            for m in _URL.finditer(t, a, b):
                u = _trim_url(m.group(0))
                if len(u) < URL_MIN:
                    continue
                if u not in seen:
                    seen.append(u)
                    continue
                h = rt.unique_head(u, seen, lo=24, hi=64)
                rep = '[=URL above "%s..."]' % h if h else None
                if rep is None or len(rep) + MIN_GAIN > len(u):
                    skipped["no_gain"] = skipped.get("no_gain", 0) + 1
                    continue
                edits[ti].append((m.start(), m.start() + len(u), rep))
    return edits, skipped


# ---- entity_coref ----------------------------------------------------------------------------------------------------
_PATH = re.compile(r"(?<![\w/.:~@%-])(?:[\w.-]+/){2,}[\w-]+(?:\.[\w-]+)+(?![\w/-])")
_DOTTED = re.compile(r"(?<![\w./@-])[A-Za-z_]\w*(?:\.[A-Za-z_]\w*){2,}(?![\w(-]|\.\w)")


_EXT = frozenset("json js ts tsx jsx py md txt yaml yml toml cfg ini html css csv xml sh log lock rs go java rb c h cpp sql".split())


def _qualified(s: str) -> bool:
    """A dotted name that is code, not a host name or a sentence: some segment has an underscore or an inner capital."""
    parts = s.split(".")
    if parts[-1].lower() in _EXT:
        return False
    return any("_" in p or re.search(r"[a-z][A-Z]|^[A-Z][a-z]", p) for p in parts)


def entity_coref(texts):
    """After one full mention in prose, a file path becomes `.../<basename>` and a qualified dotted name becomes
    `...<last two names>`, only when that tail names ONE of the distinct entities seen so far (an earlier full mention above
    can be resolved to it) and the text is shorter by 8+ characters. Never inside code."""
    edits, skipped = _no_edits(texts), {}
    seen: dict = {}                              # full entity -> tail
    for ti, t in enumerate(texts):
        found = []
        for a, b in rt.prose_spans(t):
            for m in _PATH.finditer(t, a, b):
                found.append((m.start(), m.end(), m.group(0), m.group(0).rsplit("/", 1)[1], ".../"))
            for m in _DOTTED.finditer(t, a, b):
                s = m.group(0)
                if _qualified(s):
                    found.append((m.start(), m.end(), s, ".".join(s.split(".")[-2:]), "..."))
        found.sort()
        end = -1
        for lo, hi, full, tail, pre in found:
            if lo < end:
                continue
            end = hi
            if full not in seen:
                seen[full] = pre + tail
                continue
            rep = pre + tail
            if sum(1 for f, r in seen.items() if r == rep) != 1 or len(rep) + MIN_GAIN > len(full):
                skipped["no_gain"] = skipped.get("no_gain", 0) + 1
                continue
            edits[ti].append((lo, hi, rep))
    return edits, skipped


# ---- template_specialize ---------------------------------------------------------------------------------------------
_FILLED = re.compile(r'\d|"[^"\n]+"|\b[A-Z][a-z]+[A-Z]\w*|[\w.-]+/[\w.-]+')
TEMPLATE_MIN = 60


def template_specialize(texts):
    """A whole prose LINE of 60+ chars that carries filled values (a digit, a quoted string, a CamelCase name or a path) and has
    appeared at least TWICE in full: the third and later identical copies become `[same as "<unique head>..." above]`."""
    edits, counts, order, skipped = _no_edits(texts), {}, [], {}
    for ti, t in enumerate(texts):
        for s, e in rt.whole_lines(t, rt.prose_spans(t)):
            raw = t[s:e]
            body = raw.strip()
            if len(body) < TEMPLATE_MIN or not _FILLED.search(body):
                continue
            key = rt.norm(body)
            counts[key] = counts.get(key, 0) + 1
            if counts[key] == 1:
                order.append(key)
            if counts[key] <= 2:
                continue
            h = rt.unique_head(key, order, lo=24, hi=64)
            rep = '[same as "%s..." above]' % h if h else None
            if rep is None or len(rep) + MIN_GAIN > len(body):
                skipped["no_gain"] = skipped.get("no_gain", 0) + 1
                continue
            lo = s + (len(raw) - len(raw.lstrip()))
            edits[ti].append((lo, lo + len(body), rep))
    return edits, skipped


# ---- boilerplate_extract ---------------------------------------------------------------------------------------------
BLOCK_MIN = 140                 # 40 tokens at 3.5 chars per token
TOTAL_MIN = 280                 # 80 tokens


def boilerplate_extract(texts):
    """A prose paragraph of 40+ tokens (140 chars) repeated MORE THAN TWICE: the third and later copies become
    `[same paragraph as "<unique head>..." above]`, but a copy is replaced only once the potential saving of every repeat
    copy seen so far (this one included) reaches 80 tokens (280 chars). The test reads only text above, so adding later
    text never changes an earlier result."""
    edits, counts, order, skipped, potential = _no_edits(texts), {}, [], {}, 0
    for ti, t in enumerate(texts):
        for s, e in rt.paragraphs(t, rt.prose_spans(t)):
            body = t[s:e]
            if len(body) < BLOCK_MIN:
                continue
            key = rt.norm(body)
            counts[key] = counts.get(key, 0) + 1
            if counts[key] == 1:
                order.append(key)
            if counts[key] <= 2:
                continue
            h = rt.unique_head(key, order, lo=24, hi=64)
            rep = '[same paragraph as "%s..." above]' % h if h else None
            if rep is None or len(rep) + MIN_GAIN > len(body):
                skipped["no_gain"] = skipped.get("no_gain", 0) + 1
                continue
            potential += len(body) - len(rep)
            if potential < TOTAL_MIN:
                skipped["under_total"] = skipped.get("under_total", 0) + 1
                continue
            edits[ti].append((s, e, rep))
    return edits, skipped


# ---- synonym_compress ------------------------------------------------------------------------------------------------
# (phrase, replacement, why it is meaning-preserving, guard: the phrase ends in "of" and must not be followed by a determiner)
SYNONYMS = (
    ("in order to", "to", "purpose clause: both introduce the same infinitive", False),
    ("in order for", "for", "same as above before a subject", False),
    ("so as to", "to", "purpose clause with the same infinitive", False),
    ("due to the fact that", "because", "both introduce a reason clause", False),
    ("for the reason that", "because", "both introduce a reason clause", False),
    ("despite the fact that", "although", "both introduce a concession clause", False),
    ("in the event that", "if", "both introduce a condition", False),
    ("until such time as", "until", "same temporal bound", False),
    ("at this point in time", "now", "same moment", False),
    ("at the present time", "now", "same moment", False),
    ("in the near future", "soon", "same time frame", False),
    ("on a regular basis", "regularly", "same frequency", False),
    ("at all times", "always", "same universal quantifier", False),
    ("a large number of", "many", "same quantity (skipped before a determiner)", True),
    ("a great deal of", "much", "same quantity (skipped before a determiner)", True),
    ("the majority of", "most", "same quantity (skipped before a determiner)", True),
    ("a number of", "several", "same quantity (skipped before a determiner)", True),
    ("each and every", "every", "emphatic doubling adds nothing", False),
    ("first and foremost", "first", "emphatic doubling adds nothing", False),
    ("is able to", "can", "same ability followed by a verb", False),
    ("are able to", "can", "same ability followed by a verb", False),
    ("has the ability to", "can", "same ability followed by a verb", False),
    ("have the ability to", "can", "same ability followed by a verb", False),
    ("has a tendency to", "tends to", "same habitual meaning", False),
    ("is in need of", "needs", "same relation", False),
    ("make use of", "use", "same verb phrase", False),
    ("take into consideration", "consider", "same verb phrase", False),
    ("give consideration to", "consider", "same verb phrase", False),
    ("come to a conclusion", "conclude", "same verb phrase", False),
    ("as a result of", "because of", "same causal preposition", False),
    ("on the basis of", "based on", "same grounding", False),
    ("prior to", "before", "same temporal preposition", False),
    ("subsequent to", "after", "same temporal preposition", False),
    ("with regard to", "about", "same topic preposition", False),
    ("with respect to", "about", "same topic preposition", False),
    ("in the absence of", "without", "same negation", False),
    ("for the purpose of", "for", "same purpose preposition", False),
    ("in close proximity to", "near", "same spatial relation", False),
    ("it is important to note that", "note that", "same emphasis, imperative form", False),
    ("it should be noted that", "note that", "same emphasis, imperative form", False),
)
_DET = r"(?!\s+(?:the|these|those|our|your|their|his|her|its|this|that|my|all)\b)"
_LITERAL = re.compile(r"\[(?:literal|verbatim|exact)\]|</?(?:literal|verbatim)>|\bx-cheaper-literal\b", re.I)


def _syn_regex():
    parts = []
    for i, (ph, _, _, guard) in enumerate(sorted(SYNONYMS, key=lambda r: -len(r[0]))):
        parts.append(r"(?P<s%d>\b%s\b%s)" % (i, r"\s+".join(map(re.escape, ph.split())), _DET if guard else ""))
    return re.compile("|".join(parts), re.I), [r for r in sorted(SYNONYMS, key=lambda r: -len(r[0]))]


_SYN_RX, _SYN_ROWS = _syn_regex()


def synonym_compress(texts):
    """A curated dictionary (SYNONYMS: 40 verbose phrases, each with the reason it keeps the meaning) applied as a final pass
    over PROSE: never inside fenced code, inline code or indented code, never inside a double-quoted span of the line, never in
    a text marked `[literal]`, `[verbatim]`, `<literal>` or `x-cheaper-literal`. Stateless: each text is rewritten alone."""
    edits, skipped = _no_edits(texts), {}
    for ti, t in enumerate(texts):
        if _LITERAL.search(t):
            skipped["literal"] = skipped.get("literal", 0) + 1
            continue
        for a, b in rt.prose_spans(t):
            for m in _SYN_RX.finditer(t, a, b):
                row = _SYN_ROWS[int(m.lastgroup[1:])]
                ls = t.rfind("\n", 0, m.start()) + 1
                before = t[ls:m.start()]
                if before.count('"') % 2 or before.count("\u201c") > before.count("\u201d"):
                    skipped["quoted"] = skipped.get("quoted", 0) + 1
                    continue
                rep = row[1]
                if m.group(0)[:1].isupper():
                    rep = rep[:1].upper() + rep[1:]
                edits[ti].append((m.start(), m.end(), rep))
    return edits, skipped


# id -> (rewrite, needles)
SPECS = {
    "template_specialize": (template_specialize, ()),
    "boilerplate_extract": (boilerplate_extract, ()),
    "entity_coref": (entity_coref, (".",)),
    "url_short": (url_short, ("http://", "https://")),
    "synonym_compress": (synonym_compress, ()),
}


def build(name: str) -> rt.TextLayer:
    rewrite, needles = SPECS[name]
    return rt.TextLayer(name, rewrite, needles=needles)

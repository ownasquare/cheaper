"""Shared builders for the docstring_compress tests: Python sources and Messages-API bodies."""

import json

# Filler that parses and carries no docstring, so a source clears the 1200-char candidate gate.
FILLER = "\n".join(f"def helper_{i}(x):\n    return x + {i}\n" for i in range(70))

# A docstring with NO protect word, so the layer is free to cut it. The first sentence is the
# first line; the rest is the part that goes.
PLAIN = '''def render_widget(node):
    """Render the widget tree to a flat list.

    Walks the children depth first and emits one entry per node, skipping hidden
    nodes. The walk order is stable across calls and does not depend on the
    dictionary ordering of the node attributes, which makes snapshots comparable
    between releases of the toolkit.
    """
    return [node]
'''
PLAIN_FIRST = "Render the widget tree to a flat list."
PLAIN_BODY_LINE = "dictionary ordering of the node attributes, which makes snapshots comparable"

ARGS = '''def build_index(rows, key):
    """Build an index of the rows by key.

    Rows that lack the key are skipped. The order of the input is preserved in the
    order of the keys, which keeps snapshots comparable between runs of the tool.

    Args:
        rows: an iterable of mappings.
        key: the field to index by.

    Returns:
        a dict of key to row.
    """
    return {r[key]: r for r in rows}
'''

DIRECTIVE = '''def close_all(items):
    """Close every item in the list.

    The items are closed in the order they were opened and the list is left in the
    state the reaper expects, which keeps the shutdown log easy to compare by eye.

    Callers must hold the registry lock for the whole call, because the list is
    shared with the reaper thread and is walked without a copy.
    """
    return [i for i in items]
'''

ERRORS = '''def load_table(path):
    """Load the table from disk.

    The table keeps its columns in the order of the header line, which makes the
    printed form easy to compare with the one the previous release produced.

    A missing file is reported as an empty table and a corrupt file raises an
    exception that names the first bad line, so the caller can decide what to do.
    """
    return path
'''


def mod(*funcs: str) -> str:
    return "\n\n".join(funcs) + "\n\n" + FILLER


def listing(src: str, sep: str = "\t", start: int = 1) -> str:
    """The numbered form the Read tool returns."""
    return "".join(f"{i:6d}{sep}{ln}" for i, ln in enumerate(src.splitlines(True), start))


def conv(src: str, path: str = "/r/app/widgets.py", user: str = "Fix the layout bug in the app.",
         tid: str = "t1", fmt=listing) -> list:
    return [
        {"role": "user", "content": user},
        {"role": "assistant", "content": [{"type": "text", "text": "Reading it."},
                                          {"type": "tool_use", "id": tid, "name": "Read",
                                           "input": {"file_path": path}}]},
        {"role": "user", "content": [{"type": "tool_result", "tool_use_id": tid, "content": fmt(src)}]},
    ]


def body(msgs: list, **kw) -> dict:
    b = {"model": "claude-x", "max_tokens": 1024, "messages": msgs}
    b.update(kw)
    return b


def tool_use(tid: str, **inp) -> dict:
    return {"role": "assistant", "content": [{"type": "tool_use", "id": tid, "name": "Edit", "input": inp}]}


def result_text(b: dict, msg: int = 2) -> str:
    c = b["messages"][msg]["content"][0]["content"]
    return c if isinstance(c, str) else c[0]["text"]


def dump(x) -> str:
    return json.dumps(x, sort_keys=True)

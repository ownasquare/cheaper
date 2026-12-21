"""layer_catalog: the single table of the token-saving layers built from the owner's layer specs.

WHY A TABLE
-----------
Each layer needs the same four registrations: a name in `layer_kit.LAYERS` (so `layer_mode` can read its
switch), a `Feature` row (so the Features tab, `GET/PUT /api/v1/features`, the desktop panel and the web admin
page list and flip it), a doc, and a place in the request pipeline. Written by hand for ~180 layers that is
~720 edits in four shared files, and every one of them a merge conflict. Here a layer is ONE row; `layer_kit`
and `features` build their entries from it, and `more_layers.apply_more` runs the `code` rows in one generic stage.

This module imports nothing from the gateway (it is imported by `layer_kit` and `features`, which import each
other lazily), so it can never create an import cycle. A row is plain data:

    id      the layer name and the module name (`importlib.import_module(id)`)
    label   the Features tab label
    group   the Features tab group
    summary one honest sentence: what it does
    spec    where the owner's spec defines it
    kind    "code"    a pure Python-source rewrite run by `code_layer.CodeLayer` (generic apply_more stage)
            "plan"    a sampling-parameter planner (shadow-only, write-gated like temp_adapt)
            "advise"  an advisory scorer over context blocks or tools (shadow, never edits the request)
    doc     the layer's doc under docs/infra-savings/

Rows are appended before the sentinel comment below; nothing else in this file needs editing.
"""
from __future__ import annotations

import importlib
from typing import Any, Optional

ROWS: tuple = (
    {'id': 'lstrip_collapse', 'label': 'Local repeated string-lstrip collapsing (lstrip_collapse)', 'group': 'Code text', 'summary': 'A chain of three or more `.lstrip(...)` calls on one string is folded to one literal when the receiver is a str literal, or to one call when every link repeats the same pure arguments.', 'spec': 'lstrip set, section 1', 'kind': 'code', 'doc': 'docs/infra-savings/2026-12-21-lstrip-collapse.md'},
    {'id': 'rstrip_collapse', 'label': 'Local repeated string-rstrip collapsing (rstrip_collapse)', 'group': 'Code text', 'summary': 'A chain of three or more `.rstrip(...)` calls on one string is folded to one literal when the receiver is a str literal, or to one call when every link repeats the same pure arguments.', 'spec': 'rstrip set, section 1', 'kind': 'code', 'doc': 'docs/infra-savings/2026-12-21-rstrip-collapse.md'},
    {'id': 'ljust_collapse', 'label': 'Local repeated string-ljust collapsing (ljust_collapse)', 'group': 'Code text', 'summary': 'A chain of three or more `.ljust(...)` calls is folded to one literal on a literal receiver, or to the single call with the largest width when every link has the same fill.', 'spec': 'ljust set, section 1', 'kind': 'code', 'doc': 'docs/infra-savings/2026-12-21-ljust-collapse.md'},
    {'id': 'rjust_collapse', 'label': 'Local repeated string-rjust collapsing (rjust_collapse)', 'group': 'Code text', 'summary': 'A chain of three or more `.rjust(...)` calls is folded to one literal on a literal receiver, or to the single call with the largest width when every link has the same fill.', 'spec': 'rjust set, section 1', 'kind': 'code', 'doc': 'docs/infra-savings/2026-12-21-rjust-collapse.md'},
    {'id': 'center_collapse', 'label': 'Local repeated string-center collapsing (center_collapse)', 'group': 'Code text', 'summary': 'A chain of three or more `.center(...)` calls is folded to one literal on a literal receiver, or to one call when every link repeats the same pure arguments.', 'spec': 'center set, section 1', 'kind': 'code', 'doc': 'docs/infra-savings/2026-12-21-center-collapse.md'},
    {'id': 'join_collapse', 'label': 'Local repeated string-join collapsing (join_collapse)', 'group': 'Code text', 'summary': 'A nested chain of three or more `sep.join(...)` calls over str literals is folded to one literal.', 'spec': 'join set, section 1', 'kind': 'code', 'doc': 'docs/infra-savings/2026-12-21-join-collapse.md'},
    {'id': 'insert_collapse', 'label': 'Repeated list-insert collapsing (insert_collapse)', 'group': 'Code text', 'summary': 'Three or more consecutive `.insert(...)` calls on a list bound by a literal in the same block are folded into one assignment of the final literal, only when shorter; a sequence with a comment such as `# keep` is left alone.', 'spec': 'insert set, section 1', 'kind': 'code', 'doc': 'docs/infra-savings/2026-12-21-insert-collapse.md'},
    {'id': 'append_collapse', 'label': 'Repeated list-append collapsing (append_collapse)', 'group': 'Code text', 'summary': 'Three or more consecutive `.append(...)` calls on a list bound by a literal in the same block are folded into one assignment of the final literal, only when shorter; a sequence with a comment such as `# keep` is left alone.', 'spec': 'append set, section 1', 'kind': 'code', 'doc': 'docs/infra-savings/2026-12-21-append-collapse.md'},
    {'id': 'set_add_collapse', 'label': 'Repeated set-add collapsing (set_add_collapse)', 'group': 'Code text', 'summary': 'Three or more consecutive `.add(...)` calls on a set bound by a literal in the same block are folded into one assignment of the final literal, only when shorter; a sequence with a comment such as `# keep` is left alone.', 'spec': 'add set, section 1', 'kind': 'code', 'doc': 'docs/infra-savings/2026-12-21-set-add-collapse.md'},
    {'id': 'discard_collapse', 'label': 'Repeated set-discard collapsing (discard_collapse)', 'group': 'Code text', 'summary': 'Three or more consecutive `.discard(...)` calls on a set bound by a literal in the same block are folded into one assignment of the final literal, only when shorter; a sequence with a comment such as `# keep` is left alone.', 'spec': 'discard set, section 1', 'kind': 'code', 'doc': 'docs/infra-savings/2026-12-21-discard-collapse.md'},
    {'id': 'clear_collapse', 'label': 'Repeated list-clear collapsing (clear_collapse)', 'group': 'Code text', 'summary': 'Three or more consecutive `.clear(...)` calls on a list bound by a literal in the same block are folded into one assignment of the final literal, only when shorter; a sequence with a comment such as `# keep` is left alone. Operations made dead by a later `.clear()` on a proven list are dropped.', 'spec': 'clear set, section 1', 'kind': 'code', 'doc': 'docs/infra-savings/2026-12-21-clear-collapse.md'},
    {'id': 'set_clear_collapse', 'label': 'Repeated set-clear collapsing (set_clear_collapse)', 'group': 'Code text', 'summary': 'Three or more consecutive `.clear(...)` calls on a set bound by a literal in the same block are folded into one assignment of the final literal, only when shorter; a sequence with a comment such as `# keep` is left alone. Operations made dead by a later `.clear()` on a proven set are dropped.', 'spec': 'clear set, section 1', 'kind': 'code', 'doc': 'docs/infra-savings/2026-12-21-set-clear-collapse.md'},
    {'id': 'dict_update_collapse', 'label': 'Repeated dict-update collapsing (dict_update_collapse)', 'group': 'Code text', 'summary': 'Three or more consecutive `.update(...)` calls on a dict bound by a literal in the same block are folded into one assignment of the final literal, only when shorter; a sequence with a comment such as `# keep` is left alone.', 'spec': 'update set, section 1', 'kind': 'code', 'doc': 'docs/infra-savings/2026-12-21-dict-update-collapse.md'},
    {'id': 'dict_clear_collapse', 'label': 'Repeated dict-clear collapsing (dict_clear_collapse)', 'group': 'Code text', 'summary': 'Three or more consecutive `.clear(...)` calls on a dict bound by a literal in the same block are folded into one assignment of the final literal, only when shorter; a sequence with a comment such as `# keep` is left alone. Operations made dead by a later `.clear()` on a proven dict are dropped.', 'spec': 'clear set, section 1', 'kind': 'code', 'doc': 'docs/infra-savings/2026-12-21-dict-clear-collapse.md'},
    {'id': 'reverse_collapse', 'label': 'Repeated list-reverse collapsing (reverse_collapse)', 'group': 'Code text', 'summary': 'Three or more consecutive `.reverse(...)` calls on a list bound by a literal in the same block are folded into one assignment of the final literal, only when shorter; a sequence with a comment such as `# keep` is left alone. Three or more `.reverse()` calls on a proven list collapse to none or one by parity.', 'spec': 'reverse set, section 1', 'kind': 'code', 'doc': 'docs/infra-savings/2026-12-21-reverse-collapse.md'},
    {'id': 'pop_collapse', 'label': 'Repeated dict-pop collapsing (pop_collapse)', 'group': 'Code text', 'summary': 'Three or more consecutive `.pop(...)` calls on a dict bound by a literal in the same block are folded into one assignment of the final literal, only when shorter; a sequence with a comment such as `# keep` is left alone.', 'spec': 'pop set, section 1', 'kind': 'code', 'doc': 'docs/infra-savings/2026-12-21-pop-collapse.md'},
    # @@NEXT-ROW@@
)

NAMES: tuple = tuple(r["id"] for r in ROWS)
BY_ID: dict = {r["id"]: r for r in ROWS}
CODE_NAMES: tuple = tuple(r["id"] for r in ROWS if r.get("kind") == "code")

PROOF = {
    "code": "Unit-tested pure rewrite, default off, shadow first. The saving is an estimate (chars / 3.5, "
            "no tokenizer); no measured saving on real traffic yet.",
    "plan": "Planner only: it records the value it would set and writes nothing (the API rejects sampling "
            "fields on current models). No measured saving.",
    "advise": "Advisory scorer: it records what it would drop, reorder or summarize and never edits a "
              "request. No measured saving.",
}


def env_name(layer_id: str) -> str:
    return "CHEAPER_LAYER_" + layer_id.upper()


def feature_kwargs(row: dict, modes: tuple) -> dict:
    """The keyword arguments `features.Feature` takes for one row (`features` passes its own MODES)."""
    kind = row.get("kind", "code")
    return dict(id=row["id"], label=row["label"], group=row.get("group", "Code text"), summary=row["summary"],
                states=modes, env=env_name(row["id"]), live=True, wired=True,
                proof=PROOF.get(kind, PROOF["code"]), docs=row["doc"])


def load(name: str) -> Optional[Any]:
    """The layer module for a catalog name, or None when it cannot be imported (a broken layer must never
    take the gateway down: the caller counts it and moves on)."""
    try:
        return importlib.import_module(name)
    except Exception:
        return None

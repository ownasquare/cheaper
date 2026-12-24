#!/usr/bin/env python3
"""What the scorecard can know about every feature from the code alone. Sends no request and reads no stored data.

Contract: specs/002-feature-evaluation/contracts/scorecard.md, "Instruments": dimension 11, kind, family, own
stand-down reasons, whether it is wired; and which features have a facts row.

    static_facts.py [--out docs/scorecard/<date>-static-facts.md] [--commit <sha>] [--json]

The registry is imported (`features`, `layer_catalog`, `layer_class`); every module is only parsed. A reason code is
found where the source puts one (see `reason_codes`), so "none found" means this reader saw none, not that there is
none. Nothing from a feature's `summary` or `proof` text is written out: some carry figures from real use.
"""
from __future__ import annotations

import argparse
import ast
import json
import re
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
APP = REPO / "cli" / "assets" / "gateway" / "app"
CLI = REPO / "cli"

# Feature ids whose module has another name and is not named by the catalog.
MODULE_ALIAS = {"delta": "delta_context", "budget": "output_budget", "resize": "marginal_resize", "trim": "layers",
                "terminate_shadow": "layers", "grok_effort": "fingerprints_grok", "meta_fallback": "meta_gateway",
                "prune": "importance_prune", "quota": "quota_scheduler"}
SINK_NAMES = re.compile(r"reason|blocker|blocked|skip|why", re.I)
SINK_FUNCS = re.compile(r"gate|stand_?down|blocked|why|reason", re.I)
SINK_CALLS = re.compile(r"^(_blocked|_stand_down|stay|_skip|_refuse)$")
DELEGATES = re.compile(r"^(stand_down_reason|gate|build|[A-Z]\w*Layer)$")   # another module's gate or engine
CODE = re.compile(r"[a-z][a-z0-9_]*(:[a-z0-9_]+)*")
NOT_A_CODE = {"ok", "none", "apply", "shadow", "on", "off"}
HISTORY_NEVER = ("thinking_requested", "thinking_pinned")


def _literals(node):
    """String constants an expression can evaluate to: through `a if c else b`, `or`, `+`, lists and tuples only."""
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        yield node.value
    elif isinstance(node, ast.IfExp):
        yield from _literals(node.body)
        yield from _literals(node.orelse)
    elif isinstance(node, ast.BoolOp):
        for v in node.values:
            yield from _literals(v)
    elif isinstance(node, ast.BinOp):
        yield from _literals(node.left)
        yield from _literals(node.right)
    elif isinstance(node, (ast.List, ast.Tuple)):
        for v in node.elts:
            yield from _literals(v)


def _name(node) -> str:
    return node.attr if isinstance(node, ast.Attribute) else getattr(node, "id", "")


def reason_codes(tree) -> set:
    """Reason codes a module can give for not acting: `return` in a gate-like function, assignment to a reason-like
    name, a `reason=` argument, an append to a blocked list, and any literal that starts with "skip:"."""
    found: set = set()

    def add(node):
        found.update(_literals(node))

    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and SINK_FUNCS.search(node.name):
            for r in ast.walk(node):
                if isinstance(r, ast.Return) and r.value is not None:
                    add(r.value)
        elif isinstance(node, (ast.Assign, ast.AnnAssign)) and node.value is not None:
            targets = node.targets if isinstance(node, ast.Assign) else [node.target]
            if any(SINK_NAMES.search(_name(t)) for t in targets):
                add(node.value)
        elif isinstance(node, ast.Call):
            for kw in node.keywords:
                if kw.arg in ("reason", "skip"):
                    add(kw.value)
            f = node.func
            if SINK_CALLS.match(_name(f)):
                for a in node.args:
                    add(a)
            elif isinstance(f, ast.Attribute) and f.attr == "append" and SINK_NAMES.search(_name(f.value)):
                for a in node.args:
                    add(a)
        if isinstance(node, ast.Constant) and isinstance(node.value, str) and node.value.startswith("skip:"):
            found.add(node.value)
    out = set()
    for code in found:
        code = code[5:] if code.startswith("skip:") else code
        code = code.rstrip(":")
        if CODE.fullmatch(code) and code not in NOT_A_CODE:
            out.add(code)
    return out


def _reads_thinking_blocks(tree) -> bool:
    """The code (not a comment or docstring) names the thinking block type."""
    return any(isinstance(n, ast.Constant) and n.value == "redacted_thinking" for n in ast.walk(tree))


def module_facts(app: Path, module: str, seen: frozenset = frozenset()) -> dict:
    """{"reasons": set, "reads_thinking_blocks": bool} for one module, following a call to another module's gate or
    to the engine that builds the layer (`cl.CodeLayer(...)`, `eng.build(...)`)."""
    tree = ast.parse((app / f"{module}.py").read_text(encoding="utf-8"))
    reasons, reads = reason_codes(tree), _reads_thinking_blocks(tree)
    aliases = {}
    for n in ast.walk(tree):
        if isinstance(n, ast.Import):
            aliases.update({a.asname or a.name: a.name for a in n.names})
    for n in ast.walk(tree):
        if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute) and DELEGATES.match(n.func.attr):
            other = aliases.get(_name(n.func.value))
            if other and other != module and other not in seen and (app / f"{other}.py").is_file():
                sub = module_facts(app, other, seen | {module})
                reasons |= sub["reasons"]
                reads = reads or sub["reads_thinking_blocks"]
    return {"reasons": reasons, "reads_thinking_blocks": reads}


def stands_down_on_thinking(facts: dict) -> bool:
    """True when thinking blocks in the history are a reason not to act (not merely thinking being asked for)."""
    return facts["reads_thinking_blocks"] and any("thinking" in r and r not in HISTORY_NEVER for r in facts["reasons"])


def surfaces(cli: Path) -> dict:
    """Which surfaces can switch one feature, and whether the dashboard says why a row cannot be switched."""
    write = re.compile(r"api/v1/features/(?!profile)")
    files = sorted((cli / "bin").glob("*.js")) + sorted((cli / "src").rglob("*.js"))
    page = cli / "assets" / "gateway" / "app" / "dashboard.html"
    html = page.read_text(encoding="utf-8") if page.is_file() else ""
    return {"cli_files": len(files),
            "cli_switch": any(write.search(f.read_text(encoding="utf-8", errors="replace")) for f in files),
            "dashboard_switch": bool(write.search(html)),
            "dashboard_state": "featureRowHtml" in html,
            "dashboard_why": {k for k in ("not_wired", "needs_restart") if k + ":" in html}}


def dimension_11(f, reasons, surf: dict) -> list:
    """What is missing for "plain name and description, visible state, reason when idle, switch on both command line
    and dashboard". An empty list passes."""
    missing = []
    if not (f.label or "").strip():
        missing.append("name")
    if not (f.summary or "").strip():
        missing.append("description")
    if not surf["dashboard_state"]:
        missing.append("visible_state")
    if not f.wired:
        told = "not_wired" in surf["dashboard_why"]
    elif not f.live:
        told = "needs_restart" in surf["dashboard_why"]
    else:
        told = bool(reasons)
    if not told:
        missing.append("idle_reason")
    if not surf["cli_switch"]:
        missing.append("command_line_switch")
    if not (surf["dashboard_switch"] and f.live and f.wired):
        missing.append("dashboard_switch")
    return missing


def _registry(app: Path):
    sys.path.insert(0, str(app))
    import features
    import layer_catalog
    import layer_class
    return features, layer_catalog, layer_class


def module_of(fid: str, catalog) -> str:
    row = catalog.BY_ID.get(fid) or catalog.NEW_BY_ID.get(fid) or {}
    seam = next((r.get("module") for r in catalog.SEAM_ROWS if r["id"] == fid), None)
    return catalog.STAGE_MODULE.get(fid) or row.get("module") or seam or MODULE_ALIAS.get(fid) or fid


def facts(app: Path = APP, cli: Path = CLI) -> dict:
    features, catalog, classes = _registry(app)
    surf = surfaces(cli)
    cache: dict = {}
    rows = []
    for f in features.FEATURES:
        module = module_of(f.id, catalog)
        own = module
        # an adapter runs many ids; the feature's own module is the one named after it, when there is one
        if module == "adopt_adapters" and (app / f"{f.id}.py").is_file():
            own = f.id
        found = (app / f"{own}.py").is_file()
        if own not in cache:
            cache[own] = module_facts(app, own) if found else {"reasons": set(), "reads_thinking_blocks": False}
        mf = cache[own]
        row = classes.CLASS.get(f.id)
        observer = bool((row or {}).get("observe_only")) or features._looks_like_observer(f) \
            or (catalog.BY_ID.get(f.id) or catalog.NEW_BY_ID.get(f.id) or {}).get("kind") == "advise" \
            or tuple(f.states) == ("off", "shadow")
        missing = dimension_11(f, mf["reasons"], surf)
        rows.append({"id": f.id, "module": own if found else None, "kind": "observer" if observer else "saver",
                     "family": f.group, "wired": f.wired, "live": f.live, "facts_row": row is not None,
                     "reasons": sorted(mf["reasons"]), "thinking_stand_down": stands_down_on_thinking(mf),
                     "dimension_11": {"state": "fail" if missing else "pass", "missing": missing}})
    return {"features": rows, "surfaces": {**surf, "dashboard_why": sorted(surf["dashboard_why"])}}


def _list(ids) -> str:
    return ", ".join(f"`{i}`)" if "(module" in i else f"`{i}`" for i in ids) if ids else "none found"


def render(data: dict, commit: str, date: str) -> str:
    rows = data["features"]
    unwired = [r["id"] for r in rows if not r["wired"]]
    standing = sorted((r for r in rows if r["thinking_stand_down"]), key=lambda r: r["id"])
    thinking = [r["id"] if r["id"] == r["module"] else f'{r["id"]}` (module `{r["module"]}' for r in standing]
    modules = {r["module"] for r in standing}
    no_row = [r["id"] for r in rows if not r["facts_row"]]
    missing: dict = {}
    for r in rows:
        for m in r["dimension_11"]["missing"]:
            missing[m] = missing.get(m, 0) + 1
    research = {"block_merge", "branch_prune", "context_pack", "diff_context", "error_template", "external_memory",
                "importance_prune", "incremental_inject", "nonllm_compress", "result_hash"}
    extra, absent = sorted(modules - research), sorted(research - modules)
    lines = [
        f"# Static facts of every feature ({date})", "",
        f"Made by `scripts/scorecard/static_facts.py --out <this file>` at commit `{commit}` (spec 002, T048). Code only:",
        "no request was sent and no stored data was read. Lab figures, not figures from anyone's use.", "",
        "Why: FR-036 wants a scorecard row for every feature, and these are the columns that need no run. Tests:",
        "`scripts/scorecard/tests/test_static_facts.py`. T053 (`build.py`) is to read the reader's output; nothing in the",
        "product imports it.", "",
        "## Counts", "",
        f"- Features: {len(rows)}; wired {len(rows) - len(unwired)}, not wired {len(unwired)}.",
        f"- With a facts row in `layer_class.py`: {len(rows) - len(no_row)}; without one: {len(no_row)}.",
        f"- Kind: {sum(r['kind'] == 'saver' for r in rows)} saver, {sum(r['kind'] == 'observer' for r in rows)} observer.",
        f"- Stand down on thinking blocks: {len(thinking)}.",
        f"- Dimension 11 passes for {sum(r['dimension_11']['state'] == 'pass' for r in rows)} of {len(rows)}. Missing, by part: "
        + ("; ".join(f"`{k}` {v}" for k, v in sorted(missing.items())) or "none found") + ".", "",
        "## Not wired", "", _list(unwired) + ".", "",
        "## Stand down on thinking blocks", "", _list(thinking) + ".", "",
        f"Against research.md section 3 (ten module names): found here and not named there: {_list(extra)}; named there and not found here: "
        f"{_list(absent)}.", "",
        "## Without a facts row", "", _list(no_row) + ".", "",
        "## What this reader cannot say", "",
        "- `family` is the registry group. The families of the scorecard need the edit zones of T015, which do not exist yet.",
        "- A reason code is found only where the source puts it in one of the places `reason_codes` reads. Whether a",
        "  person is shown that code for that feature was not checked.",
        "- A feature run through `adopt_adapters` is read from the module named after it.",
        "- \"Stand down\" covers a whole request left alone and a feature that protects everything before the last thinking",
        "  block. The reader does not tell the two apart.",
        "- Command-line switch: a search of `cli/bin` and `cli/src` for a write of `/api/v1/features/<id>` did not match;\n"
        "  the only write of the features API there is the profile route. A `CHEAPER_LAYER_*` variable set where the\n"
        "  gateway starts is not counted as a command-line switch."
        if not data["surfaces"]["cli_switch"] else "- A command-line switch was found under `cli/bin` or `cli/src`.",
        "- The router's row (where it changes the model inside a conversation) is not made here.", "",
        "## Every feature", "",
        "| Feature | Kind | Family (provisional) | Wired | Facts row | Stand-down reasons found | Dimension 11 missing |",
        "|---|---|---|---|---|---|---|",
    ]
    for r in rows:
        lines.append("| `%s` | %s | %s | %s | %s | %s | %s |" % (
            r["id"], r["kind"], r["family"], "yes" if r["wired"] else "no", "yes" if r["facts_row"] else "no",
            ", ".join(r["reasons"]) or "none found", ", ".join(r["dimension_11"]["missing"]) or "-"))
    return "\n".join(lines) + "\n"


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--out")
    ap.add_argument("--commit", default="unknown")
    ap.add_argument("--date", default="unknown date")
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args(argv)
    data = facts()
    if args.json:
        print(json.dumps(data, indent=1))
    if args.out:
        Path(args.out).parent.mkdir(parents=True, exist_ok=True)
        Path(args.out).write_text(render(data, args.commit, args.date), encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())

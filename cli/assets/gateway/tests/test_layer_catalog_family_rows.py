"""rows_<family>.py discovery in layer_catalog: a family file adds rows, a clash or a broken file never takes the catalog down."""
import importlib
import sys
import textwrap

import pytest

import layer_catalog as lc


def _reload_with(tmp_path, monkeypatch, files: dict):
    app = tmp_path / "app"
    app.mkdir()
    src = importlib.util.find_spec("layer_catalog").origin
    (app / "layer_catalog.py").write_text(open(src, encoding="utf-8").read(), encoding="utf-8")
    for name, body in files.items():
        (app / name).write_text(textwrap.dedent(body), encoding="utf-8")
    monkeypatch.syspath_prepend(str(app))
    for m in [m for m in sys.modules if m == "layer_catalog" or m.startswith("rows_")]:
        monkeypatch.delitem(sys.modules, m)
    return importlib.import_module("layer_catalog")


ROW = "{'id': '%s', 'label': 'L', 'group': 'Code text', 'summary': 's', 'spec': 'x', 'kind': 'code', 'doc': 'd'}"


def test_family_file_adds_rows_and_builds_derived_tables(tmp_path, monkeypatch):
    mod = _reload_with(tmp_path, monkeypatch, {"rows_demo.py": "ROWS = (%s,)\n" % (ROW % "demo_layer_x")})
    assert "demo_layer_x" in mod.NAMES and mod.BY_ID["demo_layer_x"]["kind"] == "code"
    assert "demo_layer_x" in mod.CODE_NAMES and mod.RUN_NAMES.index("demo_layer_x") >= 0


def test_duplicate_id_and_broken_file_are_skipped(tmp_path, monkeypatch):
    first = lc.ROWS[0]["id"]
    mod = _reload_with(tmp_path, monkeypatch, {
        "rows_a.py": "ROWS = (%s, %s)\n" % (ROW % first, ROW % "demo_layer_y"),
        "rows_b.py": "raise RuntimeError('broken family file')\n"})
    assert "demo_layer_y" in mod.NAMES
    assert [r["id"] for r in mod.ROWS].count(first) == 1
    assert mod.BY_ID[first]["label"] != "L"            # the original row wins


def test_real_catalog_has_no_duplicate_ids():
    ids = [r["id"] for r in lc.ROWS]
    assert len(ids) == len(set(ids)) and len(ids) >= 124

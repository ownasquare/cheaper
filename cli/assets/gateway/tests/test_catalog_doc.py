"""The Python checker of the schema-2 model list (spec 006 T012), on the same cases as
cli/test/catalog_doc.test.js, and answer for answer against the Node one."""

import json
import shutil
import subprocess
from pathlib import Path

import catalog_doc

CLI = Path(__file__).resolve().parents[3]
CASES = CLI / "test" / "fixtures" / "catalog" / "cases"
EXPECT = json.loads((CASES / "expect.json").read_text(encoding="utf-8"))
TODAY = "2026-12-24"


def _check(name):
    e = EXPECT["documents"][name]
    previous = (CASES / e["previous"]).read_bytes() if "previous" in e else None
    return catalog_doc.validate((CASES / name).read_bytes(), previous, e["now"])


def _calls():
    return catalog_doc.validate((CASES / "good-calls.json").read_bytes(), None, TODAY)["doc"]


def test_every_document_in_the_shared_folder_gets_its_verdict_code_and_rule():
    files = sorted(p.name for p in CASES.glob("*.json") if p.name != "expect.json")
    assert files == sorted(EXPECT["documents"]) and len(files) >= 40
    for name in files:
        e, got = EXPECT["documents"][name], _check(name)
        keys = ("ok", "warnings") if e["ok"] else ("ok", "code", "rule")
        assert {k: got.get(k) for k in keys} == {k: e[k] for k in keys}, name


def test_a_document_over_2_mb_is_refused():
    assert catalog_doc.validate(b" " * (catalog_doc.MAX_BYTES + 1), None, TODAY)["code"] == "too_large"


def test_every_lifecycle_case_gets_its_state():
    assert len(EXPECT["lifecycle"]) >= 20
    for c in EXPECT["lifecycle"]:
        assert catalog_doc.lifecycle_state(c["row"], c["day"]) == c["state"], (c["name"], c["day"])


def test_every_stand_in_case_gets_its_answer():
    assert len(EXPECT["standins"]) >= 8
    for c in EXPECT["standins"]:
        doc = _check(c["document"])["doc"]
        assert catalog_doc.usable_targets(doc, c["vendor"], c["day"], c["available"]) == c["answer"], c["name"]


def test_the_14_calls_and_the_further_price_rules():
    assert len(EXPECT["calls"]) == 14 and len(EXPECT["moreCalls"]) >= 15
    doc = _calls()
    for c in EXPECT["calls"] + EXPECT["moreCalls"]:
        got = catalog_doc.price_for(doc, c["call"])
        if "reason" in c:
            assert got == {"ok": False, "reason": c["reason"]}, c["name"]
            continue
        assert got["ok"], (c["name"], got)
        assert abs(got["usd"] - c["usd"]) < 1e-9, (c["name"], got["usd"])
        assert got["url"] == c["url"], c["name"]


NODE = """
const fs=require('fs'),path=require('path');const d=require(process.argv[1]+'/src/catalog_doc');
const C=process.argv[1]+'/test/fixtures/catalog/cases';
const e=JSON.parse(fs.readFileSync(path.join(C,'expect.json')));const b=(n)=>fs.readFileSync(path.join(C,n));
const docs={};for(const [n,x] of Object.entries(e.documents))docs[n]=d.validate(b(n),x.previous?b(x.previous):null,x.now);
const calls=docs['good-calls.json'].doc;
process.stdout.write(JSON.stringify({docs,calls:e.calls.concat(e.moreCalls).map((c)=>d.priceFor(calls,c.call))}));
"""


def _plain(value):
    """Both sides as JSON reads them back, with 3 and 3.0 the same number."""
    return json.loads(json.dumps(value), parse_int=float)


def test_node_and_python_give_the_same_answers_not_only_the_same_verdicts():
    node = shutil.which("node")
    assert node, "node is needed for the parity check"
    out = subprocess.run([node, "-e", NODE, str(CLI)], capture_output=True, text=True, timeout=60, check=True)
    theirs = json.loads(out.stdout, parse_int=float)
    mine = {name: _check(name) for name in EXPECT["documents"]}
    assert len(mine) >= 40
    for name, got in mine.items():
        assert _plain(got) == theirs["docs"][name], name
    doc = _calls()
    answers = [catalog_doc.price_for(doc, c["call"]) for c in EXPECT["calls"] + EXPECT["moreCalls"]]
    for got, node_got, c in zip(answers, theirs["calls"], EXPECT["calls"] + EXPECT["moreCalls"]):
        assert got.keys() == node_got.keys(), c["name"]
        for key, value in got.items():
            if key == "usd":
                assert abs(value - node_got[key]) < 1e-9, c["name"]
            else:
                assert value == node_got[key], (c["name"], key)

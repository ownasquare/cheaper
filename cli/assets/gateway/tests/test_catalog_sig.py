"""The Python half of the signature check, on the same cases as cli/test/catalog_sig.test.js."""

import json
from pathlib import Path

import catalog_sig

FIXTURES = json.loads((Path(__file__).resolve().parents[3] / "test" / "fixtures" / "catalog" / "sig"
                       / "cases.json").read_text(encoding="utf-8"))


def test_every_shared_signature_case_gets_its_code():
    assert len(FIXTURES["cases"]) >= 25
    for case in FIXTURES["cases"]:
        got = catalog_sig.verify_envelope(case["envelope"].encode("utf-8"), FIXTURES["keys"],
                                          case.get("revoked", ()))
        assert got["ok"] is bool(case.get("ok")), (case["name"], got.get("code"))
        if not case.get("ok"):
            assert got["code"] == case["code"], case["name"]
            continue
        assert got["signers"] == case["signers"], case["name"]
        ended = catalog_sig.ended_keys(json.loads(got["payload"]).get("revokes"), got["signers"])
        assert ended["ended"] == case.get("ended", []), case["name"]
        assert ended["ignored"] == case.get("ignored", []), case["name"]


def test_deep_and_oversized_envelopes_are_refused():
    deep = ("[" * 100000 + "]" * 100000).encode()
    assert catalog_sig.verify_envelope(deep, FIXTURES["keys"])["code"] == "bad_envelope"
    big = b" " * (catalog_sig.MAX_BYTES + 1)
    assert catalog_sig.verify_envelope(big, FIXTURES["keys"])["code"] == "too_large"


def test_the_built_in_key_set_is_empty_until_the_owner_makes_keys():
    assert catalog_sig.PUBLIC_KEYS == {}
    good = next(c for c in FIXTURES["cases"] if c["name"] == "good")
    assert catalog_sig.verify_envelope(good["envelope"].encode())["code"] == "unknown_key"

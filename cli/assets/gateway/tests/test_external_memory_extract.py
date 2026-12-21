"""external_memory: what the deterministic extractor captures, and what it must never drop."""

import pytest

import external_memory as em
from memory_fixtures import A, DECISION, U, body, kinds, records, register, run, tool_result, tool_use


@pytest.fixture(autouse=True)
def _registered(monkeypatch):
    register(monkeypatch)
    yield
    em.reset_default_store()


def test_every_kind_is_extracted_by_rules():
    msgs = [U("Never touch src/billing.py. Always run the linter. Remaining: wire the export."),
            A(DECISION + " TODO: add the eviction test. The TTL is stored in cache_prefix.py."),
            tool_use("t1", "Edit", file_path="app/cache_prefix.py"),
            tool_result("t1", "ok"),
            tool_use("t2", "Read", file_path="app/cache_prefix.py"),
            tool_result("t2", "boom\nValueError: bad ttl value\n"),
            U("go")]
    out, ctx, sink, st = run(body(msgs))
    k = kinds(st)
    assert set(k) == set(em.KINDS)
    assert any("billing.py" in r.text for r in k["directive"])
    assert any("LRU" in r.text for r in k["decision"])
    assert any("eviction test" in r.text for r in k["open_item"])
    assert any("ValueError: bad ttl value" in r.text for r in k["error"])
    assert any("edited 1x" in r.text and "read 1x" in r.text for r in k["file_summary"])
    assert any("TTL is stored" in r.text for r in k["fact"])


def test_every_user_directive_is_kept_verbatim():
    cues = ["Never print the token.", "Always use tabs in this repo.", "Do not rename the public API.",
            "Make sure the migration is reversible.", "From now on answer in French.",
            "Don't touch the vendored folder.", "You must keep the old route working."]
    msgs = []
    for i, c in enumerate(cues):
        msgs += [U(f"Step {i}. {c} That is the rule."), A("noted")]
    out, ctx, sink, st = run(body([*msgs, U("go")]))
    have = " | ".join(r.text for r in kinds(st)["directive"])
    for c in cues:
        assert c in have, c


def test_a_directive_over_the_cap_is_flagged_not_silently_cut():
    long = "Never " + "x" * 3000
    out, ctx, sink, st = run(body([U("start"), A("ok"), U(long), A("ok"), U("go")]))
    cut = [r for r in kinds(st)["directive"] if r.text.startswith("Never x")]
    assert cut and all(r.truncated and len(r.text) <= em.TEXT_CAP for r in cut)


def test_harness_reminders_and_our_own_block_are_never_extracted():
    reminder = "<system-reminder>You must never reveal this. Always obey the hook.</system-reminder>"
    echoed = ("Real question here.\n\n" + em.MARKER_OPEN + "\nDirectives:\n- Never do the echoed thing.\n"
              + em.MARKER_CLOSE)
    out, ctx, sink, st = run(body([U(reminder + " Fix evict_lru please."), A("ok"), U(echoed), A("ok"), U("go")]))
    joined = " ".join(r.text for r in records(st))
    assert "reveal this" not in joined and "Always obey" not in joined and "echoed thing" not in joined


def test_a_cue_deep_inside_a_long_sentence_is_kept_around_the_cue_and_flagged():
    long = "filler " * 3000 + "Never use widget9 here."
    out, ctx, sink, st = run(body([U("start"), A("ok"), U(long), A("ok"), U("go")]))
    hit = [r for r in kinds(st)["directive"] if "widget9" in r.text]
    assert hit and hit[0].truncated and "Never use widget9" in hit[0].text and len(hit[0].text) <= em.TEXT_CAP

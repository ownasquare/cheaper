"""Shared builders for the external_memory tests.

The layer is not registered in `layer_kit.LAYERS` on `origin/dev` (registration is a separate patch:
four tests elsewhere pin that tuple), so `register` adds it for one test. One test pins the
unregistered case, because that is the shipped state.
"""

import re

import external_memory as em
import layer_kit as lk

ON = {"CHEAPER_LAYER_EXTERNAL_MEMORY": "on"}
SHADOW = {"CHEAPER_LAYER_EXTERNAL_MEMORY": "shadow"}
RATIO = 0.05            # Opus 5.5 / Sonnet 5.5 cache-read over fresh-input price


def register(monkeypatch):
    if em.NAME not in lk.LAYERS:
        monkeypatch.setattr(lk, "LAYERS", lk.LAYERS + (em.NAME,))
    em.reset_default_store()


def U(t):
    return {"role": "user", "content": t}


def A(t):
    return {"role": "assistant", "content": t}


def tool_use(i, name="Read", **inp):
    return {"role": "assistant", "content": [{"type": "tool_use", "id": i, "name": name, "input": inp}]}


def tool_result(i, text, is_error=False):
    b = {"type": "tool_result", "tool_use_id": i, "content": text}
    if is_error:
        b["is_error"] = True
    return {"role": "user", "content": [b]}


def body(msgs, **kw):
    b = {"model": "claude-opus-5-5", "max_tokens": 1024, "messages": list(msgs)}
    b.update(kw)
    return b


def run(b, env=ON, session="sess-1", store=None, **kw):
    sink = lk.MemorySink()
    st = store if store is not None else em.RamStore()
    out, ctx = em.pre_forward(b, env=env, session=session, sink=sink, store=st, read_over_in=RATIO, **kw)
    return out, ctx, sink, st


def last_event(sink):
    return sink.events[-1]


def memory_block(out):
    last = out["messages"][-1]["content"]
    text = last if isinstance(last, str) else "\n".join(
        b.get("text", "") for b in last if isinstance(b, dict) and b.get("type") == "text")
    m = re.search(r"<cheaper-memory.*?</cheaper-memory>", text, re.S)
    return m.group(0) if m else None


def records(st, session="sess-1"):
    return list(st.state(em.session_key(session, {}, allow_anchor=False)[0]).records.values())


def kinds(st, session="sess-1"):
    out = {}
    for r in records(st, session):
        out.setdefault(r.kind, []).append(r)
    return out


DECISION = "I decided to use an LRU in cache_prefix.py, in the function evict_lru, with a 5 minute TTL."
EARLY = [U("We are tuning the prefix cache. Never touch src/billing.py."), A(DECISION)]
CHATTER = [U("ok"), A("understood"), U("next"), A("done"), U("and one more thing about colours"),
           A("colours are fine")]


def compacted(last_text):
    """What a client sends after it compacted its own history: a summary stands in for the turns."""
    return body([U("[summary of the earlier work]"), A("noted"), *CHATTER[-2:], U(last_text)])

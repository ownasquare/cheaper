"""Request builders and a fresh-state fixture body shared by the query_rewrite tests. Not a test module."""

import layer_kit as lk
import query_rewrite as qr

ON = {"CHEAPER_LAYER_REWRITE": "on"}
SHADOW = {"CHEAPER_LAYER_REWRITE": "shadow"}
MEMO = qr.Memo()
REAL_DEFAULT_MEMO = qr.default_memo


def _no_default_memo(env=None):
    raise AssertionError("a test reached the process-wide memo, which is a file under ~/.cheaper")


def reset(monkeypatch):
    """Register the layer's name (the wiring change does it for real), start from empty state and
    make it impossible for a test to touch the real memo file by accident."""
    global MEMO
    if "rewrite" not in lk.LAYERS:
        monkeypatch.setattr(lk, "LAYERS", lk.LAYERS + ("rewrite",))
    qr.reset_default()
    monkeypatch.setattr(qr, "default_memo", _no_default_memo)
    MEMO = qr.Memo()


def chatty(i, n=8):
    """About 1,200 characters of filler-laden prose with one number per line."""
    return "\n".join(
        f"I was wondering if you could please basically take a look at section {i}.{k} of the report, "
        f"in order to check that the totals really do not change." for k in range(n))


def user(text):
    return {"role": "user", "content": [{"type": "text", "text": text}]}


def asst(text="ok"):
    return {"role": "assistant", "content": [{"type": "text", "text": text}]}


def body(*msgs, **kw):
    return {"model": "claude-sonnet-5-5", "max_tokens": 64, "messages": list(msgs), **kw}


def run(b, env=ON, memo=None, headers=None, session="", sink=None):
    return qr.pre_forward(b, headers=headers or {}, session=session, env=env, sink=sink,
                          memo=memo if memo is not None else MEMO)

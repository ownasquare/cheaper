"""Builders shared by the nonllm_compress tests: a tool-using conversation and big outputs."""

import nonllm_compress as nc

UNCHECKED_MODEL = "claude-opus-4-8"          # a model that does not run the thinking prefix check
CHECKED_MODEL = "claude-opus-5-5"            # one that does
CANARY = "ZQX-CANARY-7731"                   # text that must never be stored by the layer


def big(n=600, tag="row", error_at=None):
    """A long, line-oriented output (about 18k characters at the default size)."""
    lines = [f"{tag} {i:04d} some filler text for a log line" for i in range(n)]
    if error_at is not None:
        lines[error_at] = f"{tag} {error_at:04d} ERROR: something failed {CANARY}"
    return "\n".join(lines)


def step(tid, name="Bash", inp=None, text=None, **result_extra):
    """One tool round: the assistant's tool_use and the user's tool_result."""
    inp = inp if inp is not None else {"command": f"cmd-{tid}"}
    return [
        {"role": "assistant", "content": [{"type": "tool_use", "id": tid, "name": name, "input": inp}]},
        {"role": "user", "content": [{"type": "tool_result", "tool_use_id": tid,
                                      "content": text if text is not None else big(tag=tid),
                                      **result_extra}]},
    ]


def conv(*steps, model=UNCHECKED_MODEL, **extra):
    msgs = [{"role": "user", "content": "start"}]
    for s in steps:
        msgs += s
    return {"model": model, "max_tokens": 1024, "messages": msgs, **extra}


def fresh_states(monkeypatch):
    """Isolated process state, so one test's decisions never reach another's."""
    on, shadow = nc.State(), nc.State()
    monkeypatch.setattr(nc, "ON_STATE", on)
    monkeypatch.setattr(nc, "SHADOW_STATE", shadow)
    return on, shadow


def result_text(body, mi, bj=0):
    c = body["messages"][mi]["content"][bj]["content"]
    return c if isinstance(c, str) else "\n".join(x["text"] for x in c)

"""Request builders shared by the cache-layer tests. Not a test module."""


def blk(text):
    return {"type": "text", "text": text}


def turns(k, chunk=2500, model="claude-sonnet-5-5", system=None, tools=None):
    """The body a client sends on its (k+1)th call: u0, a0, u1, a1, ..., u_k.

    turns(k + 1) EXTENDS turns(k): every message of the smaller body is, at the same
    position, byte-identical in the larger one, which is what an append-only transcript is.
    """
    msgs = []
    for i in range(k):
        msgs.append({"role": "user", "content": [blk(f"u{i} " + "x" * chunk)]})
        msgs.append({"role": "assistant", "content": [blk(f"a{i} " + "y" * chunk)]})
    msgs.append({"role": "user", "content": [blk(f"u{k} " + "x" * chunk)]})
    body = {"model": model, "max_tokens": 1024, "messages": msgs}
    if system is not None:
        body["system"] = system
    if tools is not None:
        body["tools"] = tools
    return body


def tool(name="lookup"):
    return {"name": name, "description": "d", "input_schema": {"type": "object", "properties": {}}}


def system_blocks(chars=3000):
    return [blk("You are a careful assistant. " + "rule " * (chars // 5))]

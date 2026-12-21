"""substring_hoist: repeated text becomes a pointer defined once inline, and a resent history rewrites byte-identically.

The properties that matter, each with a control that would go red:
  * a repeated path prefix is hoisted, a unique string is not, and the rewrite round-trips (`expand_body`);
  * the rewrite is PREFIX-STABLE: the rewrite of the first k messages is the start of the rewrite of the first k+1,
    including across the message floor, the first definition, a stop and an activation index;
  * credential-shaped and private units get no pointer (each class, plus a benign control that DOES get one);
  * the model's own blocks, `system`, `tools`, signed blocks and `citations` are never touched.
The numbers are estimates (no tokenizer): `test_net_tokens_match_an_independent_recount` recomputes them from the
rewritten text alone.
"""

import json
import random
import re

import pytest

import layer_kit as lk
import substring_hoist as sh

MODEL = "claude-sonnet-5-5"
ROOT = "/Users/dev/Documents/Github/example.com/the-project/.claude/worktrees/a-long-task-name-123456"
ALL = sh.ALL_ZONES
D = sh.DELIM
REMINDER = ("<system-reminder>\nThe task tools have not been used recently. If you are working on tasks that would "
            "benefit from tracking progress, consider using the task list tool to add new tasks and to update task "
            "status. Also consider cleaning up the task list if it has become stale. Only use this if relevant to "
            "the current work. This is just a gentle reminder, ignore it if not applicable.\n</system-reminder>")


def text(s, **kw):
    return {"type": "text", "text": s, **kw}


def result(tid, content):
    return {"type": "tool_result", "tool_use_id": tid, "content": content}


def use(tid, inp=None):
    return {"type": "tool_use", "id": tid, "name": "Read", "input": inp or {"file_path": ROOT + "/src/x.py"}}


def listing(n, start=0, root=ROOT):
    return "\n".join(f"{root}/src/mod_{start + i}.py:{i + 1}: def handler_{start + i}(request): return None"
                     for i in range(n))


def conversation(turns, make=listing, first="Find the handlers."):
    """u0, then per turn an assistant (text + tool_use) and a user (tool_result). Message 2i+2 is a user turn."""
    msgs = [{"role": "user", "content": first}]
    for i in range(turns):
        msgs.append({"role": "assistant", "content": [text(f"Looking, step {i}."), use(f"t{i}")]})
        msgs.append({"role": "user", "content": [result(f"t{i}", make(6, start=6 * i))]})
    return msgs


def body_of(msgs, **kw):
    return {"model": MODEL, "max_tokens": 1024, "messages": msgs, **kw}


def plan(body, zones=ALL, activation=0):
    return sh.plan_rewrite(body, zones=zones, activation=activation)


def texts(body):
    """Every user-visible string of the rewritable kinds, in message order."""
    out = []
    for m in body["messages"]:
        if m.get("role") != "user":
            continue
        c = m["content"]
        if isinstance(c, str):
            out.append(c)
            continue
        for b in c:
            if b.get("type") == "text":
                out.append(b["text"])
            elif b.get("type") == "tool_result":
                tc = b["content"]
                out.extend([tc] if isinstance(tc, str) else [x["text"] for x in tc if x.get("type") == "text"])
    return out


@pytest.fixture(autouse=True)
def _fresh_gate():
    sh.gate().reset()
    yield
    sh.gate().reset()


# ----------------------------------------------------------------------------------- what it hoists

def test_a_repeated_path_prefix_is_hoisted_and_the_rewrite_round_trips():
    body = body_of(conversation(10))
    p = plan(body)
    assert p.changed and p.entries >= 1 and p.net_tok > 0
    out = json.dumps(p.body, ensure_ascii=False)
    assert D + "1=" + ROOT + "/src" + D in out                          # defined once, inline
    assert len(re.findall(D + "1" + D, out)) >= 20                      # then used
    assert out.index(D + "1=") < out.index(D + "1" + D)                 # never used before it is defined
    assert sh.expand_body(p.body) == body                               # lossless


def test_a_unique_string_is_left_intact_and_the_body_is_the_same_object():
    msgs = [{"role": "user", "content": "start"}]
    for i in range(10):
        msgs.append({"role": "assistant", "content": [text("ok")]})
        msgs.append({"role": "user", "content": [result(
            f"t{i}", f"a line that appears exactly once, number {i}: " + "q" * (60 + i) + f" {i * i}")]})
    body = body_of(msgs)
    p = plan(body)
    assert not p.changed and p.body is body and p.entries == 0


def test_a_short_prefix_never_pays_for_its_pointer():
    short = lambda n, start=0: "\n".join(f"cli/assets/gateway/app/mod_{start + i}.py:{i}: x" for i in range(n))
    assert len("cli/assets/gateway/app") < sh.MIN_LEN
    body = body_of(conversation(14, make=short))
    assert not plan(body).changed


def test_a_prefix_above_the_floor_is_hoisted_once_it_has_repeated_enough():
    pre = "/srv/project/with/a/rather/long/dirname"
    assert sh.MIN_LEN <= len(pre) < 45
    mk = lambda n, start=0: "\n".join(f"{pre}/mod_{start + i}.py:{i}: x" for i in range(n))
    assert plan(body_of(conversation(14, make=mk))).changed
    few = lambda n, start=0: mk(2, start)                               # 12 sightings in all: not enough to pay
    assert not plan(body_of(conversation(6, make=few))).changed


def test_no_promotion_happens_before_the_message_floor():
    msgs = conversation(60)[: sh.MIN_MESSAGES]                          # every repeat sits below the floor
    assert not plan(body_of(msgs)).changed


def test_a_repeated_boilerplate_paragraph_in_user_text_is_hoisted_in_the_default_zone():
    msgs = [{"role": "user", "content": "begin"}]
    for i in range(20):
        msgs.append({"role": "assistant", "content": [text(f"done {i}")]})
        extra = ("\n\n" + REMINDER) if i % 3 == 0 else ""
        msgs.append({"role": "user", "content": [text(f"turn {i}: please continue.{extra}")]})
    body = body_of(msgs)
    p = plan(body, zones=sh.DEFAULT_ZONES)
    assert p.changed and p.net_tok > 0 and p.zones["tool_result"]["uses"] == 0
    assert sum(t.count("<system-reminder>") for t in texts(p.body)) <= 2     # once literal, once defined
    assert sh.expand_body(p.body) == body


def test_the_legend_is_written_once_in_the_block_that_holds_the_first_definition():
    p = plan(body_of(conversation(12)))
    with_legend = [t for t in texts(p.body) if t.startswith(sh.LEGEND + "\n")]
    assert len(with_legend) == 1 and D + "1=" in with_legend[0]
    assert sum(t.count(sh.LEGEND) for t in texts(p.body)) == 1


def test_a_whole_duplicate_tool_result_is_not_claimed():
    same = "\n".join(f"{ROOT}/src/mod_{i}.py:{i}: def handler(request): return None" for i in range(8))
    msgs = [{"role": "user", "content": "go"}]
    for i in range(10):
        msgs.append({"role": "assistant", "content": [text("again")]})
        msgs.append({"role": "user", "content": [result(f"t{i}", same if i else same + "\nfirst")]})
    p = plan(body_of(msgs))
    assert p.dup_tok > 0                                                # counted apart ...
    assert not any(D in t for t in texts(p.body))                       # ... and never rewritten


def test_net_tokens_match_an_independent_recount():
    p = plan(body_of(conversation(12)))
    table, uses, defs, gain = {}, 0, 0, 0.0
    for t in texts(p.body):
        t = t[len(sh.LEGEND) + 1:] if t.startswith(sh.LEGEND + "\n") else t
        for m in re.finditer(D + r"(\d+)(?:=([^" + D + r"]*))?" + D, t):
            n, d = int(m.group(1)), m.group(2)
            if d is not None:
                table[n], defs = d, defs + 1
            else:
                uses, gain = uses + 1, gain + len(table[n]) / 4.5 - 4
    cost = 5 * defs + (60 if defs else 0)
    assert uses == sum(z["uses"] for z in p.zones.values()) and defs == p.entries
    assert p.net_tok == int(gain - cost)


# ------------------------------------------------------------------- credential-shaped and private text

SECRET_LINES = [
    ("key", "deploy with sk-abcdefghijklmnopqrstuvwxyz123456 and keep it safe ok"),
    ("jwt", "token eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiIxMjM0NTY3ODkwIn0.abcdEFGHijkl value here"),
    ("bearer", "Authorization: Bearer abcdefghijklmnop1234567890 for the upstream call"),
    ("envline", "export OPENAI_API_KEY=abcd1234efgh5678 # set before running the build"),
    ("assign", 'config: { "password": "hunter2hunter2hunter2", "other": "value here" }'),
    ("email", "contact the maintainer at someone.example@mail.example.org for access please"),
    ("phone", "call the on-call engineer at 415-555-0134 right away before any deploy"),
    ("ssn", "employee record lists 123-45-6789 as the identifier on file for them"),
    ("card", "the saved card number 4242 4242 4242 4242 expires next year ok fine"),
    ("entropy", "payload d41d8cd98f00b204e9800998ecf8427eAbCdEfGhIjKlMnOpQrStUvWxYz0123456789 end"),
]


def repeated_line_body(line, turns=14):
    msgs = [{"role": "user", "content": "start"}]
    for i in range(turns):
        msgs.append({"role": "assistant", "content": [text("ok")]})
        msgs.append({"role": "user", "content": [result(f"t{i}", f"run {i}\n" + "\n".join([line] * 3))]})
    return body_of(msgs)


def test_the_same_shape_without_a_secret_is_hoisted_so_the_exclusions_below_are_not_vacuous():
    p = plan(repeated_line_body("deploy with the standard options and keep it safe ok please now"))
    assert p.changed and p.entries >= 1


@pytest.mark.parametrize("name,line", SECRET_LINES, ids=[n for n, _ in SECRET_LINES])
def test_a_credential_shaped_or_private_repeat_gets_no_pointer(name, line):
    p = plan(repeated_line_body(line))
    assert not p.changed and p.entries == 0
    assert p.skips.get("sensitive:" + name, 0) >= 1                      # named by class, never by text
    assert line not in json.dumps(p.skips)


def test_a_pem_block_is_skipped_whole():
    pem = "-----BEGIN RSA PRIVATE KEY-----\n" + "MIIEpAIBAAKCAQEA" * 6 + "\n-----END RSA PRIVATE KEY-----"
    msgs = [{"role": "user", "content": "start"}]
    for i in range(12):
        msgs.append({"role": "assistant", "content": [text("ok")]})
        msgs.append({"role": "user", "content": [result(f"t{i}", f"run {i}\n{pem}")]})
    p = plan(body_of(msgs))
    assert not p.changed and p.skips.get("pem_block", 0) >= 1

# ------------------------------------------------------------------------------------ prefix stability

def rewritten(body, zones=ALL, act=0):
    return plan(body, zones, act).body["messages"]


def test_the_same_input_always_gives_the_same_output_and_is_never_mutated():
    body = body_of(conversation(12))
    snap = json.dumps(body, sort_keys=True)
    a, b = plan(body), plan(body)
    assert a.changed and json.dumps(a.body, sort_keys=True) == json.dumps(b.body, sort_keys=True)
    assert json.dumps(body, sort_keys=True) == snap


@pytest.mark.parametrize("act", [0, 3])
def test_a_resent_history_rewrites_to_the_same_bytes(act):
    full = conversation(14)
    prev = None
    for k in range(1, len(full) + 1):
        cur = rewritten(body_of(full[:k]), act=act)
        if prev is not None:
            assert cur[: len(prev)] == prev, f"the prefix moved at k={k}"
        prev = cur
    assert plan(body_of(full), activation=act).changed                   # not vacuous: it crossed the floor


def test_a_session_switched_on_mid_stream_leaves_everything_already_sent_literal():
    full = conversation(14)
    p = plan(body_of(full), activation=15)
    assert p.changed and p.body["messages"][:15] == full[:15]

def random_session(seed):
    rnd = random.Random(seed)
    roots = [ROOT, ROOT + "/other", "/srv/project/with/a/rather/long/dirname"]
    msgs = [{"role": "user", "content": "start " + str(seed)}]
    for i in range(rnd.randint(8, 18)):
        msgs.append({"role": "assistant", "content": [text(f"step {i}")]})
        kind = rnd.choice(["list", "list", "reminder", "prose", "secret", "dup"])
        if kind == "list":
            blk = result(f"t{i}", listing(rnd.randint(3, 9), start=i * 10, root=rnd.choice(roots)))
        elif kind == "reminder":
            blk = text(f"turn {i}\n\n{REMINDER}")
        elif kind == "prose":
            words = " ".join(rnd.choice(["alpha", "beta", "gamma", "delta"]) for _ in range(30))
            blk = text(f"unique prose number {i}: " + words)
        elif kind == "secret":
            blk = result(f"t{i}", f"run {i}\n" + SECRET_LINES[rnd.randrange(len(SECRET_LINES))][1])
        else:
            blk = result(f"t{i}", "the same output as before, repeated verbatim on purpose, again and again")
        msgs.append({"role": "user", "content": [blk]})
    return msgs


def test_random_sessions_are_prefix_stable_and_lossless():
    changed = 0
    for seed in range(40):
        full = random_session(seed)
        prev = None
        for k in range(1, len(full) + 1):
            p = plan(body_of(full[:k]))
            if prev is not None:
                assert p.body["messages"][: len(prev)] == prev, (seed, k)
            prev = p.body["messages"]
            assert sh.expand_body(p.body) == body_of(full[:k]), (seed, k)
        changed += plan(body_of(full)).changed
    assert changed >= 10                                                 # the sessions did exercise the rewrite

def test_a_delimiter_in_the_clients_text_stops_the_rewrite_from_that_block_on():
    msgs = conversation(14)
    msgs[12]["content"].append(text("see section " + D + "3 of the contract"))
    p = plan(body_of(msgs))
    assert p.stopped == "collision" and p.stopped_at == 12
    assert p.body["messages"][13:] == msgs[13:]                          # later blocks stay literal
    head = plan(body_of(msgs[:12])).body["messages"]
    assert p.body["messages"][:12] == head                               # earlier blocks keep their rewrite
    assert any(D + "1=" in t for t in texts({"messages": head}))         # and there was one to keep


def test_a_pointer_copied_into_a_tool_call_stops_the_rewrite():
    msgs = conversation(14)
    msgs[9]["content"][1] = use("t3", {"file_path": D + "1" + D + "/src/mod_3.py"})
    p = plan(body_of(msgs))
    assert p.stopped == "collision" and p.stopped_at == 9
    assert p.body["messages"][10:] == msgs[10:]
    assert p.body["messages"][:9] == plan(body_of(msgs[:9])).body["messages"]


def test_the_char_budget_stops_the_rewrite_at_a_block_and_stays_prefix_stable(monkeypatch):
    monkeypatch.setattr(sh, "CHAR_BUDGET", 6000)
    full = conversation(14)
    prev = None
    for k in range(1, len(full) + 1):
        p = plan(body_of(full[:k]))
        if prev is not None:
            assert p.body["messages"][: len(prev)] == prev, k
        prev = p.body["messages"]
    assert p.stopped == "budget" and p.chars <= 6000

# --------------------------------------------------------------------------------- zones and what is never touched

def test_the_quoted_zone_is_untouched_unless_it_is_named():
    body = body_of(conversation(12))
    only_text = plan(body, zones=("text",))
    assert not only_text.changed and only_text.body is body
    assert plan(body, zones=("tool_result",)).changed
    assert sh.zones_from_env({}) == ("text",) and sh.zones_from_env({sh.ENV_ZONES: "nonsense"}) == ("text",)
    assert sh.zones_from_env({sh.ENV_ZONES: "text, tool_result"}) == ("text", "tool_result")


def test_only_user_text_and_tool_result_text_are_ever_rewritten():
    cc = {"type": "ephemeral"}
    msgs = [{"role": "user", "content": "begin"}]
    for i in range(10):
        msgs.append({"role": "assistant", "content": [
            text(f"turn {i}\n\n{REMINDER}"),
            {"type": "thinking", "thinking": REMINDER, "signature": f"sig{i}"},
            use(f"t{i}", {"file_path": ROOT + "/src/x.py", "note": REMINDER})]})
        msgs.append({"role": "user", "content": [
            result(f"t{i}", listing(6, 6 * i)),
            {"type": "image", "source": {"type": "base64", "media_type": "image/png", "data": "AAAA"}},
            text(f"cited {i}\n\n{REMINDER}", citations=[{"type": "char_location", "cited_text": "x"}]),
            text(f"turn {i}\n\n{REMINDER}", cache_control=cc)]})
    body = body_of(msgs, system=[text(REMINDER * 3)],
                   tools=[{"name": "Read", "description": REMINDER, "input_schema": {}}])
    snap = json.dumps(body, sort_keys=True)
    p = plan(body)
    assert p.changed and json.dumps(body, sort_keys=True) == snap
    assert p.body["system"] is body["system"] and p.body["tools"] is body["tools"]
    for i, m in enumerate(msgs):
        if m["role"] == "assistant":
            assert p.body["messages"][i] is m                            # model text, signed thinking, tool_use
    last, orig = p.body["messages"][-1]["content"], msgs[-1]["content"]
    assert last[1] is orig[1] and last[2] is orig[2]                     # image, and text with citations
    assert last[3]["cache_control"] == cc and last[3]["text"] != orig[3]["text"]   # rewritten, marker kept

# ------------------------------------------------------------------------------------------ the seam

ON = {"CHEAPER_LAYER_SUBSTRING_HOIST": "on", sh.ENV_ZONES: "text,tool_result"}
SHADOW = {"CHEAPER_LAYER_SUBSTRING_HOIST": "shadow", sh.ENV_ZONES: "text,tool_result"}


def run(body, env=ON, headers=None, session="s1", **kw):
    sink = lk.MemorySink()
    out, ctx = sh.pre_forward(body, session=session, env=env, headers=headers, sink=sink, **kw)
    return out, ctx, sink


def warm(session="s1", env=ON):
    """A session the gateway sees from its first message starts at activation 0."""
    sh.pre_forward(body_of([{"role": "user", "content": "hi"}]), session=session, env=env)


def test_off_by_default_returns_the_callers_own_object_and_no_context():
    body = body_of(conversation(12))
    out, ctx, sink = run(body, env={})
    assert out is body and ctx is None and sink.events == []


def test_on_rewrites_and_says_so_without_touching_the_callers_body():
    body = body_of(conversation(12))
    warm()
    out, ctx, sink = run(body)
    assert out is not body and ctx.applied and sh.expand_body(out) == body
    assert body["messages"] == conversation(12)
    ev = sink.events[-1]
    assert (ev.layer, ev.action, ev.applied) == ("substring_hoist", "apply", True)
    assert ev.est_basis == sh.BASIS and ev.est_tokens_avoided == ctx.plan.net_tok


def test_shadow_changes_nothing_and_reports_the_ceiling_per_zone_as_counts_only():
    body = body_of(conversation(12))
    warm(env=SHADOW)
    out, ctx, sink = run(body, env=SHADOW)
    ev = sink.events[-1]
    assert out is body and not ctx.applied and ev.action == "shadow"
    assert ev.detail["ceiling"]["tool_result"]["uses"] > 0 and ev.detail["ceiling_net_tok"] > 0
    assert "src/mod" not in json.dumps(ev.detail) and ROOT not in json.dumps(ev.detail)


def test_shadow_in_the_default_zone_still_measures_what_the_quoted_zone_would_add():
    env = {"CHEAPER_LAYER_SUBSTRING_HOIST": "shadow"}
    warm(env=env)
    out, _, sink = run(body_of(conversation(12)), env=env)
    d = sink.events[-1].detail
    assert d["zones"] == ["text"] and d["net_tok"] == 0 and d["ceiling"]["tool_result"]["uses"] > 0


def test_the_kill_switches_each_turn_it_off():
    body = body_of(conversation(12))
    warm()
    assert run(body, env={**ON, "CHEAPER_LAYERS_DISABLE": "1"})[0] is body
    for hdr in ("all", "substring_hoist", "hoist,substring_hoist", "budget, substring_hoist"):
        assert run(body, headers={"x-cheaper-layers-off": hdr})[0] is body, hdr
    assert run(body, headers={"x-cheaper-layers-off": "hoist"})[0] is not body      # another layer's name
    out, _, sink = run(body, headers={"x-cheaper-literal": "1"})
    assert out is body and sink.events[-1].action == "skip:literal"


@pytest.mark.parametrize("kw,reason", [({"session": ""}, "no_session"), ({"provider": "openai"}, "provider")])
def test_ineligible_requests_are_skipped_by_name(kw, reason):
    body = body_of(conversation(12))
    out, _, sink = run(body, **kw)
    assert out is body and sink.events[-1].action == "skip:" + reason


def test_a_body_that_is_not_a_messages_request_is_returned_untouched():
    for bad in (None, "x", [], {"model": "m"}, {"model": "m", "messages": "no"}, {"messages": []}):
        out, _, _ = run(bad)
        assert out is bad


def test_a_fault_inside_the_pass_leaves_the_body_alone_and_is_noted(monkeypatch):
    def boom(*a, **k):
        raise RuntimeError("boom")
    body = body_of(conversation(12))
    warm()
    monkeypatch.setattr(sh, "plan_rewrite", boom)
    out, ctx, sink = run(body)
    assert out is body and not ctx.applied and sink.events[-1].action == "skip:error:RuntimeError"


def test_provider_side_clearing_drops_the_quoted_zone():
    body = body_of(conversation(12), context_management={"edits": [{"type": "clear_tool_uses_20250919"}]})
    warm()
    assert run(body)[0] is body                                          # only the quoted zone had anything
    only = {**ON, sh.ENV_ZONES: "tool_result"}
    assert run(body, env=only)[2].events[-1].action == "skip:trim_active"


# ------------------------------------------------------------------------------------------- the ledger

def recorder():
    rows = []

    def rec(layer, **kw):
        rows.append((layer, kw))
    return rows, rec


USAGE = {"status": 200, "usage_source": "body", "request_id": "req-1"}


def test_on_writes_one_ledger_row_valued_at_cache_read_with_its_basis():
    rows, rec = recorder()
    warm()
    _, ctx, sink = run(body_of(conversation(12)), record_event=rec, model=MODEL)
    sh.post_usage(ctx, USAGE, sink=sink)
    (layer, kw), = rows
    assert layer == "substring_hoist" and kw["tokens_spent"] == 0
    assert kw["tokens_avoided"] == ctx.plan.net_tok and kw["tokens_avoided"] > 0
    assert (kw["token_class"], kw["basis"], kw["request_id"]) == ("cache_read", sh.BASIS, "req-1")
    assert kw["model"] == MODEL and kw["session"] == "s1" and kw["detail"]["status"] == "applied"
    assert ROOT not in json.dumps(kw["detail"])


def test_a_shadow_request_that_would_have_hoisted_writes_a_zero_saving_row():
    rows, rec = recorder()
    warm(env=SHADOW)
    _, ctx, sink = run(body_of(conversation(12)), env=SHADOW, record_event=rec, model=MODEL)
    sh.post_usage(ctx, USAGE, sink=sink)
    (_, kw), = rows
    assert kw["tokens_avoided"] == 0 and kw["tokens_spent"] == 0 and kw["basis"] == sh.BASIS + ":shadow"
    assert kw["detail"]["status"] == "would_apply" and kw["detail"]["ceiling_net_tok"] > 0
    assert len(json.dumps(kw["detail"], sort_keys=True, separators=(",", ":"))) < 1500   # the ledger keeps 2000
    rows.clear()                                                          # nothing to hoist: no row at all
    _, ctx2, sink2 = run(body_of([{"role": "user", "content": "short"}]), env=SHADOW, record_event=rec)
    sh.post_usage(ctx2, USAGE, sink=sink2)
    assert rows == []


@pytest.mark.parametrize("usage", [{"status": 200, "usage_source": "estimate"},
                                   {"status": 529, "usage_source": "body"}, None, "x"])
def test_usage_the_provider_did_not_report_writes_no_row(usage):
    rows, rec = recorder()
    warm()
    _, ctx, sink = run(body_of(conversation(12)), record_event=rec)
    sh.post_usage(ctx, usage, sink=sink)
    sh.post_usage(None, USAGE)
    assert rows == [] and sink.events[-1].action == "usage_unreported"


def test_a_net_loss_is_written_as_tokens_spent_never_as_a_negative():
    rows, rec = recorder()
    loss = sh.Plan(None, True, {}, {}, None, None, 1, 10, 0.0, 0.0, 30.0, -30)
    sh.post_usage(sh.Ctx("on", True, "s", loss, MODEL, rec, {}), USAGE)
    assert rows[0][1]["tokens_avoided"] == 0 and rows[0][1]["tokens_spent"] == 30
    zero = sh.Plan(None, True, {}, {}, None, None, 0, 0, 0.0, 0.0, 0.0, 0)
    sh.post_usage(sh.Ctx("on", True, "s", zero, MODEL, rec, {}), USAGE)
    assert len(rows) == 1                                                 # a row of zeros says nothing


def test_a_failing_ledger_write_is_swallowed_and_noted():
    def boom(*a, **k):
        raise OSError("database is locked")
    warm()
    _, ctx, sink = run(body_of(conversation(12)), record_event=boom)
    sh.post_usage(ctx, USAGE, sink=sink)
    assert sink.events[-1].action == "record_error"


def test_the_real_ledger_prices_the_row_and_a_replay_does_not_double_it(tmp_path):
    from metrics import Metrics
    m = Metrics(str(tmp_path / "metrics.db"))
    warm()
    _, ctx, sink = run(body_of(conversation(12)), record_event=m.record_layer_event, model="claude-opus-4-8")
    sh.post_usage(ctx, USAGE, sink=sink)
    sh.post_usage(ctx, USAGE, sink=sink)
    row = m.layer_summary()["layers"]["substring_hoist"]
    assert row["events"] == 1 and row["tokens_avoided"] == ctx.plan.net_tok
    assert row["dollars_avoided"] and row["dollars_avoided"] > 0


def test_fold_shadow_details_adds_counts_without_any_text():
    details = []
    for s in ("a", "b"):
        warm(session=s, env=SHADOW)
        details.append(run(body_of(conversation(12)), env=SHADOW, session=s)[1].detail)
    out = sh.fold_shadow_details(details + [{"junk": 1}, None])
    assert out["requests"] == 2 and out["would_apply"] == 2 and out["unreadable"] == 2
    assert out["ceiling_net_tok"] == 2 * details[0]["ceiling_net_tok"] > 0
    assert out["zones"]["tool_result"]["uses"] == 2 * details[0]["ceiling"]["tool_result"]["uses"]


# ------------------------------------------------------------------------------------- gate and latency

def test_a_session_first_seen_mid_stream_is_activated_at_its_current_length():
    g = sh.SessionGate()
    assert g.activation("new", 1) == 0 and g.activation("new", 40) == 0           # remembered
    assert g.activation("old", 40) == 40 and g.activation("old", 60) == 40


def test_the_gate_is_bounded():
    g = sh.SessionGate(max_sessions=3)
    for i in range(10):
        g.activation(f"s{i}", 1)
    assert len(g) == 3


def test_switching_on_mid_session_through_the_seam_does_not_move_a_warm_prefix():
    full = conversation(14)
    first = body_of(full[:21])                                            # first seen with 21 messages
    out, _, _ = run(first, session="late")
    assert out is first                                                   # nothing rewritable yet
    nxt, _, _ = run(body_of(full), session="late")
    assert nxt["messages"][:21] == full[:21] and nxt["messages"][21:] != full[21:]


def test_added_latency_stays_inside_the_budget_on_a_large_request():
    body = body_of(conversation(48, make=lambda n, start=0: listing(48, start)))
    chars = sum(len(t) for t in texts(body))
    assert 300_000 < chars < sh.CHAR_BUDGET
    warm(env=SHADOW)
    times = []
    for _ in range(7):
        with lk.timed() as t:
            run(body, env=SHADOW)
        times.append(t.ms)
    assert lk.p95(times) < lk.LATENCY_BUDGET_MS, times


def test_the_mutation_table_still_matches_the_source_and_these_tests():
    import importlib.util
    import os
    path = os.path.join(os.path.dirname(__file__), "..", "..", "..", "..", "scripts", "substring_hoist_mutations.py")
    if not os.path.exists(path):
        pytest.skip("only meaningful inside the repository (the mutation driver copies this file alone)")
    spec = importlib.util.spec_from_file_location("sh_mutations", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    src = open(sh.__file__, encoding="utf-8").read()
    names = [n for n in globals() if n.startswith("test_")]
    assert len(mod.MUTANTS) >= 15
    for name, old, new, expected in mod.MUTANTS:
        assert src.count(old) == 1 and new != old, name
        for frag in expected:
            assert any(frag in n for n in names), (name, frag)


def test_the_ceiling_script_measures_its_synthetic_fixtures_and_labels_the_zones_apart():
    import importlib.util
    import os
    path = os.path.join(os.path.dirname(__file__), "..", "..", "..", "..", "scripts", "substring_hoist_ceiling.py")
    if not os.path.exists(path):
        pytest.skip("only meaningful inside the repository")
    spec = importlib.util.spec_from_file_location("sh_ceiling", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    assert mod.absolutize("cli/a.py:1\nnot a path\ndocs/b.md", "/r/") == "/r/cli/a.py:1\nnot a path\n/r/docs/b.md"
    r = mod.measure(mod.fx_reminder())                                    # synthetic, no git needed
    assert r["text"]["net_tok"] > 0 and r["tool_result_added"] == 0 and r["share_all"] > 0
    q = mod.measure(mod.fx_tests(["a/b/test_x.py", "a/b/test_y.py"]))     # nothing above the length floor
    assert q["entries"] == 0 and q["net_all_tok"] == 0


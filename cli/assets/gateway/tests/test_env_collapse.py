"""Known-answer tests for ``app/env_collapse.py``: one fixture per verdict, exact-span edits, the kill switches and
the never-raise contract. Every expected number is worked out by hand in a comment beside it.
"""
import ast
import json

import pytest

import env_collapse as ec
from ci_budget import latency_budget_ms
import layer_kit as lk


def verdicts(src, min_uses=ec.MIN_USES):
    return [g.verdict for g in ec.analyze(src, min_uses=min_uses)[1]]


def three(lookup, first=None):
    """A function whose body holds `lookup` three times; `first` replaces the first statement."""
    return "import os\n\ndef f(x):\n" + (first or f"    a = {lookup}\n") + f"    b = {lookup}\n    c = {lookup}\n"


def test_lookup_forms_and_their_keys():
    def of(code):
        return ec.lookup_of(ast.parse(code).body[0].value)
    assert of('os.environ["K"]') == ("sub", "K")
    assert of('os.environ.get("K")') == ("get", "K")
    assert of('os.environ.get("K", "d")') == ("get", "K")
    assert of('os.getenv("K")') == ("getenv", "K")
    assert of('environ["K"]') == ("alias", "K") and of('getenv("K")') == ("alias", "K")
    assert of("os.environ[name]") == ("sub", None)                  # a dynamic key cannot be grouped
    assert of('os.getenv("K", default="d")') == ("getenv", None)    # a keyword argument is not a plain lookup
    assert of('os.environ.get("K", "d", "x")') == ("get", None)
    assert of('os.path.get("K")') is None and of('d["K"]') is None
    assert ec.lookup_of(ast.parse('os.environ["K"] = 1').body[0].targets[0]) is None   # a Store is a write


def test_the_spec_threshold_of_three_and_a_single_lookup_left_intact():
    two = "import os\n\ndef f():\n    a = os.environ['K']\n    b = os.environ['K']\n"
    assert verdicts(two) == [] and ec.collapse(two)[0] == two
    assert verdicts(two, min_uses=2) == ["ok_bound"]               # reported for the break-even study, never planned
    one = "import os\n\ndef f():\n    return os.environ['K']\n"
    assert ec.collapse(one)[0] == one
    assert verdicts(three('os.environ["K"]')) == ["ok_bound"]


def test_different_call_shapes_are_different_groups():
    src = "import os\n\ndef f():\n    a = os.environ.get('K')\n    b = os.environ.get('K', 'd')\n    c = os.environ['K']\n"
    assert verdicts(src) == [] and verdicts(src, min_uses=1) == ["ok_bound", "ok_bound", "ok_bound"]


def test_ok_bound_replaces_later_lookups_with_the_existing_name_and_adds_no_line():
    src = ("import os\n\ndef f():\n    token = os.environ[\"API_TOKEN\"]\n"
           "    a = os.environ[\"API_TOKEN\"] + 'x'  # kept\n    return token, a, os.environ[\"API_TOKEN\"]\n")
    out, m = ec.collapse(src)
    assert out == ("import os\n\ndef f():\n    token = os.environ[\"API_TOKEN\"]\n"
                   "    a = token + 'x'  # kept\n    return token, a, token\n")
    # two lookups of 23 characters become `token` (5): 2 * 18 = 36; no line is added; two existing lines change
    assert (m.saved_chars, m.lines_added, m.lines_changed, m.collapsible) == (36, 0, 2, 1)


def test_a_name_bound_twice_is_not_trusted_so_a_new_line_is_used():
    src = "import os\n\ndef f(x):\n    t = os.environ['K']\n    t = x\n    a = os.environ['K']\n    b = os.environ['K']\n"
    assert verdicts(src) == ["ok_new_line"]


def test_ok_new_line_inserts_one_line_before_the_statement_that_holds_the_first_use():
    src = ("import os\n\ndef f(x):\n    if os.environ.get(\"API_URL\"):\n        return os.environ.get(\"API_URL\")\n"
           "    return os.environ.get(\"API_URL\")\n")
    out, m = ec.collapse(src)
    assert out == ("import os\n\ndef f(x):\n    api_url = os.environ.get(\"API_URL\")\n    if api_url:\n"
                   "        return api_url\n    return api_url\n")
    # three lookups of 25 characters become `api_url` (7): 3 * 18 = 54 removed; the new line costs 4+7+3+25+1 = 40
    assert (m.saved_chars, m.lines_added, m.lines_changed) == (14, 1, 3)
    assert ec.collapse(out)[0] == out                              # idempotent: one lookup is left


L = 'os.environ["K"]'
REFUSED = {
    "alias_form": "from os import environ\n\ndef f():\n    return environ['K'], environ['K'], environ['K']\n",
    "multi_scope": ("import os\n\ndef f():\n    a = os.environ['K']\n    b = os.environ['K']\n"
                    "    def g():\n        return os.environ['K']\n    return a, b, g\n"),
    "fstring_use": f"import os\n\ndef f():\n    a = {L}\n    b = f\"{{os.environ['K']}}\"\n    return a, b, {L}\n",
    "non_literal_default": three("os.environ.get('K', compute())"),
    "multiline_lookup": ("import os\n\ndef f():\n    a = os.environ.get(\n        'K')\n"
                         "    b = os.environ.get('K')\n    c = os.environ.get('K')\n"),
    "inline_statement": f"import os\n\ndef f():\n    a = 1; print({L})\n    b = {L}\n    c = {L}\n",
    "name_collision": f"import os\n\ndef f(k, k_):\n    print({L})\n    b = {L}\n    c = {L}\n",
    "conditional_first_use": f"import os\n\ndef f(x):\n    if x:\n        a = {L}\n    b = {L}\n    c = {L}\n",
}


@pytest.mark.parametrize("verdict", sorted(REFUSED))
def test_each_refusal_is_named_and_leaves_the_text_alone(verdict):
    assert verdicts(REFUSED[verdict]) == [verdict]
    assert ec.collapse(REFUSED[verdict])[0] == REFUSED[verdict]


@pytest.mark.parametrize("first", [f"    a = x or {L}\n", f"    a = 1 if x else {L}\n", f"    a = x < 1 < {L}\n"])
def test_a_first_use_that_may_not_run_cannot_take_the_new_line(first):
    assert verdicts(three(L, first=first)) == ["conditional_first_use"]


def test_a_lookup_inside_a_lambda_or_comprehension_is_a_second_scope():
    assert verdicts(three(L, first=f"    a = lambda: {L}\n")) == ["multi_scope"]
    assert verdicts(three(L, first=f"    a = [{L} for _ in x]\n")) == ["multi_scope"]


@pytest.mark.parametrize("extra", [
    "    os.environ['K'] = 'v'\n", "    os.environ.update({'A': 'b'})\n", "    d = dict(os.environ)\n",
    "    monkeypatch.setenv('K', 'v')\n", "    os.putenv('K', 'v')\n", "    patch.dict('os.environ', {})\n",
    "    del os.environ['Z']\n"])
def test_anything_that_could_write_the_environment_stops_the_collapse(extra):
    src = "import os\n\ndef f(x):\n" + extra + f"    a = {L}\n    b = {L}\n    c = {L}\n"
    assert verdicts(src) == ["mutation_or_escape"]


@pytest.mark.parametrize("extra", ["    if 'Z' in os.environ:\n        pass\n", "    d = os.environ.copy()\n",
                                   "    n = len(os.environ.keys())\n"])
def test_membership_tests_and_read_only_views_are_reads_not_escapes(extra):
    src = "import os\n\ndef f(x):\n" + extra + f"    a = {L}\n    b = {L}\n    c = {L}\n"
    assert verdicts(src) == ["ok_bound"]


def test_the_shape_of_the_stdlib_customize_compiler_is_a_conditional_first_use():
    src = ("import os\n\ndef cc(cpp):\n    if 'CPPFLAGS' in os.environ:\n        cpp = cpp + os.environ['CPPFLAGS']\n"
           "        flags = os.environ['CPPFLAGS']\n        ld = os.environ['CPPFLAGS']\n    return cpp\n")
    assert verdicts(src) == ["conditional_first_use"]


def test_a_name_that_shadows_a_builtin_is_renamed_not_used():
    src = "import os\n\ndef f(x):\n    print(os.environ['ID'])\n    b = os.environ['ID']\n    c = os.environ['ID']\n"
    out, _ = ec.collapse(src)
    assert "    id_ = os.environ['ID']\n    print(id_)\n" in out and out.count("os.environ") == 1


def test_three_lookups_all_inside_one_inner_def_belong_to_that_def():
    src = ("import os\n\ndef outer():\n    def g():\n        a = os.environ['K']\n"
           "        b = os.environ['K']\n        return a, b, os.environ['K']\n    return g\n")
    groups = ec.analyze(src)[1]
    assert [(g.func, g.verdict) for g in groups] == [("outer.g", "ok_bound")]


def test_ast_columns_are_utf8_bytes_so_text_before_a_span_must_not_shift_the_edit():
    # 'é' is two bytes and U+2713 three: a character-indexed slice would cut the replacement three columns early
    src = "import os\n\ndef f():\n    a = 'é\u2713' + os.getenv('KEY')  # \u00fc\n    b = os.getenv('KEY')\n    c = os.getenv('KEY')\n"
    out, _ = ec.collapse(src)
    assert out == ("import os\n\ndef f():\n    key = os.getenv('KEY')\n    a = 'é\u2713' + key  # \u00fc\n"
                   "    b = key\n    c = key\n")


def test_the_new_line_keeps_the_files_own_indent_and_line_ending():
    src = "import os\r\n\r\nclass C:\r\n\tdef m(self):\r\n\t\tprint(os.getenv('KEY'))\r\n\t\tb = os.getenv('KEY')\r\n\t\tc = os.getenv('KEY')\r\n"
    out, m = ec.collapse(src)
    assert out == ("import os\r\n\r\nclass C:\r\n\tdef m(self):\r\n\t\tkey = os.getenv('KEY')\r\n\t\tprint(key)\r\n"
                   "\t\tb = key\r\n\t\tc = key\r\n")
    assert [g.func for g in ec.analyze(src)[1]] == ["C.m"]


def test_a_collapse_that_does_not_parse_or_miscounts_changes_nothing(monkeypatch):
    broken = "import os\n\ndef f(x):\n    print(os.environ['K'])\n    b = os.environ['K']\n    c = os.environ['K']\n"
    assert ec.collapse(broken)[0] != broken                        # control: the same text does collapse
    monkeypatch.setattr(ec, "_free_name", lambda key, taken: "not valid python")
    assert ec.collapse(broken)[0] == broken                        # the edited text would not parse: the original comes back


def test_lookups_are_counted_once_and_a_dynamic_key_is_counted_apart():
    src = "import os\n\ndef f(n):\n    return os.environ[n], os.environ['A'], os.environ['A']\n"
    m, groups = ec.analyze(src)
    assert (m.lookups, m.dynamic, m.groups, groups) == (3, 1, 0, [])


def body(text, extra=()):
    return {"model": "claude-x", "messages": [{"role": "user", "content": [{"type": "text", "text": text}, *extra]}]}


FENCE = "fix this\n```python\n" + three('os.getenv("KEY")') + "```\n"
SHADOW = {"CHEAPER_LAYER_ENV_COLLAPSE": "shadow"}


def test_off_by_default_and_every_kill_switch():
    b = body(FENCE)
    assert ec.shadow(b, env={}) is None
    assert ec.shadow(b, env={"CHEAPER_LAYER_ENV_COLLAPSE": "bogus"}) is None            # a typo fails closed
    assert ec.shadow(b, env=SHADOW)["collapsible"] == 1
    assert ec.shadow(b, env={**SHADOW, "CHEAPER_LAYERS_DISABLE": "1"}) is None
    for hv in ("all", "env_collapse", "hoist,ENV_COLLAPSE", "1"):
        assert ec.shadow(b, headers={"x-cheaper-layers-off": hv}, env=SHADOW) is None
    assert ec.shadow(b, headers={"x-cheaper-layers-off": "hoist"}, env=SHADOW) is not None


@pytest.mark.parametrize("mode", ["", "off", "shadow", "on", "SHADOW", "bogus"])
@pytest.mark.parametrize("kill", [None, "all", "NAME", "other"])
@pytest.mark.parametrize("disable", [None, "1", "0", "true"])
def test_mode_for_reads_the_switches_exactly_as_layer_kit_does(mode, kill, disable):
    def build(name):
        env = {lk.ENV_PREFIX + name.upper(): mode} if mode else {}
        if disable is not None:
            env[lk.ENV_DISABLE_ALL] = disable
        return ({lk.KILL_HEADER: name if kill == "NAME" else kill} if kill else None), env
    (h1, e1), (h2, e2) = build("hoist"), build("env_collapse")
    assert ec.mode_for(h2, e2) == lk.layer_mode("hoist", h1, e1)


def test_shadow_never_edits_the_body_and_never_reads_tool_results():
    tr = {"type": "tool_result", "tool_use_id": "t", "content": three('os.getenv("OTHER")')}
    b = body("no code here\n```python\n" + three('os.getenv("OTHER")') + "```", extra=[tr])
    before = json.dumps(b, sort_keys=True)
    assert ec.shadow(b, env=SHADOW)["blocks"] == 1                 # the fence in the user's own text, not the tool_result
    b2 = body(FENCE)
    before2 = json.dumps(b2, sort_keys=True)
    assert ec.shadow(b2, env={"CHEAPER_LAYER_ENV_COLLAPSE": "on"})["collapsible"] == 1   # `on` is shadow: nothing is edited
    assert json.dumps(b, sort_keys=True) == before and json.dumps(b2, sort_keys=True) == before2
    only_tool = body("plain words", extra=[tr])
    assert ec.shadow(only_tool, env=SHADOW)["blocks"] == 0


def test_line_numbered_file_reads_are_skipped_because_a_new_line_would_shift_every_number():
    code = three('os.getenv("KEY")')
    prefixed = "".join(f"{i:>6}\t{ln}\n" for i, ln in enumerate(code.splitlines(), 1))
    assert ec.numbered(prefixed) and not ec.numbered(code)
    r = ec.shadow(body("```python\n" + prefixed + "```"), env=SHADOW)
    assert (r["line_numbered"], r["blocks"], r["collapsible"]) == (1, 0, 0)


def test_the_event_and_the_measure_carry_counts_and_no_text():
    sink = lk.MemorySink()
    r = ec.shadow(body(FENCE), env=SHADOW, sink=sink)
    (ev,) = sink.by_layer("env_collapse")
    assert (ev.mode, ev.action, ev.applied) == ("shadow", "shadow", False)
    assert r["saved_chars"] == 30                                  # two 16-character lookups become `a`: 2 * 15
    assert ev.est_tokens_avoided == 8 and "3.5" in ev.est_basis    # 30 / 3.5 = 8.57, rounded down, with its basis named
    blob = json.dumps(ev.to_dict()) + json.dumps(r) + repr(ec.analyze(FENCE)[0])
    assert "KEY" not in blob and "getenv" not in blob


@pytest.mark.parametrize("bad", [None, 5, b"x", "", "\x00", "def (", "(" * 6000, "def f(:\n"])
def test_garbage_in_is_an_empty_result_not_an_exception(bad):
    m, groups = ec.analyze(bad)
    assert groups == [] and m.collapsible == 0 and ec.collapse(bad)[0] == bad


def test_shadow_survives_a_bad_body_and_a_sink_that_raises():
    class Boom:
        def record(self, ev):
            raise RuntimeError("sink down")
    assert ec.shadow("not a dict", env=SHADOW)["blocks"] == 0
    assert ec.shadow({"messages": "x"}, env=SHADOW)["blocks"] == 0
    assert ec.shadow(body(FENCE), env=SHADOW, sink=Boom())["collapsible"] == 1
    assert ec.analyze("x" * (ec.MAX_SOURCE_CHARS + 1))[0].too_big


def test_p95_overhead_is_far_under_the_two_hundred_millisecond_budget():
    big = "import os\n\n" + "".join(
        f"def f{i}(x):\n    a = os.environ.get('K{i}')\n    if x:\n        return a\n    return os.getenv('Z')\n\n"
        for i in range(300))
    samples = []
    for _ in range(20):
        with lk.timed() as t:
            ec.analyze(big)
        samples.append(t.ms)
    assert len(big) < ec.MAX_SOURCE_CHARS and lk.p95(samples) < latency_budget_ms()

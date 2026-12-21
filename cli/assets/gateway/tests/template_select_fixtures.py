"""Builders shared by the template_select tests. Not a test module.

Outcomes are fed by hand through real tickets: that is the injected feed the module is built around.
The arm is a stub (`Arm.u`) wherever a test needs a particular slice of traffic.
"""

import task_class as tc
import template_select as ts

CLS = tc.EXPLAIN
HEAD_TEXT = "You are a careful assistant. " + "rule " * 600
HEAD_SHA = ts.sha256_text(HEAD_TEXT)
MEDIUM = {"text": "Be concise: about {target} tokens.", "approved_by": "owner"}
SHORT = {"text": "Brief: {target} tokens.", "approved_by": "owner"}
HEAD_MEDIUM = "You are careful. " + "rule " * 300
HEAD_SHORT = "You are careful."


def tail_registry(levels=("medium", "short")):
    v = {}
    if "medium" in levels:
        v["medium"] = dict(MEDIUM)
    if "short" in levels:
        v["short"] = dict(SHORT)
    return ts.Registry.from_document({"version": 1, "tail": [{"template": "budget_hint", "variants": v}]})


def head_registry():
    return ts.Registry.from_document({"version": 1, "system": [{"full_sha256": HEAD_SHA, "variants": {
        "medium": {"text": HEAD_MEDIUM, "approved_by": "owner"},
        "short": {"text": HEAD_SHORT, "approved_by": "owner"}}}]})


class Arm:
    def __init__(self, u=0.5):
        self.u = u

    def __call__(self, cell, key):
        return self.u


def make(policy=None, levels=("medium", "short"), registry=None, u=0.5):
    arm = Arm(u)
    s = ts.Selector(registry or tail_registry(levels), policy, arm=arm)
    s.arm = arm
    return s


def tmpl(s):
    return s.registry.tail["budget_hint"]


def draw(s, t=None, key="k", cls=CLS, **kw):
    return s.choose(t or tmpl(s), cls, key, **kw)


def feed(s, level, ok, n, t=None, cls=CLS):
    """n outcomes at `level`, the first `ok` of them successes, through real tickets."""
    t = t or tmpl(s)
    for i in range(n):
        s.record_outcome(ts.Ticket((t.id, cls), level), i < ok)


def cell(s, t=None, cls=CLS):
    t = t or tmpl(s)
    return next(c for c in s.report()["cells"] if c["template"] == t.id and c["task_class"] == cls)


def status(s, level, **kw):
    return cell(s, **kw)["variants"][level]["status"]


def trial(s):
    """A tail cell past the 20-success gate, with a strong full baseline of 100 of 100."""
    draw(s)
    feed(s, "full", 100, 100)
    return s


def head_selector(**kw):
    s = make(registry=head_registry(), **kw)
    s.head_t = next(iter(s.registry.system.values()))
    return s


def hdraw(s, session="s1", cls=CLS, start=True, **kw):
    return s.choose(s.head_t, cls, session, session=session, conversation_start=start, **kw)


def hfeed(s, level, ok, n):
    feed(s, level, ok, n, t=s.head_t)


def hadopt(s, level="medium"):
    """Adopt `level` on the head template (52 of 52 against a 100 of 100 baseline)."""
    hdraw(s, session="warm")
    hfeed(s, "full", 100, 100)
    hfeed(s, level, 52, 52)

"""Layer: adaptive structured-output forcing, behind an explicit opt-in.

When a consumer says it parses a structured form, append one instruction to the last user turn and
set one stop sequence, so the answer carries no preamble, restatement or closing remarks. Full
reasoning, the premises of the spec that fail and the evidence: docs/infra-savings/2026-12-21-structured-output.md.

WHAT THE REPO CAN TRUTHFULLY SUPPORT (the spec's premises that fail)
  1. `task_class.py` has no extraction, classification or tool-argument class; this module keeps its own
     small `kind` vocabulary for the ledger and uses `task_class` only for the refusals.
  2. "Consumed programmatically" is not knowable at a proxy. The trigger is the header
     `x-cheaper-structured`. A request that merely ASKS for JSON in its text is counted
     (`skip:no_opt_in_text_declared`) and never changed.
  3. A request that carries a schema (`output_config.format`) or a forced `tool_choice` is already
     structured by the provider, so those stand the layer down; they are not triggers.
  4. No outcome signal reaches a layer: `usage` holds counts, status and ids, never `stop_reason` or
     text. `ResponseProbe` collects them; it has no caller until the `_forward` hunk of the seam patch
     lands, so the success window learns nothing until then.
  5. A closing `}` cannot be a stop sequence (it fires on the first nested brace), so the model is asked
     to write a unique marker after the closing delimiter and the marker is the stop sequence.

WHAT IT CHANGES: on a tool-free Anthropic Messages request, one paragraph appended to the LAST user turn
(`layer_kit.append_to_last_user`: `system`, `tools` and earlier messages stay the same objects, so the
cached prefix is untouched) and `stop_sequences` set to one marker. Never `max_tokens`. The caller's
`stop_reason` becomes "stop_sequence": the header is a contract the consumer accepts.

THE HEADER  x-cheaper-structured:
  json | xml | code            declare the form; still refused for explain, review, summarize, brainstorm
                               text and the critical classes (code_fix, code_gen), and subject to the
                               learned fallback and the control-group holdout
  force-json | force-xml | force-code
                               also overrides those four; never a hard stand-down
  off                          skip this request

HARD STAND-DOWNS: non-Anthropic provider, `tools`, a tool_result turn, an assistant prefill, explicit
`thinking`, a client `stop_sequences`, `output_config.format` / `output_format`, a top-level
`cache_control` (automatic caching would put its breakpoint after the appended text).

MEASURED, NOT CLAIMED: no per-request saving exists (the free-text answer is never produced). In `on` one
eligible request in `holdout_every` is the control group; in `shadow` every eligible request is.
`compare_groups` gives mean provider-reported output tokens per kind, forced versus control. Output tokens
include thinking, so the means are noisy.

THE 15 % FALLBACK: `Ledger` keeps the last WINDOW outcomes per (family, kind) and refuses a cell whose
failure rate is MORE than FAIL_THRESHOLD once it has MIN_SAMPLES outcomes; a refused cell still lets every
PROBE_EVERY-th request through so it can recover. Counts, never text, in memory. "Success" is FORMAT
CONFORMANCE of the response, not task success: the consumer is not observable.
"""

from __future__ import annotations

import json
import os
import re
import tempfile
import threading
import xml.etree.ElementTree as ET
from collections import deque
from dataclasses import dataclass, replace
from typing import Any, Mapping, Optional

import layer_kit as lk
import task_class as tc

LAYER = "structured_output"
HEADER = "x-cheaper-structured"
FORMS = ("json", "xml", "code")
MARKERS = {"json": "<END_JSON>", "xml": "<END_XML>", "code": "<END_CODE>"}
KINDS = ("extract", "classify", "code_extract", "structured_other")

FAIL_THRESHOLD = 0.15               # "more than 15 %" falls back to free text
MIN_SAMPLES = 20                    # outcomes before a rate can refuse a cell
WINDOW = 50                         # most recent outcomes kept per cell
PROBE_EVERY = 20                    # a refused cell still lets every Nth request through
DEFAULT_HOLDOUT_EVERY = 10          # in `on`, every Nth eligible request is the control group
MIN_GROUP = 30                      # calls per group before a difference is reported
CAPTURE_CAP = 65536                 # response characters the probe keeps
LEDGER_VERSION = 1
BASIS = "population_mean_delta_forced_vs_control"

_HEAD, _TAIL = 4000, 2000           # the instruction is almost always at one end of the turn
_NEUTRAL_STOPS = ("max_tokens", "refusal", "model_context_window_exceeded", "pause_turn")


@dataclass(frozen=True)
class StopField:
    name: str
    verified: bool
    source: str


# Only Anthropic's field was read (docs, 2026-12-21). The rest are recalled and NOT verified, so
# `plan_structured` refuses them; chat_completions() has no layer seam anyway (phase two).
STOP_FIELDS = {
    "anthropic": StopField(
        "stop_sequences", True,
        "platform.claude.com/docs/en/api/messages/create, read 2026-12-21: on a match stop_reason is "
        "\"stop_sequence\" and `stop_sequence` holds the matched string"),
    "openai": StopField("stop", False, "recalled, not read"),
    "xai": StopField("stop", False, "recalled, not read"),
    "mistral": StopField("stop", False, "recalled, not read"),
    "deepseek": StopField("stop", False, "recalled, not read"),
    "moonshot": StopField("stop", False, "recalled, not read"),
    "qwen": StopField("stop", False, "recalled, not read"),
    "google": StopField("stopSequences", False, "recalled (native API), not read"),
}

_INSTRUCTIONS = {
    "json": ("Reply with only the JSON value: no text before it, no restatement of the question, "
             "no closing remarks and no code fence. Write {m} directly after the closing brace "
             "or bracket, then stop."),
    "xml": ("Reply with only the XML document: no text before it, no restatement of the question "
            "and no closing remarks. Write {m} directly after the closing tag, then stop."),
    "code": ("Reply with only one fenced code block: no text before it, no explanation and no "
             "closing remarks. Write {m} directly after the closing fence, then stop."),
}


def instruction_text(form: str) -> str:
    return _INSTRUCTIONS[form].format(m=MARKERS[form])


# ------------------------------------------------------------------------- classification

_OPEN_ENDED = re.compile(
    r"\b(brainstorm|ideas?|suggest(?:ions?)?|draft|compose|essay|story|poem|blog post|"
    r"pros and cons|opinion|recommend(?:ation)?s?)\b", re.I)
_CLASSIFY = re.compile(
    r"\b(classif(?:y|ication)|categori[sz]e|sentiment|assign (?:a |one )?(?:label|category|class))\b",
    re.I)
_EXTRACT = re.compile(r"\b(extract|pull out|parse out|find all|list all|identify all)\b", re.I)
_CODE_EXTRACT = re.compile(
    r"\b(?:only|just)\s+(?:the\s+)?code\b|\bcode\s+only\b|\bextract (?:the )?code\b", re.I)
_DECLARED = {
    "json": re.compile(
        r"\b(?:respond|reply|answer|return|output|emit|give|format|write)\b[^.\n]{0,40}\bjson\b|"
        r"\bjson\s+(?:only|object|array|format)\b|\b(?:as|in|into)\s+json\b", re.I),
    "xml": re.compile(
        r"\b(?:respond|reply|answer|return|output|emit|give|format|write)\b[^.\n]{0,40}\bxml\b|"
        r"\bxml\s+(?:only|document|format)\b|\b(?:as|in|into)\s+xml\b", re.I),
    "code": _CODE_EXTRACT,
}


def classify_kind(text: str) -> str:
    """The ledger's task kind: a keyword report over (a bounded slice of) the last user turn."""
    if _CODE_EXTRACT.search(text):
        return "code_extract"
    if _CLASSIFY.search(text):
        return "classify"
    if _EXTRACT.search(text):
        return "extract"
    return "structured_other"


def declared_form(text: str) -> Optional[str]:
    """The structured form the request's own words ask for, or None. Measured, never acted on."""
    for form in FORMS:
        if _DECLARED[form].search(text):
            return form
    return None


def _bounded(text: str) -> str:
    return text if len(text) <= _HEAD + _TAIL else text[:_HEAD] + "\n" + text[-_TAIL:]


def read_header(headers: Any) -> tuple[Optional[str], Optional[str], bool]:
    """(state, form, force). state is None (absent, or unparseable: ignored, not obeyed), "off" or "form"."""
    raw = lk.header(headers, HEADER)
    if raw is None:
        return None, None, False
    v = raw.strip().lower()
    if v == "off":
        return "off", None, False
    force = v.startswith("force-")
    form = v[6:] if force else v
    if form in FORMS:
        return "form", form, force
    return None, None, False


# ------------------------------------------------------------------------------- ledger


class Ledger:
    """Per (family, kind) window of format-conformance outcomes. In memory, counts only."""

    def __init__(self, *, window: int = WINDOW, min_samples: int = MIN_SAMPLES,
                 threshold: float = FAIL_THRESHOLD, probe_every: int = PROBE_EVERY) -> None:
        self.window, self.min_samples = window, min_samples
        self.threshold, self.probe_every = threshold, probe_every
        self._cells: dict = {}
        self._skipped: dict = {}
        self._eligible = 0
        self._lock = threading.Lock()

    def record(self, family: str, kind: str, ok: bool) -> None:
        with self._lock:
            self._cells.setdefault((family, kind), deque(maxlen=self.window)).append(1 if ok else 0)

    def stats(self, family: str, kind: str) -> dict:
        with self._lock:
            cell = self._cells.get((family, kind), ())
            n = len(cell)
            fails = n - sum(cell)
        return {"n": n, "fails": fails, "rate": (fails / n) if n else None}

    def decision(self, family: str, kind: str, tick: bool = True) -> tuple[bool, str]:
        """(allowed, why). why: "ok", "insufficient_data", "probe" or "fallback". `tick` False
        reads without consuming a probe slot (shadow mode)."""
        st = self.stats(family, kind)
        if st["n"] < self.min_samples:
            return True, "insufficient_data"
        if st["rate"] <= self.threshold:
            return True, "ok"
        key = (family, kind)
        with self._lock:
            n = self._skipped.get(key, 0) + (1 if tick else 0)
            if tick:
                self._skipped[key] = n
        if tick and self.probe_every > 0 and n % self.probe_every == 0:
            return True, "probe"
        return False, "fallback"

    def holdout_tick(self, every: int) -> bool:
        """True for every `every`-th eligible request (the control group). Below 2 disables."""
        if every < 2:
            return False
        with self._lock:
            self._eligible += 1
            return self._eligible % every == 0

    def to_dict(self) -> dict:
        with self._lock:
            return {"v": LEDGER_VERSION,
                    "cells": {f"{f}|{k}": list(c) for (f, k), c in self._cells.items()}}

    @classmethod
    def from_dict(cls, doc: Any, **kw) -> "Ledger":
        led = cls(**kw)
        ok = isinstance(doc, dict) and doc.get("v") == LEDGER_VERSION
        cells = doc.get("cells") if ok else None
        if isinstance(cells, dict):
            for key, vals in cells.items():
                fam, _, kind = str(key).partition("|")
                if kind in KINDS and isinstance(vals, list):
                    led._cells[(fam, kind)] = deque(
                        (1 if v == 1 else 0 for v in vals[-led.window:]), maxlen=led.window)
        return led

    def save(self, path: str) -> bool:
        """Atomic, mode 0600, counts only. False on any problem; never raises."""
        try:
            d = os.path.dirname(os.path.abspath(path))
            fd, tmp = tempfile.mkstemp(dir=d, prefix=".structured-")
            with os.fdopen(fd, "w", encoding="utf-8") as fh:
                json.dump(self.to_dict(), fh, separators=(",", ":"))
            os.chmod(tmp, 0o600)
            os.replace(tmp, path)
            return True
        except Exception:
            return False

    @classmethod
    def load(cls, path: str, **kw) -> "Ledger":
        try:
            with open(path, encoding="utf-8") as fh:
                return cls.from_dict(json.load(fh), **kw)
        except Exception:
            return cls(**kw)


LEDGER = Ledger()


# ----------------------------------------------------------------------------- the plan


@dataclass(frozen=True)
class StructuredPlan:
    apply: bool                       # eligible and not held out
    reason: str                       # "ok" or the skip reason
    kind: str = "structured_other"
    form: Optional[str] = None
    task_class: str = tc.DEFAULT
    source: Optional[str] = None      # "header" | "force"
    control: bool = False             # eligible but held out: the control group
    probe: bool = False               # let through by a refused cell's probe slot
    text_signal: Optional[str] = None


def _thinking_field(body: dict) -> str:
    th = body.get("thinking")
    if not th:
        return "absent"
    return str(th.get("type")) if isinstance(th, dict) else "set"


def plan_structured(body: Any, *, provider: str = "anthropic", headers: Any = None,
                    ledger: Optional[Ledger] = None, mode: str = "on",
                    holdout_every: int = DEFAULT_HOLDOUT_EVERY) -> StructuredPlan:
    ledger = LEDGER if ledger is None else ledger
    if provider != "anthropic":
        return StructuredPlan(False, "family_unverified" if provider in STOP_FIELDS else "provider")
    if not lk.is_anthropic_messages(body):
        return StructuredPlan(False, "shape")
    state, form, force = read_header(headers)
    if state == "off":
        return StructuredPlan(False, "override_off")
    if lk.has_tools(body):
        return StructuredPlan(False, "has_tools")
    if lk.last_user_has_tool_result(body):
        return StructuredPlan(False, "tool_result_turn")
    if lk.last_user_index(body) is None:
        return StructuredPlan(False, "no_user_turn")
    if isinstance(body["messages"][-1], dict) and body["messages"][-1].get("role") == "assistant":
        return StructuredPlan(False, "assistant_prefill")
    if lk.has_thinking(body):
        return StructuredPlan(False, "thinking")
    if body.get("stop_sequences"):
        return StructuredPlan(False, "client_stop_sequences")
    if body.get("output_format") or (isinstance(body.get("output_config"), dict)
                                     and body["output_config"].get("format")):
        return StructuredPlan(False, "already_structured")
    if body.get("cache_control"):
        return StructuredPlan(False, "automatic_cache_control")

    full = lk.last_user_text(body)
    text = _bounded(full)
    cls = tc.classify_text(text)
    kind = classify_kind(text)
    signal = None if state == "form" else declared_form(text)
    if state is None and signal is None:
        return StructuredPlan(False, "no_opt_in", kind, None, cls.name)
    use_form = form if state == "form" else signal
    if not force:
        if cls.name in tc.CRITICAL:
            return StructuredPlan(False, "critical_class", kind, use_form, cls.name,
                                  text_signal=signal)
        if cls.name in (tc.EXPLAIN, tc.REVIEW, tc.SUMMARIZE) or _OPEN_ENDED.search(text):
            return StructuredPlan(False, "open_ended", kind, use_form, cls.name,
                                  text_signal=signal)
    if state is None:                                     # measured, never acted on
        return StructuredPlan(False, "no_opt_in_text_declared", kind, use_form, cls.name,
                              text_signal=signal)
    if MARKERS[use_form] in full:
        return StructuredPlan(False, "already_applied", kind, use_form, cls.name)
    source = "force" if force else "header"
    probe = False
    if not force:
        ok, why = ledger.decision(provider, kind, tick=(mode == "on"))
        if not ok:
            return StructuredPlan(False, "fallback_free_text", kind, use_form, cls.name, source)
        probe = why == "probe"
        if mode == "on" and not probe and ledger.holdout_tick(holdout_every):
            return StructuredPlan(False, "holdout", kind, use_form, cls.name, source, control=True)
    return StructuredPlan(True, "ok", kind, use_form, cls.name, source, probe=probe)


def apply_structured(body: dict, plan: StructuredPlan) -> dict:
    """A new body with the instruction appended to the last user turn and `stop_sequences` set.
    Earlier messages, `system`, `tools` and `max_tokens` are the same objects as before."""
    if not plan.apply or plan.form is None:
        return body
    new = lk.append_to_last_user(body, instruction_text(plan.form))
    if new is None:
        return body
    new["stop_sequences"] = [MARKERS[plan.form]]
    return new


# ---------------------------------------------------------------- outcome (the phase-two feed)


@dataclass(frozen=True)
class Outcome:
    status: str                       # "ok" | "fail" | "neutral"
    reason: str
    stop_reason: Optional[str] = None


def check_output(text: Optional[str], form: str, marker: str, *, required: tuple = (),
                 stop_reason: Optional[str] = None) -> Outcome:
    """Did the response keep the contract: the form parses, nothing but the marker follows it,
    nothing precedes it, and every `required` field is present? A response cut by max_tokens, a
    refusal or a window overflow is neutral: that is not the structured mode's fault."""
    if stop_reason in _NEUTRAL_STOPS:
        return Outcome("neutral", stop_reason, stop_reason)
    if not isinstance(text, str) or not text.strip():
        return Outcome("fail", "empty", stop_reason)
    t = text.strip()
    if t.endswith(marker):
        t = t[:-len(marker)].rstrip()
    if marker in t:
        return Outcome("fail", "marker_inside", stop_reason)
    if form == "json":
        if t.startswith("```"):
            return Outcome("fail", "fenced", stop_reason)
        if t[:1] not in ("{", "["):
            return Outcome("fail", "prose_before", stop_reason)
        try:
            obj, end = json.JSONDecoder().raw_decode(t)
        except ValueError:
            return Outcome("fail", "invalid_json", stop_reason)
        if t[end:].strip():
            return Outcome("fail", "prose_after", stop_reason)
        for name in required:
            if not isinstance(obj, dict) or name not in obj:
                return Outcome("fail", "missing_field:" + str(name), stop_reason)
        return Outcome("ok", "ok", stop_reason)
    if form == "xml":
        if t[:1] != "<":
            return Outcome("fail", "prose_before", stop_reason)
        if re.search(r"<!(?:DOCTYPE|ENTITY)", t, re.I):
            return Outcome("fail", "unsafe_xml", stop_reason)
        try:
            root = ET.fromstring(t)
        except ET.ParseError:
            return Outcome("fail", "invalid_xml", stop_reason)
        have = {c.tag for c in root}
        for name in required:
            if name not in have:
                return Outcome("fail", "missing_field:" + str(name), stop_reason)
        return Outcome("ok", "ok", stop_reason)
    m = re.match(r"\A```[^\n`]*\n(.*?)\n?```\Z", t, re.S)
    if m is None:
        return Outcome("fail", "prose_outside" if "```" in t else "no_fence", stop_reason)
    return Outcome("ok", "ok", stop_reason)


class ResponseProbe:
    """Collects what `check_output` needs from one response. Observation only: it feeds on an SSE
    event stream or a buffered body and never touches either. No caller exists until the
    `_forward` hunk of the seam patch lands."""

    __slots__ = ("_parts", "_n", "seen", "stop_reason", "stop_sequence", "unsafe", "capped")

    def __init__(self) -> None:
        self._parts: list = []
        self._n = 0
        self.seen = False
        self.stop_reason: Optional[str] = None
        self.stop_sequence: Optional[str] = None
        self.unsafe = False
        self.capped = False

    def _add(self, s: str) -> None:
        if self._n + len(s) > CAPTURE_CAP:
            self.capped = True
            return
        self._parts.append(s)
        self._n += len(s)

    def feed_event(self, obj: Any) -> None:
        try:
            t = obj.get("type")
            self.seen = True
            if t == "content_block_start":
                cb = obj.get("content_block")
                if not (isinstance(cb, dict)
                        and cb.get("type") in ("text", "thinking", "redacted_thinking")):
                    self.unsafe = True
            elif t == "content_block_delta":
                d = obj.get("delta")
                if isinstance(d, dict) and d.get("type") == "text_delta" \
                        and isinstance(d.get("text"), str):
                    self._add(d["text"])
            elif t == "message_delta":
                d = obj.get("delta")
                if isinstance(d, dict):
                    self.stop_reason = d.get("stop_reason") or self.stop_reason
                    self.stop_sequence = d.get("stop_sequence") or self.stop_sequence
        except Exception:
            self.unsafe = True

    def feed_body(self, parsed: Any) -> None:
        try:
            self.seen = True
            for blk in parsed.get("content") or []:
                if blk.get("type") == "text" and isinstance(blk.get("text"), str):
                    self._add(blk["text"])
                elif blk.get("type") not in ("thinking", "redacted_thinking"):
                    self.unsafe = True
            self.stop_reason = parsed.get("stop_reason")
            self.stop_sequence = parsed.get("stop_sequence")
        except Exception:
            self.unsafe = True

    def text(self) -> str:
        return "".join(self._parts)

    def outcome(self, form: str, *, required: tuple = ()) -> Outcome:
        if not self.seen:
            return Outcome("neutral", "no_response")
        if self.unsafe:
            return Outcome("neutral", "non_text_block", self.stop_reason)
        if self.capped:
            return Outcome("neutral", "capture_cap", self.stop_reason)
        return check_output(self.text(), form, MARKERS[form], required=required,
                            stop_reason=self.stop_reason)


# ------------------------------------------------------------------ pre_forward / post_usage


@dataclass
class StructuredCtx:
    mode: str
    plan: StructuredPlan
    session: str
    applied: bool
    ledger: Ledger
    family: str = "anthropic"


def pre_forward(body: Any, *, provider: str = "anthropic", headers: Any = None,
                session: str = "", sink: Any = None, env: Optional[Mapping[str, str]] = None,
                ledger: Optional[Ledger] = None,
                holdout_every: int = DEFAULT_HOLDOUT_EVERY) -> tuple[Any, Optional[StructuredCtx]]:
    """Returns (body, ctx). ctx is None when the layer is off: nothing read, nothing recorded."""
    mode = lk.layer_mode(LAYER, headers, env)
    if mode == "off":
        return body, None
    ledger = LEDGER if ledger is None else ledger
    with lk.timed() as t:
        try:
            plan = plan_structured(body, provider=provider, headers=headers, ledger=ledger,
                                   mode=mode, holdout_every=holdout_every)
            new_body = apply_structured(body, plan) if (mode == "on" and plan.apply) else body
        except Exception as exc:              # a layer fault must never reach the request
            plan = StructuredPlan(False, "error:" + type(exc).__name__)
            new_body = body
    if mode == "on" and plan.apply and new_body is body:
        plan = replace(plan, apply=False, reason="no_usable_content")
    applied = new_body is not body
    action = "apply" if applied else ("shadow" if (mode == "shadow" and plan.apply)
                                      else "skip:" + plan.reason)
    n_msgs = len(body["messages"]) if isinstance(body, dict) and isinstance(
        body.get("messages"), list) else None
    lk.emit(sink, lk.LayerEvent(
        LAYER, mode, action, applied, session=session, reason=plan.reason, overhead_ms=t.ms,
        detail={"kind": plan.kind, "form": plan.form, "task_class": plan.task_class,
                "source": plan.source, "probe": plan.probe, "control": plan.control,
                "text_signal": plan.text_signal, "stop_field": STOP_FIELDS["anthropic"].name,
                "thinking_field": _thinking_field(body) if isinstance(body, dict) else None,
                "messages": n_msgs}))
    return new_body, StructuredCtx(mode, plan, session, applied, ledger, provider)


def post_usage(ctx: Optional[StructuredCtx], usage: Optional[Mapping[str, Any]], *,
               outcome: Optional[Outcome] = None, sink: Any = None) -> None:
    """Record provider-reported output tokens for a call in a measured group, and feed the ledger
    when a conformance `outcome` is supplied for a forced call. No saving is computed here."""
    if ctx is None:
        return
    p = ctx.plan
    group = "forced" if ctx.applied else ("control" if (p.apply or p.control) else None)
    if group is None:
        return
    out = None
    if isinstance(usage, Mapping):
        v = usage.get("output_tokens")
        out = v if isinstance(v, int) and not isinstance(v, bool) else None
    if group == "forced" and outcome is not None and outcome.status in ("ok", "fail"):
        ctx.ledger.record(ctx.family, p.kind, outcome.status == "ok")
    lk.emit(sink, lk.LayerEvent(
        LAYER, ctx.mode, "observe", ctx.applied, session=ctx.session, reason="usage",
        observed={"output_tokens": out, "stop_reason": outcome.stop_reason if outcome else None},
        detail={"group": group, "kind": p.kind, "form": p.form, "task_class": p.task_class,
                "conformance": outcome.status if outcome else None,
                "conformance_reason": outcome.reason if outcome else None}))


# ----------------------------------------------------------------------------- measurement


def compare_groups(events: list, min_group: int = MIN_GROUP) -> dict:
    """Mean provider-reported output tokens per kind, forced versus control. `delta_mean_out` is
    None until both groups have `min_group` measured calls; it is a population difference, not a
    per-request saving."""
    groups: dict = {}
    for e in events:
        if e.layer != LAYER or e.action != "observe":
            continue
        out = (e.observed or {}).get("output_tokens")
        if not isinstance(out, int) or isinstance(out, bool):
            continue
        g = groups.setdefault(e.detail.get("kind", "structured_other"),
                              {"forced": [], "control": []})
        grp = e.detail.get("group")
        if grp in g:
            g[grp].append(out)
    result = {}
    for kind, g in groups.items():
        f, c = g["forced"], g["control"]
        mf = sum(f) / len(f) if f else None
        mc = sum(c) / len(c) if c else None
        delta = (mf - mc) if (len(f) >= min_group and len(c) >= min_group) else None
        result[kind] = {"n_forced": len(f), "n_control": len(c), "mean_out_forced": mf,
                        "mean_out_control": mc, "delta_mean_out": delta}
    return result


def est_savings(groups: dict, out_price_per_mtok: Optional[float] = None) -> dict:
    """An ESTIMATE from `compare_groups`: the tokens the forced group did not write, scaled by its
    size. Dollars only when the caller supplies the served model's OUTPUT price; never an input rate
    (`metrics.record_layer_event` values avoided tokens at the input rate, wrong for output)."""
    avoided = spent = 0.0
    for g in groups.values():
        d = g.get("delta_mean_out")
        if d is None:
            continue
        if d < 0:
            avoided += -d * g["n_forced"]
        else:
            spent += d * g["n_forced"]
    dollars = None if out_price_per_mtok is None else (avoided - spent) / 1e6 * out_price_per_mtok
    return {"basis": BASIS, "est_tokens_avoided": int(avoided), "est_tokens_spent": int(spent),
            "est_dollars_avoided": dollars, "out_price_per_mtok": out_price_per_mtok}

"""Layer: token-aware task decomposition (spec section 6), as a planner and a runner.

WHERE IT LIVES, AND WHY NOT "IN THE CLI"
----------------------------------------
The spec put this in the CLI. The CLI has no model-call site (`cli/src` and `cli/bin`
only mention `/v1/messages` in comments), and no incoming task to size: tasks reach the
GATEWAY. So this is a pure library in the gateway app directory. `call` is injected, so
it holds no HTTP client and no credential, and it never imports the router.

WHAT IT DOES
------------
`plan_decomposition` sizes one tool-free, single-turn, non-streaming request against a
window table the CALLER passes in (`windows`: model id -> context tokens; this repo has no
such table, so none is invented here). Three outcomes:
  * it fits the cheap model              -> no split ("fits_cheap"), serve normally;
  * it does not fit even the mid model   -> no split ("too_big_for_mid"), serve normally;
  * it fits mid but not cheap            -> split at natural boundaries into chunks that each
                                            fit the cheap model, in this order of preference:
                                            file headers, headings and rules, top-level code,
                                            blank lines, sentence ends, then a hard cut at
                                            whitespace. The chunks concatenate back to the
                                            payload exactly; nothing is dropped or duplicated.
`run_decomposition` sends each chunk to the cheap model (up to 4 at once), validates each reply
for completeness, RETRIES ONLY THE MISSING PIECE (twice at most), then stitches on the cheap
model, falling back to the mid model if the partial results do not fit the cheap window.
`result.response is None` always means "serve the request the normal way". A piece that
still fails after its retries abandons the whole attempt; it never stitches around a hole.

LIMITS, STATED UP FRONT
-----------------------
  * Splitting loses what spans the boundary. Map-then-merge summarising is lossy against one
    long-context call; the layer only takes summarize / explain / review, never code_fix or
    code_gen (atomic), and the caller can mark any request atomic with `x-cheaper-atomic: 1`.
  * It turns one upstream call into N+1, so it cannot meet spec section 8 (200 ms at p95) and
    the caller must opt in per request with `x-cheaper-decompose: 1`.
  * The saving is a price difference between the cheap and the mid model on the same tokens.
    That is an ESTIMATE, recorded as such. No measured saving is claimed.

Kill switch: CHEAPER_LAYER_DECOMPOSE=off|shadow|on (default off), CHEAPER_LAYERS_DISABLE=1,
x-cheaper-layers-off: decompose|all. `shadow` plans and records, and calls nothing.
"""

from __future__ import annotations

import asyncio
import re
from bisect import bisect_right
from dataclasses import dataclass, field
from typing import Any, Awaitable, Callable, Mapping, Optional

import layer_kit as lk
import task_class as tc

LAYER = "decompose"
OPT_IN_HEADER = "x-cheaper-decompose"
ATOMIC_HEADER = "x-cheaper-atomic"
ELIGIBLE_CLASSES = (tc.SUMMARIZE, tc.EXPLAIN, tc.REVIEW)
RESERVE_OUT = 2000                 # tokens kept free in a window for the reply
SAFETY = 0.9                       # headroom on top of the coarse token estimate
CHARS_PER_TOKEN = 3.5              # the same coarse figure layer_kit.est_tokens uses
MAX_RETRIES = 2
CONCURRENCY = 4
SUB_MAX_TOKENS = 1500
MERGE_MAX_TOKENS = 2500
INSTRUCTION_MAX_CHARS = 600

SUB_PREAMBLE = ("This is part {i} of {n} of one larger task. Do the task below for THIS PART only, "
                "completely and without referring to other parts.\n\nTASK: {instruction}\n\nPART {i} of {n}:\n")
MERGE_PREAMBLE = ("Below are the results for each part of one larger task. Combine them into one "
                  "final, coherent answer to the task. Do not drop anything that matters.\n\n"
                  "TASK: {instruction}\n\n")

# (pattern, cut at match END). Every level cuts at the END of its match, so a chunk begins at the
# header or the paragraph itself and not on the newline before it. Order is the order of preference.
_LEVELS = (
    (re.compile(r"\n(?=diff --git )"), True),
    (re.compile(r"\n(?=(?:#{1,3} \S|={3,}|-{3,}\s*$))", re.M), True),
    (re.compile(r"\n(?=(?:def |class |async def |function |export |public |private ))"), True),
    (re.compile(r"\n[ \t]*\n"), True),
    (re.compile(r"(?<=[.!?])\s+"), True),
)


def usable_tokens(window: int, reserve_out: int = RESERVE_OUT) -> int:
    return max(0, int((int(window) - reserve_out) * SAFETY))


def _cuts(text: str, s: int, e: int, level: int) -> list:
    rgx, at_end = _LEVELS[level]
    out = []
    for m in rgx.finditer(text, s, e):
        p = m.end() if at_end else m.start()
        if s < p < e:
            out.append(p)
    return out


def _hard_cut(text: str, s: int, e: int, max_chars: int) -> list:
    spans, cur = [], s
    while e - cur > max_chars:
        lo = cur + int(max_chars * 0.8)
        cut = max(text.rfind(" ", lo, cur + max_chars), text.rfind("\n", lo, cur + max_chars))
        cut = cut + 1 if cut > cur else cur + max_chars
        spans.append((cur, cut))
        cur = cut
    spans.append((cur, e))
    return spans


def _spans(text: str, s: int, e: int, max_chars: int, level: int) -> list:
    if e - s <= max_chars:
        return [(s, e)]
    if level >= len(_LEVELS):
        return _hard_cut(text, s, e, max_chars)
    cuts = _cuts(text, s, e, level)
    if not cuts:
        return _spans(text, s, e, max_chars, level + 1)
    spans, cur = [], s
    while cur < e:
        if e - cur <= max_chars:
            spans.append((cur, e))
            break
        i = bisect_right(cuts, cur + max_chars) - 1
        if i >= 0 and cuts[i] > cur:
            spans.append((cur, cuts[i]))
            cur = cuts[i]
        else:
            j = bisect_right(cuts, cur)
            nxt = cuts[j] if j < len(cuts) else e
            spans.extend(_spans(text, cur, nxt, max_chars, level + 1))
            cur = nxt
    return spans


def split_payload(payload: str, max_chars: int) -> list:
    """Chunks of `payload`, each at most `max_chars`, cut at the most natural boundary that
    fits. `"".join(chunks) == payload` always holds."""
    if max_chars < 1:
        raise ValueError("max_chars must be positive")
    return [payload[a:b] for a, b in _spans(payload, 0, len(payload), max_chars, 0)]


def split_task(text: str) -> tuple:
    """(instruction, payload): a short first paragraph followed by a much longer body is the
    instruction; anything else is all payload and the instruction is empty."""
    head, sep, rest = text.partition("\n\n")
    if sep and 0 < len(head) <= INSTRUCTION_MAX_CHARS and len(rest) >= 3 * len(head):
        return head.strip(), rest
    return "", text


@dataclass(frozen=True)
class Subtask:
    index: int
    text: str
    est_tokens: int


@dataclass(frozen=True)
class DecompPlan:
    action: str                       # "split" | "none"
    reason: str
    task_class: str = tc.DEFAULT
    instruction: str = ""
    subtasks: tuple = ()
    est_total_tokens: int = 0
    cheap_model: str = ""
    mid_model: str = ""


def plan_decomposition(body: Any, *, cheap_model: str, mid_model: str, windows: Mapping[str, int],
                       headers: Any = None, provider: str = "anthropic",
                       reserve_out: int = RESERVE_OUT) -> DecompPlan:
    def no(reason: str, cls: str = tc.DEFAULT) -> DecompPlan:
        return DecompPlan("none", reason, cls)

    if provider != "anthropic":
        return no("provider")
    if not lk.is_anthropic_messages(body):
        return no("shape")
    if (lk.header(headers, OPT_IN_HEADER) or "").strip().lower() not in ("1", "true", "yes"):
        return no("no_opt_in")
    if (lk.header(headers, ATOMIC_HEADER) or "").strip().lower() in ("1", "true", "yes"):
        return no("atomic_flag")
    if body.get("stream"):
        return no("stream")
    if lk.has_tools(body):
        return no("has_tools")
    if len(body["messages"]) != 1 or lk.last_user_has_tool_result(body):
        return no("not_single_plain_turn")
    cls = tc.classify(body)
    if cls.atomic:
        return no("atomic_class", cls.name)
    if cls.name not in ELIGIBLE_CLASSES:
        return no("class", cls.name)
    cheap_w, mid_w = windows.get(cheap_model), windows.get(mid_model)
    if not isinstance(cheap_w, int) or not isinstance(mid_w, int):
        return no("window_unknown", cls.name)
    text = lk.last_user_text(body)
    sysv = body.get("system")
    extra = len(sysv) if isinstance(sysv, str) else len(str(sysv or ""))
    total = lk.est_tokens(len(text) + extra)
    cheap_use, mid_use = usable_tokens(cheap_w, reserve_out), usable_tokens(mid_w, reserve_out)
    if total <= cheap_use:
        return no("fits_cheap", cls.name)
    if total > mid_use:
        return no("too_big_for_mid", cls.name)
    instruction, payload = split_task(text)
    overhead = lk.est_tokens(len(SUB_PREAMBLE) + len(instruction) + extra)
    budget = cheap_use - overhead
    if budget < 200:
        return no("window_too_small", cls.name)
    chunks = split_payload(payload, int(budget * CHARS_PER_TOKEN))
    subs = tuple(Subtask(i, c, lk.est_tokens(len(c))) for i, c in enumerate(chunks))
    return DecompPlan("split", "ok", cls.name, instruction, subs, total, cheap_model, mid_model)


# ---------------------------------------------------------------------------- the runner

Call = Callable[[dict], Awaitable[dict]]


@dataclass
class DecompResult:
    response: Optional[dict]
    action: str
    subtasks: int = 0
    retries: int = 0
    usages: list = field(default_factory=list)       # provider-reported, one per call made
    cost_decomposed: Optional[float] = None
    cost_baseline_est: Optional[float] = None


def _complete(resp: Any) -> bool:
    return (isinstance(resp, dict) and resp.get("type") != "error"
            and resp.get("stop_reason") != "max_tokens" and bool(lk.message_text(resp).strip()))


def _usage(resp: Any) -> Optional[dict]:
    u = resp.get("usage") if isinstance(resp, dict) else None
    return dict(u) if isinstance(u, dict) else None


def _price(price_fn: Optional[Callable], model: str, usage: Any) -> Optional[float]:
    if price_fn is None or not isinstance(usage, dict):
        return None
    try:
        v = price_fn(model, usage)
        return float(v) if v is not None else None
    except Exception:
        return None


def _one_body(model: str, text: str, max_tokens: int, system: Any) -> dict:
    b = {"model": model, "max_tokens": max_tokens, "messages": [{"role": "user", "content": text}]}
    if system:
        b["system"] = system
    return b


async def run_decomposition(body: Any, *, call: Call, cheap_model: str, mid_model: str,
                            windows: Mapping[str, int], headers: Any = None, session: str = "",
                            sink: Any = None, env: Optional[Mapping[str, str]] = None,
                            price_fn: Optional[Callable] = None,
                            provider: str = "anthropic") -> DecompResult:
    mode = lk.layer_mode(LAYER, headers, env)
    if mode == "off":
        return DecompResult(None, "off")
    with lk.timed() as t:
        plan = plan_decomposition(body, cheap_model=cheap_model, mid_model=mid_model,
                                  windows=windows, headers=headers, provider=provider)
    detail = {"task_class": plan.task_class, "subtasks": len(plan.subtasks),
              "est_total_tokens": plan.est_total_tokens,
              "split_sizes_est_tokens": [s.est_tokens for s in plan.subtasks][:50]}

    def emit(action: str, applied: bool, reason: str, **extra: Any) -> None:
        lk.emit(sink, lk.LayerEvent(LAYER, mode, action, applied, session=session, reason=reason,
                                    overhead_ms=t.ms, detail={**detail, **extra.pop("detail", {})},
                                    **extra))

    if plan.action != "split":
        emit("skip:" + plan.reason, False, plan.reason)
        return DecompResult(None, "skip:" + plan.reason)
    if mode == "shadow":
        emit("shadow", False, "ok")
        return DecompResult(None, "shadow")

    n, system = len(plan.subtasks), body.get("system")
    usages: list = []
    retries = 0
    sem = asyncio.Semaphore(CONCURRENCY)

    async def do_piece(sub: Subtask):
        nonlocal retries
        text = SUB_PREAMBLE.format(i=sub.index + 1, n=n, instruction=plan.instruction or "do what the text of this part asks") + sub.text
        for attempt in range(MAX_RETRIES + 1):
            async with sem:
                try:
                    r = await call(_one_body(cheap_model, text, SUB_MAX_TOKENS, system))
                except Exception:
                    r = None
            if r is not None:
                usages.append(_usage(r))
            if _complete(r):
                return r
            if attempt < MAX_RETRIES:
                retries += 1
        return None

    parts = await asyncio.gather(*(do_piece(s) for s in plan.subtasks))
    if any(p is None for p in parts):
        emit("error:piece_failed", False, "piece_failed", observed={"usages": usages},
             detail={"retries": retries})
        return DecompResult(None, "error:piece_failed", n, retries, usages)

    joined = "\n\n".join(f"[Part {i + 1}]\n{lk.message_text(p)}" for i, p in enumerate(parts))
    merge_text = MERGE_PREAMBLE.format(instruction=plan.instruction or "do what the text of this part asks") + joined
    merge_tokens = lk.est_tokens(len(merge_text))
    merge_model = cheap_model if merge_tokens <= usable_tokens(windows[cheap_model]) else mid_model
    if merge_tokens > usable_tokens(windows[merge_model]):
        emit("error:merge_too_big", False, "merge_too_big", observed={"usages": usages})
        return DecompResult(None, "error:merge_too_big", n, retries, usages)
    try:
        final = await call(_one_body(merge_model, merge_text, MERGE_MAX_TOKENS, system))
    except Exception:
        final = None
    if final is not None:
        usages.append(_usage(final))
    if not _complete(final):
        emit("error:merge_failed", False, "merge_failed", observed={"usages": usages})
        return DecompResult(None, "error:merge_failed", n, retries, usages)

    costs = [_price(price_fn, cheap_model, u) for u in usages[:-1]] + [_price(price_fn, merge_model, usages[-1])]
    cost = sum(costs) if costs and all(c is not None for c in costs) else None
    out_u = usages[-1] or {}
    base = _price(price_fn, mid_model, {"input_tokens": plan.est_total_tokens,
                                        "output_tokens": out_u.get("output_tokens") or 0})
    emit("decompose", True, "ok", observed={"usages": usages},
         detail={"retries": retries, "merge_model": merge_model, "cost_decomposed": cost,
                 "cost_baseline_est": base})
    return DecompResult(final, "decompose", n, retries, usages, cost, base)

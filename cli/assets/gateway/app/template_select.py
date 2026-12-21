"""Layer: cost-aware prompt-template selection (second-wave layer 5, kill switch `template_select`).

THE SPEC, AND WHAT THE REPO CAN SUPPORT
---------------------------------------
The spec: keep short / medium / full variants of each system prompt and tool schema, track per task
class the shortest variant whose success rate is within 5% of full, start new classes on full, allow
shortening after 20 observed successes, retire a variant that loses more than 5% at once, let the
user force full, log token savings and success-rate deltas per variant.

Four premises fail against this repo (evidence and numbers: docs/infra-savings/2026-12-21-template-select.md):

  1. The gateway does not author `system` or `tools`; the harness does. Rewriting them is a change of
     meaning, and it moves the provider cache prefix. Cheaper authors only a few hundred tokens of
     text (the budget hint, the cascade strings, the triage prompt).
  2. The saving of a shorter head is small and its sign depends on WHEN it starts. Cache reads are 98%
     of input tokens, so a token removed from the head is worth 0.1x, not 1x: about 0.22% of spend
     per 1,000 tokens, 9.7x less than a full-price count, and only if the session is pinned to the
     shorter head from its first call. A mid-session switch rewrites the whole cached prefix (on
     average 8.6 calls' spend) and pays back only after 397 to 3,969 more calls.
  3. There is no success label on the gateway. `on_complete` carries counts; `learning_store` keeps a
     re-ask similarity whose threshold is unvalidated, off by default. A status 200 is not a success.
  4. Task class changes every turn, so per-request selection of a HEAD variant would flip the cached
     head at about 8.6 calls' spend each time.

WHAT THIS MODULE IS
-------------------
A pure library: a registry of human-approved variants, the selection state machine, the retirement
logic, two application slots and the ledger. Outcomes come from an INJECTED feed (`Selector.
record_outcome`); live outcome collection is phase two. With an empty registry every call is a no-op.

  tail slot   text Cheaper itself appends to the last user turn (the budget hint, a cascade string).
              That region is never cached, so a per-request, per-class choice is free.
  head slot   a system block or a tool DESCRIPTION, keyed by the sha256 of that block's text. Chosen
              once at a session's first call (a conversation of one message) and frozen for the
              session. Only the description of a tool is ever replaced: never its name, its
              `input_schema` or its `cache_control`. A session first seen mid-conversation is pinned
              to full.

STATE MACHINE, per cell = (template, task class). A class outside summarize / explain / review
(critical, default) never has a cell and is never shortened:

    full ──20 successes on full──> trial          (Policy.eligible_after)
    trial: rungs are tried ONE AT A TIME, medium then short (a rung is `candidate` only when every
           shallower rung is `adopted`); `locked` rungs wait their turn
    candidate ──enough evidence, within tolerance──> adopted
    candidate | adopted ──drop of more than tolerance, at once──> retired   (sticky; deeper rungs locked)

  "Within 5%" is read as ABSOLUTE success-rate points (Policy.tolerance = 1/20, an exact Fraction, so
  the boundary is exact). Adoption is conservative (Wilson bounds, a sample floor); retirement is
  eager (point estimate), because a false retirement costs a missed saving and a false adoption
  serves a worse prompt. `Policy.spec_literal()` is the spec's bare reading. Each of these choices is
  an owner decision, named in the doc.

  Arms are hashed from (cell, key), never random: a holdout slice stays on full so the baseline does
  not go stale, an explore slice serves the candidate, the rest serves the shortest adopted rung.

KILL SWITCHES: CHEAPER_LAYER_TEMPLATE_SELECT=off|shadow|on (default off), CHEAPER_LAYERS_DISABLE=1,
`x-cheaper-layers-off: template_select|all`, and the user's own `x-cheaper-template: full` per
request or CHEAPER_TEMPLATE_FORCE_FULL=1. Shadow serves full and records what it WOULD have served.
Every fault, unknown hash or unapproved variant resolves to full.

WHAT IT RECORDS. Avoided tokens are an ESTIMATE (characters / 4, fewer tokens than the 3.5 chars the
kit uses for size gates, because over-counting a saving is the unsafe direction), valued at the
cache-read rate for a head slot and the fresh rate for a tail slot, in `layer_events` under this
layer's own name: never blended into routing savings. A forced mid-session switch is recorded as
`tokens_spent`.

NOT WIRED. No file in `app/` calls this module. The `app.py` hooks are a patch under
docs/infra-savings/ for the decide-path owner (board hard rule 1). Without the injected outcome
feed no cell leaves `full`, so wiring it alone changes no request.
"""

from __future__ import annotations

import hashlib
import json
import math
import os
import re
import tempfile
import threading
import time
from collections import OrderedDict
from dataclasses import dataclass, field
from fractions import Fraction
from typing import Any, Callable, Iterable, Mapping, Optional

import cache_prefix as cp
import layer_kit as lk
import layers
import task_class as tc

LAYER = "template_select"

FULL, MEDIUM, SHORT = "full", "medium", "short"
LADDER = (MEDIUM, SHORT)                       # the order rungs are tried, one at a time
SLOT_TAIL, SLOT_SYSTEM, SLOT_TOOL = "tail", "system", "tool"
PHASE_FULL, PHASE_TRIAL = "full", "trial"
LOCKED, CANDIDATE, ADOPTED, RETIRED = "locked", "candidate", "adopted", "retired"

FORCE_HEADER = "x-cheaper-template"            # `full` forces the full variant for this request
FORCE_ENV = "CHEAPER_TEMPLATE_FORCE_FULL"
VARIANTS_ENV = "CHEAPER_TEMPLATE_VARIANTS"     # an optional local JSON file of approved variants
STATE_ENV = "CHEAPER_TEMPLATE_STATE"
MAX_VARIANT_CHARS = 20_000
MAX_PINS = 500
BASIS_TAIL = "est_chars_div4_fresh"            # <= 40 chars: layer_events.basis is cut at 40
BASIS_HEAD = "est_chars_div4_cache_read"
EST_BASIS_TAIL = "characters removed / 4 per token, valued at the fresh input rate (uncached tail)"
EST_BASIS_HEAD = ("characters removed / 4 per token, valued at the cache-read rate "
                  "(head pinned from the session's first call)")
DEFAULT_REASK_SIM = 0.8                        # mirrors learning_store.DEFAULT_REASK_SIM (display default)
_TRUTHY = ("1", "true", "yes", "on")

COUNTERS = layers.Counters()                   # this layer's own; /api/v1/layers can add it later


# ----------------------------------------------------------------------------- policy


@dataclass(frozen=True)
class Policy:
    eligible_after: int = 20                   # spec: observed SUCCESSES on full before shortening
    tolerance: Fraction = Fraction(1, 20)      # spec: "within 5%", read as absolute points
    min_trial_n: int = 20                      # floor on a rung's observations before it may be adopted
    adopt_z: float = 1.645                     # Wilson z for the adoption test; 0 = point estimates
    retire_min_n: int = 5                      # observations before a drop can retire a rung
    holdout_rate: float = 0.10                 # share of a trial cell kept on full as the control
    explore_rate: float = 0.20                 # share of a trial cell that serves the candidate rung
    eligible_classes: tuple = (tc.SUMMARIZE, tc.EXPLAIN, tc.REVIEW)
    chars_per_token: float = 4.0               # savings estimate; conservative

    def __post_init__(self) -> None:
        # A critical class can never be shortened, whatever the caller passes.
        object.__setattr__(self, "eligible_classes", tuple(
            c for c in self.eligible_classes if c in tc.CLASSES and c not in tc.CRITICAL))
        object.__setattr__(self, "tolerance", Fraction(self.tolerance))

    @classmethod
    def spec_literal(cls) -> "Policy":
        """The spec's bare reading: any single failure retires, one success adopts."""
        return cls(adopt_z=0.0, min_trial_n=1, retire_min_n=1)


# ----------------------------------------------------------------------------- statistics


def wilson(ok: int, n: int, z: float) -> tuple[float, float]:
    """Wilson score interval for a proportion; (p, p) when z == 0, (0, 1) when n == 0."""
    if n <= 0:
        return 0.0, 1.0
    p = ok / n
    if z <= 0:
        return p, p
    z2 = z * z
    denom = 1.0 + z2 / n
    centre = (p + z2 / (2 * n)) / denom
    half = z * math.sqrt(p * (1 - p) / n + z2 / (4 * n * n)) / denom
    return max(0.0, centre - half), min(1.0, centre + half)


@dataclass
class Counts:
    n: int = 0
    ok: int = 0

    def add(self, success: bool) -> None:
        self.n += 1
        self.ok += 1 if success else 0

    @property
    def rate(self) -> Optional[float]:
        return None if not self.n else self.ok / self.n


# ----------------------------------------------------------------------------- registry


def sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


@dataclass(frozen=True)
class Variant:
    level: str
    text: str
    approved_by: str = ""                      # empty = a draft: it is never served
    fp: str = field(default="", compare=False)  # fingerprint of the text: counts belong to ONE wording

    def __post_init__(self) -> None:
        object.__setattr__(self, "fp", sha256_text(self.text)[:12])


@dataclass(frozen=True)
class Template:
    id: str
    slot: str
    full_sha: str = ""                         # head slots: sha256 of the block text
    full_fmt: str = ""                         # tail slots: the exact text, with {field} placeholders
    fields: tuple = ()                         # tail placeholders; all digits
    name: str = ""                             # tool slot: the tool name must match too
    variants: Mapping = field(default_factory=dict)

    def ladder(self) -> tuple:
        return tuple(lv for lv in LADDER
                     if lv in self.variants and self.variants[lv].approved_by
                     and self.variants[lv].text)


# Cheaper's own text. The wording is pinned to the live modules by a test, not imported here.
BUILTIN_TAIL = (
    Template("budget_hint", SLOT_TAIL, full_fmt="Keep your answer concise: aim for no more than "
                                                "about {target} tokens.", fields=("target",)),
    Template("cascade_confidence", SLOT_TAIL, full_fmt=(
        "At the very end of your reply, add one line of the form <confidence>0.00</confidence> "
        "giving, as a number from 0 to 1, how likely it is that your answer is correct and complete.")),
)


def _placeholders(fmt: str) -> list:
    return sorted(re.findall(r"\{([a-z_]+)\}", fmt))


def _tail_regex(t: Template) -> "re.Pattern":
    rx = re.escape(t.full_fmt)
    for f in t.fields:
        rx = rx.replace(re.escape("{" + f + "}"), r"(?P<%s>\d+)" % f)
    return re.compile(rx + r"\Z")


def _render(fmt: str, params: Mapping) -> str:
    for k, v in params.items():
        fmt = fmt.replace("{" + k + "}", str(v))
    return fmt


class Registry:
    """The approved variants. Built-in tail templates are present with no variants; everything else
    comes from a document the owner approved. A malformed entry is skipped and named in `rejected`
    (never its text), and the registry stays usable."""

    def __init__(self, templates: Iterable[Template] = ()) -> None:
        self.tail: dict = {}
        self.system: dict = {}
        self.tool: dict = {}
        self.rejected: list = []
        self._rx: dict = {}
        for t in list(BUILTIN_TAIL) + list(templates):
            self.add(t)

    def add(self, t: Template) -> None:
        if t.slot == SLOT_TAIL:
            self.tail[t.id] = t
            self._rx[t.id] = _tail_regex(t)
        elif t.slot == SLOT_SYSTEM:
            self.system[t.full_sha] = t
        elif t.slot == SLOT_TOOL:
            self.tool[(t.name, t.full_sha)] = t

    def has_variants(self, *slots: str) -> bool:
        pools = {SLOT_TAIL: self.tail, SLOT_SYSTEM: self.system, SLOT_TOOL: self.tool}
        return any(t.ladder() for s in (slots or tuple(pools)) for t in pools[s].values())

    def tail_rx(self, tid: str) -> "re.Pattern":
        return self._rx[tid]

    @classmethod
    def from_document(cls, doc: Any) -> "Registry":
        reg = cls()
        if not isinstance(doc, dict) or doc.get("version") != 1:
            reg.rejected.append("document: not a version 1 object")
            return reg
        for slot, adder in ((SLOT_TAIL, reg._add_tail), (SLOT_SYSTEM, reg._add_head),
                            (SLOT_TOOL, reg._add_head)):
            entries = doc.get(slot)
            for i, e in enumerate(entries if isinstance(entries, list) else []):
                try:
                    adder(e, i) if slot == SLOT_TAIL else adder(slot, e, i)
                except Exception as exc:                 # one bad entry never costs the others
                    reg.rejected.append(f"{slot}[{i}]: {type(exc).__name__}")
        return reg

    @staticmethod
    def _variants(e: Any, full_len: Optional[int], need: Optional[list]) -> dict:
        out = {}
        raw = e.get("variants") if isinstance(e, dict) else None
        for lv, v in (raw.items() if isinstance(raw, dict) else ()):
            if lv not in LADDER or not isinstance(v, dict):
                continue
            text, who = v.get("text"), v.get("approved_by")
            if not (isinstance(text, str) and text.strip() and 0 < len(text) <= MAX_VARIANT_CHARS):
                continue
            if full_len is not None and len(text) >= full_len:
                continue                       # a "shorter" variant that is not shorter
            if need is not None and _placeholders(text) != need:
                continue                       # a tail variant must keep every {field} and add none
            if isinstance(who, str) and who.strip():
                out[lv] = Variant(lv, text, who.strip())
        return out

    def _add_tail(self, e: Any, i: int) -> None:
        base = self.tail.get(e.get("template")) if isinstance(e, dict) else None
        if base is None:
            self.rejected.append(f"tail[{i}]: unknown template")
            return
        vs = self._variants(e, len(base.full_fmt), _placeholders(base.full_fmt))
        self.add(Template(base.id, SLOT_TAIL, full_fmt=base.full_fmt, fields=base.fields,
                          variants={**base.variants, **vs}))

    def _add_head(self, slot: str, e: Any, i: int) -> None:
        sha = e.get("full_sha256") if isinstance(e, dict) else None
        name = e.get("name") if isinstance(e, dict) else ""
        if not (isinstance(sha, str) and re.fullmatch(r"[0-9a-f]{64}", sha)):
            self.rejected.append(f"{slot}[{i}]: bad full_sha256")
            return
        if slot == SLOT_TOOL and not (isinstance(name, str) and name):
            self.rejected.append(f"{slot}[{i}]: a tool entry needs its name")
            return
        vs = self._variants(e, None, None)
        if not vs:
            self.rejected.append(f"{slot}[{i}]: no approved variant")
            return
        tid = f"system:{sha[:16]}" if slot == SLOT_SYSTEM else f"tool:{name}:{sha[:16]}"
        self.add(Template(tid, slot, full_sha=sha, name=name if slot == SLOT_TOOL else "",
                          variants=vs))

    @classmethod
    def from_file(cls, path: Optional[str]) -> "Registry":
        """Never raises: a missing or broken file is an empty registry with the reason recorded."""
        if not path:
            return cls()
        try:
            with open(os.path.expanduser(path), encoding="utf-8") as fh:
                return cls.from_document(json.load(fh))
        except Exception as exc:
            reg = cls()
            reg.rejected.append("file: " + type(exc).__name__)
            return reg


# ----------------------------------------------------------------------------- selection


class Ticket:
    """One served choice, closed by exactly one outcome."""
    __slots__ = ("cell_key", "level", "closed")

    def __init__(self, cell_key: tuple, level: str) -> None:
        self.cell_key, self.level, self.closed = cell_key, level, False


@dataclass(frozen=True)
class Choice:
    level: str                                  # what is served
    reason: str
    variant: Optional[Variant] = None           # set when level != full
    would: Optional[str] = None                 # shadow: the level that would have been served
    ticket: Optional[Ticket] = None
    switch: bool = False                        # a forced mid-session change of a pinned head
    cell_key: Optional[tuple] = None


@dataclass
class LevelState:
    status: str = LOCKED
    counts: Counts = field(default_factory=Counts)
    uses: int = 0
    est_tokens_avoided: int = 0
    fp: str = ""                                # the wording these counts were gathered on


@dataclass
class Cell:
    phase: str = PHASE_FULL
    forced_full: bool = False
    full: Counts = field(default_factory=Counts)
    full_uses: int = 0
    levels: dict = field(default_factory=dict)  # rung -> LevelState, in ladder order
    censored: int = 0


def _arm_hash(cell_id: str, key: str) -> float:
    h = hashlib.blake2b(f"{LAYER}|{cell_id}|{key}".encode("utf-8", "replace"), digest_size=8).digest()
    return int.from_bytes(h, "big") / 2.0 ** 64


class Selector:
    def __init__(self, registry: Optional[Registry] = None, policy: Optional[Policy] = None, *,
                 arm: Optional[Callable[[str, str], float]] = None, max_pins: int = MAX_PINS) -> None:
        self.registry = registry if registry is not None else Registry()
        self.policy = policy or Policy()
        self._arm = arm or _arm_hash
        self._cells: dict = {}
        self._pins: "OrderedDict" = OrderedDict()
        self._max_pins = max_pins
        self._lock = threading.RLock()

    # ------------------------------------------------------------------ state machine

    def _cell(self, tmpl: Template, cls: str) -> Cell:
        key = (tmpl.id, cls)
        cell = self._cells.get(key)
        if cell is None:
            cell = Cell()
            self._cells[key] = cell
        self._sync(cell, tmpl)
        return cell

    def _sync(self, cell: Cell, tmpl: Template) -> None:
        """Make the cell's rungs the template's CURRENT approved ones, in ladder order. Counts belong
        to one wording: a rung whose text changed starts over, and so does every rung below it. A
        rung the registry no longer offers is dropped, so a restored state can never name a variant
        that is not there."""
        new, reset = {}, False
        for lv in tmpl.ladder():
            st, fp = cell.levels.get(lv), tmpl.variants[lv].fp
            if st is None or reset or st.fp != fp:
                st, reset = LevelState(fp=fp), True
            new[lv] = st
        cell.levels = new
        self._unlock(cell)

    @staticmethod
    def _unlock(cell: Cell) -> None:
        """Rungs are tried one at a time: the first once the trial starts, each later one only when
        the rung above it is adopted. A retired rung leaves everything below it locked."""
        if cell.phase != PHASE_TRIAL:
            return
        prev = None
        for st in cell.levels.values():
            if st.status == LOCKED and (prev is None or prev.status == ADOPTED):
                st.status = CANDIDATE
            prev = st

    def _worse(self, v: Counts, full: Counts) -> bool:
        p = self.policy
        return bool(v.n >= max(1, p.retire_min_n) and full.n
                    and Fraction(full.ok, full.n) - Fraction(v.ok, v.n) > p.tolerance)

    def _non_inferior(self, v: Counts, full: Counts) -> bool:
        p = self.policy
        if v.n < max(1, p.min_trial_n) or not full.n:
            return False
        if p.adopt_z <= 0:
            return Fraction(v.ok, v.n) >= Fraction(full.ok, full.n) - p.tolerance
        return wilson(v.ok, v.n, p.adopt_z)[0] >= wilson(full.ok, full.n, p.adopt_z)[1] - float(p.tolerance)

    def _advance(self, cell: Cell) -> None:
        if cell.phase == PHASE_FULL and cell.full.ok >= self.policy.eligible_after:
            cell.phase = PHASE_TRIAL
        if cell.phase != PHASE_TRIAL:
            return
        self._unlock(cell)
        rungs = list(cell.levels.values())
        for i, st in enumerate(rungs):                       # retirement first, and at once
            if st.status in (CANDIDATE, ADOPTED) and self._worse(st.counts, cell.full):
                st.status = RETIRED
                for deeper in rungs[i + 1:]:
                    if deeper.status == CANDIDATE:
                        deeper.status = LOCKED
        for st in rungs:                                     # then adoption, one rung at a time
            if st.status == CANDIDATE and self._non_inferior(st.counts, cell.full):
                st.status = ADOPTED
        self._unlock(cell)

    def _level_for(self, cell: Cell, u: float) -> tuple:
        p = self.policy
        if cell.forced_full:
            return FULL, "cell_forced_full"
        if cell.phase == PHASE_FULL:
            return FULL, f"warming:{cell.full.ok}/{p.eligible_after}"
        if u < p.holdout_rate:
            return FULL, "holdout"
        cand = next((lv for lv, s in cell.levels.items() if s.status == CANDIDATE), None)
        if cand and u < p.holdout_rate + p.explore_rate:
            return cand, "explore"
        for lv in (SHORT, MEDIUM):
            st = cell.levels.get(lv)
            if st is not None and st.status == ADOPTED:
                return lv, "adopted"
        return FULL, "no_adopted"

    # ------------------------------------------------------------------ choosing

    def choose(self, tmpl: Template, task_class: str, key: str, *, session: str = "",
               forced: bool = False, conversation_start: bool = False,
               has_thinking: bool = False, shadow: bool = False) -> Choice:
        """The variant to serve for one template on one request: every refusal is `full` with a
        reason. Head slots are pinned per session (see the module docstring)."""
        if forced:
            return Choice(FULL, "forced_full")
        if not tmpl.ladder():
            return Choice(FULL, "no_variants")
        head = tmpl.slot != SLOT_TAIL
        if head and not session:
            return Choice(FULL, "no_session")
        with self._lock:
            pin = self._pins.get((session, tmpl.id)) if head else None
            if pin is not None:
                # Once pinned, the head is served as pinned whatever class a later turn has: a flip
                # to full for one critical turn and back would rewrite the cached prefix twice.
                self._pins.move_to_end((session, tmpl.id))
                return self._pinned(tmpl, session, pin, has_thinking, shadow)
            if task_class not in self.policy.eligible_classes:
                return Choice(FULL, "class_not_eligible")
            if head and not conversation_start:
                if not shadow:
                    self._pin(session, tmpl, FULL, None)    # frozen on full: no cache rewrite
                return Choice(FULL, "mid_conversation")
            cell_key = (tmpl.id, task_class)
            cell = self._cell(tmpl, task_class)
            level, reason = self._level_for(cell, self._arm(f"{tmpl.id}|{task_class}", key))
            if shadow:
                return Choice(FULL, reason, would=None if level == FULL else level,
                              ticket=Ticket(cell_key, FULL), cell_key=cell_key)
            if head:
                self._pin(session, tmpl, level, cell_key)
            return self._serve(tmpl, cell, cell_key, level, reason)

    def _serve(self, tmpl: Template, cell: Cell, cell_key: tuple, level: str, reason: str,
               switch: bool = False) -> Choice:
        if level != FULL and level not in cell.levels:
            level, reason = FULL, "variant_gone"
        if level == FULL:
            cell.full_uses += 1
            return Choice(FULL, reason, ticket=Ticket(cell_key, FULL), switch=switch, cell_key=cell_key)
        cell.levels[level].uses += 1
        return Choice(level, reason, variant=tmpl.variants[level], ticket=Ticket(cell_key, level),
                      switch=switch, cell_key=cell_key)

    def _pin(self, session: str, tmpl: Template, level: str, cell_key: Optional[tuple]) -> None:
        self._pins[(session, tmpl.id)] = (level, cell_key)
        self._pins.move_to_end((session, tmpl.id))
        while len(self._pins) > self._max_pins:
            self._pins.popitem(last=False)

    def _pinned(self, tmpl: Template, session: str, pin: tuple, has_thinking: bool,
                shadow: bool) -> Choice:
        level, cell_key = pin
        cell = self._cells.get(cell_key) if cell_key else None
        if cell is None:                                     # pinned on a mid-conversation first sight
            return Choice(FULL, "pinned_full")
        self._sync(cell, tmpl)
        if level == FULL:
            if shadow:
                return Choice(FULL, "pinned", ticket=Ticket(cell_key, FULL), cell_key=cell_key)
            return self._serve(tmpl, cell, cell_key, FULL, "pinned")
        st = cell.levels.get(level)
        dead = cell.forced_full or st is None or st.status == RETIRED
        if dead and not has_thinking:
            # A retired rung leaves at once, even though the swap rewrites the cached prefix:
            # quality before cache. Under thinking blocks a head change is unverified, so it waits.
            if shadow:
                return Choice(FULL, "pin_retired", ticket=Ticket(cell_key, FULL), cell_key=cell_key)
            self._pins[(session, tmpl.id)] = (FULL, cell_key)
            return self._serve(tmpl, cell, cell_key, FULL, "pin_retired", switch=True)
        reason = "pin_kept_thinking" if dead else "pinned"
        if shadow:
            return Choice(FULL, reason, would=level, ticket=Ticket(cell_key, FULL), cell_key=cell_key)
        return self._serve(tmpl, cell, cell_key, level, reason)

    # ------------------------------------------------------------------ outcomes (injected feed)

    def record_outcome(self, ticket: Optional[Ticket], success: Optional[bool], signal: str = "") -> bool:
        """Close one ticket. `success` None is censored (no later turn, or not attributable to the
        variant): counted apart, never a success. Idempotent. True only when a count was added."""
        if ticket is None:
            return False
        with self._lock:
            if ticket.closed:
                return False
            ticket.closed = True
            cell = self._cells.get(ticket.cell_key)
            if cell is None:
                return False
            if success is None:
                cell.censored += 1
                return False
            if ticket.level == FULL:
                cell.full.add(bool(success))
            else:
                st = cell.levels.get(ticket.level)
                if st is None:
                    return False
                st.counts.add(bool(success))
            self._advance(cell)
            return True

    def note_savings(self, choice: Choice, tokens: int) -> None:
        if choice.cell_key is None or choice.level == FULL or tokens <= 0:
            return
        with self._lock:
            cell = self._cells.get(choice.cell_key)
            if cell is not None and choice.level in cell.levels:
                cell.levels[choice.level].est_tokens_avoided += int(tokens)

    # ------------------------------------------------------------------ controls and reports

    def set_force_full(self, template_id: str, task_class: str, on: bool = True) -> bool:
        """Force the full variant for one cell (the user's switch). True when the cell exists."""
        with self._lock:
            cell = self._cells.get((template_id, task_class))
            if cell is None:
                return False
            cell.forced_full = bool(on)
            return True

    def report(self) -> dict:
        """Per cell and per variant: observations, success rate, delta against full in points,
        uses and the ESTIMATED tokens avoided. A delta is None until both sides have data."""
        out = []
        with self._lock:
            for (tid, cls), c in sorted(self._cells.items()):
                variants = {}
                for lv, st in c.levels.items():
                    d = None
                    if st.counts.n and c.full.n:
                        d = round((st.counts.ok / st.counts.n - c.full.ok / c.full.n) * 100, 2)
                    variants[lv] = {"status": st.status, "n": st.counts.n, "ok": st.counts.ok,
                                    "rate": st.counts.rate, "delta_vs_full_points": d,
                                    "uses": st.uses, "est_tokens_avoided": st.est_tokens_avoided}
                out.append({"template": tid, "task_class": cls, "phase": c.phase,
                            "forced_full": c.forced_full, "censored": c.censored,
                            "full": {"n": c.full.n, "ok": c.full.ok, "rate": c.full.rate,
                                     "uses": c.full_uses},
                            "variants": variants})
        p = self.policy
        return {"cells": out, "est_basis": "characters / 4 per token; an estimate, not a measurement",
                "policy": {"eligible_after": p.eligible_after,
                           "tolerance_points": float(p.tolerance) * 100, "min_trial_n": p.min_trial_n,
                           "adopt_z": p.adopt_z, "retire_min_n": p.retire_min_n,
                           "holdout_rate": p.holdout_rate, "explore_rate": p.explore_rate}}

    def snapshot(self) -> dict:
        with self._lock:
            return {"v": 1, "cells": [
                {"key": [tid, cls], "phase": c.phase, "forced_full": c.forced_full,
                 "full": [c.full.n, c.full.ok], "full_uses": c.full_uses, "censored": c.censored,
                 "levels": {lv: {"status": s.status, "n": s.counts.n, "ok": s.counts.ok,
                                 "uses": s.uses, "est": s.est_tokens_avoided, "fp": s.fp}
                            for lv, s in c.levels.items()}}
                for (tid, cls), c in self._cells.items()]}

    def restore(self, snap: Any) -> int:
        """Load counts saved by `snapshot`. Malformed cells are skipped; returns cells restored."""
        n = 0
        if not isinstance(snap, dict) or snap.get("v") != 1:
            return 0
        with self._lock:
            for e in snap.get("cells") or []:
                try:
                    tid, cls = e["key"]
                    c = Cell(phase=e["phase"] if e["phase"] in (PHASE_FULL, PHASE_TRIAL) else PHASE_FULL,
                             forced_full=bool(e["forced_full"]), censored=int(e["censored"]),
                             full_uses=int(e["full_uses"]))
                    c.full = Counts(int(e["full"][0]), int(e["full"][1]))
                    for lv, s in e["levels"].items():
                        if lv not in LADDER:
                            raise ValueError("level")
                        st = s["status"] if s["status"] in (LOCKED, CANDIDATE, ADOPTED, RETIRED) else LOCKED
                        c.levels[lv] = LevelState(st, Counts(int(s["n"]), int(s["ok"])),
                                                  int(s["uses"]), int(s["est"]), str(s.get("fp", "")))
                    self._cells[(str(tid), str(cls))] = c
                    n += 1
                except Exception:
                    continue
        return n

    def save(self, path: str) -> None:
        """Counts only, no text: atomic and mode 0600, local-only."""
        d = os.path.dirname(os.path.abspath(path))
        os.makedirs(d, mode=0o700, exist_ok=True)
        fd, tmp = tempfile.mkstemp(dir=d, prefix=".template_select.")
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as fh:
                json.dump(self.snapshot(), fh, separators=(",", ":"))
            os.chmod(tmp, 0o600)
            os.replace(tmp, path)
        except Exception:
            try:
                os.unlink(tmp)
            except OSError:
                pass
            raise

    def load(self, path: str) -> int:
        try:
            with open(path, encoding="utf-8") as fh:
                return self.restore(json.load(fh))
        except Exception:
            return 0


def outcome_from_learning_row(row: Mapping, *, tau: float = DEFAULT_REASK_SIM) -> Optional[bool]:
    """Map one `learning_store` turn row to an outcome for `record_outcome`. Pure.

    None (censored) when there is no later turn yet, or when the failure is not attributable to the
    prompt (a 429 or a 5xx). False for a 400/422, a tool error in the turn, or a re-ask at or above
    `tau`. True otherwise. `tau` is unvalidated (learning loop, design section 8): this mapping is
    a stand-in until a validated label exists, and nothing in this module calls it."""
    st = row.get("status")
    try:
        st = int(st) if st is not None else None
    except (TypeError, ValueError):
        st = None
    if st is not None and not 200 <= st < 300:
        return False if st in (400, 422) else None
    if row.get("tool_errors"):
        return False
    sim = row.get("sim_next")
    if sim is None:
        return None
    return float(sim) < tau


# ----------------------------------------------------------------------------- mode


def mode(headers: Any = None, env: Optional[Mapping[str, str]] = None) -> str:
    """off | shadow | on. `layer_kit.layer_mode` when this layer is registered in `LAYERS`, and the same
    rules, in the same order, when it is not: registering it is a patch (docs/infra-savings), and
    this layer must behave the same before and after. Fail-closed: anything unknown is off."""
    if LAYER in lk.LAYERS:
        return lk.layer_mode(LAYER, headers, env)
    env = lk._default_env() if env is None else env
    if str(env.get(lk.ENV_DISABLE_ALL, "")).strip().lower() in _TRUTHY:
        return "off"
    kill = lk.header(headers, lk.KILL_HEADER)
    if kill is not None:
        names = {p.strip().lower() for p in kill.split(",") if p.strip()}
        if names & {"all", "1", "true", "yes", LAYER}:
            return "off"
    raw = str(env.get(lk.ENV_PREFIX + LAYER.upper(), "off")).strip().lower()
    return raw if raw in lk.MODES else "off"


def _forced(headers: Any, env: Optional[Mapping[str, str]]) -> bool:
    if str(lk.header(headers, FORCE_HEADER) or "").strip().lower() == FULL:
        return True
    e = os.environ if env is None else env
    return str(e.get(FORCE_ENV, "")).strip().lower() in _TRUTHY


# ----------------------------------------------------------------------------- applying


def _est_tokens(old: str, new: str, cpt: float) -> int:
    return int(max(0, len(old) - len(new)) / cpt)


def _text_of(block: Any) -> Optional[str]:
    if isinstance(block, dict) and block.get("type") == "text" and isinstance(block.get("text"), str):
        return block["text"]
    return None


class _Applied:
    """One request's handle: `head`, then the caller's other layers, then `tail`, then `complete`."""

    def __init__(self, sel: Selector, md: str, headers: Any, session: str, model: str,
                 record_event: Callable, env: Optional[Mapping[str, str]], sink: Any) -> None:
        self.sel, self.mode, self.session, self.model = sel, md, session, model
        self.record_event, self.sink = record_event, sink
        self.forced = _forced(headers, env)
        self.served: list = []                 # (slot, template_id, level, est_tokens, switch)
        self.tickets: list = []                # for the injected outcome feed (phase two)
        self._cls: Optional[str] = None

    def _class(self, body: dict) -> str:
        if self._cls is None:
            self._cls = tc.classify(body).name
        return self._cls

    def _consider(self, tmpl: Template, body: dict, old: str, key: str, t0: float,
                  start: bool = False, thinking: bool = False,
                  params: Optional[Mapping] = None) -> Optional[str]:
        """Choose for one matched block, record the event, and return the replacement text, or
        None when the block is left as the caller sent it. `params` fills a tail placeholder, so a
        variant is measured as it will be sent, not as it is stored."""
        sel = self.sel
        ch = sel.choose(tmpl, self._class(body), key, session=self.session, forced=self.forced,
                        conversation_start=start, has_thinking=thinking, shadow=self.mode == "shadow")
        v = ch.variant if ch.variant is not None else (tmpl.variants.get(ch.would) if ch.would else None)
        vtext = None if v is None else (_render(v.text, params) if params else v.text)
        shorter = vtext is not None and 0 < len(vtext) < len(old)
        est = _est_tokens(old, vtext, sel.policy.chars_per_token) if shorter else 0
        applied = ch.variant is not None and self.mode == "on" and shorter
        if ch.variant is not None and not applied:
            sel.record_outcome(ch.ticket, None)            # nothing changed: never counted against it
        elif ch.ticket is not None:
            self.tickets.append(ch.ticket)
        if applied:
            sel.note_savings(ch, est)
        if applied or ch.switch:                           # a switch back to full is a cost to record
            self.served.append((tmpl.slot, tmpl.id, ch.level, est if applied else 0, ch.switch))
        action = "apply" if applied else ("shadow" if ch.would else "skip:" + ch.reason.split(":")[0])
        COUNTERS.bump(f"{tmpl.slot}.{action}")
        basis = EST_BASIS_TAIL if tmpl.slot == SLOT_TAIL else EST_BASIS_HEAD
        lk.emit(self.sink, lk.LayerEvent(
            LAYER, self.mode, action, applied, session=self.session, reason=ch.reason,
            est_tokens_avoided=est or None, est_basis=basis if est else None,
            overhead_ms=(time.perf_counter() - t0) * 1000.0,
            detail={"template": tmpl.id, "slot": tmpl.slot, "level": ch.level, "would": ch.would,
                    "switch": ch.switch}))
        return vtext if applied else None

    # -- head: system blocks and tool descriptions, pinned per session ---------------------------

    def head(self, body: Any) -> Any:
        if self.mode == "off" or not isinstance(body, dict):
            return body
        reg = self.sel.registry
        if not (reg.has_variants(SLOT_SYSTEM) or reg.has_variants(SLOT_TOOL)):
            return body
        try:
            return self._head(body)
        except Exception:
            COUNTERS.bump("template_select.error")
            return body

    def _head(self, body: dict) -> dict:
        reg, t0 = self.sel.registry, time.perf_counter()
        msgs = body.get("messages")
        start = (isinstance(msgs, list) and len(msgs) == 1 and isinstance(msgs[0], dict)
                 and msgs[0].get("role") == "user")
        thinking = cp.has_thinking_blocks(body)
        system, tools = body.get("system"), body.get("tools")

        def consider(tmpl: Template, old: str) -> Optional[str]:
            return self._consider(tmpl, body, old, self.session, t0, start, thinking)

        new_system = system
        if isinstance(system, str):
            t = reg.system.get(sha256_text(system))
            r = consider(t, system) if t is not None else None
            new_system = system if r is None else r
        elif isinstance(system, list):
            blocks = list(system)
            for i, b in enumerate(system):
                txt = _text_of(b)
                t = reg.system.get(sha256_text(txt)) if txt is not None else None
                r = consider(t, txt) if t is not None else None
                if r is not None:
                    blocks[i] = {**b, "text": r}              # cache_control and any other key kept
            if any(x is not y for x, y in zip(blocks, system)):
                new_system = blocks
        new_tools = tools
        if isinstance(tools, list) and reg.tool:
            tl = list(tools)
            for i, tool in enumerate(tools):
                desc = tool.get("description") if isinstance(tool, dict) else None
                t = reg.tool.get((tool.get("name"), sha256_text(desc))) if isinstance(desc, str) else None
                r = consider(t, desc) if t is not None else None
                if r is not None:
                    tl[i] = {**tool, "description": r}        # name, input_schema, cache_control kept
            if any(x is not y for x, y in zip(tl, tools)):
                new_tools = tl
        if new_system is system and new_tools is tools:
            return body
        out = dict(body)
        if new_system is not system:
            out["system"] = new_system
        if new_tools is not tools:
            out["tools"] = new_tools
        return out

    # -- tail: Cheaper's own text on the last user turn ---------------------------------------

    def tail(self, body: Any) -> Any:
        if self.mode == "off" or not isinstance(body, dict):
            return body
        if not self.sel.registry.has_variants(SLOT_TAIL):
            return body
        try:
            return self._tail(body)
        except Exception:
            COUNTERS.bump("template_select.error")
            return body

    def _tail(self, body: dict) -> dict:
        reg, t0 = self.sel.registry, time.perf_counter()
        i = lk.last_user_index(body)
        if i is None:
            return body
        msg = body["messages"][i]
        content = msg.get("content")
        if isinstance(content, str):
            text, bi = content, None
        elif isinstance(content, list) and content and _text_of(content[-1]) is not None:
            text, bi = content[-1]["text"], len(content) - 1
        else:
            return body
        for t in reg.tail.values():
            if not t.ladder():
                continue
            m = reg.tail_rx(t.id).search(text)
            if m is None:
                continue
            new = self._consider(t, body, m.group(0), f"{self.session}:{len(body['messages'])}", t0,
                                 params=m.groupdict())
            if new is None:
                return body
            new_text = text[:m.start()] + new
            msgs = list(body["messages"])
            if bi is None:
                msgs[i] = {**msg, "content": new_text}
            else:
                blocks = list(content)
                blocks[bi] = {**content[bi], "text": new_text}
                msgs[i] = {**msg, "content": blocks}
            out = dict(body)
            out["messages"] = msgs
            return out
        return body

    # -- completion: one ledger row, only from provider-reported usage ------------------------

    def complete(self, usage: Any) -> None:
        if not self.served:
            return
        try:
            u = usage if isinstance(usage, Mapping) else {}
            if u.get("status") not in (None, 200) or u.get("usage_source") != "body":
                COUNTERS.bump("template_select.usage_unreported")        # unknown stays unknown
                return
            head = sum(s[3] for s in self.served if s[0] != SLOT_TAIL)
            tail = sum(s[3] for s in self.served if s[0] == SLOT_TAIL)
            c5, c1 = u.get("cache_create_5m") or 0, u.get("cache_create_1h") or 0
            spent = int(round(1.15 * c5 + 1.9 * c1)) if any(s[4] for s in self.served) else 0
            if not (head or tail or spent):
                return
            has_head = any(s[0] != SLOT_TAIL for s in self.served)
            cls, basis = ("cache_read", BASIS_HEAD) if has_head else ("in_tok", BASIS_TAIL)
            self.record_event(
                LAYER, tokens_avoided=head if has_head else tail, tokens_spent=spent,
                model=self.model, token_class=cls, request_id=u.get("request_id"),
                session=self.session, basis=basis,
                detail={"served": [[s[0], s[1], s[2], s[3]] for s in self.served],
                        "tail_not_in_row": tail if has_head else 0, "switch_cost_est": spent})
            COUNTERS.bump("template_select.recorded")
        except Exception:
            COUNTERS.bump("template_select.record_error")


class _Off:
    """The shared handle for off, the wrong family and every setup fault: it changes nothing."""
    served: tuple = ()
    tickets: tuple = ()

    @staticmethod
    def head(body: Any) -> Any:
        return body

    @staticmethod
    def tail(body: Any) -> Any:
        return body

    @staticmethod
    def complete(usage: Any) -> None:
        return None


OFF = _Off()
_default: dict = {"sel": None}


def default_selector() -> Selector:
    """The process-wide selector: approved variants from CHEAPER_TEMPLATE_VARIANTS (none by default;
    read once, so an edit takes a restart, which is the point of an approval), counts restored from
    CHEAPER_TEMPLATE_STATE when that file exists."""
    sel = _default["sel"]
    if sel is None:
        sel = Selector(Registry.from_file(os.environ.get(VARIANTS_ENV)))
        path = os.environ.get(STATE_ENV)
        if path:
            sel.load(path)
        _default["sel"] = sel
    return sel


def begin(req_headers: Any, *, session: str, model: str, record_event: Callable,
          family: str = "anthropic", env: Optional[Mapping[str, str]] = None,
          selector: Optional[Selector] = None, sink: Any = None):
    """The seam entry point: one call per request, returning a handle with `head(body)`,
    `tail(body)` and `complete(usage)`. Off, a non-Anthropic family or any fault returns `OFF`,
    which hands every body back untouched. Never raises."""
    try:
        if family != "anthropic":
            return OFF
        md = mode(req_headers, env)
        if md == "off":
            return OFF
        return _Applied(selector or default_selector(), md, req_headers, session or "", model,
                        record_event, env, sink)
    except Exception:
        COUNTERS.bump("template_select.error")
        return OFF

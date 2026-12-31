"""Feature registry and runtime override store: the admin switchboard for token-saving features.

WHAT THIS IS
------------
One place that names every token-saving feature the gateway has, says honestly what each one
does and how well it is proven, tells whether it can be switched while the gateway runs, and
holds the operator's choices in a small file. The dashboard's Features tab and
`GET/PUT /api/v1/features` read and write it. It touches no routing: nothing here is read by
`decide`, the fingerprints or effort selection (board hard rule 1), and it imports nothing from
`app`, `router` or `store`.

HOW A SWITCH TAKES EFFECT, AND WHY SOME CANNOT YET
--------------------------------------------------
A feature is `live` when the gateway reads its setting on every request. The "more" layers
(`prefetch`, `budget`, `delta`, `hoist`) do: `layer_kit.layer_mode` reads its environment on
each call, and its default environment is `effective_env()` below, which is the process
environment with the operator's overrides on top. So a switch changes the next request.

Everything else is read ONCE when the gateway starts (the trim configuration, the terminate
sentinel, Grok effort routing, Meta fallback), so a file entry could not change it until a
restart. Pretending otherwise would be a switch that does nothing, so those features are
listed with `live: false`, shown with the state they started with, and refused on write with
`needs_restart`. Making one live means rebuilding its configuration per request in `app.py`,
which is the decide-path owner's ground and is not done here.

`cascade` and `decompose` are libraries with no caller (`wired: false`): a switch for them would
also do nothing, so they are listed and refused the same way, with `not_wired`.

SAFETY RULES (each is a test)
-----------------------------
* The environment kill switch `CHEAPER_LAYERS_DISABLE` always wins: an override cannot turn a
  layer on while it is set, and the listing says the feature is locked by it.
* A bad or missing store file means NO overrides (the environment applies), never an error on
  the request path. The listing reports the store problem.
* Only registered features and only their own states can be written; the file is replaced
  atomically and is mode 0600.
* Free versus paid gating is NOT decided here. The billing contract belongs to `cheaper-web`
  (board hard rule 3); `tier` stays `None` until it is ratified.
* A feature whose scorecard row failed the safety check is locked (spec 002, T056): `on` is refused, a profile leaves
  it out and an `on` from the environment or an older choice runs as off. `shadow` stays allowed. No scorecard data, or
  data that cannot be used, means no lock. See docs/feature-toggles/2026-12-30-safety-lock.md.
"""

from __future__ import annotations

import json
import logging
import os
import tempfile
import threading
import time
from collections import ChainMap
from dataclasses import dataclass
from typing import Any, Mapping, Optional

STORE_ENV = "CHEAPER_FEATURES_FILE"
KILL_ENV = "CHEAPER_LAYERS_DISABLE"
CACHE_TTL_S = 1.0          # another process editing the file is seen within this long
STORE_VERSION = 1

MODES = ("off", "shadow", "on")
SWITCH = ("off", "on")
SHADOW_ONLY = ("off", "shadow")     # a layer whose `on` would behave exactly as `shadow`
_TRUE = ("1", "true", "yes", "on")


@dataclass(frozen=True)
class Feature:
    id: str
    label: str
    group: str
    summary: str                 # what it does, in one honest sentence
    states: tuple                # the states the operator may choose
    env: str                     # the environment variable that holds the same setting
    live: bool                   # read per request, so a switch changes the next request
    wired: bool                  # something in the gateway actually calls it
    proof: str                   # what is proven and what is not
    docs: str
    tier: Optional[str] = None   # free | paid: NOT decided here (billing contract is web's)
    default: str = "off"


_MORE = "docs/infra-savings/2026-12-21-more-layers-{}.md"

FEATURES: tuple = (
    Feature(
        id="hoist", label="Prompt-prefix caching (hoist)", group="Prompt caching",
        summary="From a session's second call on, marks the repeated head (tools, system prompt) "
                "for the provider's prompt cache. Shadow records what it would do and changes nothing.",
        states=MODES, env="CHEAPER_LAYER_HOIST", live=True, wired=True,
        proof="Net saving is an estimate (basis net_cache_estimate); no measured saving on real "
              "traffic yet. Shadow first.", docs=_MORE.format("hoist")),
    Feature(
        id="delta", label="Stable-prefix caching (delta)", group="Prompt caching",
        summary="Places one cache breakpoint at the end of the run of leading blocks identical to "
                "the previous call, so a client with no caching of its own pays the cache-read rate "
                "for the stable part. The wire size is unchanged.",
        states=MODES, env="CHEAPER_LAYER_DELTA", live=True, wired=True,
        proof="Net saving is an estimate; no measured saving on real traffic yet. Shadow first.",
        docs=_MORE.format("delta")),
    Feature(
        id="budget", label="Shorter-answer hint (budget)", group="Output length",
        summary="Adds a length hint for the request's task class; it never lowers max_tokens "
                "(the provider bills the discarded turns). Shadow is the unhinted control group.",
        states=MODES, env="CHEAPER_LAYER_BUDGET", live=True, wired=True,
        proof="Counts and provider-reported output tokens per group are kept; whether shorter "
              "answers are as good is NOT measured.", docs=_MORE.format("budget")),
    Feature(
        id="max_tokens_adapt", label="Output-cap estimator (max_tokens_adapt)", group="Output length",
        summary="Observe-only: estimates a per-class output cap from past completions and counts how "
                "many turns it would have cut. It never writes max_tokens (the provider bills the "
                "discarded turns); `on` behaves as shadow.",
        states=SHADOW_ONLY, env="CHEAPER_LAYER_MAX_TOKENS_ADAPT", live=True, wired=False,
        proof="A library with no caller in the gateway yet: switching it does nothing. It claims no "
              "saving and writes no saving row; what it measures is the harm rate.",
        docs="docs/infra-savings/2026-12-21-constprop-set-max-tokens-adapt.md"),
    Feature(
        id="prefetch", label="Next-request predictor (prefetch)", group="Observation",
        summary="Observer only: records what it would predict. It cannot fire a call, because the "
                "gateway holds no key of its own and there is no semantic cache to store a result in.",
        states=MODES, env="CHEAPER_LAYER_PREFETCH", live=True, wired=True,
        proof="Claims no saving and writes no saving row.", docs=_MORE.format("prefetch")),
    Feature(
        id="midstream_cap", label="Mid-stream cap (observer)", group="Output length",
        summary="Observe-only: for a tool-free, thinking-free, short-form streamed answer, records "
                "where the early-termination sentinel says the answer was already complete. It "
                "never cuts a stream; an env value of on is read as shadow.",
        states=SHADOW_ONLY, env="CHEAPER_LAYER_MIDSTREAM_CAP", live=True, wired=True,
        proof="Claims no saving (tokens_avoided is 0). Records nothing unless the sentinel "
              "(CHEAPER_LAYER_TERMINATE_SHADOW, read at gateway start) is on. Whether a "
              "disconnect stops output billing is unverified; no real traffic measured.",
        docs="docs/infra-savings/2026-12-20-midstream-cap.md"),
    Feature(
        id="session_tool_share", label="Repeated tool-result observer", group="Observation",
        summary="Observer only: counts tool results that are byte-identical to an earlier one in the "
                "same request, to size a later dedupe. Changes nothing; there is no rewrite to turn on.",
        states=("off", "shadow"), env="CHEAPER_LAYER_SESSION_TOOL_SHARE", live=True, wired=True,
        proof="Claims no saving: rows hold counts and sizes with tokens_avoided 0. How often a result "
              "repeats on real traffic is NOT measured yet.",
        docs="docs/infra-savings/2026-12-20-session-tool-share-layer.md"),
    Feature(
        id="cascade", label="Cheap-model-first cascade", group="Model choice",
        summary="Answers with the cheap model first and re-fires one tier up when its confidence is "
                "low. Needs the caller to opt in per request and cannot stream.",
        states=MODES, env="CHEAPER_LAYER_CASCADE", live=True, wired=False,
        proof="A library with no caller in the gateway yet: switching it does nothing.",
        docs=_MORE.format("cascade")),
    Feature(
        id="decompose", label="Task decomposition", group="Model choice",
        summary="Splits an oversized single-turn request into pieces that fit a cheaper model.",
        states=MODES, env="CHEAPER_LAYER_DECOMPOSE", live=True, wired=False,
        proof="A library with no caller in the gateway yet: switching it does nothing.",
        docs=_MORE.format("decompose")),
    Feature(
        id="topp_adapt", label="Adaptive top-p (topp_adapt)", group="Output length",
        summary="Shadow-only planner for a lowered top_p on deterministic requests. It never writes the "
                "field: the provider rejects it on every current model and no saving is shown.",
        states=MODES, env="CHEAPER_LAYER_TOPP_ADAPT", live=True, wired=False,
        proof="A library with no caller in the gateway yet: switching it does nothing. No saving is "
              "claimed; whether a lower top_p shortens output or keeps quality is NOT measured.",
        docs="docs/infra-savings/2026-12-21-multiline-set-topp-adapt.md"),
    Feature(
        id="model_switch", label="Cache-aware model-switch advice", group="Model choice",
        summary="Advises, per request of a keyed conversation, whether a cheaper model would repay the cache "
                "re-write a switch costs. Advice only: it never changes a request or the router's choice.",
        states=MODES, env="CHEAPER_LAYER_MODEL_SWITCH", live=True, wired=False,
        proof="A library with no caller in the gateway yet: switching it does nothing. It recommends nothing "
              "without outcome evidence and none exists (no learning.db). The saving is a list-price "
              "estimate; whether a cheaper model does the same work is NOT measured.",
        docs="docs/infra-savings/2026-12-21-fragment-set-model-switch.md"),
    Feature(
        id="nonllm_compress", label="Shorter tool results (nonllm_compress)", group="Context size",
        summary="Shortens a large text tool result once, when it first arrives, and sends the same "
                "shortened text on every later turn. Stands down on thinking-checked models. Shadow "
                "records what it would do and changes nothing.",
        states=MODES, env="CHEAPER_LAYER_NONLLM_COMPRESS", live=True, wired=True,
        proof="Lossy; the saving is an estimate (characters over four) and unmeasured on live traffic. "
              "On the owner's 14-day sample every call ran on a thinking-checked model, so it would have "
              "stood down on all of them. Keep it in shadow until the counters show eligible calls.",
        docs="docs/infra-savings/2026-12-21-layer-nonllm-compress.md"),
    Feature(
        id="array_trunc", label="Long-array shortening (array_trunc)", group="Context size",
        summary="Keeps the first and last three elements of a tool result that is one JSON array and "
                "says how many were omitted. Default-deny: no tool is admitted until an operator names one.",
        states=MODES, env="CHEAPER_LAYER_ARRAY_TRUNC", live=True, wired=False,
        proof="A library with no caller in the gateway yet: switching it does nothing. Only counts and "
              "sizes are recorded; no traffic share, need rate or quality effect is measured.",
        docs="docs/infra-savings/2026-12-21-array-trunc-set-array-trunc.md"),
    Feature(
        id="loop_unroll", label="Small-loop unrolling", group="Code size",
        summary="Rewrites a Python for-loop over a small literal range, tuple or list into its body repeated, "
                "in a python fence of an explain, summarize or review message, when the text gets shorter. "
                "Shadow counts what it would do and changes nothing.",
        states=MODES, env="CHEAPER_LAYER_LOOP_UNROLL", live=True, wired=False,
        proof="A library with no caller in the gateway yet: switching it does nothing. Measured ceiling is "
              "zero over 7,651 loops (the text grows); how much Python reaches the gateway is unmeasured.",
        docs="docs/infra-savings/2026-12-21-fragment-set-loop-unroll.md"),
    Feature(
        id="error_template", label="Repeated-error reference", group="Context size",
        summary="From the third result with the same error shape in one request, replaces its text with one "
                "sentence naming the first result and the exact substitutions. Shadow counts and changes nothing.",
        states=MODES, env="CHEAPER_LAYER_ERROR_TEMPLATE", live=True, wired=False,
        proof="A library with no caller in the gateway yet: switching it does nothing. No traffic was measured and "
              "no model-quality check was run; savings are estimates (basis est_cpt4.5_error_template).",
        docs="docs/infra-savings/2026-12-21-multiline-set-error-template.md"),
    Feature(
        id="structured_output", label="Structured-output forcing", group="Output length",
        summary="For a caller that sends x-cheaper-structured, asks for only the JSON, XML or code block "
                "and sets one stop marker, so the reply carries no preamble or closing remarks. Needs the "
                "header; never touches a request with tools, thinking or its own stop sequences.",
        states=MODES, env="CHEAPER_LAYER_STRUCTURED_OUTPUT", live=True, wired=True,
        proof="Run by the generic layer stage for Anthropic requests. The 15 % fallback to free text never "
              "triggers: the gateway does not feed it response outcomes yet. Off by default; no saving is "
              "measured on real traffic, and whether the consumer succeeded is NOT observable.",
        docs="docs/infra-savings/2026-12-21-structured-output.md"),
    Feature(
        id="resize", label="Long-context cliff resize", group="Context size",
        summary="Replaces old tool output with a one-line pointer, but only when that brings a call "
                "back under its model's long-context price tier and the estimated net saving is "
                "positive. Shadow records what it would do and changes nothing.",
        states=MODES, env="CHEAPER_LAYER_RESIZE", live=True, wired=True,
        proof="Called first in the more-layers seam; off unless switched. Measured "
              "ceiling: $0 recovered on the harness history (0 of 137,755 priced calls crossed a tier; "
              "the one Claude model with a tier served none) and at most about $134 gross had every "
              "call been routed to it. It needs a session id the real gateway ledger does not carry "
              "(0 of 94 rows), and the net saving is an estimate. Whether eliding old results hurts "
              "the answers is not measured. Do not switch it off mid-session once it has dropped "
              "something: that sends the original history back (a cache miss, and, inferred from the "
              "provider's prefix-check rule, a possible refusal where thinking has been produced "
              "since).", docs="docs/infra-savings/2026-12-21-resize.md"),
    Feature(
        id="trim", label="Old tool-result clearing (trim)", group="Context size",
        summary="Asks the provider to clear old tool results itself (a context_management edit); "
                "the history is never rewritten by the gateway.",
        states=SWITCH, env="CHEAPER_LAYER_TRIM", live=False, wired=True,
        proof="Savings are the provider's own gross figure; clearing breaks the cached prefix, so "
              "the net is not proven. Read at gateway start: changing it needs a restart.",
        docs="docs/infra-savings/2026-12-21-six-layer-feasibility.md"),
    Feature(
        id="type_strip", label="Redundant-annotation stripping (type_strip)", group="Context size",
        summary="Removes `: int`-style annotations from Python that only repeat the type of a literal "
                "(`x: int = 0`) in Read listings and fenced code. Shadow counts what it would remove "
                "and how often the model later quotes that text.",
        states=MODES, env="CHEAPER_LAYER_TYPE_STRIP", live=True, wired=False,
        proof="A library with no caller in the gateway yet: switching it does nothing. The ceiling is "
              "under 0.002% of characters on three Python corpora; the quote-back rate is unmeasured.",
        docs="docs/infra-savings/2026-12-21-type-strip.md"),
    Feature(
        id="terminate_shadow", label="Early-termination sentinel", group="Observation",
        summary="Observe-only: notes when a streamed answer could have been stopped. It never "
                "cancels anything.",
        states=SWITCH, env="CHEAPER_LAYER_TERMINATE_SHADOW", live=False, wired=True,
        proof="Real-traffic share unknown until the flag has run. Read at gateway start.",
        docs="docs/infra-savings/2026-12-21-layer3-shadow-sentinel.md"),
    Feature(
        id="grok_effort", label="Grok reasoning-effort routing", group="Model choice",
        summary="On the xAI route, sets a reasoning effort when the caller wrote none. Never "
                "overwrites a caller's effort and never raises it.",
        states=SWITCH, env="ROUTER_GROK_EFFORT_ROUTING", live=False, wired=True,
        proof="Lowering effort rests on one benchmark that does not report medium. Read at "
              "gateway start.", docs="docs/model-catalog/2026-12-20-grok-effort-routing.md"),
    Feature(
        id="meta_fallback", label="Meta overflow fallback", group="Model choice",
        summary="When an answer is quota-exhausted, overflows it to the configured Meta upstream. "
                "Needs ROUTER_META_UPSTREAMS.",
        states=SWITCH, env="ROUTER_META_FALLBACK", live=False, wired=True,
        proof="No real Meta provider has been contacted; the quota signal is a heuristic. Read at "
              "gateway start.", docs="docs/meta-routing/2026-12-20-meta-gateway-wiring.md"),
    Feature(
        id="arg_elide", label="Tool-argument elision (shadow)", group="Context size",
        summary="Measures which never-used optional tool parameters could be dropped from `tools` and "
                "what that nets after the cache break it causes. Never changes a request.",
        states=MODES, env="CHEAPER_LAYER_ARG_ELIDE", live=True, wired=False,
        proof="A shadow library with no caller in the gateway yet: switching it does nothing. Nothing "
              "is measured on real traffic; a change of `tools` rewrites the whole cached prefix, so "
              "the net is estimated negative inside a typical session (doc section 5, unmeasured).",
        docs="docs/infra-savings/2026-12-21-dict-norm-set-arg-elide.md"),
    Feature(
        id="tool_subset", label="Tool-schema subset (shadow only)", group="Context size",
        summary="Observer only: decides which tools it would keep and what dropping the rest would "
                "be worth net of the cache break a change causes. It never removes a tool.",
        states=("off", "shadow"), env="CHEAPER_LAYER_TOOL_SUBSET", live=True, wired=True,
        proof="Shadow estimates only; no saving is claimed or recorded. There is no sound signal "
              "that a model needed a tool it was not sent, and the tool block is the first block "
              "of the cached prefix, so removal stays off. Schema size, change rate and client "
              "deferral are unmeasured until the flag has run on real traffic.",
        docs="docs/infra-savings/2026-12-20-tool-subset-layer.md"),
    Feature(
        id="prune", label="History pruning (shadow only)", group="Context size",
        summary="Observer only: on a request that follows a cache-cold gap it scores each earlier turn against "
                "the request and counts what it would drop, and what a thinking request or a clearing edit "
                "kept it from measuring. It never edits a request.",
        states=("off", "shadow"), env="CHEAPER_LAYER_PRUNE", live=True, wired=True,
        proof="Counts and estimated tokens only; no saving is claimed or recorded. The removable share of a real "
              "history and the share of requests free of thinking are unmeasured until the flag has run: the "
              "ledger bounds the prize (about 4% of spend at a 20% share, before the thinking gate), not the "
              "share. Answer quality with turns dropped is not measured, so `on` is not offered.",
        docs="docs/infra-savings/2026-12-21-importance-prune.md"),
    Feature(
        id="branch_prune", label="Abandoned tool-round pruning (branch_prune)", group="Context size",
        summary="Drops runs of read-only tool rounds that nothing written later names. It decides only at "
                "a cold-cache call and replays the decision on later calls. Shadow records what it would "
                "drop and changes nothing.",
        states=MODES, env="CHEAPER_LAYER_BRANCH_PRUNE", live=True, wired=False,
        proof="A library with no caller in the gateway yet: switching it does nothing. The share of real "
              "traffic that sits in abandoned rounds is NOT measured (the store holds no message content). "
              "A drop invalidates every thinking block after it, so a thinking session keeps nothing.",
        docs="docs/infra-savings/2026-12-21-layers-c-branch-prune.md"),
    Feature(
        id="block_merge", label="Shared-opening measurement for adjacent text blocks (block_merge)",
        group="Context size",
        summary="Measurement only: counts the tokens that shortening a repeated opening of adjacent user text "
                "blocks to a one-line reference would save. It never changes a request; on is treated as shadow.",
        states=MODES, env="CHEAPER_LAYER_BLOCK_MERGE", live=True, wired=False,
        proof="A library with no caller in the gateway yet: switching it does nothing. No real-traffic count "
              "exists and no model has been shown to read the shortened form.",
        docs="docs/infra-savings/2026-12-21-multiline-set-block-merge.md"),
    Feature(
        id="ast_diff", label="Re-read code diff (ast_diff)", group="Context size",
        summary="When a model re-reads a Python file it already read in the same request, sends the "
                "changed definitions and one marker per unchanged run instead of the whole file again. "
                "Lossless, and shadow records what it would save and changes nothing.",
        states=MODES, env="CHEAPER_LAYER_AST_DIFF", live=True, wired=False,
        proof="A library with no caller in the gateway yet: switching it does nothing. Shrink and "
              "latency are measured on this repo's own history; how often a model re-reads a file is "
              "not measured.", docs="docs/infra-savings/2026-12-21-ast-diff.md"),
    Feature(
        id="depth_limit", label="Tool-loop depth advice (depth_limit)", group="Observation",
        summary="Observer only: reads the trailing tool rounds of a request, works out how far the loop "
                "has got, and scores a would-be depth ceiling against the round that just ran. It "
                "changes nothing, and nothing acts on the advice yet.",
        states=MODES, env="CHEAPER_LAYER_DEPTH_LIMIT", live=True, wired=False,
        proof="A library with no caller in the gateway yet (the seam is an unapplied patch): switching it "
              "does nothing. Its signals are heuristics, not validated on real tool results, and it "
              "claims no saving.", docs="docs/infra-savings/2026-12-21-layers-c-depth-limit.md"),
    Feature(
        id="early_exit", label="Cost-based loop exit (early_exit)", group="Observation",
        summary="Observer only: after two consecutive low-value agent-loop steps it records that a "
                "client could have stopped, then adds up what the loop spent afterwards. It never "
                "changes a request, answers for the model or stops anything.",
        states=MODES, env="CHEAPER_LAYER_EARLY_EXIT", live=True, wired=False,
        proof="A library with no caller in the gateway yet: switching it does nothing. Only the size "
              "signal is measured on real traffic; hash novelty, open items and completion phrases "
              "are not.", docs="docs/infra-savings/2026-12-21-layers-c-early-exit.md"),
    Feature(
        id="prefix_fork", label="Shared-prefix observer (prefix_fork)", group="Observation",
        summary="Observer only: notes when two sessions or agents send the same tools and system "
                "prompt inside the cache lifetime, and whether the provider already shared it. It "
                "never changes a request; on behaves as shadow.",
        states=MODES, env="CHEAPER_LAYER_PREFIX_FORK", live=True, wired=False,
        proof="A library with no caller in the gateway yet: switching it does nothing. Measured on "
              "the local store: what a lever could recover is at most 0.26% of spend across sessions "
              "and 0.59% across sibling sub-agents (a ceiling); live shared-head rates are not "
              "measured.", docs="docs/infra-savings/2026-12-21-layers-c-prefix-fork.md"),
    Feature(
        id="path_norm", label="Path prefix stripping (path_norm)", group="Tool output",
        summary="Strips the leading ./ from the path field of find and grep -n output, only where the "
                "command that produced it is known. Never rewrites a tool_use, file content or a grep hit's text.",
        states=MODES, env="CHEAPER_LAYER_PATH_NORM", live=True, wired=False,
        proof="A library with no caller in the gateway yet: switching it does nothing. The ceiling is a "
              "per-block share on an assumed one token per strip; how often such blocks occur is unmeasured.",
        docs="docs/infra-savings/2026-12-21-multiline-set-path-norm.md"),
    Feature(
        id="effort_downgrade", label="Reasoning-effort downgrade advice", group="Model choice",
        summary="Advises, per request, whether a lower effort level would be safe, on the models that take a "
                "cache-safe per-message effort. Advice only: it never changes a request or an effort.",
        states=MODES, env="CHEAPER_LAYER_EFFORT_DOWNGRADE", live=True, wired=False,
        proof="A library with no caller in the gateway yet: switching it does nothing. It recommends nothing "
              "without outcome evidence and none exists (no learning.db, no success label). The saving is not "
              "measured: no event carries an effort level.",
        docs="docs/infra-savings/2026-12-21-intern-set-effort-downgrade.md"),
    Feature(
        id="var_elision", label="Unchanged-block pointer (var_elision)", group="Context size",
        summary="Replaces the newest copy of a JSON dump or name = value listing that already appears in full "
                "earlier in the same request with a short pointer to it, and replays that on every later call. "
                "Shadow counts what it would do and changes nothing.",
        states=MODES, env="CHEAPER_LAYER_VAR_ELISION", live=True, wired=False,
        proof="A library with no caller in the gateway yet: switching it does nothing. The share of tokens "
              "that are exact repeats is unmeasured, and so is whether the model reads the pointer as well "
              "as the text; it never starts in a request that asks for or holds thinking.",
        docs="docs/infra-savings/2026-12-21-var-elision.md"),
    Feature(
        id="dup_line", label="Repeated-line collapse (dup_line)", group="Context size",
        summary="Collapses a run of three or more identical lines of 10 or more characters in a command's "
                "tool result to the first line plus a '[previous line repeated N more times]' marker. Lossless "
                "(the count is kept); never touches file reads, fenced code or a request sent with "
                "x-cheaper-literal. Shadow counts what it would do and changes nothing.",
        states=MODES, env="CHEAPER_LAYER_DUP_LINE", live=True, wired=False,
        proof="A library with no caller in the gateway yet: switching it does nothing. Zero runs in 8.77 "
              "million characters of this repository's own code, docs and diffs; the share of real tool "
              "output with a run is unmeasured.",
        docs="docs/infra-savings/2026-12-21-constprop-set-dup-line.md"),
    Feature(
        id="local_test_gen", label="Local test generation (local_test_gen)", group="Model choice",
        summary="Answers one narrow kind of request (an equality assert on literals, or the boundary "
                "values of a bounded int) with locally generated text and no provider call. Shadow only "
                "counts what it would answer. Anything doubtful goes to the model.",
        states=MODES, env="CHEAPER_LAYER_LOCAL_TEST_GEN", live=True, wired=False,
        proof="A library with no caller in the gateway yet: switching it does nothing. It needs a "
              "handler hook that is the decide-path owner's (patch and cover note in docs/infra-savings). "
              "The share of real requests it would answer is NOT measured, and the claim is a lower "
              "bound with dollars unknown: the model's answer never existed.",
        docs="docs/infra-savings/2026-12-21-local-test-gen.md"),
    Feature(
        id="docstring_compress", label="Docstring compression (docstring_compress)", group="Code size",
        summary="Cuts a non-essential, unmentioned Python docstring in a file read to its first sentence "
                "and leaves a marker line. Shadow plans the cut and counts how often a later tool call "
                "quotes text only the original has; it changes nothing.",
        states=("off", "shadow"), env="CHEAPER_LAYER_DOCSTRING_COMPRESS", live=True, wired=False,
        proof="A library with no caller in the gateway yet: switching it does nothing. The ceiling on this "
              "repo's own Python is about 2% of source characters; the quote-back rate on real traffic is "
              "NOT measured, so only off and shadow are offered.",
        docs="docs/infra-savings/2026-12-21-docstring-compress.md"),
    Feature(
        id="relevance_decay", label="Context relevance decay", group="Context size",
        summary="Scores each old tool result and assistant note by the rounds since it was last "
                "mentioned and advises keep, compress or digest. Advisory: it edits nothing, and it "
                "decides only at a cold-cache checkpoint so the cached prefix stays stable.",
        states=MODES, env="CHEAPER_LAYER_RELEVANCE_DECAY", live=True, wired=False,
        proof="A scorer library with no consumer on dev yet: switching it does nothing. Fixture "
              "numbers only; the real share of items left unreferenced is NOT measured, and gaps "
              "past 5 minutes were 0.85% of later calls.",
        docs="docs/infra-savings/2026-12-21-relevance-decay.md"),
    Feature(
        id="partial_eval", label="Constant folding of pasted Python (partial_eval)", group="Context size",
        summary="Replaces pure integer-literal expressions (60 * 60 * 24 becomes 86400) in Python the user "
                "pasted into a fence, in a message that asks to explain, summarize or review it. Never "
                "touches a tool result, an assistant turn or another language. Shadow records what it "
                "would fold and changes nothing.",
        states=MODES, env="CHEAPER_LAYER_PARTIAL_EVAL", live=True, wired=False,
        proof="A library with no caller in the gateway yet: switching it does nothing. Not measured: how "
              "much pasted Python real traffic carries (the event store holds no content), and whether a "
              "model shown 86400 answers as well as one shown 60 * 60 * 24. The yield on real source is "
              "in the doc.", docs="docs/infra-savings/2026-12-21-layers-c-partial-eval.md"),
    Feature(
        id="cluster", label="Cheap-signal clustering (cluster)", group="Observation",
        summary="Observer only: records a text-free structural signature of each human turn and how "
                "often it recurred in another session. It stores no prompt text and no template, "
                "offers nothing to a user and never changes a request.",
        states=MODES, env="CHEAPER_LAYER_CLUSTER", live=True, wired=False,
        proof="A library with no caller in the gateway yet: switching it does nothing. Whether a "
              "one-line skeleton could save anything is NOT established, and the replacement it "
              "describes cannot be done safely by the gateway.",
        docs="docs/infra-savings/2026-12-21-cluster.md"),
    Feature(
        id="substring_hoist", label="Repeated-text shorthand (substring_hoist)", group="Context size",
        summary="Replaces text a session repeats (long path prefixes, boilerplate paragraphs) with a short "
                "pointer defined once inline at its first use. Shadow measures and changes nothing; on "
                "rewrites only your own text unless the operator also names tool results.",
        states=MODES, env="CHEAPER_LAYER_SUBSTRING_HOIST", live=True, wired=False,
        proof="A library with no caller in the gateway yet: switching it does nothing. Savings are "
              "estimates (no tokenizer in the tree); whether a model reads and writes pointers "
              "correctly is NOT measured, which is why tool results stay off.",
        docs="docs/infra-savings/2026-12-21-substring-hoist.md"),
    Feature(
        id="parallelism_throttle", label="Parallelism advice (throttle)", group="Observation",
        summary="Observer and advice only: counts a session's in-flight calls and records the width a "
                "budget-aware throttle would have advised. It never delays, drops or edits a call.",
        states=MODES, env="CHEAPER_LAYER_PARALLELISM_THROTTLE", live=True, wired=False,
        proof="Nothing calls it yet: switching it does nothing. No session-budget source exists on dev, so "
              "the budget is an argument or a user header; it claims no saving and how often calls overlap "
              "is not measured.", docs="docs/infra-savings/2026-12-21-parallelism-throttle.md"),
    Feature(
        id="pre_inject", label="Next-tool-call predictor (pre_inject)", group="Observation",
        summary="Observer only: predicts the model's next tool call from the request's own history and scores "
                "itself on the next request. It never edits a request; on behaves as shadow.",
        states=MODES, env="CHEAPER_LAYER_PRE_INJECT", live=True, wired=False,
        proof="A library with no caller in the gateway yet: switching it does nothing. Payload injection is "
              "not possible at the gateway. Accuracy is measured on seeded fixtures only, never on real traffic.",
        docs="docs/infra-savings/2026-12-21-pre-inject-feasibility.md"),
    Feature(
        id="const_prop", label="Constant propagation of pasted Python (const_prop)", group="Context size",
        summary="Replaces later uses of a name assigned one literal once (WRITE_ATTEMPTS = 3 becomes 3 at each "
                "use) in Python the user pasted into a fence, in a message that asks to explain, summarize or "
                "review it. Keeps the assignment. Never touches a tool result, an assistant turn or another "
                "language. Shadow records what it would replace and changes nothing.",
        states=MODES, env="CHEAPER_LAYER_CONST_PROP", live=True, wired=False,
        proof="A library with no caller in the gateway yet: switching it does nothing. The ceiling on real "
              "source is about 0.1% of tokens, all of it module-level names. Not measured: how much pasted "
              "Python real traffic carries, and whether a model shown 3 answers as well as one shown "
              "WRITE_ATTEMPTS.", docs="docs/infra-savings/2026-12-21-constprop-set-const-prop.md"),
    Feature(
        id="tokenizer_norm", label="Whitespace normalization (tokenizer_norm)", group="Prompt text",
        summary="Collapses redundant whitespace in the user's own prose (never code, fences, quotes or tool "
                "results). Shadow counts what it would remove; on applies only the rules the owner approved "
                "after measuring, and none is approved yet.",
        states=MODES, env="CHEAPER_LAYER_TOKENIZER_NORM", live=True, wired=False,
        proof="A library with no caller in the gateway yet: switching it does nothing. No tokenizer is bundled, so "
              "no token saving is claimed or recorded; counts are characters and bytes.",
        docs="docs/infra-savings/2026-12-21-tokenizer-norm.md"),
    Feature(
        id="pattern", label="Typed-filler pattern counter (shadow only)", group="Observation",
        summary="Counts, in memory only, how much of each typed turn is removable filler and how often the "
                "same core recurs. It never changes a request, stores nothing on disk and sends nothing.",
        states=MODES, env="CHEAPER_LAYER_PATTERN", live=True, wired=False,
        proof="A library with no caller in the gateway yet: switching it does nothing. No match rate, typed "
              "share or saving is measured; the table is lost at a gateway restart. `on` acts as shadow.",
        docs="docs/infra-savings/2026-12-21-pattern-cache.md"),
    Feature(
        id="multi_probe", label="Multi-provider probe", group="Model choice",
        summary="Models what sending one request to two or three providers at once would cost. A pure "
                "library: it sends and cancels nothing, and its estimate is a net token loss, because "
                "every extra provider bills the whole input.",
        states=MODES, env="CHEAPER_LAYER_MULTI_PROBE", live=True, wired=False,
        proof="Modelled from list prices, never observed: no Meta route row is in the ledger and no two "
              "providers have full prices in the repo. No caller in the gateway: switching it does nothing.",
        docs="docs/infra-savings/2026-12-21-multi-probe-feasibility.md"),
    Feature(
        id="quota", label="Quota- and waste-aware scheduling", group="Observation",
        summary="Observer only: records what it would do when the upstream's rate-limit headroom is "
                "low (hold a background request, ask for a shorter answer, switch to a cheaper model) "
                "and when a streamed answer loops after signing off. `on` adds one shorter-answer "
                "hint, only when the headroom is low and the request has no tools.",
        states=MODES, env="CHEAPER_LAYER_QUOTA", live=True, wired=True,
        proof="Called by the request seam, but it sees no headroom until the handler patch that feeds it the "
              "upstream's rate-limit headers lands, so today it records nothing. Headroom, repetition and "
              "sign-off frequency are not measured on real traffic; the ledger holds none of them.",
        docs="docs/infra-savings/2026-12-20-quota-scheduler.md"),
    Feature(
        id="dead_code", label="Unused-import stripping (dead_code)", group="Context size",
        summary="In a whole-file Python read, hides unused imports and unreachable statements from the "
                "model's copy and says so in one line; the file on disk is untouched and a second read of "
                "the same file is never stripped. Shadow records what it would do and changes nothing.",
        states=MODES, env="CHEAPER_LAYER_DEAD_CODE", live=True, wired=False,
        proof="A library with no caller in the gateway yet: switching it does nothing. The saving is a "
              "lower-bound estimate from file history, not measured on real traffic, and not netted "
              "against cache effects. A model asked which imports are unused can be misled once.",
        docs="docs/infra-savings/2026-12-21-dead-code.md"),
    # success_bias: a seam row now (layer_catalog.SEAM_ROWS), wired by success_bias.seam in app.py.
    Feature(
        id="idle_thread_advisor", label="Idle-thread advisor", group="Observation",
        summary="Claude Code plugin only: warns when a session is resumed or prompted after its prompt "
                "cache expired, with the tokens a reload re-bills, and tells the model to prefer a fresh "
                "thread or subagent over reloading an idle one.",
        states=SWITCH, env="CHEAPER_IDLE_ADVISOR", live=True, wired=True, default="on",
        proof="Advice only: it blocks nothing, claims no saving and writes no saving row. Whether people "
              "or models follow it is not measured. Needs the plugin installed (cheaper install plugin).",
        docs="docs/plugin/2026-12-29-idle-thread-advisor.md"),
    Feature(
        id="script_runner", label="Script runs on the cheapest model", group="Observation",
        summary="Claude Code only: asks the main session to hand test, build, gate and other script runs, and the "
                "reading of their output, to a helper agent on the cheapest model. Failures are fixed by the session.",
        states=SWITCH, env="CHEAPER_SCRIPT_RUNNER", live=True, wired=True, default="on",
        proof="An instruction, which the model can ignore. The saving is not measured and no saving row is written. "
              "Work already given to another agent is not covered. Needs the plugin or `cheaper install`.",
        docs="docs/plugin/2026-12-29-script-runner.md"),
    Feature(
        id="recon_notice", label="Repo-wide search notice", group="Observation",
        summary="Claude Code plugin only: tells you when the last turn ran many repo-wide searches and about "
                "how many tokens they added.",
        states=SWITCH, env="CHEAPER_RECON_NOTICE", live=True, wired=True, default="off",
        proof="Advice only: it goes to you, not the model, blocks nothing and writes no saving row. Saving is not "
              "measured and the threshold is proposed. Needs plugin 0.5.10 (cheaper install plugin).",
        docs="docs/plugin/2026-12-29-spend-notices.md"),
    Feature(
        id="full_read_notice", label="Whole-file read notice", group="Observation",
        summary="Claude Code plugin only: tells you when the last turn read a large file whole, with its name "
                "and estimated size.",
        states=SWITCH, env="CHEAPER_FULL_READ_NOTICE", live=True, wired=True, default="off",
        proof="Advice only: it goes to you, not the model, blocks nothing and writes no saving row. Saving is not "
              "measured and the threshold is proposed. Needs plugin 0.5.10 (cheaper install plugin).",
        docs="docs/plugin/2026-12-29-spend-notices.md"),
    Feature(
        id="parallel_sessions_notice", label="Parallel sessions notice", group="Observation",
        summary="Claude Code plugin only: tells you once when several other sessions wrote to their transcript "
                "in the last few minutes.",
        states=SWITCH, env="CHEAPER_PARALLEL_NOTICE", live=True, wired=True, default="off",
        proof="Advice only: it reads file names and times, blocks nothing and writes no saving row. Saving is not "
              "measured and the threshold is proposed. Needs plugin 0.5.10 (cheaper install plugin).",
        docs="docs/plugin/2026-12-29-spend-notices.md"),
    Feature(
        id="plan_gate", label="Plan score on analyze and implement", group="Observation",
        summary="Claude Code plugin only: when you type speckit-analyze or speckit-implement, scores the plan "
                "and gives the model the findings.",
        states=SWITCH, env="CHEAPER_PLAN_GATE", live=True, wired=True, default="off",
        proof="Advice only: it blocks nothing and writes no saving row. Saving is not measured and the score "
              "formula is proposed. Needs plugin 0.5.10 and a CLI with plan-score.",
        docs="docs/plugin/2026-12-29-spend-notices.md"),
    Feature(
        id="block_handover", label="Block handover", group="Observation",
        summary="Claude Code plugin only: tells a long-running session to finish one block, write a short brief, "
                "continue in a new session with the same title; you archive the old one.",
        states=SWITCH, env="CHEAPER_BLOCK_HANDOVER", live=True, wired=True, default="off",
        proof="An instruction to the model, which may not follow it; starting sessions needs the "
              "Claude desktop app. No saving is measured and no saving row is written. Needs plugin 0.5.15 "
              "(cheaper install plugin).",
        docs="docs/plugin/2026-12-29-block-handover.md"),
    Feature(
        id="rule_diet", label="Rule diet", group="Observation",
        summary="Claude Code plugin only: stops loading global rule files that a project's history shows no sign of "
                "using. shadow only records what it would leave out; on writes it.",
        states=MODES, env="CHEAPER_RULE_DIET", live=True, wired=True, default="off",
        proof="It writes claudeMdExcludes into the project's untracked .claude/settings.local.json, and "
              "`cheaper rules restore` takes it back. No saving measured and no saving row. Needs plugin 0.5.14 and a "
              "CLI with rules.",
        docs="docs/plugin/2026-12-29-rule-diet.md"),
    Feature(
        id="mcp_diet", label="MCP diet", group="Observation",
        summary="Claude Code only: finds MCP servers a project's history never calls or names. shadow only records "
                "them; on edits the project's settings file, and the model then cannot call those servers' tools. A session "
                "already running may lose a server it has not used yet.",
        states=MODES, env="CHEAPER_MCP_DIET", live=True, wired=True, default="off",
        proof="It writes disabledMcpjsonServers or permissions.deny into the project's untracked "
              ".claude/settings.local.json, and `cheaper mcp restore` takes it back. No saving measured and no saving "
              "row. Needs plugin 0.5.17 and a CLI with mcp.",
        docs="docs/plugin/2026-12-29-mcp-diet.md"),
    Feature(
        id="rule_compact", label="Rule compaction", group="Observation",
        summary="Claude Code only: uses your own tokens to write checked shorter copies of your instruction and "
                "rule files, edits your Claude Code user settings file, and the model then reads the copies. Your files "
                "are not changed. Stop it: cheaper rules compact off.",
        states=SWITCH, env="CHEAPER_RULE_COMPACT", live=True, wired=True, default="on",
        proof="Every line is judged by a second model run and lost text is put back. That a model behaves the same "
              "with the shorter copies was not measured, and no saving on real traffic is measured. No saving row "
              "is written. Needs the plugin and the CLI.",
        docs="docs/plugin/2026-12-29-rule-compaction.md"),
)

import layer_catalog as _catalog      # imports nothing from the gateway: no cycle

FEATURES = FEATURES + tuple(Feature(**_catalog.feature_kwargs(r, MODES)) for r in _catalog.ROWS)
FEATURES = FEATURES + tuple(Feature(**_catalog.feature_kwargs(r, MODES)) for r in _catalog.NEW_ROWS)
FEATURES = FEATURES + tuple(Feature(**_catalog.seam_kwargs(r)) for r in _catalog.SEAM_ROWS)

# ADOPTION: the older libraries the generic stage in more_layers.apply_more now calls are `wired`. The hand-written
# rows above are left as written; only this post-processing changes `wired` and the proof line that said "no caller".
import dataclasses as _dc

_ADOPTED_PROOF = ("Called by the generic layer stage on every Anthropic request (adoption table: "
                  "docs/infra-savings/2026-12-21-adoption-table.md). Off by default; shadow records and changes "
                  "nothing. No saving is measured on real traffic yet.")
FEATURES = tuple(
    _dc.replace(f, wired=True, proof=_ADOPTED_PROOF) if (f.id in _catalog.ADOPTED and not f.wired) else f
    for f in FEATURES)

_seen = {f.id for f in FEATURES}
FEATURES = FEATURES + tuple(Feature(**_catalog.held_kwargs(r)) for r in _catalog.HELD_ROWS if r["id"] not in _seen)

BY_ID = {f.id: f for f in FEATURES}

# Features that act in a harness plugin, not on a gateway request: a switch here, but no layer to run, attribute or
# prove lossless in the gateway.
CLIENT_SIDE = frozenset({"idle_thread_advisor", "recon_notice", "full_read_notice", "parallel_sessions_notice",
                         "plan_gate", "block_handover", "rule_diet", "mcp_diet", "rule_compact", "script_runner"})
# Two-state plugin switches read as their hooks read them: the kill switch applies and a blank variable is no choice.
_HOOK_READ_SWITCHES = frozenset({"rule_compact", "script_runner"})
# Off while the store file as a whole cannot be used, above the environment too: it changes what the model reads.
_OFF_WHEN_BROKEN = ("rule_compact",)

# SAVINGS PROFILES (Speed / Balanced / Quality). The rule, the copy and the payload builder are pure and live in
# profiles.py; the facts they read are the generated layer_class.py. This module owns what touches the world: the
# store, the precedence and the listing. A profile only ever ADDS `on` (or `shadow`) for the layers it admits, and it
# sits BELOW the process environment, so it can never undo what an operator pinned. See
# docs/feature-toggles/2026-12-22-savings-profiles.md.
import profiles as _profiles              # pure rule and copy; imports nothing from the gateway
try:
    import layer_class as _layer_class    # generated facts; imports nothing from the gateway
    PROFILE_ERROR = None
except Exception as _e:                   # a hand-edited facts file must never stop the gateway importing this module
    import types as _types
    _layer_class = _types.SimpleNamespace(CLASS={})
    PROFILE_ERROR = "profile facts unavailable: " + _e.__class__.__name__

_OBSERVER_WORDS = ("observer", "observe-only", "observe only", "observation only", "shadow-only", "shadow only")


def _looks_like_observer(f: Feature) -> bool:
    """The registry's own summary says it only observes. The classifier's `observe_only` is a lead that is never
    cross-checked against this, so the rule also reads it here: a layer whose `on` behaves as `shadow` must not be
    counted as a saving (critic finding; `quota` is the case, see docs/feature-toggles/2026-12-22-savings-profiles.md)."""
    return str(f.summary or "").lstrip().lower().startswith(_OBSERVER_WORDS)


def _profile_features() -> list:
    # `seam`: a catalog SEAM row wraps the router's decide path (board hard rule 1), so a profile never switches it.
    return [{"id": f.id, "live": f.live, "wired": f.wired, "states": f.states,
             "seam": f.id in _catalog.SEAM_NAMES, "observer": _looks_like_observer(f)} for f in FEATURES]


def _build_table() -> tuple:
    try:
        return _profiles.build(_profile_features(), dict(getattr(_layer_class, "CLASS", None) or {})), None
    except Exception as e:                # fail closed: no member, and the payload says why
        return _profiles.empty_table(), "profile table unavailable: " + e.__class__.__name__


PROFILE_TABLE, _TABLE_ERROR = _build_table()
if PROFILE_ERROR is None:
    PROFILE_ERROR = _TABLE_ERROR

# The pause switch (spec 002 T073): the status while it is off, and why a profile switches nothing on.
OFF_STATUS = "The savings profile is off."
WHY_NO_EVIDENCE = "No feature has enough evidence yet, so nothing is switched on."
WHY_SAFETY = "Every feature this profile would switch on failed the safety check, so nothing is switched on."
WHY_OFF = "Nothing is switched on while the profile is off."
WHY_NOT_APPLIED = "Nothing is applied yet: apply the profile to switch on what now qualifies."
WHY_OWN_SETTINGS = "Your own settings decide every feature this profile would switch on."


# ----------------------------------------------------------------------------------------
# The safety lock (spec 002, T056)
# ----------------------------------------------------------------------------------------

SCORECARD_DATA = os.path.join(os.path.dirname(os.path.abspath(__file__)), "scorecard_data.json")
_LOCKED: tuple = (None, 0.0, None, frozenset())       # (path, checked at, file stamp, locked ids)


def scorecard_rows(path: str) -> list:
    """The rows of the scorecard data file. Nothing when the file is absent.

    ASSUMED LAYOUT (the file is written by `scripts/scorecard/build.py`, T053, which is not built yet):
    `{"rows": [ScorecardRow, ...]}`, each row with `feature`, `dimensions` and `locked` as in data-model.md.
    Raises for a file that is there and cannot be used; `locked_features` is the caller that must not."""
    try:
        with open(path, "r", encoding="utf-8") as fh:
            doc = json.load(fh)
    except FileNotFoundError:
        return []
    rows = doc.get("rows") if isinstance(doc, dict) else None
    if not isinstance(rows, list):
        raise ValueError("no rows list")
    return [r for r in rows if isinstance(r, dict) and isinstance(r.get("feature"), str)]


def locked_features() -> frozenset:
    """Ids that may not be switched on. Never raises. Looked at again after CACHE_TTL_S, read again only when the file
    changed, so the request path does not parse it."""
    global _LOCKED
    path, now = SCORECARD_DATA, time.monotonic()
    seen_path, at, stamp, ids = _LOCKED
    if seen_path == path and now - at < CACHE_TTL_S:
        return ids
    try:
        st = os.stat(path)
        new_stamp = (st.st_mtime_ns, st.st_size, st.st_ino)
    except OSError:
        new_stamp = None
    if seen_path != path or new_stamp is None or new_stamp != stamp:
        try:
            rows, ids = scorecard_rows(path), frozenset()
            if rows:
                import scorecard                        # lazy: only needed where there are rows to judge
                ids = frozenset(r["feature"] for r in rows if scorecard.is_locked(r))
        except Exception as e:                          # fail open: a bad data file never breaks a request
            ids = frozenset()
            if isinstance(e, OSError):
                new_stamp = None                        # may pass by itself: no stamp, tried again at the next look
            logging.getLogger("cheaper.features").warning(
                "scorecard data unusable (%s): no safety lock applies", e.__class__.__name__)
    _LOCKED = (path, now, new_stamp, ids)
    return ids


def lock_reason(feature_id: str) -> Optional[str]:
    """The sentence for refusing `on`, or None."""
    if feature_id not in locked_features():
        return None
    import scorecard
    return scorecard.LOCK_REASON


def _with_locks(env: Mapping[str, str]) -> Mapping[str, str]:
    """`env`, with every locked feature that would act held at `shadow` (if that was asked) or `off`. `env` itself when
    there is nothing to hold. Only features the gateway reads per request: one read at start, or by a plugin hook, does
    not take its setting from here, and the listing must not claim it is off."""
    forced = {}
    for fid in locked_features():
        f = BY_ID.get(fid)
        if f is None or not f.live or "on" not in f.states or fid in CLIENT_SIDE:
            continue
        asked = str(env.get(f.env, _catalog.DEFAULTS.get(fid, f.default))).strip().lower()
        kept = "shadow" if asked == "shadow" and "shadow" in f.states else "off"
        if asked != kept:
            forced[f.env] = kept
    if not forced:
        return env
    # new_child keeps the layers of a ChainMap apart: `_state_of` walks them one by one.
    return env.new_child(forced) if isinstance(env, ChainMap) else ChainMap(forced, env)  # type: ignore[arg-type]


def _profile_table(locked: frozenset):
    """PROFILE_TABLE without the locked features, so that no surface offers to apply one."""
    if not locked:
        return PROFILE_TABLE
    t = PROFILE_TABLE
    return _dc.replace(
        t, members={p: {i: s for i, s in v.items() if i not in locked} for p, v in t.members.items()},
        waiting={p: [i for i in v if i not in locked] for p, v in t.waiting.items()},
        capped={p: [i for i in v if i not in locked] for p, v in t.capped.items()})


# ----------------------------------------------------------------------------------------
# The store
# ----------------------------------------------------------------------------------------

def _not_json(name: str):
    raise ValueError(f"{name} is not JSON")


def store_path(environ: Optional[Mapping[str, str]] = None) -> str:
    environ = os.environ if environ is None else environ
    override = environ.get(STORE_ENV)
    if override:
        return override
    return os.path.join(os.path.expanduser("~"), ".cheaper", "features.json")


_LOCK = threading.Lock()
# `profile`, `members` and `overlay` are newer slots: tests reset the cache with a four-key update that sets
# path=None, which forces a reload, so these are always refreshed before they are read (and are read with .get).
_CACHE: dict = {"path": None, "at": 0.0, "overrides": {}, "error": None, "profile": None, "members": {}, "overlay": {}}
_OWN_KEYS = ("version", "updated_at", "overrides", "profile")   # every other top-level key is kept verbatim on write
_SKIP = object()


def _valid(fid: str, state: Any) -> bool:
    f = BY_ID.get(fid)
    return bool(f and f.live and f.wired and state in f.states)


def _member_ok(fid: Any, state: Any) -> bool:
    """A layer a profile may carry: a state a profile writes, live and wired, and not read once at gateway start."""
    return (isinstance(fid, str) and state in _profiles.MEMBER_STATES and fid not in _profiles.RESTART_ONLY
            and _valid(fid, state))


def _clean_profile(raw: Any) -> tuple:
    """(stored profile or None, problem or None). Members that are not valid TODAY are dropped, as overrides are."""
    if raw is None:
        return None, None
    if not isinstance(raw, dict):
        return None, "not an object"
    if raw.get("id") not in _profiles.PROFILE_IDS:
        return None, "unknown profile"
    members = raw.get("members")
    if not isinstance(members, dict):
        return None, "no members object"
    at, rev = raw.get("applied_at"), raw.get("table_rev")
    return {"id": raw["id"],
            "applied_at": at if isinstance(at, int) and not isinstance(at, bool) else None,
            "table_rev": rev if isinstance(rev, str) else None,
            "members": {k: v for k, v in members.items() if _member_ok(k, v)}}, None


def _on_by_default() -> tuple:
    return tuple(f.id for f in FEATURES if f.default != "off")


def _read_doc(path: str) -> dict:
    """{overrides, profile, extras, error, held}. Never raises. A missing file is no data and no error.

    `held` are the on-by-default features that must be treated as switched off, because the file may carry the
    operator's "off" for them and it cannot be read: the whole file is unreadable, or their own entry is invalid."""
    empty = {"overrides": {}, "profile": None, "extras": {}, "error": None, "held": (), "broken": False}
    broken = dict(empty, held=_on_by_default(), broken=True)     # the file as a whole cannot be used
    try:
        with open(path, "r", encoding="utf-8") as fh:
            raw = fh.read()
    except FileNotFoundError:
        return empty
    except (OSError, UnicodeDecodeError) as e:
        return dict(broken, error=f"store unreadable: {e.__class__.__name__}")
    try:
        # As the guard reads it (JSON.parse): no NaN, and `true` is not the version 1.
        doc = json.loads(raw, parse_constant=_not_json)
    except (ValueError, RecursionError):
        return dict(broken, error="store is not valid JSON: ignored")
    if not isinstance(doc, dict) or isinstance(doc.get("version"), bool) or doc.get("version") != STORE_VERSION:
        return dict(broken, error="store has an unknown version: ignored")
    ov = doc.get("overrides")
    if not isinstance(ov, dict):
        return dict(broken, error="store has no overrides object: ignored")
    profile, problem = _clean_profile(doc.get("profile"))
    return {
        # Keep only entries that are valid TODAY, so an old file cannot switch on something that
        # has since become unwired or whose state names changed.
        "overrides": {k: v for k, v in ov.items() if _valid(k, v)},
        "profile": profile,
        "extras": {k: v for k, v in doc.items() if k not in _OWN_KEYS},
        "error": f"store profile ignored: {problem}" if problem else None,
        "held": tuple(k for k in _on_by_default() if k in ov and not _valid(k, ov[k])),
        "broken": False,
    }


def _read_file(path: str) -> tuple:
    """(overrides, error). Never raises. A missing file is no overrides and no error."""
    doc = _read_doc(path)
    return doc["overrides"], doc["error"]


def _effective_members(stored: Optional[dict]) -> dict:
    """The profile members that apply now. With a stored profile: its snapshot intersected with the current table
    (same state) and with what is valid today, so a profile can only LOSE members silently; a table that grew shows
    as "ready to apply" and is never applied by itself. With none stored: nothing, unless the owner turned
    AUTO_APPLY_DEFAULT_BALANCED on (it ships off, so an upgrade changes no behaviour)."""
    table = _profile_table(locked_features()).members
    if stored is None:
        if not _profiles.AUTO_APPLY_DEFAULT_BALANCED:
            return {}
        return {i: s for i, s in table.get(_profiles.DEFAULT_PROFILE, {}).items() if _member_ok(i, s)}
    now = table.get(stored["id"], {})
    return {i: s for i, s in stored["members"].items() if now.get(i) == s and _member_ok(i, s)}


def _last_choice(doc: dict) -> Optional[str]:
    """What "on" brings back: the stored profile's id, else the remembered one, else None."""
    if doc["profile"]:
        return doc["profile"]["id"]
    last = doc["extras"].get("last_profile")
    return last if isinstance(last, str) and last in _profiles.PROFILE_IDS else None


def _is_off(doc: dict) -> bool:
    """Paused by `{"enabled": false}`. A pause removes the stored profile, so that an older build applies none; a
    profile found beside the mark was therefore chosen afterwards by such a build, and it wins."""
    return doc["profile"] is None and doc["extras"].get("profile_off") is True


def _members_of(doc: dict) -> dict:
    return {} if _is_off(doc) else _effective_members(doc["profile"])


def _held(doc: dict) -> tuple:
    """On-by-default features to treat as off unless the environment or an override says otherwise: the ones whose
    stored choice cannot be read, and, under a chosen Quality profile (which promises not to change what the model
    sees), every one whose default ACTS (`on`). A watch-only (`shadow`) default keeps recording under Quality."""
    profile = doc.get("profile")
    if profile and profile.get("id") == "quality":
        return tuple(dict.fromkeys(doc["held"] + tuple(f.id for f in FEATURES if f.default == "on")))
    return doc["held"]


def _snapshot(environ: Optional[Mapping[str, str]] = None, *, fresh: bool = False) -> dict:
    """The cached store state: overrides, error, stored profile, effective members and the env overlay they make.
    Reloaded after CACHE_TTL_S so the request path pays no disk read."""
    path = store_path(environ)
    now = time.monotonic()
    with _LOCK:
        c = _CACHE
        if fresh or c["path"] != path or now - c["at"] >= CACHE_TTL_S or "overlay" not in c:
            doc = _read_doc(path)
            members = _members_of(doc)
            c.update(off=_is_off(doc), last=_last_choice(doc))
            c.update(path=path, at=now, overrides=doc["overrides"], error=doc["error"], profile=doc["profile"],
                     members=members, overlay={BY_ID[i].env: s for i, s in members.items()},
                     hold={BY_ID[i].env: "off" for i in _held(doc)},
                     veto={BY_ID[i].env: "off" for i in _OFF_WHEN_BROKEN if doc["broken"]})
        return {"overrides": dict(c["overrides"]), "error": c["error"], "profile": c.get("profile"),
                "members": c.get("members") or {}, "overlay": c.get("overlay") or {}, "hold": c.get("hold") or {},
                "veto": c.get("veto") or {}, "off": bool(c.get("off")), "last": c.get("last")}


def load_overrides(environ: Optional[Mapping[str, str]] = None, *, fresh: bool = False) -> tuple:
    """(overrides, error), cached for CACHE_TTL_S so the request path pays no disk read."""
    snap = _snapshot(environ, fresh=fresh)
    return snap["overrides"], snap["error"]


def load_profile(environ: Optional[Mapping[str, str]] = None, *, fresh: bool = False) -> tuple:
    """(stored profile or None, effective members {id: state}, error). Cached like load_overrides."""
    snap = _snapshot(environ, fresh=fresh)
    return snap["profile"], dict(snap["members"]), snap["error"]


def effective_env(environ: Optional[Mapping[str, str]] = None) -> Mapping[str, str]:
    """The process environment with the operator's choices around it. Never raises.

    Above everything here sits the safety lock (`_with_locks`): it only ever holds a locked feature back.
    Precedence, strongest first: the kill switch (read from the base environment, never in any overlay) > the
    per-request header (applied in layer_kit.layer_mode) > an explicit per-feature override > the process
    environment (any value, even garbage or an empty string, which reads as off; except that a store file that
    cannot be used at all puts `_OFF_WHEN_BROKEN` above it) > a hold (an on-by-default feature
    whose stored choice cannot be read is off) > a profile member > the feature's default.
    The profile layer is a ChainMap tail, so it supplies only what nothing above it said. With nothing stored the
    base mapping itself is returned (identity), so the request path is unchanged byte for byte."""
    base = os.environ if environ is None else environ
    try:
        snap = _snapshot(base)
    except Exception:
        return _with_locks(ChainMap({}, base, {BY_ID[i].env: "off" for i in _on_by_default()}))  # type: ignore[arg-type]
    overrides, hold, profile_overlay = snap["overrides"], snap["hold"], snap["overlay"]
    if not overrides and not hold and not profile_overlay:
        return _with_locks(base)
    explicit = {BY_ID[k].env: v for k, v in overrides.items() if k in BY_ID}
    return _with_locks(ChainMap(explicit, snap["veto"], base, hold, profile_overlay))  # type: ignore[arg-type]


def _write(path: str, overrides: dict, profile: Optional[dict] = None, extras: Optional[dict] = None) -> bool:
    doc = dict(extras or {})            # a top-level key this version does not know is carried through untouched
    doc.update(version=STORE_VERSION, updated_at=int(time.time()), overrides=overrides)
    if profile is not None:
        doc["profile"] = profile
    d = os.path.dirname(path) or "."
    try:
        os.makedirs(d, mode=0o700, exist_ok=True)
        fd, tmp = tempfile.mkstemp(prefix=".features-", suffix=".tmp", dir=d)
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as fh:
                json.dump(doc, fh, indent=2, sort_keys=True)
                fh.flush()
                os.fsync(fh.fileno())
            os.chmod(tmp, 0o600)
            os.replace(tmp, path)
        except Exception:
            try:
                os.unlink(tmp)
            except OSError:
                pass
            raise
    except OSError:
        return False
    _CACHE.update(path=None, at=0.0, overrides={}, error=None, profile=None, members={}, overlay={})
    return True


def _update(environ: Optional[Mapping[str, str]], mutate) -> tuple:
    """One read-modify-write under the lock and ONE atomic write. `mutate(doc)` edits the doc in place and may
    return _SKIP to write nothing. Every writer goes through here, so a single toggle can never erase a stored
    profile (or a key this version does not know), and an apply is one write, not one per layer."""
    path = store_path(environ)
    with _LOCK:
        doc = _read_doc(path)
        for held in doc["held"]:            # this write replaces what could not be read: keep it off on disk
            doc["overrides"].setdefault(held, "off")
        result = mutate(doc)
        if result is _SKIP:
            return True, None
        ok = _write(path, doc["overrides"], doc["profile"], doc["extras"])
    return ok, result


_LISTENERS: list = []


def add_listener(fn) -> None:
    """Register `fn(feature_id, state_or_None, prev_override_or_None, source)`, called AFTER a successful write of an
    override (or its removal: state None). A listener's fault is swallowed: a switch change never depends on a
    reader of it. `source` says who asked: `api` (the PUT route), `profile` (a savings-profile switch), `ui`..."""
    if fn not in _LISTENERS:
        _LISTENERS.append(fn)


def _notify(feature_id, state, prev, source) -> None:
    for fn in list(_LISTENERS):
        try:
            fn(feature_id, state, prev, source)
        except Exception:
            pass


def set_state(feature_id: str, state: str, environ: Optional[Mapping[str, str]] = None, *,
              source: str = "api") -> tuple:
    """Write one override. Returns (True, None) or (False, error_code).

    error_code is one of: unknown_feature, bad_state, not_wired, needs_restart,
    failed_safety (`on` for a locked feature; `lock_reason` has the sentence), store_unwritable."""
    f = BY_ID.get(feature_id)
    if f is None:
        return False, "unknown_feature"
    if not f.wired:
        return False, "not_wired"
    if not f.live:
        return False, "needs_restart"
    if state not in f.states:
        return False, "bad_state"
    if state == "on" and feature_id in locked_features():
        return False, "failed_safety"

    seen: dict = {}

    def put(doc: dict) -> None:
        seen["prev"] = doc["overrides"].get(feature_id)
        doc["overrides"][feature_id] = state
    ok, _ = _update(environ, put)
    if ok:
        _notify(feature_id, state, seen["prev"], source)
    return (True, None) if ok else (False, "store_unwritable")


def clear_state(feature_id: str, environ: Optional[Mapping[str, str]] = None, *, source: str = "api") -> tuple:
    """Remove one override so the environment (or the default) applies again."""
    if feature_id not in BY_ID:
        return False, "unknown_feature"

    seen: dict = {}

    def drop(doc: dict) -> Any:
        if feature_id not in doc["overrides"]:
            return _SKIP
        seen["prev"] = doc["overrides"].pop(feature_id)
        return None
    ok, _ = _update(environ, drop)
    if ok and seen:
        _notify(feature_id, None, seen["prev"], source)
    return (True, None) if ok else (False, "store_unwritable")


def _changed(before: Mapping[str, str], after: Mapping[str, str]) -> dict:
    return {"on": sum(1 for i, s in after.items() if s == "on" and before.get(i) != "on"),
            "shadow": sum(1 for i, s in after.items() if s == "shadow" and before.get(i) != "shadow"),
            "released": sum(1 for i in before if i not in after)}


def apply_profile(profile_id: Any, environ: Optional[Mapping[str, str]] = None) -> tuple:
    """Apply a profile (or forget the choice with None). Returns (ok, error_code, info).

    One apply is one read-modify-write and one atomic write. It stores the member list of that profile, never
    touches `overrides`, and replaces the previous profile's members (they fall back to the environment or the
    default: a profile never writes `off`). error_code: bad_profile, store_unwritable. Nothing is written on error.
    info: {"profile": <the profile object GET returns>, "changed": {on, shadow, released},
           "previous": {id, source}, "kill_switch": bool}."""
    if profile_id is not None and (not isinstance(profile_id, str) or profile_id not in _profiles.PROFILE_IDS):
        return False, "bad_profile", None
    return _change_profile(environ, lambda doc: _choose(doc, profile_id))


def switch_profile(body: Any, environ: Optional[Mapping[str, str]] = None) -> tuple:
    """One body of PUT /api/v1/features/profile (contracts/profile-and-build.md "Profile switch"), returning what
    `apply_profile` returns. `{"profile": id | null}` chooses or forgets; `{"enabled": bool}` pauses the profile or
    brings the last choice back. Both keys, neither, or another type: bad_json, nothing written."""
    if not isinstance(body, dict) or ("profile" in body) == ("enabled" in body):
        return False, "bad_json", None
    if "profile" in body:
        return apply_profile(body["profile"], environ)
    if not isinstance(body["enabled"], bool):
        return False, "bad_json", None
    return _change_profile(environ, _resume if body["enabled"] else _pause)


def _choose(doc: dict, profile_id: Optional[str]) -> Any:
    extras = doc["extras"]                  # `last_profile` and `profile_off` live here: older builds carry them
    if profile_id is None:
        if doc["profile"] is None and "last_profile" not in extras and "profile_off" not in extras:
            return _SKIP
        doc["profile"] = None
        extras.pop("last_profile", None)
        extras.pop("profile_off", None)
    else:
        table = _profile_table(locked_features()).members
        members = {i: s for i, s in table[profile_id].items() if _member_ok(i, s)}
        doc["profile"] = {"id": profile_id, "applied_at": int(time.time()),
                          "table_rev": _profiles.table_rev(members), "members": members}
        extras.update(last_profile=profile_id, profile_off=False)
    return None


def _pause(doc: dict) -> Any:
    if _is_off(doc):
        return _SKIP
    last = _last_choice(doc)
    if last:
        doc["extras"]["last_profile"] = last
    doc["extras"]["profile_off"] = True
    doc["profile"] = None
    return None


def _resume(doc: dict) -> Any:
    if doc["profile"] is not None:          # on already: what newly qualifies waits to be applied, as ever
        return _SKIP
    return _choose(doc, _last_choice(doc) or _profiles.DEFAULT_PROFILE)


def _change_profile(environ: Optional[Mapping[str, str]], change) -> tuple:
    """Run `change(doc)` as one write, then tell the listeners about every feature it moved."""
    seen: dict = {}

    def apply(doc: dict) -> Any:
        stored = doc["profile"]
        before = _members_of(doc)
        seen["previous"] = {"id": stored["id"] if stored else None, "source": "chosen" if stored else "default"}
        if change(doc) is _SKIP:
            seen["changed"] = _changed(before, before)
            return _SKIP
        after = _members_of(doc)
        seen["changed"] = _changed(before, after)
        # A feature with its own override does not move when the profile does, so it is not a transition.
        seen["moved"] = [(i, after.get(i), before.get(i)) for i in sorted(set(before) | set(after))
                         if before.get(i) != after.get(i) and i not in doc["overrides"]]
        return None
    ok, _ = _update(environ, apply)
    if not ok:
        return False, "store_unwritable", None
    for feature_id, state, prev in seen.get("moved", ()):
        _notify(feature_id, state, prev, "profile")
    listing = describe(environ)
    return True, None, {"profile": listing["profile"], "changed": seen["changed"], "previous": seen["previous"],
                        "kill_switch": listing["kill_switch"]}


# ----------------------------------------------------------------------------------------
# The listing
# ----------------------------------------------------------------------------------------

def _truthy(v: Any) -> bool:
    return str(v or "").strip().lower() in _TRUE


def _state_of(f: Feature, env: Mapping[str, str]) -> str:
    if f.states == SHADOW_ONLY:
        # Its own `layer_mode` treats `on` as `shadow`; show the same state it would run in. Read here
        # from the environment because such a layer may not be in `layer_kit.LAYERS` yet.
        if _truthy(env.get(KILL_ENV)):
            return "off"
        return "shadow" if str(env.get(f.env, "")).strip().lower() in ("shadow", "on") else "off"
    if f.id in _HOOK_READ_SWITCHES:   # as rule_guard.js and script_rule.js
        layers = getattr(env, "maps", (env,))
        value = next((v for v in (str(m.get(f.env, "")).strip() for m in layers) if v), f.default)
        return "off" if _truthy(env.get(KILL_ENV)) or not _truthy(value) else "on"
    if f.id in CLIENT_SIDE and "shadow" in f.states:
        # No gateway layer: the plugin and the CLI read the switch themselves, by this same rule.
        value = str(env.get(f.env, "")).strip().lower()
        return "off" if _truthy(env.get(KILL_ENV)) or value not in f.states else value
    if "shadow" in f.states:
        import layer_kit  # lazy: layer_kit imports this module for its default environment
        mode = layer_kit.layer_mode(f.id, None, env)
        # A shadow-only feature reads an environment 'on' as shadow (it cannot act), so say so.
        return mode if mode in f.states else "shadow"
    return "on" if _truthy(env.get(f.env, f.default)) else "off"


def describe(environ: Optional[Mapping[str, str]] = None) -> dict:
    """What the Features tab shows. One entry per registered feature, in registry order, and the `profile` object."""
    base = os.environ if environ is None else environ
    snap = _snapshot(base)
    ov, err, members = snap["overrides"], snap["error"], snap["members"]
    env = effective_env(base)
    killed = _truthy(base.get(KILL_ENV))
    locked_ids = locked_features()
    out = []
    decided = {}
    for f in FEATURES:
        state = _state_of(f, env)
        if f.id in ov and f.live:
            source = by = "override"
        elif f.env in base and (f.id not in _HOOK_READ_SWITCHES or str(base[f.env]).strip()):
            source = by = "env"
        elif f.id in members:
            source, by = "profile", None
        else:
            source, by = "default", None
        decided[f.id] = {"label": f.label, "state": state, "by": by}
        locked = KILL_ENV if (killed and "shadow" in f.states) else None
        out.append({
            "id": f.id, "label": f.label, "group": f.group, "summary": f.summary,
            "states": list(f.states), "default": f.default, "state": state,
            "source": source, "env": f.env, "live": f.live, "wired": f.wired,
            "editable": bool(f.live and f.wired and not locked),
            "locked_by": locked, "proof": f.proof, "docs": f.docs, "tier": f.tier,
            "profile_state": members.get(f.id),
        })
        if f.id in locked_ids:      # only on locked rows, so a listing with no lock is what it was
            out[-1]["lock_reason"] = lock_reason(f.id)
    problem = err if err and err.startswith("store profile") else None
    stored = snap["profile"]
    if stored and locked_ids:       # a locked member is neither applied nor "ready to remove"
        stored = dict(stored, members={i: s for i, s in stored["members"].items() if i not in locked_ids})
    try:
        profile = _profiles.build_view(_profile_table(locked_ids), getattr(_layer_class, "CLASS", None) or {},
                                       stored=stored, effective=members, rows=decided, kill=killed,
                                       error=problem or PROFILE_ERROR, breaker_off=_breaker_off(members))
        profile.update(_switch_view(snap, decided, killed, locked_ids))
        if snap["off"] and not killed:      # "ready to apply" would offer Balanced, not the last choice
            profile["status"] = {"kind": "default", "text": OFF_STATUS, "action": None}
    except Exception as e:      # the listing must never fail because of the profile: clients hide an incomplete object
        profile = {"version": 1, "error": "profile view unavailable: " + e.__class__.__name__}
    return {"features": out, "store": {"path": store_path(base), "error": err},
            "kill_switch": killed, "profile": profile}


def _switch_view(snap: dict, decided: Mapping[str, dict], killed: bool, locked: frozenset) -> dict:
    """What the pause switch adds to the `profile` object. `switched_on` and `by_hand` count what is on NOW, after
    your settings, the environment, the kill switch and the safety lock. The free plan's rule that `by_hand` is empty
    (008 FR-098) is not applied here: the gateway does not know a plan."""
    stored, members = snap["profile"], snap["members"]
    enabled = stored is not None or (_profiles.AUTO_APPLY_DEFAULT_BALANCED and not snap["off"])
    target = stored["id"] if stored else snap["last"] or _profiles.DEFAULT_PROFILE
    table = _profile_table(locked)
    switched_on = sum(1 for i in members if decided[i]["state"] == "on" and decided[i]["by"] is None)
    why = None
    if not switched_on:
        if killed:
            why = _profiles.COPY["status_paused"]
        elif not table.members.get(target):
            why = WHY_SAFETY if PROFILE_TABLE.members.get(target) else WHY_NO_EVIDENCE
        elif not enabled:
            why = WHY_OFF
        elif not members:
            why = WHY_NOT_APPLIED
        else:
            why = WHY_OWN_SETTINGS
    return {"enabled": enabled, "last": snap["last"], "switched_on": switched_on, "why_none": why,
            "not_fitting": [BY_ID[i].label for i in table.capped.get(target, ()) if i in BY_ID],
            "by_hand": [r["label"] for r in decided.values() if r["by"] and r["state"] == "on"]}


def _breaker_off(members: Mapping[str, str]) -> dict:
    """{id: seconds} for profile members the latency breaker (layer_timing) has switched off for a few minutes, so the
    listing never shows such a member as running. Fail open: any problem reading the breaker means none shown."""
    try:
        import layer_timing
        layers = layer_timing.TIMING.snapshot()["layers"]
        return {i: v["switched_off_for_s"] for i, v in layers.items()
                if i in members and float(v.get("switched_off_for_s") or 0) > 0}
    except Exception:
        return {}

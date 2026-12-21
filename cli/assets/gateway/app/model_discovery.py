"""Account-aware model discovery without persisting credentials or provider payloads."""

from __future__ import annotations

import re
from typing import Iterable

TIERS = ("haiku", "sonnet", "opus")


def canonical_model_id(model_id: object) -> str:
    value = str(model_id or "").strip().lower()
    value = re.sub(r"^[a-z0-9_-]+/", "", value)
    value = re.sub(r"^(?:[a-z]{2}\.)?anthropic\.", "", value)
    value = re.sub(r"@\d{8}$", "", value)
    value = re.sub(r"-\d{8}$", "", value)
    value = re.sub(r"-(?:latest|preview|exp)$", "", value)
    return value.replace(".", "-")


def extract_available_ids(payload: object) -> set[str]:
    """Accept OpenAI/xAI/Mistral ``data`` and Google ``models`` envelopes."""
    if not isinstance(payload, dict):
        return set()
    rows = payload.get("data")
    if not isinstance(rows, list):
        rows = payload.get("models")
    if not isinstance(rows, list):
        return set()
    result: set[str] = set()
    for row in rows:
        if isinstance(row, str):
            model_id = row
        elif isinstance(row, dict):
            model_id = row.get("id") or row.get("name")
        else:
            continue
        if isinstance(model_id, str) and model_id.strip():
            result.add(canonical_model_id(model_id))
    return result


def select_model_map(
    defaults: dict[str, str],
    candidates: dict[str, Iterable[str]],
    available: set[str] | None,
    pinned_tiers: set[str] | None = None,
) -> dict[str, str]:
    """Choose the first reviewed candidate the current credential can actually use.

    Explicit operator pins always win. A failed/empty discovery retains the reviewed
    default so a transient provider list outage cannot take inference down.
    """
    selected = dict(defaults)
    if not available:
        return selected
    pinned = pinned_tiers or set()
    for tier in TIERS:
        if tier in pinned:
            continue
        for model_id in candidates.get(tier, []):
            if canonical_model_id(model_id) in available:
                selected[tier] = model_id
                break
    return selected

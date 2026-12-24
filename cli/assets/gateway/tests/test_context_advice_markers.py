"""context_advice: an explicit keep or position marker counts wherever it sits in a block, however long."""
from __future__ import annotations

import os
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "app"))

import context_advice as ca  # noqa: E402

SIZES = [1_000, 14_000, 140_000]       # under the two-ends limit, over it, over the word clip
FILLER = "filler words here "


def _first_block(marker, size):
    half = FILLER * (size // len(FILLER) // 2)
    body = {"model": "claude-x", "messages": [
        {"role": "user", "content": half + " " + marker + " " + half},
        {"role": "assistant", "content": "ok"}, {"role": "user", "content": "next"}]}
    blocks, why = ca.split_blocks(body)
    assert blocks, why
    return blocks[0]


@pytest.mark.parametrize("size", SIZES)
@pytest.mark.parametrize("marker", ["[keep]", "[required]", "<keep>", "cheaper:required"])
def test_a_required_marker_in_the_middle_keeps_the_block(marker, size):
    b = _first_block(marker, size)
    assert b.required and b.protected == "required"


@pytest.mark.parametrize("size", SIZES)
@pytest.mark.parametrize("marker", ["[position]", "[ordered]"])
def test_a_position_marker_in_the_middle_pins_the_block(marker, size):
    assert _first_block(marker, size).position


@pytest.mark.parametrize("size", SIZES)
def test_a_block_with_no_marker_is_neither(size):
    head = FILLER * (size // len(FILLER))
    body = {"model": "claude-x", "messages": [
        {"role": "user", "content": "first"}, {"role": "assistant", "content": head},
        {"role": "user", "content": "next"}]}
    blocks, _ = ca.split_blocks(body)
    assert not blocks[1].required and not blocks[1].position

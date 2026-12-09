"""The scenes of the reference sequence equal the recorded ones.

These tests pin the behavior that the migration of SkyWeaver's core to Reed
must preserve. See `reference_harness.py` for the sequence and the rounding.
"""

from __future__ import annotations

from typing import Any

import pytest

import reference_harness as harness


@pytest.fixture(scope="module")
def scenes() -> dict[str, Any]:
    return harness.run_sequence()


@pytest.mark.parametrize("step", [step.name for step in harness.SEQUENCE])
def test_scene_matches_reference(scenes: dict[str, Any], step: str) -> None:
    expected = harness.read_reference(step)
    actual = scenes[step]
    assert harness.layer_summary(actual) == harness.layer_summary(expected), step
    assert actual == expected, f"{step}: scene differs from tests/reference/{step}.json"


def test_websocket_sends_one_reference_scene_after_intent() -> None:
    observed = harness.observe_websocket_after_intent()

    assert observed["initial"] == harness.read_reference("00_startup")
    assert observed["updates"] == [harness.read_reference("01_add_vertiport")]

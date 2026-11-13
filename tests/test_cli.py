"""Tests for command-line resource policies."""

from __future__ import annotations

import argparse

import pytest

from bincompress.__main__ import _jobs_argument, _parser, _resolve_jobs


def test_encode_defaults_to_auto_jobs() -> None:
    """The user-facing encoder should select the memory-aware policy by default."""

    arguments = _parser().parse_args(["encode", "input.exe", "output.blc1"])

    assert arguments.jobs == "auto"


@pytest.mark.parametrize("policy, expected", [("1", 1), ("2", 2)])
def test_explicit_jobs_override_auto_policy(policy: str, expected: int) -> None:
    """An explicit worker count must be honored for every input size."""

    assert _resolve_jobs(policy, 128 << 20, 9) == expected


def test_auto_jobs_serializes_large_preset_nine_inputs() -> None:
    """XL preset-9 inputs avoid two simultaneous high-memory encoders."""

    assert _resolve_jobs("auto", 32 << 20, 9) == 1


@pytest.mark.parametrize("input_size, preset", [((32 << 20) - 1, 9), (128 << 20, 8)])
def test_auto_jobs_keeps_parallelism_outside_xl_preset_nine(
    input_size: int, preset: int
) -> None:
    """Smaller inputs and lower-memory presets retain the faster policy."""

    assert _resolve_jobs("auto", input_size, preset) == 2


def test_jobs_argument_rejects_unknown_policy() -> None:
    """Invalid worker policies fail during argument parsing."""

    with pytest.raises(argparse.ArgumentTypeError, match="jobs"):
        _jobs_argument("many")

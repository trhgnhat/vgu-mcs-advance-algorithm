"""End-to-end smoke test for the Stage 3 fixture demonstration."""

import subprocess
import sys
from pathlib import Path


ROOT = Path(__file__).parents[2]


def test_stage3_example_cases_match_expected_outcomes() -> None:
    result = subprocess.run(
        [sys.executable, "examples/stage3/run_cases.py"],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    assert (
        "Summary: 10/10 Stage 3 cases matched expected outcomes"
        in result.stdout
    )

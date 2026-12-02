"""End-to-end smoke test for the Stage 5 fixture demonstration."""

import subprocess
import sys
from pathlib import Path


ROOT = Path(__file__).parents[2]


def test_stage5_example_cases_match_expected_outcomes() -> None:
    result = subprocess.run(
        [sys.executable, "examples/stage5/run_cases.py"],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    assert (
        "Summary: 18/18 Stage 5 cases matched expected outcomes"
        in result.stdout
    )

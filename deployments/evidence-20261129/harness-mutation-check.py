"""Mutation check: would these tests have caught the original harness defect?

Loads accept-deliverables.py, replaces its case-insensitive ``header`` helper with
the historical broken behaviour (``dict(headers).get(name)`` on canonical-case
names), then runs the two most relevant tests from tests/test_acceptance_harness.py
and asserts they FAIL. If they pass under the broken helper, they do not actually
protect against the defect.

Run: python deployments/evidence-20261129/harness-mutation-check.py
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
PLUGIN = ROOT / "deployments" / "evidence-20261129" / "_mutation_conftest.py"

CONFTEST = '''
import sys

import pytest


@pytest.fixture(autouse=True)
def _break_header_lookup(monkeypatch):
    # pytest imports the test module under its bare name, so resolve that exact
    # module object rather than importing a second copy under ``tests.``.
    harness = sys.modules["test_acceptance_harness"]
    monkeypatch.setattr(
        harness.accept, "header",
        lambda headers, name: dict(headers or {}).get(name),
        raising=True,
    )
'''


def main() -> int:
    PLUGIN.write_text(CONFTEST, encoding="utf-8")
    try:
        result = subprocess.run(
            [sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider",
             "-p", "_mutation_conftest",
             "tests/test_acceptance_harness.py::test_headers_are_read_case_insensitively",
             "tests/test_acceptance_harness.py::test_range_windows_are_derived_from_artifact_size"],
            cwd=ROOT, capture_output=True, text=True,
            env={**__import__("os").environ, "PYTHONPATH": str(PLUGIN.parent)},
        )
    finally:
        PLUGIN.unlink(missing_ok=True)
    tail = (result.stdout or result.stderr).strip().splitlines()[-1:]
    print("mutation run:", tail)
    caught = result.returncode != 0
    print("RESULT:", "tests catch the defect" if caught else "tests DO NOT catch the defect")
    return 0 if caught else 1


if __name__ == "__main__":
    sys.exit(main())

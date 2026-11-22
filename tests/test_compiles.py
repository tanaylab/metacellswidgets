"""
Test that the precompiled workloads cover the cases of ``compile_cases``, so a user's first graph of each kind doesn't
wait for Julia to compile. The cases run in a fresh process, with compile tracing enabled, as a user enables it (see
``dafpy.compile_report``).
"""

import os
import subprocess
import sys
from pathlib import Path
from typing import Set

from .compile_cases import CANARY
from .compile_cases import KNOWN_GAPS


def _raised_cases(stdout: str) -> Set[str]:
    """
    The names of the cases which compiled, from the executor's output.
    """
    return {line.split()[1] for line in stdout.splitlines() if line.startswith("RAISED ")}


def test_compiles(tmp_path: Path) -> None:
    """
    Only the canary compiles (and the known gaps, until the workloads cover them).
    """
    traces = tmp_path / "traces"
    data = tmp_path / "data"
    data.mkdir()
    # The output goes to files rather than pipes: a large write to a pipe Julia shares may fail as "would block".
    stdout_path = tmp_path / "stdout.txt"
    stderr_path = tmp_path / "stderr.txt"
    with open(stdout_path, "w", encoding="utf8") as stdout, open(stderr_path, "w", encoding="utf8") as stderr:
        # Debug logging compiles code (e.g. progress bars) a user's session doesn't, so it is off, as for a user.
        result = subprocess.run(
            [sys.executable, "-m", "tests.compile_executor", str(data)],
            env=dict(os.environ, METACELLS_TRACE_COMPILE=str(traces), JULIA_DEBUG=""),
            cwd=Path(__file__).parent.parent,
            check=False,
            stdout=stdout,
            stderr=stderr,
        )
    output = stdout_path.read_text(encoding="utf8")
    assert result.returncode == 0, f"the cases failed to run:\n{output}\n{stderr_path.read_text(encoding='utf8')}"
    raised = _raised_cases(output)
    report_path = traces / "report.txt"
    report = report_path.read_text(encoding="utf8") if report_path.exists() else output

    assert CANARY.name in raised, f"the canary didn't compile, so compiling isn't detected:\n{report}"
    new_gaps = raised - KNOWN_GAPS - {CANARY.name}
    assert not new_gaps, f"cases compiled: {sorted(new_gaps)}\n{report}"
    covered = KNOWN_GAPS - raised
    assert not covered, f"cases no longer compile, remove them from KNOWN_GAPS: {sorted(covered)}"

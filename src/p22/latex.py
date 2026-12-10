"""Compile reports until LaTeX auxiliary state and table widths converge."""

import os
from pathlib import Path
import shutil
import subprocess

RERUN_MESSAGES = (
    "table widths have changed",
    "column widths have changed",
    "label(s) may have changed",
    "rerun to get",
    "rerun to get outlines right",
)


def auxiliary_state(directory):
    """Capture files that govern cross-references and longtable layout."""
    return {
        suffix: path.read_bytes()
        for suffix in ("aux", "out", "toc", "lof", "lot")
        if (path := Path(directory) / f"report.{suffix}").exists()
    }


def compile_report(directory, max_passes=6):
    """Require two or more successful passes, stable auxiliaries and no rerun request."""
    executable = shutil.which("pdflatex")
    if executable is None:
        raise RuntimeError(
            "Install a TeX distribution providing pdflatex; see README. "
            "The generated report.tex is ready."
        )
    env = dict(os.environ, SOURCE_DATE_EPOCH="1795046400", TZ="UTC")
    previous = auxiliary_state(directory)
    for number in range(1, max_passes + 1):
        run = subprocess.run(
            [executable, "-interaction=nonstopmode", "-halt-on-error", "report.tex"],
            cwd=directory,
            env=env,
            capture_output=True,
            text=True,
        )
        log = run.stdout + run.stderr
        if run.returncode:
            raise RuntimeError("LaTeX report failed: " + log[-3500:])
        current = auxiliary_state(directory)
        rerun = any(message in log.lower() for message in RERUN_MESSAGES)
        if number >= 2 and current == previous and not rerun:
            return number
        previous = current
    raise RuntimeError(
        f"LaTeX report did not converge after {max_passes} passes; "
        "inspect report.log for table-width or cross-reference warnings."
    )

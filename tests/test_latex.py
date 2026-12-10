"""Exercise LaTeX convergence rather than assuming two passes suffice."""

from types import SimpleNamespace

import pytest

from p22 import latex


def runner(monkeypatch, tmp_path, steps):
    """Stand in for LaTeX with explicit auxiliary changes and rerun warnings."""
    calls = []
    monkeypatch.setattr(latex.shutil, "which", lambda _: "pdflatex")

    def run(*args, **kwargs):
        aux, log, code = steps[len(calls)]
        (tmp_path / "report.aux").write_text(aux)
        calls.append(kwargs)
        return SimpleNamespace(stdout=log, stderr="", returncode=code)

    monkeypatch.setattr(latex.subprocess, "run", run)
    return calls


def test_waits_for_auxiliary_stability_and_clear_width_warning(monkeypatch, tmp_path):
    calls = runner(
        monkeypatch,
        tmp_path,
        [
            ("first", "", 0),
            ("final", "Table widths have changed. Rerun LaTeX.", 0),
            ("final", "", 0),
        ],
    )
    assert latex.compile_report(tmp_path) == 3
    assert len(calls) == 3


def test_warning_prevents_accepting_unchanged_auxiliary_files(monkeypatch, tmp_path):
    runner(
        monkeypatch, tmp_path, [("same", "Rerun to get cross-references right", 0)] * 3
    )
    with pytest.raises(RuntimeError, match="did not converge"):
        latex.compile_report(tmp_path, max_passes=3)


def test_changed_auxiliary_files_prevent_accepting_silent_run(monkeypatch, tmp_path):
    runner(monkeypatch, tmp_path, [(str(i), "", 0) for i in range(3)])
    with pytest.raises(RuntimeError, match="did not converge"):
        latex.compile_report(tmp_path, max_passes=3)


def test_latex_error_fails_immediately(monkeypatch, tmp_path):
    calls = runner(monkeypatch, tmp_path, [("", "Undefined control sequence", 1)])
    with pytest.raises(RuntimeError, match="Undefined control sequence"):
        latex.compile_report(tmp_path)
    assert len(calls) == 1

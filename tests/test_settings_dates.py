"""The analysis window is committed in settings.py; the paper sample stays fixed."""

import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PROBE = (
    "from settings import config; from p22.common import settings; "
    "print(config('START_DATE').date(), config('END_DATE').date(), "
    "settings()['baseline_end_year'], settings()['update_end_year'])"
)


def probe(*args, **env):
    """Import the settings in a fresh interpreter, as each doit stage does."""
    completed = subprocess.run(
        [sys.executable, "-c", PROBE, *args],
        cwd=ROOT,
        env=dict(os.environ, PYTHONPATH=str(ROOT / "src"), **env),
        capture_output=True,
        text=True,
        check=True,
    )
    return completed.stdout.split(), completed.stderr


EXPECTED = ["1629-01-01", "2025-12-31", "2022", "2025"]


def test_end_date_sets_the_update_but_not_the_paper_sample():
    values, _ = probe()
    assert values[-4:] == EXPECTED


def test_environment_and_cli_cannot_change_dates():
    values, stderr = probe("--END_DATE=1999-12-31", START_DATE="1700-01-01")
    assert values[-4:] == EXPECTED
    assert "Ignoring END_DATE" in stderr and "Ignoring START_DATE" in stderr


def test_every_pipeline_stage_reruns_when_settings_change():
    """doit reruns a task when a file_dep changes, so END_DATE edits propagate."""
    sys.path.insert(0, str(ROOT))
    import dodo

    for name in dir(dodo):
        if not name.startswith("task_"):
            continue
        result = getattr(dodo, name)()
        tasks = result if isinstance(result, dict) else list(result)
        for task in [tasks] if isinstance(tasks, dict) else tasks:
            if task.get("actions") and "file_dep" in task and name != "task_site":
                assert "src/settings.py" in task["file_dep"], (name, task.get("name"))

"""Prevent Markdown pseudo-anchors and validate real published navigation destinations."""

import os
from pathlib import Path
import subprocess
import sys
from urllib.parse import urljoin

import pytest

from p22.navigation import NAVIGATION, Page, resolve_target, verify_navigation
from test_site_release import release, seal
from p22.site_release import verify


@pytest.mark.parametrize(
    "href",
    [
        "#sector/index.html",
        "#sector/index.html#forecast-robustness",
        "/sector/index.html",
        "https://example.com/sector/index.html",
        "../outside.html",
    ],
)
def test_rejects_nonportable_and_fragment_only_navigation(href):
    files = release()
    files["index.html"] = files["index.html"].replace(
        b'href="sector/index.html"', f'href="{href}"'.encode()
    )
    seal(files)  # Correct hashes and good README links must not excuse bad navigation.
    with pytest.raises(ValueError):
        verify(files.__getitem__)


def test_rejects_missing_custom_target():
    files = release()
    del files["quality/checks.html"]
    with pytest.raises(ValueError, match="Missing navigation target"):
        verify_navigation(files.__getitem__)


def test_requires_actual_fragment_not_text_mention():
    files = release()
    files["sector/index.html"] = (
        b"<p>forecast-evaluation forecast-robustness forecast-dynamics</p>"
    )
    with pytest.raises(ValueError, match="Missing navigation fragment"):
        verify_navigation(files.__getitem__)


def test_requires_prominent_link_even_if_another_link_exists_elsewhere():
    files = release()
    link = '<a href="sector/index.html">Result</a>'
    files["index.html"] = (
        files["index.html"].replace(link.encode(), b"") + link.encode()
    )
    with pytest.raises(ValueError, match="Missing research links"):
        verify_navigation(files.__getitem__)


def test_templates_preserve_links_through_real_sphinx_render(tmp_path):
    """Exercise the renderer that caused the bug, rather than checking Markdown text."""
    root = Path(__file__).resolve().parents[1]
    source = tmp_path / "source"
    source.mkdir()
    (source / "conf.py").write_text("extensions=['myst_parser']\nmaster_doc='index'\n")
    for source_name, target in [
        ("index_toc.md", "index.md"),
        ("project_overview.md", "project_overview.md"),
    ]:
        (source / target).write_text((root / "docs_src/site" / source_name).read_text())
    output = tmp_path / "html"
    run = subprocess.run(
        [sys.executable, "-m", "sphinx", "-b", "html", str(source), str(output)],
        env=dict(os.environ, LC_ALL="C", LANG="C", LC_CTYPE="C"),
        text=True,
        capture_output=True,
    )
    assert run.returncode == 0, run.stdout + run.stderr
    for page, expected in NAVIGATION.items():
        rendered = Page((output / page).read_bytes())
        assert rendered.navigation_count == 1
        assert set(rendered.links) == expected
        for href in rendered.links:
            target, fragment = resolve_target(page, href)
            for base in ["http://127.0.0.1:8000/", "https://example.com/project/"]:
                assert urljoin(base + page, href) == base + target + (
                    "#" + fragment if fragment else ""
                )

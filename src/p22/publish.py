"""Publish only the generated aggregate site to the separate public Pages repository."""

import shutil
import subprocess
import tempfile
from pathlib import Path

from .common import ROOT

SITE_REPO = "Lauristt/p22-equity-duration-site"


def publish():
    """Copy the reviewed site into an isolated checkout and push without force."""
    site = ROOT / "docs"
    if not (site / "report/report.pdf").exists():
        raise RuntimeError("Build the full submission with doit before publishing")
    from .site_release import verify

    revision = subprocess.check_output(
        ["git", "rev-parse", "HEAD"], cwd=ROOT, text=True
    ).strip()
    verify(lambda name: (site / name).read_bytes(), revision)
    forbidden = {".parquet", ".xlsx", ".xls", ".dta", ".log", ".aux"}
    for p in site.rglob("*"):
        if p.is_symlink() or p.suffix in forbidden or p.name.startswith(".env"):
            raise RuntimeError(f"Unexpected publication input: {p.relative_to(site)}")
    with tempfile.TemporaryDirectory(prefix="p22-pages-") as temporary:
        checkout = Path(temporary) / "site"
        subprocess.run(["gh", "repo", "clone", SITE_REPO, str(checkout)], check=True)
        for p in checkout.iterdir():
            if p.name != ".git":
                shutil.rmtree(p) if p.is_dir() else p.unlink()
        shutil.copytree(site, checkout, dirs_exist_ok=True)
        (checkout / ".nojekyll").touch()
        for key in ["user.name", "user.email"]:
            value = subprocess.check_output(
                ["git", "config", key], cwd=ROOT, text=True
            ).strip()
            subprocess.run(["git", "config", key, value], cwd=checkout, check=True)
        subprocess.run(["git", "checkout", "-B", "gh-pages"], cwd=checkout, check=True)
        subprocess.run(["git", "add", "--all"], cwd=checkout, check=True)
        changed = subprocess.run(["git", "diff", "--cached", "--quiet"], cwd=checkout)
        if changed.returncode == 1:
            revision = subprocess.check_output(
                ["git", "rev-parse", "--short", "HEAD"], cwd=ROOT, text=True
            ).strip()
            subprocess.run(
                [
                    "git",
                    "commit",
                    "-m",
                    f"Publish generated research site from {revision}",
                ],
                cwd=checkout,
                check=True,
            )
            subprocess.run(
                ["git", "push", "-u", "origin", "gh-pages"], cwd=checkout, check=True
            )
        elif changed.returncode:
            raise RuntimeError("Could not inspect publication changes")


if __name__ == "__main__":
    publish()

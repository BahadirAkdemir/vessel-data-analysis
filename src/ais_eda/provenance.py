"""Provenance of generated results: which code version produced them."""
import subprocess

from ais_eda.paths import REPO_ROOT


def git_state():
    """Short commit hash and whether code/config differ from it (generated files in reports/ do not count)."""
    try:
        commit = subprocess.check_output(["git", "rev-parse", "--short", "HEAD"], cwd=REPO_ROOT, text=True).strip()
        dirty = bool(subprocess.check_output(["git", "status", "--porcelain", "--", ".", ":(exclude)reports"],
                                             cwd=REPO_ROOT, text=True).strip())
    except Exception:
        commit, dirty = "?", True
    return commit, dirty

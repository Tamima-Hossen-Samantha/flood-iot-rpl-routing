"""Refuse evaluation runs on non-development seeds from an uncommitted tree.

Development seeds 42-71 are free to use. Any other seed may only be run when
tracked files are committed (git status clean), so results can be tied to a
code revision. Added after protocol deviation D1 (docs/deviations.md).
"""

from __future__ import annotations

import os
import subprocess
import sys

DEV_SEEDS = range(42, 72)


def tree_is_dirty() -> bool | None:
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    try:
        out = subprocess.run(["git", "status", "--porcelain", "--untracked-files=no"],
                             cwd=root, capture_output=True, text=True, check=True).stdout
        return bool(out.strip())
    except Exception:
        return None   # git unavailable: cannot verify


def require_clean_for(seeds) -> None:
    outside = [s for s in seeds if s not in DEV_SEEDS]
    if not outside:
        return
    dirty = tree_is_dirty()
    if dirty or dirty is None:
        why = "tracked files have uncommitted changes" if dirty else "git status unavailable"
        sys.exit(f"Refusing to run non-development seeds {outside[0]}..{outside[-1]}: {why}. "
                 "Commit first (see docs/evaluation_plan.md).")

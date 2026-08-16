"""Locate the HEC-RAS executable (needed only by ``ras_run``).

Resolution order (first hit wins):

1. an explicit ``ras_exe`` tool argument
2. the ``HECRAS_EXE`` environment variable
3. ``<repo>/.local/HEC-RAS/<version>/Ras.exe``  (this repo's private, git-ignored install)
4. ``C:/Program Files (x86)/HEC/HEC-RAS/<version>/Ras.exe`` (default installer location)

Highest version wins within a folder. Everything here is pure Python and RAS-free.
"""
from __future__ import annotations

import os
import re
from pathlib import Path

ENV_VAR = "HECRAS_EXE"
_REPO_ROOT = Path(__file__).resolve().parent.parent
_SEARCH_ROOTS = (
    _REPO_ROOT / ".local" / "HEC-RAS",
    Path(os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)")) / "HEC" / "HEC-RAS",
    Path(os.environ.get("ProgramFiles", r"C:\Program Files")) / "HEC" / "HEC-RAS",
)


def _version_key(name: str) -> tuple:
    """'7.0.1' -> (7, 0, 1); non-numeric parts sort last-but-stable."""
    nums = re.findall(r"\d+", name)
    return tuple(int(n) for n in nums) if nums else (-1,)


def _newest_ras_exe(root: Path) -> Path | None:
    if not root.is_dir():
        return None
    hits = [p / "Ras.exe" for p in root.iterdir() if p.is_dir() and (p / "Ras.exe").is_file()]
    if not hits:
        return None
    return max(hits, key=lambda p: _version_key(p.parent.name))


def find_ras_exe(explicit: str | None = None) -> str | None:
    """Absolute path to ``Ras.exe`` or ``None`` when HEC-RAS is not installed."""
    if explicit:
        return str(Path(explicit)) if Path(explicit).is_file() else None
    env = os.environ.get(ENV_VAR)
    if env and Path(env).is_file():
        return str(Path(env))
    for root in _SEARCH_ROOTS:
        hit = _newest_ras_exe(root)
        if hit:
            return str(hit)
    return None


def ras_version_of(ras_exe: str | None) -> str | None:
    """'…/HEC-RAS/7.0.1/Ras.exe' -> '7.0.1' (the install folder name)."""
    return Path(ras_exe).parent.name if ras_exe else None

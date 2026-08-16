"""Thin adapter over ras-commander (imported lazily and quietly).

ras-commander prints an agent banner and logs at INFO on import / init; an MCP
server's stdout is the protocol wire, so everything it prints is redirected to
stderr and its logger is raised to WARNING. Each tool call opens its own
``RasPrj`` (never the library's global ``ras``) so several projects can be used
from one server process.
"""
from __future__ import annotations

import contextlib
import io
import logging
import math
import re
import sys
from pathlib import Path
from typing import Any

from .config import find_ras_exe


@contextlib.contextmanager
def quiet():
    """Silence ras-commander chatter (stdout banner + INFO logs) for the block."""
    lg = logging.getLogger("ras_commander")
    old_level = lg.level
    lg.setLevel(logging.ERROR)  # WARNING-level chatter ("no boundary conditions found") is expected
    try:
        with contextlib.redirect_stdout(sys.stderr):
            yield
    finally:
        lg.setLevel(old_level)


def rc():
    """Import and return the ``ras_commander`` module (cached by Python)."""
    with quiet():
        import ras_commander  # noqa: WPS433 - lazy on purpose (slow import, prints)
    return ras_commander


def project_folder(project: str) -> Path:
    """Accept a project folder or a ``.prj`` path; return the folder."""
    p = Path(project)
    if p.is_file():
        return p.parent
    return p


def open_project(project: str, ras_exe: str | None = None, load_results: bool = True):
    """``(RasPrj, ras_exe_used)`` for a HEC-RAS project folder or ``.prj`` file."""
    r_c = rc()
    exe = find_ras_exe(ras_exe)
    obj = r_c.RasPrj()
    with quiet():
        r_c.init_ras_project(
            str(project_folder(project)),
            exe,  # None -> parse only; running will need an install
            ras_object=obj,
            load_results_summary=load_results,
            hide_intro=True,
        )
    return obj, exe


def norm_plan(plan) -> str:
    """'3' / 3 / 'p03' / '03' -> '03'."""
    s = str(plan).strip().lower()
    s = s[1:] if s.startswith("p") else s
    if not s.isdigit():
        raise ValueError(f"plan must be a number like '03', got {plan!r}")
    return f"{int(s):02d}"


def norm_num(num) -> str:
    """'1' / 'u01' / 'g02' -> '01' (file-number normalizer for g/u/f files)."""
    s = str(num).strip().lower()
    s = s[1:] if s and s[0] in "ugf" and s[1:].isdigit() else s
    if not s.isdigit():
        raise ValueError(f"file number must be like '01', got {num!r}")
    return f"{int(s):02d}"


def plan_row(prj, plan: str) -> dict:
    """The ``plan_df`` row for a plan number as a plain dict (or raise)."""
    df = prj.plan_df
    hit = df[df["plan_number"].astype(str) == plan]
    if hit.empty:
        known = ", ".join(df["plan_number"].astype(str).tolist()) or "(none)"
        raise ValueError(f"plan {plan!r} not found; plans in project: {known}")
    return {k: jsonable(v) for k, v in hit.iloc[0].to_dict().items()}


def results_hdf(prj, plan: str) -> Path | None:
    """``<project>.p<plan>.hdf`` if it exists next to the project, else None."""
    p = Path(prj.project_folder) / f"{prj.project_name}.p{plan}.hdf"
    return p if p.is_file() else None


def jsonable(v: Any) -> Any:
    """Coerce numpy / pandas / Path scalars to JSON-safe Python values."""
    if v is None:
        return None
    if isinstance(v, (str, bool)):
        return v
    if isinstance(v, int):
        return int(v)  # numpy ints included
    if isinstance(v, float):
        return None if math.isnan(v) else float(v)  # np.float64 -> float
    if isinstance(v, Path):
        return str(v)
    if hasattr(v, "item"):  # numpy scalar
        try:
            out = v.item()
            return None if isinstance(out, float) and math.isnan(out) else out
        except Exception:  # noqa: BLE001
            return str(v)
    if hasattr(v, "isoformat"):
        return v.isoformat()
    if isinstance(v, dict):
        return {str(k): jsonable(x) for k, x in v.items()}
    if isinstance(v, (list, tuple, set)):
        return [jsonable(x) for x in v]
    try:
        f = float(v)
        return None if math.isnan(f) else f
    except Exception:  # noqa: BLE001
        return str(v)


def records(df, limit: int | None = None) -> list[dict]:
    """DataFrame -> list of JSON-safe row dicts (optionally truncated)."""
    if df is None or len(df) == 0:
        return []
    sub = df if limit is None else df.head(limit)
    return [{str(k): jsonable(v) for k, v in row.items()} for row in sub.to_dict("records")]


def clean_str(v) -> str | None:
    if v is None:
        return None
    s = str(v).strip()
    return s or None


def capture_logs(name: str = "ras_commander"):
    """Context manager: collect WARNING+ log lines from ras-commander into a list."""
    return _LogCapture(name)


class _LogCapture:
    def __init__(self, name: str):
        self.lines: list[str] = []
        self._name = name
        self._buf = io.StringIO()
        self._h = logging.StreamHandler(self._buf)
        self._h.setLevel(logging.WARNING)
        self._h.setFormatter(logging.Formatter("%(levelname)s %(message)s"))

    def __enter__(self):
        logging.getLogger(self._name).addHandler(self._h)
        return self

    def __exit__(self, *exc):
        logging.getLogger(self._name).removeHandler(self._h)
        self.lines = [ln for ln in self._buf.getvalue().splitlines() if ln.strip()]
        return False


_INTERVAL_RE = re.compile(r"^(\d+)(SEC|MIN|HOUR|DAY)$", re.I)


def interval_seconds(text: str | None) -> float | None:
    """'15SEC' -> 15, '1HOUR' -> 3600, '5MIN' -> 300 (HEC-RAS interval strings)."""
    if not text:
        return None
    m = _INTERVAL_RE.match(str(text).strip())
    if not m:
        return None
    n, unit = int(m.group(1)), m.group(2).upper()
    return n * {"SEC": 1, "MIN": 60, "HOUR": 3600, "DAY": 86400}[unit]

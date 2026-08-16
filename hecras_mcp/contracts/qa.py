"""Classify a HEC-RAS run from what the results HDF and compute messages say (pure Python).

``ras_run`` returns ``ok:true`` whenever the tool call itself returned; the agent
must gate on ``status``. Inputs are plain dicts / strings so this is unit-tested
without HEC-RAS:

- ``summary``: the ``Results/Unsteady/Summary`` attributes (``Solution``,
  ``Maximum WSEL Error``, ``Time Solution Went Unstable`` ...) as a dict
- ``volume``: ``Volume Accounting`` attributes (``Error Percent`` ...) as a dict
- ``messages``: the compute-messages text (``.computeMsgs.txt`` / HDF)
"""
from __future__ import annotations

import re

STATUS_OK = "completed"
STATUS_WARN = "completed_with_warnings"
STATUS_UNSTABLE = "unstable"
STATUS_FAILED = "failed"
STATUS_NO_RESULTS = "no_results"
STATUS_UNKNOWN = "unknown"
USABLE = (STATUS_OK, STATUS_WARN)

_ERROR_PAT = re.compile(r"^\s*(ERROR|Error:|\*\*\* ?ERROR|Fatal|FATAL|Simulation (?:aborted|terminated)|Unable to)", re.M)
_WARN_PAT = re.compile(r"^\s*(WARNING|Warning:)", re.M)


def _f(v):
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def classify(summary: dict | None, volume: dict | None, messages: str | None,
             *, hdf_exists: bool = True, process_ok: bool = True,
             wsel_error_warn: float = 0.05, volume_error_warn_pct: float = 1.0) -> dict:
    """Return ``{status, usable, reasons[], metrics{}}``.

    Rules (first match wins):
    - no results HDF                                    -> no_results
    - solution text says unstable / went unstable time  -> unstable
    - process failed or messages contain ERROR lines    -> failed
    - solution text says finished successfully:
        - max WSEL error > wsel_error_warn (ft/m) or |volume error %| > volume_error_warn_pct
          or WARNING lines                              -> completed_with_warnings
        - else                                          -> completed
    - anything else                                     -> unknown
    """
    summary = summary or {}
    volume = volume or {}
    messages = messages or ""
    reasons: list[str] = []
    solution = str(summary.get("Solution") or summary.get("solution") or "").strip()
    max_wsel_err = _f(summary.get("Maximum WSEL Error"))
    unstable_time = str(summary.get("Time Solution Went Unstable") or "").strip()
    vol_err_pct = _f(volume.get("Error Percent"))
    n_err = len(_ERROR_PAT.findall(messages))
    n_warn = len(_WARN_PAT.findall(messages))
    metrics = {
        "solution": solution or None,
        "max_wsel_error": max_wsel_err,
        "volume_error_pct": vol_err_pct,
        "n_error_lines": n_err,
        "n_warning_lines": n_warn,
    }
    if not hdf_exists:
        return {"status": STATUS_NO_RESULTS, "usable": False,
                "reasons": ["no results HDF was produced"], "metrics": metrics}
    unstable = "unstable" in solution.lower() or (unstable_time and unstable_time.lower() not in ("nan", "not applicable", "none", ""))
    if unstable:
        reasons.append(f"solution reported unstable ({solution or unstable_time})")
        return {"status": STATUS_UNSTABLE, "usable": False, "reasons": reasons, "metrics": metrics}
    if not process_ok:
        reasons.append("HEC-RAS process did not report success")
    if n_err:
        reasons.append(f"{n_err} ERROR line(s) in compute messages")
    if reasons:
        return {"status": STATUS_FAILED, "usable": False, "reasons": reasons, "metrics": metrics}
    finished = "finished successfully" in solution.lower() or "complete" in solution.lower()
    if not finished:
        return {"status": STATUS_UNKNOWN, "usable": False,
                "reasons": [f"unrecognised solution text: {solution!r}"], "metrics": metrics}
    if max_wsel_err is not None and max_wsel_err > wsel_error_warn:
        reasons.append(f"max WSEL error {max_wsel_err:.3f} > {wsel_error_warn}")
    if vol_err_pct is not None and abs(vol_err_pct) > volume_error_warn_pct:
        reasons.append(f"volume error {vol_err_pct:.2f}% > {volume_error_warn_pct}%")
    if n_warn:
        reasons.append(f"{n_warn} WARNING line(s) in compute messages")
    status = STATUS_WARN if reasons else STATUS_OK
    return {"status": status, "usable": True, "reasons": reasons, "metrics": metrics}


def tail(text: str | None, n: int = 25) -> list[str]:
    """Last ``n`` non-empty lines of a log (for the tool return)."""
    if not text:
        return []
    lines = [ln.rstrip() for ln in str(text).splitlines() if ln.strip()]
    return lines[-n:]

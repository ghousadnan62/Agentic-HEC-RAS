"""Headless run tool: ``Ras.exe -c <project.prj> <plan.p##>`` via ras-commander, then QA from the HDF."""
from __future__ import annotations

import time
from pathlib import Path

from .._types import ToolDef
from ..config import ras_version_of
from ..contracts import qa
from ..hdf import compute_messages, run_qa, runtime
from ..rasapi import capture_logs, clean_str, norm_plan, open_project, plan_row, quiet, rc
from ..tcu import RunWatchdog

DEFAULT_TIMEOUT_S = 4 * 3600.0


def _run(a: dict) -> dict:
    prj, exe = open_project(a["project"], a.get("ras_exe"), load_results=False)
    if not exe:
        return {"ok": False, "error": "HEC-RAS not found: pass ras_exe, set HECRAS_EXE, or install HEC-RAS "
                                      "(C:/Program Files (x86)/HEC/HEC-RAS/<ver>/Ras.exe or <repo>/.local/HEC-RAS/<ver>/Ras.exe). "
                                      "Reading existing .p##.hdf results does not need it."}
    plan = norm_plan(a["plan"])
    row = plan_row(prj, plan)
    run_dir = Path(a["run_dir"]).resolve() if a.get("run_dir") else None
    t0 = time.time()
    r_c = rc()
    proc_ok = False
    err = None
    watchdog = RunWatchdog(accept=bool(a.get("accept_tcu", True)),
                           timeout_s=float(a.get("timeout_s", DEFAULT_TIMEOUT_S)))
    watchdog.start()
    try:
        with capture_logs() as logs, quiet():
            try:
                res = r_c.RasCmdr.compute_plan(
                    plan, dest_folder=str(run_dir) if run_dir else None, ras_object=prj,
                    num_cores=a.get("num_cores"), overwrite_dest=bool(a.get("overwrite", True)),
                    force_rerun=True, clear_geompre=bool(a.get("clear_geompre", False)),
                )
                proc_ok = bool(getattr(res, "success", res))
            except Exception as exc:  # noqa: BLE001 - reported in the result, not raised
                err = f"{type(exc).__name__}: {exc}"
    finally:
        watchdog.stop()
    if watchdog.timed_out:
        proc_ok = False
        err = f"run exceeded timeout_s={watchdog.timeout_s:.0f} and was terminated"
    if any(e["event"] == "tcu_blocked" for e in watchdog.events):
        proc_ok = False
        err = ("HEC-RAS 'Terms and Conditions for Use' dialog blocked the run (accept_tcu=false): open HEC-RAS "
               "once and click 'I agree', or call ras_run with accept_tcu=true")
    elapsed = round(time.time() - t0, 1)
    folder = run_dir if run_dir else Path(prj.project_folder)
    hdf = folder / f"{prj.project_name}.p{plan}.hdf"
    log = folder / f"{prj.project_name}.p{plan}.computeMsgs.txt"
    hdf_exists = hdf.is_file() and hdf.stat().st_mtime >= t0 - 5  # must be from THIS run
    verdict = run_qa(hdf if hdf_exists else None, process_ok=proc_ok and err is None)
    if err and not verdict["reasons"]:
        verdict["reasons"].append(err)
    elif err:
        verdict["reasons"].insert(0, err)
    out = {
        "ok": True,
        "project": str(prj.prj_file), "project_name": prj.project_name,
        "plan": plan, "plan_title": clean_str(row.get("Plan Title")), "short_id": clean_str(row.get("Short Identifier")),
        "run_dir": str(folder), "in_place": run_dir is None,
        "hdf": str(hdf) if hdf_exists else None,
        "ras_exe": exe, "ras_version": ras_version_of(exe),
        "elapsed_s": elapsed, "process_ok": proc_ok, "error": err,
        "status": verdict["status"], "usable": verdict["usable"], "reasons": verdict["reasons"],
        "metrics": verdict["metrics"],
        "log_file": str(log) if log.is_file() else None,
        "log_tail": qa.tail(compute_messages(hdf) if hdf_exists else (log.read_text(errors="replace") if log.is_file() else ""), 20),
        "watchdog_events": watchdog.events,
        "ras_commander_warnings": logs.lines[-10:],
    }
    if hdf_exists:
        out["runtime"] = runtime(hdf)
    return out


def get_tools():
    return [
        ToolDef(
            name="ras_run",
            description=(
                "Run one HEC-RAS plan headless (Ras.exe -c project.prj plan.p##; geometry preprocessing, "
                "unsteady/steady computation and post-processing) and QA the result. If run_dir is given the "
                "whole project is first copied there and run inside it (safe); otherwise the plan runs in place "
                "(use on a copy!). Blocks until the run finishes. Returns status ('completed', "
                "'completed_with_warnings', 'unstable', 'failed', 'no_results'), usable (bool), reasons, metrics "
                "(max WSEL error, volume error %, ERROR/WARNING line counts), the results HDF path, runtime and "
                "the log tail. Gate on 'status'/'usable', not on 'ok'. A watchdog accepts HEC-RAS's 'Terms and "
                "Conditions for Use' dialog if it appears (accept_tcu, default true) and kills the run after "
                "timeout_s (default 4 h). Needs HEC-RAS installed (Windows)."
            ),
            input_schema={
                "type": "object",
                "properties": {
                    "project": {"type": "string", "description": "Project folder or .prj."},
                    "plan": {"type": "string", "description": "Plan number, e.g. '03'."},
                    "run_dir": {"type": "string", "description": "Optional folder to copy the project into and run there (recommended)."},
                    "num_cores": {"type": "integer", "description": "Override cores for the solvers (2-8)."},
                    "overwrite": {"type": "boolean", "description": "Replace run_dir if it exists (default true)."},
                    "clear_geompre": {"type": "boolean", "description": "Delete .c## preprocessor files first (after geometry edits). Default false."},
                    "timeout_s": {"type": "number", "description": "Kill the run after this many seconds (default 14400)."},
                    "accept_tcu": {"type": "boolean", "description": "Auto-accept HEC-RAS's Terms and Conditions for Use dialog if it blocks the run (default true; false = terminate the run and report)."},
                    "ras_exe": {"type": "string", "description": "Path to Ras.exe (else HECRAS_EXE / auto-detect)."},
                },
                "required": ["project", "plan"],
            },
            handler=_run,
        )
    ]

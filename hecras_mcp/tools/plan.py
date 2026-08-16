"""Plan settings tool (simulation window, intervals, cores, ids, geometry / flow file)."""
from __future__ import annotations

import re
from datetime import datetime, timedelta

from .._types import ToolDef
from ..rasapi import clean_str, norm_num, norm_plan, open_project, plan_row, quiet, rc

_HEC_DT = re.compile(r"^\s*(\d{1,2})([A-Za-z]{3})(\d{4})[ ,]+(\d{2}):?(\d{2})\s*$")


def parse_dt(text: str) -> datetime:
    """Accept HEC-RAS '02JAN1900 0000' / '02JAN1900,2400' or ISO '1900-01-02T00:00'."""
    s = str(text).strip()
    m = _HEC_DT.match(s)
    if m:
        d, mon, y, hh, mm = m.groups()
        base = datetime.strptime(f"{int(d):02d}{mon.upper()}{y}", "%d%b%Y")
        return base + timedelta(hours=int(hh), minutes=int(mm))  # '2400' -> next day 00:00
    for fmt in ("%Y-%m-%dT%H:%M", "%Y-%m-%d %H:%M", "%Y-%m-%dT%H:%M:%S", "%Y-%m-%d %H:%M:%S", "%Y-%m-%d"):
        try:
            return datetime.strptime(s, fmt)
        except ValueError:
            continue
    raise ValueError(f"cannot parse date/time {text!r}; use '02JAN1900 0000' or '1900-01-02T00:00'")


def current_window(sim_date: str) -> tuple[datetime, datetime]:
    """'02JAN1900,0000,02JAN1900,2400' -> (start, end) datetimes."""
    parts = [p.strip() for p in str(sim_date).split(",")]
    if len(parts) != 4:
        raise ValueError(f"unexpected Simulation Date {sim_date!r}")
    return parse_dt(f"{parts[0]} {parts[1]}"), parse_dt(f"{parts[2]} {parts[3]}")


def _plan_set(a: dict) -> dict:
    prj, _ = open_project(a["project"], a.get("ras_exe"), load_results=False)
    plan = norm_plan(a["plan"])
    before = plan_row(prj, plan)
    r_c = rc()
    changes: dict = {}
    with quiet():
        if a.get("simulation_start") or a.get("simulation_end"):
            s0, e0 = current_window(before.get("Simulation Date"))
            s1 = parse_dt(a["simulation_start"]) if a.get("simulation_start") else s0
            e1 = parse_dt(a["simulation_end"]) if a.get("simulation_end") else e0
            if e1 <= s1:
                return {"ok": False, "error": f"simulation_end {e1} must be after simulation_start {s1}"}
            r_c.RasPlan.update_simulation_date(plan, s1, e1, ras_object=prj)
            changes["simulation_window"] = {"start": s1.isoformat(), "end": e1.isoformat()}
        intervals = {k: a.get(k) for k in ("computation_interval", "output_interval", "mapping_interval") if a.get(k)}
        if intervals:
            r_c.RasPlan.update_plan_intervals(
                plan, computation_interval=intervals.get("computation_interval"),
                output_interval=intervals.get("output_interval"),
                mapping_interval=intervals.get("mapping_interval"), ras_object=prj)
            changes.update({k: str(v).upper() for k, v in intervals.items()})
        if a.get("num_cores") is not None:
            r_c.RasPlan.set_num_cores(plan, int(a["num_cores"]), ras_object=prj)
            changes["num_cores"] = int(a["num_cores"])
        if a.get("short_id"):
            r_c.RasPlan.set_shortid(plan, str(a["short_id"])[:24], ras_object=prj)
            changes["short_id"] = str(a["short_id"])[:24]
        if a.get("title"):
            r_c.RasPlan.set_plan_title(plan, str(a["title"]), ras_object=prj)
            changes["title"] = str(a["title"])
        if a.get("description") is not None:
            r_c.RasPlan.update_plan_description(plan, str(a["description"]), ras_object=prj)
            changes["description"] = str(a["description"])
        if a.get("geom"):
            g = norm_num(a["geom"])
            r_c.RasPlan.set_geom(plan, g, ras_object=prj)
            changes["geom"] = g
        if a.get("flow"):
            u = norm_num(a["flow"])
            r_c.RasPlan.set_unsteady(plan, u, ras_object=prj)
            changes["flow"] = u
    if not changes:
        return {"ok": False, "error": "nothing to change: pass at least one setting"}
    prj2, _ = open_project(a["project"], a.get("ras_exe"), load_results=False)
    after = plan_row(prj2, plan)
    keys = ("Plan Title", "Short Identifier", "Simulation Date", "Computation Interval", "Output Interval",
            "Mapping Interval", "UNET D1 Cores", "UNET D2 Cores", "geometry_number", "unsteady_number", "Geom File", "Flow File")
    return {
        "ok": True, "plan": plan, "plan_file": clean_str(after.get("full_path")), "changes": changes,
        "before": {k: before.get(k) for k in keys if k in before},
        "after": {k: after.get(k) for k in keys if k in after},
    }


def get_tools():
    return [
        ToolDef(
            name="ras_plan_set",
            description=(
                "Change settings of one plan (.p##) in place: simulation window, computation / output / mapping "
                "interval, number of cores, short id, title, description, and which geometry (g##) or unsteady "
                "flow file (u##) the plan uses. Returns before/after values. Edit a COPY of the project "
                "(ras_project_copy) — this rewrites the plan file. Intervals use HEC-RAS strings "
                "('10SEC','1MIN','15MIN','1HOUR'); dates accept '02JAN1900 0000' or ISO '1900-01-02T00:00'."
            ),
            input_schema={
                "type": "object",
                "properties": {
                    "project": {"type": "string", "description": "Project folder or .prj (a copy!)."},
                    "plan": {"type": "string", "description": "Plan number, e.g. '03'."},
                    "simulation_start": {"type": "string", "description": "New start, e.g. '02JAN1900 0000' or '1900-01-02T00:00'."},
                    "simulation_end": {"type": "string", "description": "New end, e.g. '03JAN1900 0000'."},
                    "computation_interval": {"type": "string", "description": "e.g. '10SEC', '1MIN'."},
                    "output_interval": {"type": "string", "description": "e.g. '5MIN', '1HOUR'."},
                    "mapping_interval": {"type": "string", "description": "e.g. '1HOUR'."},
                    "num_cores": {"type": "integer", "description": "Cores for the 1D/2D solvers (2-8 typical)."},
                    "short_id": {"type": "string", "description": "Short identifier (<= 24 chars)."},
                    "title": {"type": "string", "description": "Plan title."},
                    "description": {"type": "string", "description": "Plan description text."},
                    "geom": {"type": "string", "description": "Geometry number to use, e.g. '02'."},
                    "flow": {"type": "string", "description": "Unsteady flow file number to use, e.g. '01'."},
                    "ras_exe": {"type": "string", "description": "Optional Ras.exe path."},
                },
                "required": ["project", "plan"],
            },
            handler=_plan_set,
        )
    ]

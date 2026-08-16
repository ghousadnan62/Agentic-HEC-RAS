"""Unsteady flow boundary editing tool (hydrograph values / multiplier / interval / QMult)."""
from __future__ import annotations

from pathlib import Path

from .._types import ToolDef
from ..contracts import unsteady as us
from ..rasapi import norm_num, norm_plan, open_project, plan_row


def _resolve_flow_file(a: dict) -> tuple[Path, str]:
    """(path to .u##, flow number) from 'flow' or from the plan's Flow File."""
    prj, _ = open_project(a["project"], a.get("ras_exe"), load_results=False)
    if a.get("flow"):
        u = norm_num(a["flow"])
    elif a.get("plan"):
        row = plan_row(prj, norm_plan(a["plan"]))
        un = row.get("unsteady_number")
        ft = str(row.get("flow_type") or "").lower()
        if un in (None, "", "None") or ("steady" in ft and "unsteady" not in ft):
            raise ValueError(f"plan {a['plan']} uses flow file {row.get('Flow File')!r} ({ft or 'steady'}); "
                             "only unsteady .u## files can be edited")
        u = norm_num(un)
    else:
        raise ValueError("pass 'flow' (unsteady file number) or 'plan'")
    path = Path(prj.project_folder) / f"{prj.project_name}.u{u}"
    if not path.is_file():
        raise FileNotFoundError(f"unsteady flow file not found: {path}")
    return path, u


def _flow_set(a: dict) -> dict:
    path, u = _resolve_flow_file(a)
    text = path.read_text(encoding="utf-8", errors="replace")
    bcs = us.parse_boundaries(text)
    bc = us.match_boundary(
        bcs, index=a.get("boundary_index"), river=a.get("river"), reach=a.get("reach"), rs=a.get("rs"),
        area=a.get("area"), bc_line=a.get("bc_line"),
    )
    if a.get("values") is None and a.get("multiplier") is None and a.get("qmult") is None and a.get("interval") is None:
        return {"ok": False, "error": "nothing to change: pass values, multiplier, qmult and/or interval"}
    new_text, summary = us.set_table(
        text, bc, a.get("values"), multiplier=a.get("multiplier"), interval=a.get("interval"),
        qmult=a.get("qmult"), kind=a.get("kind"),
    )
    path.write_text(new_text, encoding="utf-8")
    after = us.parse_boundaries(new_text)[bc.index]
    return {"ok": True, "flow_file": str(path), "flow": u, "boundary": after.to_dict(), "edit": summary}


def get_tools():
    return [
        ToolDef(
            name="ras_flow_set_hydrograph",
            description=(
                "Edit ONE boundary condition table in an unsteady flow file (.u##): replace the hydrograph "
                "'values' (any length; count line rewritten), or scale the existing values by 'multiplier', "
                "or set the HEC-RAS flow multiplier 'qmult' (Flow Hydrograph QMult, applied at run time), and/or "
                "change the 'interval' ('1HOUR','15MIN'). Select the boundary by boundary_index (from "
                "ras_project_info plan detail) or river/reach/rs, or area/bc_line for 2D BC lines. Works for Flow, "
                "Stage, Lateral Inflow, Uniform Lateral Inflow, Precipitation hydrographs and Gate Openings. "
                "Edit a COPY of the project. Returns the boundary before/after summary (n, peak)."
            ),
            input_schema={
                "type": "object",
                "properties": {
                    "project": {"type": "string", "description": "Project folder or .prj (a copy!)."},
                    "plan": {"type": "string", "description": "Plan whose unsteady flow file to edit (or give 'flow')."},
                    "flow": {"type": "string", "description": "Unsteady flow file number, e.g. '01'."},
                    "boundary_index": {"type": "integer", "description": "0-based boundary index in the file (see ras_project_info)."},
                    "river": {"type": "string"}, "reach": {"type": "string"},
                    "rs": {"type": "string", "description": "River station, e.g. '15696.24'."},
                    "area": {"type": "string", "description": "2D flow area / storage area name (2D BC lines)."},
                    "bc_line": {"type": "string", "description": "2D boundary condition line name."},
                    "values": {"type": "array", "items": {"type": "number"}, "description": "New series (replaces the table)."},
                    "multiplier": {"type": "number", "description": "Scale existing table values by this factor."},
                    "qmult": {"type": "number", "description": "HEC-RAS 'Flow Hydrograph QMult' multiplier (values untouched)."},
                    "interval": {"type": "string", "description": "New Interval= string, e.g. '15MIN'."},
                    "kind": {"type": "string", "description": "Table kind if the boundary has none yet, e.g. 'Flow Hydrograph'."},
                    "ras_exe": {"type": "string"},
                },
                "required": ["project"],
            },
            handler=_flow_set,
        )
    ]

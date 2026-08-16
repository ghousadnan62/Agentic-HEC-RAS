"""Project inspection + safe copy tools."""
from __future__ import annotations

import shutil
from pathlib import Path

from .._types import ToolDef
from ..config import ras_version_of
from ..contracts import unsteady as us
from ..rasapi import clean_str, jsonable, norm_plan, open_project, project_folder, records, results_hdf


def _flow_kind(row: dict) -> str:
    ft = str(row.get("flow_type") or "").lower()
    if "unsteady" in ft:
        return "unsteady"
    if "steady" in ft:
        return "steady"
    ff = str(row.get("Flow File") or "")
    return "unsteady" if ff.lower().startswith("u") else "steady" if ff.lower().startswith("f") else "unknown"


def _boundaries(path: str, include_values: bool) -> list[dict]:
    text = Path(path).read_text(encoding="utf-8", errors="replace")
    return [b.to_dict(include_values=include_values) for b in us.parse_boundaries(text)]


def _project_info(a: dict) -> dict:
    prj, exe = open_project(a["project"], a.get("ras_exe"))
    include_values = bool(a.get("include_values", False))
    plans = []
    for row in prj.plan_df.to_dict("records"):
        row = {k: jsonable(v) for k, v in row.items()}
        pn = str(row["plan_number"])
        hdf = results_hdf(prj, pn)
        extra = _plan_keys(row.get("full_path"), ("Output Interval", "Instantaneous Interval"))
        plans.append({
            "plan": pn,
            "title": clean_str(row.get("Plan Title")),
            "short_id": clean_str(row.get("Short Identifier")),
            "geom": clean_str(row.get("geometry_number") or row.get("Geom File")),
            "flow": clean_str(row.get("unsteady_number") or row.get("Flow File")),
            "flow_kind": _flow_kind(row),
            "simulation_date": clean_str(row.get("Simulation Date")),
            "computation_interval": clean_str(row.get("Computation Interval")),
            "output_interval": clean_str(extra.get("Output Interval")),
            "instantaneous_interval": clean_str(extra.get("Instantaneous Interval")),
            "mapping_interval": clean_str(row.get("Mapping Interval")),
            "cores_1d": jsonable(row.get("UNET D1 Cores")),
            "cores_2d": jsonable(row.get("UNET D2 Cores")),
            "results_hdf": str(hdf) if hdf else None,
            "path": clean_str(row.get("full_path")),
        })
    geoms = [{"geom": str(r.get("geom_number")), "title": clean_str(r.get("Geom Title") or r.get("geom_title")),
              "path": r.get("full_path"), "has_hdf": Path(str(r.get("full_path")) + ".hdf").is_file()}
             for r in records(prj.geom_df)]
    flows = []
    for r in records(prj.unsteady_df):
        p = str(r.get("full_path"))
        bcs = us.parse_boundaries(Path(p).read_text(encoding="utf-8", errors="replace")) if Path(p).is_file() else []
        flows.append({"flow": str(r.get("unsteady_number")), "kind": "unsteady", "title": clean_str(r.get("Flow Title")),
                      "path": p, "n_boundaries": len(bcs),
                      "boundaries": [b.label() + f" [{b.kind}]" for b in bcs]})
    steady = [{"flow": str(r.get("flow_number")), "kind": "steady", "title": clean_str(r.get("Flow Title")), "path": r.get("full_path")}
              for r in records(getattr(prj, "flow_df", None))]
    out = {
        "ok": True,
        "project": str(prj.prj_file),
        "project_folder": str(prj.project_folder),
        "project_name": prj.project_name,
        "current_plan": clean_str(getattr(prj, "current_plan", None)) or _prj_value(prj, "Current Plan"),
        "ras_exe": exe,
        "ras_version": ras_version_of(exe),
        "plans": plans,
        "geometries": geoms,
        "unsteady_flows": flows,
        "steady_flows": steady,
    }
    if a.get("plan") is not None:
        pn = norm_plan(a["plan"])
        row = next((p for p in plans if p["plan"] == pn), None)
        if row is None:
            return {"ok": False, "error": f"plan {pn!r} not in project; plans: {[p['plan'] for p in plans]}"}
        out["plan_detail"] = dict(row)
        if row["flow_kind"] == "unsteady":
            fpath = next((f["path"] for f in flows if f["flow"] == row["flow"]), None)
            if fpath and Path(fpath).is_file():
                out["plan_detail"]["boundaries"] = _boundaries(fpath, include_values)
                out["plan_detail"]["flow_path"] = fpath
    return out


def _plan_keys(plan_path, keys: tuple) -> dict:
    """``key=value`` lines of a plan file for the given keys (plan_df lacks a few)."""
    out: dict = {}
    try:
        for ln in Path(str(plan_path)).read_text(encoding="utf-8", errors="replace").splitlines():
            k, sep, v = ln.partition("=")
            if sep and k.strip() in keys and k.strip() not in out:
                out[k.strip()] = v.strip()
    except OSError:
        pass
    return out


def _prj_value(prj, key: str):
    try:
        text = Path(prj.prj_file).read_text(encoding="utf-8", errors="replace")
        for ln in text.splitlines():
            if ln.startswith(key + "="):
                return ln.split("=", 1)[1].strip()
    except Exception:  # noqa: BLE001
        return None
    return None


def _project_copy(a: dict) -> dict:
    src = project_folder(a["project"])
    dst = Path(a["dest"])
    if not src.is_dir():
        return {"ok": False, "error": f"project folder not found: {src}"}
    if dst.exists():
        if not a.get("overwrite", False):
            return {"ok": False, "error": f"destination exists: {dst} (pass overwrite=true to replace)"}
        shutil.rmtree(dst)
    ignore = None
    if not a.get("include_results", False):
        # results HDFs / logs are large and belong to the source run; copies start clean
        ignore = shutil.ignore_patterns("*.p??.hdf", "*.p??.tmp.hdf", "*.bco??", "*.computeMsgs.txt",
                                        "*.comp_msgs.txt", "*.dsc??", "*.O??", "*.ic.O??", "*.r??", "*.log")
    shutil.copytree(src, dst, ignore=ignore)
    n_files = sum(1 for _ in dst.rglob("*") if _.is_file())
    prj = next(iter(dst.glob("*.prj")), None)
    return {"ok": True, "source": str(src), "dest": str(dst), "project": str(prj) if prj else None,
            "n_files": n_files, "results_copied": bool(a.get("include_results", False))}


def get_tools():
    return [
        ToolDef(
            name="ras_project_info",
            description=(
                "Inspect a HEC-RAS project: plans (title, geometry, flow file, simulation window, intervals, "
                "cores, whether a results .p##.hdf exists), geometries, unsteady/steady flow files with their "
                "boundary conditions, current plan, and which Ras.exe would be used. Pass 'plan' to also get "
                "that plan's boundary conditions in detail (river/reach/RS or 2D area/BC line, kind, interval, "
                "n values, peak; include_values=true for the full hydrograph). No HEC-RAS install needed."
            ),
            input_schema={
                "type": "object",
                "properties": {
                    "project": {"type": "string", "description": "Path to the project folder or its .prj file."},
                    "plan": {"type": "string", "description": "Optional plan number ('03') to expand its boundary conditions."},
                    "include_values": {"type": "boolean", "description": "Include full hydrograph values for the plan's boundaries (default false)."},
                    "ras_exe": {"type": "string", "description": "Optional path to Ras.exe (else HECRAS_EXE env var / auto-detect)."},
                },
                "required": ["project"],
            },
            handler=_project_info,
        ),
        ToolDef(
            name="ras_project_copy",
            description=(
                "Copy a whole HEC-RAS project folder to a new folder (all .prj/.g##/.p##/.u##/.f##/terrain/DSS "
                "files, relative references stay valid). Use it BEFORE editing or running so the original model is "
                "never modified. Results HDFs and logs are excluded unless include_results=true."
            ),
            input_schema={
                "type": "object",
                "properties": {
                    "project": {"type": "string", "description": "Source project folder or .prj file."},
                    "dest": {"type": "string", "description": "Destination folder (created; e.g. runs/<case>/00_model)."},
                    "overwrite": {"type": "boolean", "description": "Replace the destination if it exists (default false)."},
                    "include_results": {"type": "boolean", "description": "Also copy existing .p##.hdf results and logs (default false)."},
                },
                "required": ["project", "dest"],
            },
            handler=_project_copy,
        ),
    ]

"""Results tools: one-screen summary of a run, and one time series."""
from __future__ import annotations

from pathlib import Path

from .._types import ToolDef
from .. import hdf as H
from ..rasapi import jsonable

KINDS = ("xsec", "ref_line", "ref_point", "boundary", "mesh_cell")


def _check(hdf: str) -> Path:
    p = Path(hdf)
    if not p.is_file():
        raise FileNotFoundError(f"results HDF not found: {p}")
    return p


def _summary(a: dict) -> dict:
    p = _check(a["hdf"])
    top_n = int(a.get("top_n", 10))
    units = H.units_system(p)
    raw = H.raw_summary(p)
    out = {
        "ok": True, "hdf": str(p), "units_system": units,
        "plan_info": {k: raw["plan_info"].get(k) for k in (
            "Plan Name", "Plan ShortID", "Plan Filename", "Geometry Filename", "Geometry Title", "Flow Filename",
            "Flow Title", "Simulation Start Time", "Simulation End Time", "Computation Time Step Base",
            "Base Output Interval") if raw["plan_info"] and k in raw["plan_info"]} if raw["plan_info"] else None,
        "run_qa": H.run_qa(p),
        "unsteady_summary": raw["summary"],
        "volume_accounting": raw["volume"],
        "runtime": H.runtime(p),
        "units": {"flow": H.unit_for("flow", units), "wse": H.unit_for("wse", units), "velocity": H.unit_for("velocity", units)},
    }
    if raw["steady"]:
        out["cross_sections"] = None
        out["steady"] = H.steady_summary(p, top_n)
    else:
        try:
            ds = H.xsec_dataset(p)
            out["cross_sections"] = H.xsec_summary(ds, top_n) if ds is not None and ds.sizes.get("cross_section", 0) else None
        except Exception as exc:  # noqa: BLE001
            out["cross_sections"] = None
            out["cross_sections_error"] = f"{type(exc).__name__}: {exc}"
    out["mesh_areas"] = H.mesh_summary(p)
    out["reference_lines"] = H.ref_summary(H.ref_series(p, "ref_line"))
    out["reference_points"] = H.ref_summary(H.ref_series(p, "ref_point"))
    out["boundary_conditions"] = H.ref_summary(H.boundary_series(p))
    return out


def load_series(hdf: str | Path, kind: str, location=None, variable: str | None = None, mesh: str | None = None):
    """Shared by results / compare / plot: -> (Series, label, variable_name, unit)."""
    p = _check(str(hdf))
    units = H.units_system(p)
    kind = (kind or "xsec").lower()
    if kind not in KINDS:
        raise ValueError(f"kind must be one of {KINDS}")
    if kind == "xsec":
        ds = H.xsec_dataset(p)
        i = H.find_xsec(ds, location)
        var = H.XSEC_VARS.get((variable or "flow").lower(), variable or "Flow")
        s = H.xsec_series(ds, i, var)
        return s, H.xsec_labels(ds)[i]["label"], var, H.unit_for(var, units)
    if kind == "mesh_cell":
        if mesh is None or location is None:
            raise ValueError("mesh_cell needs 'mesh' (2D area name) and 'location' (cell id)")
        var = variable or "Water Surface"
        s = H.mesh_cell_series(p, mesh, int(location), var)
        return s, f"{mesh}/cell {int(location)}", var, H.unit_for(var, units)
    table = H.boundary_series(p) if kind == "boundary" else H.ref_series(p, kind)
    if not table:
        raise ValueError(f"results have no {kind} output")
    if location is None:
        location = next(iter(table))
    key = next((k for k in table if k.strip().lower() == str(location).strip().lower()), None)
    if key is None:
        raise ValueError(f"{kind} {location!r} not found; available: {list(table)}")
    vars_ = table[key]
    var = variable or next((v for v in vars_ if "flow" in v.lower()), next(iter(vars_)))
    vkey = next((v for v in vars_ if v.lower().replace("_", " ") == str(var).lower().replace("_", " ")), None)
    if vkey is None:
        raise ValueError(f"variable {var!r} not in {list(vars_)}")
    return vars_[vkey], key, vkey, H.unit_for(vkey, units)


def _timeseries(a: dict) -> dict:
    s, label, var, unit = load_series(a["hdf"], a.get("kind", "xsec"), a.get("location"), a.get("variable"), a.get("mesh"))
    rec = H.series_record(s, kind=a.get("kind", "xsec"), location=label, variable=var, unit=unit,
                          max_points=int(a.get("max_points", 500)))
    rec["ok"] = True
    rec["hdf"] = str(a["hdf"])
    return rec


def get_tools():
    return [
        ToolDef(
            name="ras_results_summary",
            description=(
                "One-screen summary of a HEC-RAS results HDF (.p##.hdf): plan info, run QA status, unsteady "
                "summary (max WSEL error, solution text), volume accounting (error %), runtime, cross sections "
                "(count, reaches, upstream/downstream, top-N by max flow with max WSE / velocity and time), 2D "
                "mesh areas (cells, max WSE stats + where/when), reference lines / points and boundary "
                "conditions with their peaks. Units follow the project (US customary or SI). No HEC-RAS needed."
            ),
            input_schema={
                "type": "object",
                "properties": {
                    "hdf": {"type": "string", "description": "Path to the plan results HDF (<project>.p##.hdf)."},
                    "top_n": {"type": "integer", "description": "How many top cross sections to list (default 10)."},
                },
                "required": ["hdf"],
            },
            handler=_summary,
        ),
        ToolDef(
            name="ras_results_timeseries",
            description=(
                "One time series from a results HDF with peak / time of peak / min / mean, downsampled to at most "
                "max_points. kind: 'xsec' (location 'River/Reach/Station' or just the station; variable flow | "
                "water_surface | velocity | velocity_channel | flow_lateral), 'ref_line' / 'ref_point' / "
                "'boundary' (location = name; variable e.g. 'Flow' or 'Water Surface'), 'mesh_cell' (mesh = 2D "
                "area name, location = cell id, variable 'Water Surface'). Omit location to get the first one."
            ),
            input_schema={
                "type": "object",
                "properties": {
                    "hdf": {"type": "string"},
                    "kind": {"type": "string", "enum": list(KINDS), "description": "Default 'xsec'."},
                    "location": {"type": ["string", "number"], "description": "See description; cell id for mesh_cell."},
                    "variable": {"type": "string", "description": "flow (default) | water_surface | velocity | ... or the HDF variable name."},
                    "mesh": {"type": "string", "description": "2D flow area name (mesh_cell only)."},
                    "max_points": {"type": "integer", "description": "Downsample to at most this many points (default 500)."},
                },
                "required": ["hdf"],
            },
            handler=_timeseries,
        ),
    ]

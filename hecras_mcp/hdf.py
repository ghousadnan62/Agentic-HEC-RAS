"""Read HEC-RAS results HDF files (``.p##.hdf``) into small JSON-able records.

Uses ras-commander's Hdf* readers (h5py under the hood). No HEC-RAS install is
needed, so everything here works on any machine that has the HDF files.
"""
from __future__ import annotations

from pathlib import Path

import h5py
import numpy as np
import pandas as pd

from .contracts import qa
from .rasapi import jsonable, quiet, rc, records

# canonical variable names the tools accept -> xsec dataset variables
XSEC_VARS = {
    "flow": "Flow", "water_surface": "Water_Surface", "wse": "Water_Surface", "stage": "Water_Surface",
    "velocity": "Velocity_Total", "velocity_total": "Velocity_Total", "velocity_channel": "Velocity_Channel",
    "flow_lateral": "Flow_Lateral",
}
XSEC_MAX = {"Flow": "Maximum_Flow", "Water_Surface": "Maximum_Water_Surface",
            "Velocity_Total": "Maximum_Velocity_Total", "Velocity_Channel": "Maximum_Channel_Velocity",
            "Flow_Lateral": "Maximum_Flow_Lateral"}


def units_system(hdf: str | Path) -> str:
    with h5py.File(hdf, "r") as f:
        u = f.attrs.get("Units System", "")
        return u.decode() if isinstance(u, bytes) else str(u)


def unit_for(variable: str, system: str) -> str:
    si = "si" in system.lower()
    v = variable.lower()
    if "flow" in v:
        return "m3/s" if si else "cfs"
    if "velocity" in v:
        return "m/s" if si else "ft/s"
    if "depth" in v or "surface" in v or "wse" in v or "stage" in v or "elevation" in v:
        return "m" if si else "ft"
    if "volume" in v:
        return "m3" if si else "ft3"
    return ""


def _attrs(group) -> dict:
    return {k: jsonable(v.decode() if isinstance(v, bytes) else v) for k, v in group.attrs.items()}


def raw_summary(hdf: str | Path) -> dict:
    """Unsteady summary + volume accounting attributes straight from h5py (cheap, robust)."""
    out = {"summary": None, "volume": None, "steady": False, "plan_info": None}
    with h5py.File(hdf, "r") as f:
        if "Plan Data/Plan Information" in f:
            out["plan_info"] = _attrs(f["Plan Data/Plan Information"])
        if "Results/Unsteady/Summary" in f:
            out["summary"] = _attrs(f["Results/Unsteady/Summary"])
            va = "Results/Unsteady/Summary/Volume Accounting"
            if va in f:
                out["volume"] = _attrs(f[va])
        elif "Results/Steady" in f:
            out["steady"] = True
    return out


def compute_messages(hdf: str | Path) -> str:
    p = Path(hdf)
    txt = p.with_name(p.name.replace(".hdf", ".computeMsgs.txt"))
    if txt.is_file():
        return txt.read_text(errors="replace")
    try:
        with quiet():
            return str(rc().HdfResultsPlan.get_compute_messages(p) or "")
    except Exception:  # noqa: BLE001
        return ""


def run_qa(hdf: str | Path | None, process_ok: bool = True) -> dict:
    """QA classification for a results HDF (or its absence)."""
    if hdf is None or not Path(hdf).is_file():
        return qa.classify(None, None, None, hdf_exists=False, process_ok=process_ok)
    raw = raw_summary(hdf)
    if raw["steady"] and raw["summary"] is None:
        # steady runs have no unsteady summary; treat a present Results/Steady group as completed
        return {"status": qa.STATUS_OK, "usable": True, "reasons": ["steady flow plan (no unsteady summary)"],
                "metrics": {"solution": "steady", "n_error_lines": 0, "n_warning_lines": 0}}
    msgs = compute_messages(hdf)
    return qa.classify(raw["summary"], raw["volume"], msgs, process_ok=process_ok)


def runtime(hdf: str | Path) -> dict | None:
    try:
        with quiet():
            df = rc().HdfResultsPlan.get_runtime_data(Path(hdf))
        return records(df, 1)[0] if df is not None and len(df) else None
    except Exception:  # noqa: BLE001
        return None


# ---------------------------------------------------------------- cross sections (1D)

def xsec_dataset(hdf: str | Path):
    with quiet():
        return rc().HdfResultsXsec.get_xsec_timeseries(Path(hdf))


def xsec_labels(ds) -> list[dict]:
    """[{index, river, reach, station, label}] in file order."""
    out = []
    for i in range(ds.sizes.get("cross_section", 0)):
        river = str(ds["River"].values[i]).strip()
        reach = str(ds["Reach"].values[i]).strip()
        st = str(ds["Station"].values[i]).strip()
        out.append({"index": i, "river": river, "reach": reach, "station": st, "label": f"{river}/{reach}/{st}"})
    return out


def find_xsec(ds, location: str | dict | None) -> int:
    """Index of one cross section. ``location`` = 'River/Reach/Station', 'Station', or a dict."""
    labels = xsec_labels(ds)
    if not labels:
        raise ValueError("results have no cross sections")
    if location is None:
        return 0
    if isinstance(location, dict):
        river, reach, st = location.get("river"), location.get("reach"), location.get("station")
    else:
        parts = [p.strip() for p in str(location).replace(",", "/").split("/") if p.strip()]
        if len(parts) >= 3:
            river, reach, st = parts[0], parts[1], parts[2]
        elif len(parts) == 2:
            river, reach, st = None, parts[0], parts[1]
        else:
            river, reach, st = None, None, parts[0] if parts else None

    def eq(a, b):
        return b is None or (a or "").strip().lower() == str(b).strip().lower()

    def near(a, b):
        if b is None:
            return True
        try:
            return abs(float(a) - float(b)) < 1e-6
        except (TypeError, ValueError):
            return eq(a, b)

    hits = [l for l in labels if eq(l["river"], river) and eq(l["reach"], reach) and near(l["station"], st)]
    if len(hits) == 1:
        return hits[0]["index"]
    if not hits:
        raise ValueError(f"cross section {location!r} not found; e.g. {labels[0]['label']!r} ... {labels[-1]['label']!r} ({len(labels)} total)")
    raise ValueError(f"{len(hits)} cross sections match {location!r}; give River/Reach/Station")


def xsec_series(ds, index: int, variable: str) -> pd.Series:
    var = XSEC_VARS.get(variable.lower(), variable)
    if var not in ds.data_vars:
        raise ValueError(f"unknown variable {variable!r}; available: {list(ds.data_vars)}")
    da = ds[var].isel(cross_section=index)
    return pd.Series(da.values.astype(float), index=pd.to_datetime(ds["time"].values), name=var)


def xsec_summary(ds, top_n: int = 10) -> dict:
    labels = xsec_labels(ds)
    rows = []
    for l in labels:
        i = l["index"]
        row = dict(l)
        for var, mx in XSEC_MAX.items():
            if mx in ds.coords:
                row[mx.lower()] = jsonable(ds[mx].values[i])
        if "Flow" in ds.data_vars:
            fl = ds["Flow"].isel(cross_section=i).values
            if len(fl):
                row["max_flow_time"] = str(pd.to_datetime(ds["time"].values[int(np.nanargmax(fl))]))
        rows.append(row)
    ranked = sorted(rows, key=lambda r: -(r.get("maximum_flow") or 0))
    return {"n": len(rows), "reaches": sorted({f"{r['river']}/{r['reach']}" for r in rows}),
            "upstream": rows[0] if rows else None, "downstream": rows[-1] if rows else None,
            "top_by_max_flow": ranked[:top_n]}


def xsec_peaks(ds, variable: str) -> dict:
    var = XSEC_VARS.get(variable.lower(), variable)
    mx = XSEC_MAX.get(var)
    out = {}
    for l in xsec_labels(ds):
        i = l["index"]
        if mx and mx in ds.coords:
            out[l["label"]] = float(ds[mx].values[i])
        elif var in ds.data_vars:
            out[l["label"]] = float(np.nanmax(ds[var].isel(cross_section=i).values))
    return out


def steady_summary(hdf: str | Path, top_n: int = 10) -> dict | None:
    """Steady-flow plans: profiles + per-profile max WSE / flow (from ras-commander get_steady_results)."""
    try:
        with quiet():
            names = list(rc().HdfResultsPlan.get_steady_profile_names(Path(hdf)) or [])
            df = rc().HdfResultsPlan.get_steady_results(Path(hdf))
    except Exception:  # noqa: BLE001
        return None
    if df is None or len(df) == 0:
        return {"profiles": names, "n_cross_sections": 0, "per_profile": []}
    per = []
    for prof, sub in df.groupby("profile", sort=False):
        i = sub["wsel"].astype(float).idxmax()
        per.append({
            "profile": str(prof), "n_xs": int(len(sub)),
            "max_wse": jsonable(sub.loc[i, "wsel"]), "max_wse_station": str(sub.loc[i, "node_id"]),
            "max_flow": jsonable(sub["flow"].astype(float).max()),
            "max_velocity": jsonable(sub["velocity"].astype(float).max()),
        })
    return {"profiles": names, "n_cross_sections": int(df["node_id"].nunique()), "per_profile": per[:top_n]}


# ---------------------------------------------------------------- 2D mesh

def mesh_names(hdf: str | Path) -> list[str]:
    try:
        with quiet():
            return list(rc().HdfMesh.get_mesh_area_names(Path(hdf)) or [])
    except Exception:  # noqa: BLE001
        return []


_SUMMARY_2D = "Results/Unsteady/Output/Output Blocks/Base Output/Summary Output/2D Flow Areas"


def mesh_max(hdf: str | Path, mesh: str | None = None) -> dict[str, dict]:
    """Per-mesh maximum water surface + depth per cell straight from h5py.

    ``{mesh: {cell_id[], max_ws[], time_hr[], min_elev[], max_depth[], wet[]}}`` (numpy arrays).
    A never-wetted cell carries max_ws = its minimum elevation at t=0, so ``wet`` (depth > 0.01)
    is what every statistic should be taken over.
    """
    out: dict[str, dict] = {}
    with h5py.File(hdf, "r") as f:
        if _SUMMARY_2D not in f:
            return out
        for name in f[_SUMMARY_2D].keys():
            if mesh is not None and name != mesh:
                continue
            g = f[f"{_SUMMARY_2D}/{name}"]
            if "Maximum Water Surface" not in g:
                continue
            mws = g["Maximum Water Surface"][:]
            max_ws = mws[0].astype(float)
            t_days = mws[1].astype(float) if mws.shape[0] > 1 else np.full(max_ws.shape, np.nan)
            geo = f"Geometry/2D Flow Areas/{name}/Cells Minimum Elevation"
            min_elev = f[geo][:].astype(float) if geo in f else np.full(max_ws.shape, np.nan)
            n = min(len(max_ws), len(min_elev))
            max_ws, min_elev, t_days = max_ws[:n], min_elev[:n], t_days[:n]
            depth = max_ws - min_elev
            wet = np.isfinite(depth) & (depth > 0.01)
            out[name] = {"cell_id": np.arange(n), "max_ws": max_ws, "time_hr": t_days * 24.0,
                         "min_elev": min_elev, "max_depth": depth, "wet": wet}
    return out


def mesh_summary(hdf: str | Path) -> list[dict]:
    rows = []
    for name, d in mesh_max(hdf).items():
        wet = d["wet"]
        row = {"mesh_name": name, "n_cells": int(len(d["cell_id"])), "n_wet_cells": int(wet.sum())}
        if wet.any():
            i_ws = int(np.nanargmax(np.where(wet, d["max_ws"], -np.inf)))
            i_dp = int(np.nanargmax(np.where(wet, d["max_depth"], -np.inf)))
            row.update({
                "max_ws_max": jsonable(d["max_ws"][i_ws]), "max_ws_max_cell": int(i_ws),
                "max_ws_max_time_hr": jsonable(d["time_hr"][i_ws]),
                "max_ws_min_wet": jsonable(np.nanmin(np.where(wet, d["max_ws"], np.inf))),
                "max_depth": jsonable(d["max_depth"][i_dp]), "max_depth_cell": int(i_dp),
                "max_depth_time_hr": jsonable(d["time_hr"][i_dp]),
                "mean_max_depth_wet": jsonable(np.nanmean(d["max_depth"][wet])),
            })
        rows.append(row)
    return rows


def mesh_cell_series(hdf: str | Path, mesh: str, cell: int, variable: str = "Water Surface") -> pd.Series:
    var = {"wse": "Water Surface", "water_surface": "Water Surface", "stage": "Water Surface",
           "depth": "Depth", "velocity": "Face Velocity"}.get(variable.lower(), variable)
    with quiet():
        da = rc().HdfResultsMesh.get_mesh_timeseries(Path(hdf), mesh, var)
    # DataArray dims (time, cell/face); pick the cell column
    dims = [d for d in da.dims if d != "time"]
    if not dims:
        raise ValueError("unexpected mesh timeseries shape")
    arr = da.isel({dims[0]: int(cell)})
    return pd.Series(arr.values.astype(float), index=pd.to_datetime(da["time"].values), name=var)


# ---------------------------------------------------------------- reference lines / points / boundaries

def _xr_series_table(ds, kind: str) -> dict[str, dict]:
    """xarray Dataset (time, <dim>) -> {name: {variable: Series}}"""
    out: dict[str, dict] = {}
    if ds is None or not len(ds.data_vars):
        return out
    dim = next((d for d in ds.dims if d != "time"), None)
    if dim is None:
        return out
    names = [str(x) for x in ds[dim].values]
    times = pd.to_datetime(ds["time"].values)
    for i, name in enumerate(names):
        out[name] = {}
        for var in ds.data_vars:
            da = ds[var]
            if "time" in da.dims and dim in da.dims:
                out[name][str(var)] = pd.Series(da.isel({dim: i}).values.astype(float), index=times, name=str(var))
    return out


def ref_series(hdf: str | Path, kind: str) -> dict[str, dict]:
    """``kind`` = 'ref_line' | 'ref_point' -> {name: {variable: Series}} (empty if none)."""
    try:
        with quiet():
            fn = rc().HdfResultsXsec.get_ref_lines_timeseries if kind == "ref_line" else rc().HdfResultsXsec.get_ref_points_timeseries
            ds = fn(Path(hdf))
        return _xr_series_table(ds, kind)
    except Exception:  # noqa: BLE001
        return {}


def boundary_series(hdf: str | Path) -> dict[str, dict]:
    try:
        with quiet():
            ds = rc().HdfResultsMesh.get_boundary_conditions_timeseries(Path(hdf))
        return _xr_series_table(ds, "boundary")
    except Exception:  # noqa: BLE001
        return {}


def ref_summary(table: dict[str, dict]) -> list[dict]:
    out = []
    for name, vars_ in table.items():
        row = {"name": name}
        for var, s in vars_.items():
            if len(s):
                row[f"peak_{var.lower().replace(' ', '_')}"] = jsonable(s.max())
                row[f"peak_{var.lower().replace(' ', '_')}_time"] = str(s.idxmax())
        out.append(row)
    return out


# ---------------------------------------------------------------- generic series -> JSON

def series_record(s: pd.Series, *, kind: str, location: str, variable: str, unit: str,
                  max_points: int = 500) -> dict:
    s = s.dropna()
    n = int(len(s))
    if n == 0:
        raise ValueError("series is empty")
    step = max(1, int(np.ceil(n / max_points))) if max_points else 1
    sub = s.iloc[::step]
    dt = None
    if n >= 2:
        dt = float((s.index[1] - s.index[0]).total_seconds())
    return {
        "kind": kind, "location": location, "variable": variable, "unit": unit,
        "n": n, "n_returned": int(len(sub)), "downsample_step": step, "dt_seconds": dt,
        "start": str(s.index[0]), "end": str(s.index[-1]),
        "peak": jsonable(s.max()), "peak_time": str(s.idxmax()),
        "min": jsonable(s.min()), "mean": jsonable(s.mean()),
        "times": [str(t) for t in sub.index], "values": [jsonable(v) for v in sub.values],
    }

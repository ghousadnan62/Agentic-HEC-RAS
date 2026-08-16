"""Plot tool: hydrograph overlay, 1D max-WSE profile, 2D max-WSE map (matplotlib -> PNG)."""
from __future__ import annotations

from pathlib import Path

from .._types import ToolDef
from .. import hdf as H
from .results import load_series

# fixed categorical order (validated palette): baseline blue, scenario orange, then aqua
SERIES = ("#2a78d6", "#eb6834", "#1baf7a", "#eda100")
INK, INK2, GRID, SURFACE = "#0b0b0b", "#52514e", "#e6e5e1", "#fcfcfb"
SEQ_STEPS = ("#cde2fb", "#9ec5f4", "#6da7ec", "#3987e5", "#256abf", "#184f95", "#0d366b")  # one hue, light -> dark


def _mpl():
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    plt.rcParams.update({
        "figure.facecolor": SURFACE, "axes.facecolor": SURFACE, "axes.edgecolor": GRID,
        "axes.labelcolor": INK2, "xtick.color": INK2, "ytick.color": INK2, "text.color": INK,
        "axes.grid": True, "grid.color": GRID, "grid.linewidth": 0.8, "axes.spines.top": False,
        "axes.spines.right": False, "font.size": 10, "legend.frameon": False,
    })
    return plt


def _hdfs(a: dict) -> list[str]:
    hdfs = a.get("hdfs") or ([a["hdf"]] if a.get("hdf") else [])
    if not hdfs:
        raise ValueError("pass 'hdf' or 'hdfs' (list of results HDF paths)")
    if len(hdfs) > len(SERIES):
        raise ValueError(f"at most {len(SERIES)} runs per plot")
    for h in hdfs:
        if not Path(h).is_file():
            raise FileNotFoundError(f"results HDF not found: {h}")
    return [str(h) for h in hdfs]


def _labels(a: dict, n: int) -> list[str]:
    labels = list(a.get("labels") or [])
    defaults = ["baseline", "scenario", "scenario 2", "scenario 3"]
    return [labels[i] if i < len(labels) and labels[i] else (Path(a.get("hdfs", [a.get("hdf")])[i] if a.get("hdfs") else a["hdf"]).stem if n == 1 else defaults[i]) for i in range(n)]


def _finish(plt, fig, out_png: str) -> dict:
    out = Path(out_png)
    out.parent.mkdir(parents=True, exist_ok=True)
    fig.tight_layout()
    fig.savefig(out, dpi=150, bbox_inches="tight")
    plt.close(fig)
    return {"png": str(out), "bytes": out.stat().st_size}


def _plot_hydrograph(a: dict, plt) -> dict:
    hdfs = _hdfs(a)
    labels = _labels(a, len(hdfs))
    kind = a.get("kind", "xsec")
    fig, ax = plt.subplots(figsize=(9, 4.2))
    peaks = []
    unit = var = loc = None
    for i, h in enumerate(hdfs):
        s, loc, var, unit = load_series(h, kind, a.get("location"), a.get("variable"), a.get("mesh"))
        ax.plot(s.index, s.values, color=SERIES[i], linewidth=1.6, label=labels[i])
        peaks.append({"label": labels[i], "peak": H.jsonable(s.max()), "peak_time": str(s.idxmax())})
        ax.annotate(f"{s.max():,.0f}" if abs(s.max()) >= 100 else f"{s.max():.2f}", (s.idxmax(), s.max()),
                    textcoords="offset points", xytext=(4, 4), fontsize=8, color=INK2)
    ax.set_title(a.get("title") or f"{var.replace('_', ' ')} at {loc}", loc="left", color=INK)
    ax.set_ylabel(f"{var.replace('_', ' ')} ({unit})" if unit else var.replace("_", " "))
    ax.set_xlabel("time")
    if len(hdfs) > 1:
        ax.legend(loc="best")
    fig.autofmt_xdate()
    rec = _finish(plt, fig, a["out_png"])
    rec.update({"kind": "hydrograph", "location": loc, "variable": var, "unit": unit, "series": peaks})
    return rec


def _plot_profile(a: dict, plt) -> dict:
    hdfs = _hdfs(a)
    labels = _labels(a, len(hdfs))
    var = a.get("variable", "water_surface")
    fig, ax = plt.subplots(figsize=(9, 4.2))
    info = []
    reach_label = None
    for i, h in enumerate(hdfs):
        ds = H.xsec_dataset(h)
        rows = H.xsec_labels(ds)
        peaks = H.xsec_peaks(ds, var)
        want = a.get("reach")  # 'River/Reach' filter
        pts = []
        for r in rows:
            rr = f"{r['river']}/{r['reach']}"
            if want and rr.lower() != str(want).lower():
                continue
            try:
                pts.append((float(r["station"]), peaks[r["label"]], rr))
            except (ValueError, KeyError):
                continue
        if not pts:
            reaches = sorted({r["river"] + "/" + r["reach"] for r in rows})
            raise ValueError(f"no cross sections for reach {want!r}; reaches: {reaches}")
        pts.sort()
        reach_label = pts[0][2] if len({p[2] for p in pts}) == 1 else "all reaches"
        xs, ys = [p[0] for p in pts], [p[1] for p in pts]
        ax.plot(xs, ys, color=SERIES[i], linewidth=1.6, marker="o", markersize=3, label=labels[i])
        info.append({"label": labels[i], "n_xs": len(pts), "max": max(ys), "max_station": xs[ys.index(max(ys))]})
    units = H.units_system(hdfs[0])
    vname = H.XSEC_VARS.get(var.lower(), var)
    ax.set_title(a.get("title") or f"Maximum {vname.replace('_', ' ').lower()} profile — {reach_label}", loc="left", color=INK)
    ax.set_xlabel("river station")
    ax.set_ylabel(f"max {vname.replace('_', ' ').lower()} ({H.unit_for(vname, units)})")
    ax.invert_xaxis() if a.get("downstream_right", True) else None  # upstream (large RS) on the left
    if len(hdfs) > 1:
        ax.legend(loc="upper right")
    rec = _finish(plt, fig, a["out_png"])
    rec.update({"kind": "profile", "variable": vname, "reach": reach_label, "series": info})
    return rec


def _plot_mesh_max(a: dict, plt) -> dict:
    """Map of maximum depth (max WSE - cell minimum elevation) over the wet cells of one 2D area."""
    import numpy as np
    import pandas as pd
    from matplotlib.colors import LinearSegmentedColormap
    hdfs = _hdfs(a)
    meshes = H.mesh_max(hdfs[0], a.get("mesh"))
    if not meshes:
        raise ValueError(f"results have no 2D summary output{' for mesh ' + repr(a.get('mesh')) if a.get('mesh') else ''}")
    name, d = next(iter(meshes.items()))
    variable = (a.get("variable") or "depth").lower()
    col = "max_ws" if variable in ("wse", "water_surface", "stage") else "max_depth"
    unit = H.unit_for("wse", H.units_system(hdfs[0]))
    wet = d["wet"]
    df = pd.DataFrame({"cell_id": d["cell_id"][wet], "value": d[col][wet]})
    geom = "points"
    plot_gdf = None
    try:  # cell polygons make a proper map; fall back to cell centres
        with H.quiet():
            cells = H.rc().HdfMesh.get_mesh_cell_polygons(Path(hdfs[0]))
        if cells is not None and len(cells) and {"mesh_name", "cell_id"} <= set(cells.columns):
            sub = cells[cells["mesh_name"].astype(str) == name].copy()
            sub["cell_id"] = sub["cell_id"].astype(int)
            plot_gdf = sub.merge(df, on="cell_id", how="inner")
            geom = "polygons" if len(plot_gdf) else "points"
    except Exception:  # noqa: BLE001
        plot_gdf = None
    cmap = LinearSegmentedColormap.from_list("hecras_seq", SEQ_STEPS)
    fig, ax = plt.subplots(figsize=(8, 7))
    label = f"max {'water surface' if col == 'max_ws' else 'depth'} ({unit})"
    if plot_gdf is not None and len(plot_gdf):
        plot_gdf.plot(column="value", cmap=cmap, ax=ax, legend=True, edgecolor="none",
                      legend_kwds={"label": label, "shrink": 0.7})
    else:
        with H.quiet():
            pts = H.rc().HdfMesh.get_mesh_cell_points(Path(hdfs[0]))
        pts = pts[pts["mesh_name"].astype(str) == name] if pts is not None and "mesh_name" in pts.columns else pts
        xy = np.array([(g.x, g.y) for g in pts.geometry])[df["cell_id"].to_numpy()]
        sc = ax.scatter(xy[:, 0], xy[:, 1], c=df["value"], cmap=cmap, s=6, linewidths=0)
        fig.colorbar(sc, ax=ax, shrink=0.7, label=label)
    ax.set_title(a.get("title") or f"Maximum {'water surface' if col == 'max_ws' else 'depth'} — {name}", loc="left", color=INK)
    ax.set_aspect("equal")
    ax.grid(False)
    ax.ticklabel_format(style="plain", useOffset=False)
    ax.tick_params(axis="x", labelrotation=30)
    ax.set_xlabel("easting"); ax.set_ylabel("northing")
    rec = _finish(plt, fig, a["out_png"])
    rec.update({"kind": "mesh_max", "mesh": name, "variable": col, "unit": unit, "n_cells": int(len(wet)),
                "n_wet_cells": int(wet.sum()), "max": H.jsonable(np.nanmax(df["value"])) if len(df) else None,
                "geometry": geom})
    return rec


def _plot(a: dict) -> dict:
    plt = _mpl()
    kind = a.get("plot", "hydrograph")
    if kind == "hydrograph":
        rec = _plot_hydrograph(a, plt)
    elif kind == "profile":
        rec = _plot_profile(a, plt)
    elif kind == "mesh_max":
        rec = _plot_mesh_max(a, plt)
    else:
        raise ValueError("plot must be 'hydrograph', 'profile' or 'mesh_max'")
    rec["ok"] = True
    return rec


def get_tools():
    return [
        ToolDef(
            name="ras_plot",
            description=(
                "Make a PNG figure from results HDF(s). plot='hydrograph': one time series (kind/location/"
                "variable/mesh as in ras_results_timeseries) for 1-4 runs overlaid (hdfs + labels), peaks "
                "annotated. plot='profile': maximum water surface (or flow / velocity) along the river stations "
                "of a reach ('reach'='River/Reach', default all) for 1-4 runs. plot='mesh_max': map of the 2D "
                "cells coloured by maximum water surface (single hdf, optional 'mesh'). Returns the PNG path."
            ),
            input_schema={
                "type": "object",
                "properties": {
                    "plot": {"type": "string", "enum": ["hydrograph", "profile", "mesh_max"], "description": "Default 'hydrograph'."},
                    "hdf": {"type": "string", "description": "One results HDF."},
                    "hdfs": {"type": "array", "items": {"type": "string"}, "description": "Several results HDFs to overlay (baseline first)."},
                    "labels": {"type": "array", "items": {"type": "string"}, "description": "Legend labels matching hdfs."},
                    "out_png": {"type": "string", "description": "Where to write the PNG."},
                    "kind": {"type": "string", "enum": ["xsec", "ref_line", "ref_point", "boundary", "mesh_cell"]},
                    "location": {"type": ["string", "number"]},
                    "variable": {"type": "string"},
                    "mesh": {"type": "string"},
                    "reach": {"type": "string", "description": "profile only: 'River/Reach' to plot (default: all)."},
                    "title": {"type": "string"},
                },
                "required": ["out_png"],
            },
            handler=_plot,
        )
    ]

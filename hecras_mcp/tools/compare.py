"""Baseline-vs-scenario comparison tool."""
from __future__ import annotations

from .._types import ToolDef
from .. import hdf as H
from ..contracts import compare as cmp
from .results import load_series


def _compare(a: dict) -> dict:
    kind = a.get("kind", "xsec")
    label_a, label_b = a.get("label_a", "baseline"), a.get("label_b", "scenario")
    out = {"ok": True, "hdf_a": a["hdf_a"], "hdf_b": a["hdf_b"], "kind": kind}
    if kind == "xsec" and a.get("location") is None:
        # every shared cross section, ranked by change of the peak
        var = a.get("variable", "flow")
        ds_a, ds_b = H.xsec_dataset(a["hdf_a"]), H.xsec_dataset(a["hdf_b"])
        pa, pb = H.xsec_peaks(ds_a, var), H.xsec_peaks(ds_b, var)
        units = H.units_system(a["hdf_a"])
        rank = cmp.compare_peaks(pa, pb, top_n=int(a.get("top_n", 10)))
        rank.update({"variable": H.XSEC_VARS.get(var.lower(), var), "unit": H.unit_for(var, units),
                     "label_a": label_a, "label_b": label_b})
        out["ranked"] = rank
        # plus the detailed record at the location with the largest change
        if rank["top"]:
            loc = rank["top"][0]["location"]
            sa, lab, vname, unit = load_series(a["hdf_a"], "xsec", loc, var)
            sb, _, _, _ = load_series(a["hdf_b"], "xsec", loc, var)
            out["largest_change"] = cmp.compare_series(sa, sb, vname, unit, label_a, label_b)
            out["largest_change"]["location"] = lab
        return out
    sa, lab, vname, unit = load_series(a["hdf_a"], kind, a.get("location"), a.get("variable"), a.get("mesh"))
    sb, _, _, _ = load_series(a["hdf_b"], kind, a.get("location"), a.get("variable"), a.get("mesh"))
    rec = cmp.compare_series(sa, sb, vname, unit, label_a, label_b)
    rec["location"] = lab
    out["compare"] = rec
    return out


def get_tools():
    return [
        ToolDef(
            name="ras_results_compare",
            description=(
                "Compare two runs (baseline HDF vs scenario HDF) at one location: delta peak (value and %), "
                "peak timing shift, RMSE, NSE, and for flows the delta volume; time bases are aligned "
                "('exact' or 'interpolated'). kind/location/variable/mesh as in ras_results_timeseries. For "
                "kind 'xsec' with NO location, ranks every shared cross section by change of peak "
                "(n increased / decreased / unchanged, top-N) and details the largest change."
            ),
            input_schema={
                "type": "object",
                "properties": {
                    "hdf_a": {"type": "string", "description": "Baseline results HDF."},
                    "hdf_b": {"type": "string", "description": "Scenario results HDF."},
                    "kind": {"type": "string", "enum": ["xsec", "ref_line", "ref_point", "boundary", "mesh_cell"]},
                    "location": {"type": ["string", "number"]},
                    "variable": {"type": "string", "description": "flow (default) | water_surface | velocity | ..."},
                    "mesh": {"type": "string"},
                    "top_n": {"type": "integer", "description": "Ranked mode: rows to return (default 10)."},
                    "label_a": {"type": "string"}, "label_b": {"type": "string"},
                },
                "required": ["hdf_a", "hdf_b"],
            },
            handler=_compare,
        )
    ]

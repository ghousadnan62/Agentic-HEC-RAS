"""Baseline-vs-scenario comparison of two result series (engine-agnostic, pure).

Two pandas Series indexed by datetime go in; a small canonical delta record comes
out (peaks, timing shift, RMSE, NSE, and volumes when the quantity is a rate).
Same record shape as the Agentic MIKE+ / SWMM siblings so downstream skills can
treat all engines alike.
"""
from __future__ import annotations

import math

import numpy as np
import pandas as pd

RATE_UNITS = ("cfs", "m3/s", "cms", "ft3/s")


def align(a: pd.Series, b: pd.Series) -> tuple[pd.Series, pd.Series, str]:
    """Put two series on one time index: exact common stamps when the time bases
    (nearly) match, otherwise interpolate ``b`` onto ``a``. Returns ``(a, b, how)``."""
    a = a.dropna()
    b = b.dropna()
    common = a.index.intersection(b.index)
    if len(common) >= 2 and len(common) >= 0.9 * max(len(a), len(b)):
        return a.loc[common], b.loc[common], "exact"
    if len(a) < 2 or len(b) < 2:
        raise ValueError("series too short to align (need >= 2 points each)")
    union = a.index.union(b.index)
    bi = b.reindex(union).interpolate(method="time").reindex(a.index)
    lo, hi = b.index.min(), b.index.max()
    mask = (a.index >= lo) & (a.index <= hi)   # never extrapolate beyond b's span
    return a[mask], bi[mask], "interpolated"


def volume(s: pd.Series) -> float:
    """Trapezoidal integral of a per-second rate series over its own time axis."""
    if len(s) < 2:
        return 0.0
    t = (s.index - s.index[0]).total_seconds().to_numpy(dtype=float)
    y = s.to_numpy(dtype=float)
    return float(np.sum(0.5 * (y[1:] + y[:-1]) * np.diff(t)))


def compare_series(a: pd.Series, b: pd.Series, quantity: str, unit: str | None = None,
                   label_a: str = "baseline", label_b: str = "scenario") -> dict:
    """Canonical delta record for one location (b relative to a)."""
    aa, bb, how = align(a, b)
    if len(aa) < 2:
        raise ValueError("no overlapping time steps between the two series")
    av, bv = aa.to_numpy(dtype=float), bb.to_numpy(dtype=float)
    peak_a, peak_b = float(np.nanmax(av)), float(np.nanmax(bv))
    t_pa, t_pb = aa.idxmax(), bb.idxmax()
    diff = bv - av
    i_max = int(np.nanargmax(np.abs(diff)))
    denom = float(np.nansum((av - np.nanmean(av)) ** 2))
    nse = 1.0 - float(np.nansum(diff ** 2)) / denom if denom > 0 else None
    out = {
        "quantity": quantity,
        "unit": unit,
        "label_a": label_a,
        "label_b": label_b,
        "aligned": how,
        "n_points": int(len(aa)),
        "peak_a": round(peak_a, 6),
        "peak_b": round(peak_b, 6),
        "delta_peak": round(peak_b - peak_a, 6),
        "delta_peak_pct": pct(peak_b - peak_a, peak_a),
        "peak_time_a": str(t_pa),
        "peak_time_b": str(t_pb),
        "peak_time_shift_min": round((t_pb - t_pa).total_seconds() / 60.0, 2),
        "mean_a": round(float(np.nanmean(av)), 6),
        "mean_b": round(float(np.nanmean(bv)), 6),
        "max_abs_diff": round(float(abs(diff[i_max])), 6),
        "max_abs_diff_time": str(aa.index[i_max]),
        "rmse": round(float(math.sqrt(np.nanmean(diff ** 2))), 6),
        "nse_b_vs_a": None if nse is None else round(nse, 4),
    }
    if unit and unit.lower() in RATE_UNITS:
        va, vb = volume(aa), volume(bb)
        out.update({
            "volume_a": round(va, 3), "volume_b": round(vb, 3),
            "delta_volume": round(vb - va, 3), "delta_volume_pct": pct(vb - va, va),
            "volume_unit": "ft3" if unit.lower() in ("cfs", "ft3/s") else "m3",
        })
    return out


def compare_peaks(peaks_a: dict, peaks_b: dict, top_n: int = 10, tol: float = 1e-6) -> dict:
    """Peak change per location for ``{location: peak}`` maps of two runs; ranked by |delta|."""
    shared = [k for k in peaks_a if k in peaks_b]
    rows = []
    for k in shared:
        pa, pb = peaks_a[k], peaks_b[k]
        if pa is None or pb is None or math.isnan(pa) or math.isnan(pb):
            continue
        rows.append({"location": k, "peak_a": round(float(pa), 6), "peak_b": round(float(pb), 6),
                     "delta_peak": round(float(pb - pa), 6), "delta_peak_pct": pct(pb - pa, pa)})
    deltas = np.array([r["delta_peak"] for r in rows], dtype=float)
    rows.sort(key=lambda r: -abs(r["delta_peak"]))
    return {
        "n_shared": len(rows),
        "n_only_a": len(peaks_a) - len(shared),
        "n_only_b": len(peaks_b) - len(shared),
        "n_increased": int((deltas > tol).sum()) if len(deltas) else 0,
        "n_decreased": int((deltas < -tol).sum()) if len(deltas) else 0,
        "n_unchanged": int((np.abs(deltas) <= tol).sum()) if len(deltas) else 0,
        "top": rows[:top_n],
    }


def pct(delta: float, base: float):
    if base is None or base == 0 or (isinstance(base, float) and math.isnan(base)):
        return None
    return round(100.0 * delta / abs(base), 2)

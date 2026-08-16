"""Baseline-vs-scenario comparison contract (pure pandas)."""
import numpy as np
import pandas as pd
import pytest

from hecras_mcp.contracts import compare as cmp


def _series(values, start="1900-01-02", freq="5min"):
    idx = pd.date_range(start, periods=len(values), freq=freq)
    return pd.Series(np.asarray(values, dtype=float), index=idx)


def test_compare_series_scaled_hydrograph():
    a = _series([0, 10, 20, 30, 20, 10, 0])
    b = a * 1.2
    r = cmp.compare_series(a, b, "Flow", "cfs")
    assert r["aligned"] == "exact" and r["n_points"] == 7
    assert r["peak_a"] == 30 and r["peak_b"] == pytest.approx(36) and r["delta_peak_pct"] == 20.0
    assert r["peak_time_shift_min"] == 0.0
    assert r["delta_volume_pct"] == pytest.approx(20.0) and r["volume_unit"] == "ft3"
    assert r["nse_b_vs_a"] < 1.0 and r["rmse"] > 0


def test_compare_series_time_shift_and_si_units():
    a = _series([0, 10, 20, 10, 0])
    b = _series([0, 0, 10, 20, 10])            # peak one step (5 min) later
    r = cmp.compare_series(a, b, "Flow", "m3/s")
    assert r["peak_time_shift_min"] == 5.0 and r["volume_unit"] == "m3"


def test_compare_series_no_volume_for_stage():
    a, b = _series([1, 2, 3]), _series([1, 2, 4])
    r = cmp.compare_series(a, b, "Water_Surface", "ft")
    assert "volume_a" not in r and r["delta_peak"] == 1.0


def test_align_interpolates_when_time_bases_differ():
    a = _series([0, 10, 20, 30, 20, 10, 0], freq="10min")
    b = _series([0, 5, 10, 15, 20, 25, 30, 25, 20, 15, 10, 5, 0], freq="5min")
    aa, bb, how = cmp.align(a, b)
    assert how == "interpolated" and len(aa) == len(bb) == 7
    assert bb.iloc[3] == pytest.approx(30.0)


def test_align_rejects_too_short():
    with pytest.raises(ValueError):
        cmp.align(_series([1]), _series([1, 2, 3], freq="7min"))


def test_compare_peaks_ranking():
    pa = {"A": 10.0, "B": 20.0, "C": 5.0, "onlyA": 1.0}
    pb = {"A": 12.0, "B": 18.0, "C": 5.0, "onlyB": 9.0}
    r = cmp.compare_peaks(pa, pb, top_n=2)
    assert r["n_shared"] == 3 and r["n_only_a"] == 1 and r["n_only_b"] == 1
    assert r["n_increased"] == 1 and r["n_decreased"] == 1 and r["n_unchanged"] == 1
    assert [x["location"] for x in r["top"]] == ["A", "B"] and r["top"][0]["delta_peak_pct"] == 20.0


def test_pct_guards_zero_base():
    assert cmp.pct(1.0, 0.0) is None and cmp.pct(1.0, 4.0) == 25.0

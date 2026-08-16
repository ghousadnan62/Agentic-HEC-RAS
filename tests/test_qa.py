"""Run-status classification from HDF summary attributes / compute messages (pure Python)."""
from hecras_mcp.contracts import qa

GOOD = {"Solution": "Unsteady Finished Successfully", "Maximum WSEL Error": 0.0099,
        "Time Solution Went Unstable": float("nan"), "Time Stamp Solution Went Unstable": "Not Applicable"}
VOL = {"Error Percent": 0.0055}


def test_clean_run_is_completed():
    v = qa.classify(GOOD, VOL, "Finished Unsteady Flow Simulation\nComplete Process")
    assert v["status"] == "completed" and v["usable"] is True and v["reasons"] == []
    assert v["metrics"]["max_wsel_error"] == 0.0099 and v["metrics"]["volume_error_pct"] == 0.0055


def test_high_wsel_error_or_volume_error_gives_warnings_but_stays_usable():
    v = qa.classify({**GOOD, "Maximum WSEL Error": 0.31}, {"Error Percent": -2.4}, "")
    assert v["status"] == "completed_with_warnings" and v["usable"] is True
    assert any("WSEL" in r for r in v["reasons"]) and any("volume" in r for r in v["reasons"])


def test_warning_lines_in_messages_are_counted():
    v = qa.classify(GOOD, VOL, "WARNING: The energy equation could not be balanced\nWARNING: another\n")
    assert v["status"] == "completed_with_warnings" and v["metrics"]["n_warning_lines"] == 2


def test_unstable_solution():
    v = qa.classify({"Solution": "Unsteady Went Unstable", "Time Solution Went Unstable": 0.42}, VOL, "")
    assert v["status"] == "unstable" and v["usable"] is False


def test_error_lines_or_failed_process_are_failed():
    v = qa.classify(GOOD, VOL, "ERROR: Unable to open the geometry file")
    assert v["status"] == "failed" and v["usable"] is False and v["metrics"]["n_error_lines"] == 1
    v2 = qa.classify(GOOD, VOL, "", process_ok=False)
    assert v2["status"] == "failed" and "did not report success" in v2["reasons"][0]


def test_missing_hdf_and_unknown_solution():
    assert qa.classify(None, None, None, hdf_exists=False)["status"] == "no_results"
    v = qa.classify({"Solution": "Something odd"}, None, "")
    assert v["status"] == "unknown" and v["usable"] is False


def test_tail_keeps_last_non_empty_lines():
    assert qa.tail("a\n\nb\nc\n", 2) == ["b", "c"]
    assert qa.tail(None) == []

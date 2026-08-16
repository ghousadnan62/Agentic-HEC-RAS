"""Provenance manifest contract."""
import hashlib

from hecras_mcp.contracts import manifest as mf


def test_file_info_hashes_existing_and_flags_missing(tmp_path):
    p = tmp_path / "Muncie.u01"
    p.write_bytes(b"Flow Title=x\n")
    info = mf.file_info(p)
    assert info["exists"] and info["bytes"] == 13
    assert info["sha256"] == hashlib.sha256(b"Flow Title=x\n").hexdigest()
    missing = mf.file_info(tmp_path / "nope.hdf")
    assert missing["exists"] is False and missing["sha256"] is None


def test_build_manifest_keeps_run_qa_subset_and_reports_missing(tmp_path):
    hdf = tmp_path / "M.p03.hdf"
    hdf.write_bytes(b"\x89HDF")
    run = {"ok": True, "status": "completed", "usable": True, "reasons": [], "hdf": str(hdf),
           "log_tail": ["should be dropped"], "elapsed_s": 61.1, "ras_version": "7.0.1"}
    doc = mf.build_manifest(case="c", project=str(tmp_path / "M.prj"), plan="03",
                            results=[hdf], figures=[tmp_path / "x.png"], run=run, edits=[{"e": 1}],
                            tool_calls=[{"tool": "ras_run", "ok": True}], notes="n", version="0.1.0")
    assert doc["schema"] == mf.SCHEMA and doc["engine"] == "hec-ras" and doc["plan"] == "03"
    assert doc["run"]["status"] == "completed" and "log_tail" not in doc["run"]
    assert doc["environment"]["hecras_mcp"] == "0.1.0"
    assert mf.missing_files(doc) == [str(tmp_path / "M.prj"), str(tmp_path / "x.png")]

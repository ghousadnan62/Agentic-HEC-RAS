"""Pure-Python contracts (no ras-commander / h5py / HEC-RAS needed) — unit-tested in CI.

- ``unsteady``: parse + rewrite boundary tables in HEC-RAS ``.u##`` files
- ``qa``: classify a run from its HDF summary / compute messages
- ``compare``: baseline-vs-scenario deltas of two time series
- ``manifest``: provenance manifest with sha256 per file
"""

# Muncie example (official HEC-RAS 2D unsteady project)

`Muncie` ships with HEC-RAS as an example project (1D White River reach + one 2D
flow area "2D Interior Area", 5765 cells, US customary units). It is NOT bundled
here — HEC's example projects are downloaded separately:

- zip: `Example_Projects_7_0.zip` (408 MB) from the official mirror
  https://github.com/HydrologicEngineeringCenter/hec-downloads/releases (release
  tag `1.0.45`), folder `2D Unsteady Flow Hydraulics/Muncie/`
- or via ras-commander: `RasExamples.extract_project(["Muncie"])`

Then run the end-to-end verification (needs HEC-RAS installed):

```bash
.venv\Scripts\python.exe scripts\e2e_muncie.py path\to\Muncie
```

It copies the project twice, scales the upstream inflow of the copy by 1.2,
runs plan `03` ("Unsteady Run with 2D 50ft Grid", 24 h at 10 s) for both, and
writes summary / comparison / three figures / a manifest under `runs/muncie_demo/`.
The recorded outcome is in [docs/verification.md](../../docs/verification.md).

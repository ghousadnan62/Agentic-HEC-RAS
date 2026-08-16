---
name: ras-runner
version: 0.1.0
description: Run a HEC-RAS plan headless (Ras.exe -c) via the hec-ras MCP server and QA the result — status (completed / completed_with_warnings / unstable / failed / no_results), max WSEL error, volume error %, ERROR / WARNING counts, results HDF path, runtime, log tail. Use whenever a HEC-RAS model must actually be computed (1D, 2D, 1D/2D, steady or unsteady). Requires HEC-RAS installed on Windows (auto-detected, HECRAS_EXE, or ras_exe).
---

# ras-runner: headless run + QA gate

## Tool

`ras_run(project, plan, run_dir?, num_cores?, overwrite?, clear_geompre?, timeout_s?, accept_tcu?, ras_exe?)`

- runs `Ras.exe -c <project.prj> <project.p##>` (geometry preprocessing + unsteady/steady compute + post-processing), blocking
- `run_dir` given -> the project is copied there first and run inside it (safe); omitted -> runs in place (only on a copy!)
- a watchdog thread handles HEC-RAS's *Terms and Conditions for Use (TCU)* form (`accept_tcu`, default true: pages
  through it and presses "I agree" / OK; false: terminates the run and reports `failed`) and kills the run after
  `timeout_s` (default 14400 s); what it did is listed in `watchdog_events`
- returns `status`, `usable`, `reasons`, `metrics{max_wsel_error, volume_error_pct, n_error_lines, n_warning_lines}`,
  `hdf` (the `.p##.hdf`), `runtime` (unsteady speed hr/hr, complete process hr), `elapsed_s`, `log_file`, `log_tail`,
  `watchdog_events`, `ras_exe` / `ras_version`

## Procedure

1. Copy (`ras_project_copy`) and edit first (`ras-model`).
2. `ras_run(project=<copy>, plan="03", num_cores=4)`.
3. Gate: usable = `status` in `{completed, completed_with_warnings}` AND `hdf` non-null.
   - `completed_with_warnings`: usable, but quote `reasons` (max WSEL error > 0.05, |volume error| > 1 %, WARNING lines).
   - `unstable` / `failed` / `no_results` / `unknown`: NOT usable — report `reasons` + `log_tail`, do not read results, stop the branch.
4. Hand `hdf` to `ras-results`; keep the whole `ras_run` return for `ras_manifest_write(run=...)`.

## Rules

- HEC-RAS is auto-detected (`HECRAS_EXE` env var, `<repo>/.local/HEC-RAS/<ver>/Ras.exe`, `C:/Program Files (x86)/HEC/HEC-RAS/<ver>/Ras.exe`, newest first). If `ras_run` returns `ok:false` mentioning `HECRAS_EXE`, HEC-RAS is not installed: stop and say so (results of earlier runs can still be read).
- Runs block until HEC-RAS exits; a 2D run can take minutes to hours. Do not run the same copy twice concurrently; run baseline and variant sequentially or in separate copies.
- Runtime scales with cores only up to ~4-8; `num_cores` overrides the plan's setting for this run.
- After geometry edits (not supported by these tools) pass `clear_geompre=true`; otherwise leave it.
- HEC-RAS 7.0.1 can show its "Terms and Conditions for Use" form even on headless launches (seen on some, not all, runs). The built-in watchdog accepts it (~15 s overhead) unless `accept_tcu=false`; if a run still returns `failed` with a TCU reason, ask the user to open HEC-RAS once and accept.
- Set `timeout_s` to something realistic for big 2D models; a timed-out run is killed and returns `status=failed` with the reason.
- Linux compute engines exist (`RasUnsteady`, `.local/HEC-RAS/7.0.1/Linux`) but need Windows-side preprocessing first; not wired into `ras_run` in v0.1.

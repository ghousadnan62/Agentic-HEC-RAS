---
name: ras-end-to-end
version: 0.1.0
description: Standard operating procedure for an auditable, headless HEC-RAS workflow via the hec-ras MCP server — how to plan, copy, edit boundaries, run, QA-gate, read results, compare, plot, audit, and safely stop. Use FIRST whenever an agent is handed a HEC-RAS project (.prj folder) or a results file (.p##.hdf) plus a plain-language goal; it picks the operating mode and tells the agent which ras-* skill to open next and in what order.
---

# HEC-RAS End-to-End (SOP)

The other `ras-*` skills describe one tool group each. This one says how they fit
together, what must be true before a number or figure is reported, and when to stop.

## 1. Pick an operating mode (state it in the first reply)

| Mode | When | Chain | HEC-RAS install |
|---|---|---|---|
| **A. Read / plot only** | a `.p##.hdf` already exists, or no HEC-RAS install | `ras-results` -> `ras-audit` | none |
| **B. Run an existing plan** | a `.prj` and a goal ("run the 2D plan") | `ras_project_copy` -> `ras-model` (info) -> `ras-runner` -> `ras-results` -> `ras-audit` | yes |
| **C. What-if / compare** | "what if inflow is +20 %", "shorter time step", "before vs after" | copy baseline + copy variant -> `ras-model` (edit variant only) -> `ras-runner` x2 -> `ras-results` (compare + plots) -> `ras-audit` | yes |
| **D. New event** | a hydrograph / hyetograph CSV to drive the model | `ras-model` (`ras_flow_set_hydrograph` values) -> B | yes |

If the goal only needs Mode A, do not touch the model at all: it is faster and needs no HEC-RAS.
Building a NEW model (terrain, 2D mesh, cross sections, infiltration layers) is out of scope: that
is RAS Mapper / GUI work — say so and stop.

## 2. Standard run directory (create it, use it everywhere)

```
runs/<case>/
  00_baseline/     COPY of the whole project folder (ras_project_copy) — run in place
  00_<variant>/    second COPY for a what-if (edit + run in place)
  03_plots/        every PNG (ras_plot)
  manifest.json    ras_manifest_write, written last
```
Results (`<name>.p##.hdf`, `.computeMsgs.txt`, `.bco##`) land next to the copied `.prj`.

## 3. Hard rules

1. **Copy first, always the whole folder** (`ras_project_copy`). Plan / flow edits rewrite `.p##` /
   `.u##` in place and a run writes results next to the project; terrain, land cover and DSS files
   are referenced relatively, so copying only the `.prj` breaks the run.
2. **Gate on `status` / `usable`, not `ok`.** `ras_run` returns `ok:true` whenever the call returned.
   Usable = `status` in `{completed, completed_with_warnings}`; `unstable` / `failed` / `no_results` /
   `unknown` = do not report the numbers, surface `reasons`, `metrics`, `log_tail`, `log_file`.
3. **Discover ids before using them.** `ras_project_info` (plans, geometries, flow files, boundary
   indices, river/reach/RS), `ras_results_summary` (cross-section labels, mesh names, reference
   line names). Never invent a plan number, boundary, station or mesh name.
4. **Variants are copies, not plans in the same folder.** A what-if edit goes on its own copy so the
   baseline HDF is never overwritten (same plan number, different folder).
5. **Edit the flow file the plan actually uses.** `ras_flow_set_hydrograph` with `plan` resolves the
   plan's `.u##`; several plans can share one `.u##` — say so if they do.
6. **Long runs block.** A 2D run can take minutes to hours; set `num_cores` (2-8), keep the client's
   MCP timeout in mind, and never start a second run of the same copy while one is running.
7. **Evidence only.** Report a number only from a tool return; report a figure only when
   `ras_plot` returned `ok:true` and `png`; say "not run" for anything skipped.

## 4. Stop rules (stop the branch, report, ask)

- `ras_run` status is `unstable`, `failed`, `no_results` or `unknown`.
- `ras_run` says HEC-RAS is not installed (`error` mentions `HECRAS_EXE`) and the goal needs a run.
- The requested plan / boundary / cross section / mesh / reference line does not exist.
- The plan uses a steady flow file (`.f##`) and the goal needs a hydrograph edit (only `.u##` is editable).
- `ras_results_compare` returns `aligned: interpolated` and the two runs were meant to share a
  time base (different output intervals were compared).
- The user's model would have to be edited in place (no copy possible).

## 5. QA gates before the final answer

| Claim | Evidence required |
|---|---|
| "the run completed" | `status` in `{completed, completed_with_warnings}` and `hdf` non-null |
| "peak X at t" | from `ras_results_summary` / `ras_results_timeseries` / `ras_results_compare` with unit |
| "N cells wet / max depth d" | `ras_results_summary.mesh_areas` (`n_wet_cells`, `max_depth`) |
| "the change increased/decreased ..." | `ras_results_compare` deltas, signed, with unit and `%` |
| "see figure" | the PNG path returned by `ras_plot` |
| "reproducible" | `manifest.json` written, `missing_files: []` |

## 6. Report template (one screen)

1. Mode + what ran: project copy, plan (title / short id), geometry + flow file, elapsed.
2. QA: `status`, max WSEL error, volume error %, warnings; anything skipped and why.
3. Numbers: peaks with units + times (1D XS / reference lines), 2D wet cells + max depth, deltas (Mode C).
4. Figures: paths.
5. Provenance: manifest path.
6. Not done / next step.

## 7. Skill map

| Skill | Tools | HEC-RAS install |
|---|---|---|
| ras-model | ras_project_info, ras_project_copy, ras_plan_set, ras_flow_set_hydrograph | no (edits are text) |
| ras-runner | ras_run | yes |
| ras-results | ras_results_summary, ras_results_timeseries, ras_results_compare, ras_plot | no |
| ras-audit | ras_manifest_write | no |

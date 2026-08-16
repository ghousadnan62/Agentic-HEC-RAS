---
name: ras-model
version: 0.1.0
description: Inspect and edit a HEC-RAS project without the GUI via the hec-ras MCP server — list plans / geometries / flow files / boundary conditions (ras_project_info), copy the whole project safely (ras_project_copy), change plan settings such as simulation window, time step, output interval, cores, geometry or flow file (ras_plan_set), and replace or scale a boundary hydrograph / precipitation / gate table in a .u## file (ras_flow_set_hydrograph). Use when the goal mentions a plan, boundary condition, inflow, hydrograph, rainfall table, time step or a what-if edit. No HEC-RAS install needed for any of it.
---

# ras-model: inspect + edit (no GUI, no HEC-RAS needed)

## Tools

| Tool | Does | Needs |
|---|---|---|
| `ras_project_info` | project overview: plans (title, short id, g##, u##/f##, sim window, intervals, cores, results HDF present?), geometries, flow files + boundaries, current plan, detected `Ras.exe`; `plan` -> that plan's boundaries in detail (`boundary_index`, river/reach/rs or area/bc_line, kind, interval, n, peak; `include_values` for the series) | `.prj` |
| `ras_project_copy` | copy the whole project folder to `dest` (results/logs excluded unless `include_results`) | folder |
| `ras_plan_set` | edit one `.p##`: `simulation_start` / `simulation_end`, `computation_interval`, `output_interval`, `mapping_interval`, `num_cores`, `short_id`, `title`, `description`, `geom`, `flow` | a copy |
| `ras_flow_set_hydrograph` | edit ONE boundary table in a `.u##`: `values` (replace, any length), `multiplier` (scale existing values), `qmult` (HEC-RAS QMult multiplier, values untouched), `interval`; select by `boundary_index` or `river`/`reach`/`rs` or `area`/`bc_line` | a copy |

## Procedure

1. `ras_project_info(project)` -> pick the plan; note `flow_kind` (only `unsteady` plans have an editable `.u##`).
2. `ras_project_copy(project, dest=runs/<case>/00_<name>)` for EVERY variant (baseline too).
3. `ras_project_info(project=<copy>, plan=..)` -> read `plan_detail.boundaries`; use its `index`.
4. Edit the copy:
   - inflow +20 %: `ras_flow_set_hydrograph(project=<copy>, plan="03", boundary_index=0, multiplier=1.2)`
   - new event: `ras_flow_set_hydrograph(..., values=[...], interval="15MIN")` (values in the project's units)
   - shorter time step / window / cores: `ras_plan_set(project=<copy>, plan="03", computation_interval="5SEC", num_cores=4)`
5. Re-run `ras_project_info(plan=..)` and quote the `before`/`after` from the tool return in the report.

## Rules

- Never edit the original folder; every edit tool rewrites files in place.
- One boundary per `ras_flow_set_hydrograph` call; the tool refuses ambiguous selectors — add river/reach/rs.
- `multiplier` and `values` are mutually exclusive; `qmult` leaves the table alone (HEC-RAS scales at run time) —
  prefer `multiplier` when the edited file must show the actual numbers.
- Precipitation: only a `Precipitation Hydrograph` TABLE in the `.u##` is editable; gridded (DSS) precipitation is not.
- Steady-flow files (`.f##`), geometry (`.g##`), terrain, land cover, 2D mesh, structures: not editable here (GUI / RAS Mapper).
- Intervals must be HEC-RAS strings (`1SEC ... 1DAY`); dates `02JAN1900 0000` or ISO `1900-01-02T00:00`.
- Units follow the project (US customary: cfs / ft; SI: m3/s / m) — check `ras_results_summary.units_system` on any HDF or the plan HDF root.

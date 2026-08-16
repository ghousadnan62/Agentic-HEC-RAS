---
name: ras-results
version: 0.1.0
description: Read, compare and plot HEC-RAS results (.p##.hdf) via the hec-ras MCP server without HEC-RAS — one-screen run summary (QA, volume accounting, cross-section peaks, 2D wet cells / max depth, reference lines), one time series with peak and timing (cross section, reference line / point, boundary, 2D cell), baseline-vs-scenario deltas (peak, timing, RMSE, NSE, volume; or every cross section ranked by change), and PNG figures (hydrograph overlay, max-WSE profile, 2D max-depth map). Use for any question about flows, stages, depths, peaks, flooding extent, or "did the change matter".
---

# ras-results: read / compare / plot (no HEC-RAS needed)

## Tools

| Tool | Does |
|---|---|
| `ras_results_summary(hdf, top_n?)` | plan info, `run_qa`, unsteady summary, volume accounting, runtime, `units_system` + `units`, `cross_sections` (n, reaches, upstream / downstream, `top_by_max_flow` with max WSE / velocity / time), `mesh_areas` (n_cells, `n_wet_cells`, `max_ws_max`, `max_depth` + cell + time), `reference_lines` / `reference_points` / `boundary_conditions` peaks |
| `ras_results_timeseries(hdf, kind?, location?, variable?, mesh?, max_points?)` | one series + `peak`, `peak_time`, `min`, `mean`, `dt_seconds`; `kind` = `xsec` (default; `location` `'River/Reach/Station'` or the station; `variable` flow / water_surface / velocity / velocity_channel / flow_lateral), `ref_line`, `ref_point`, `boundary` (`location` = name; `variable` e.g. `Flow`, `Water Surface`), `mesh_cell` (`mesh` + `location` = cell id) |
| `ras_results_compare(hdf_a, hdf_b, kind?, location?, variable?, mesh?, top_n?)` | at one location: `delta_peak` (+ `%`), `peak_time_shift_min`, `rmse`, `nse_b_vs_a`, flows also `delta_volume`; `xsec` with NO location: `ranked` (n increased / decreased / unchanged, top-N by change) + `largest_change` |
| `ras_plot(plot, hdf | hdfs, labels?, out_png, kind?, location?, variable?, mesh?, reach?, title?)` | `hydrograph` (1-4 runs overlaid, peaks annotated), `profile` (max WSE / flow / velocity along river stations, `reach='River/Reach'`), `mesh_max` (map of max depth over wet cells; `variable='wse'` for max water surface) |

## Procedure

1. `ras_results_summary(hdf)` first: confirm `run_qa.status` is usable, learn the units, the cross-section labels
   (`upstream` / `downstream` / `top_by_max_flow[].label`), mesh names, reference line names.
2. Numbers: `ras_results_timeseries` at the location the question is about (downstream XS for "outflow",
   a reference line for a 2D area, `mesh_cell` for one place on the mesh).
3. What-if: `ras_results_compare(hdf_a=baseline, hdf_b=variant, kind='xsec')` for the ranked view, then the same
   with a `location` for the headline delta (flow AND water_surface).
4. Figures into `runs/<case>/03_plots/`: `hydrograph` overlay at the headline location, `profile` for 1D
   reaches, `mesh_max` for 2D areas. Report the PNG paths the tool returned.

## Rules

- Units come from the HDF (`units_system`): US customary -> cfs / ft / ft/s; SI -> m3/s / m / m/s. Always print them.
- A never-wetted 2D cell carries max WSE = its terrain elevation at t=0; use `n_wet_cells` / `max_depth`, not raw max WSE minima.
- Peaks at t=0 can be the initial condition (1D hot start); report `peak_time` and say so when it equals the start.
- `aligned: interpolated` in a compare means the two runs have different output intervals — say so.
- Muncie-style 1D/2D models: cross sections are the 1D river; the 2D area's flooding is in `mesh_areas`.
- Reference lines / points / boundary series exist only if the geometry defines them; empty lists are normal.

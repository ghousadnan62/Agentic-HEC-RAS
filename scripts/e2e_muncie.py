"""End-to-end verification on the official HEC-RAS 'Muncie' example (2D unsteady, US units).

Baseline vs scenario (+20 % upstream inflow), through the MCP tool handlers only:
copy -> edit boundary -> run x2 -> summary -> timeseries -> compare -> plots -> manifest.

Run:  .venv\\Scripts\\python.exe scripts\\e2e_muncie.py [path\\to\\Muncie]   (needs HEC-RAS installed)
Writes everything under runs/muncie_demo/ and prints a one-screen report.
"""
import json
import os
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from hecras_mcp.registry import discover_tools  # noqa: E402

TOOLS = {t.name: t for t in discover_tools()}
SRC = sys.argv[1] if len(sys.argv) > 1 else os.path.join(ROOT, ".local", "examples", "Muncie")
RUN = os.path.join(ROOT, "runs", "muncie_demo")
PLAN = "03"
CALLS = []


def call(name, **args):
    t0 = time.time()
    out = TOOLS[name].handler(args)
    CALLS.append({"tool": name, "args": args, "ok": out.get("ok"), "elapsed_s": round(time.time() - t0, 1)})
    if not out.get("ok"):
        print(f"!! {name} failed: {out.get('error')}")
        raise SystemExit(1)
    print(f"-- {name} ok ({CALLS[-1]['elapsed_s']} s)")
    return out


def main() -> int:
    os.makedirs(RUN, exist_ok=True)
    base_dir, scen_dir = os.path.join(RUN, "00_baseline"), os.path.join(RUN, "00_scenario_q120")
    figs = os.path.join(RUN, "03_plots")

    info = call("ras_project_info", project=SRC, plan=PLAN)
    bc0 = info["plan_detail"]["boundaries"][0]
    print(f"   project {info['project_name']} plans={[p['plan'] for p in info['plans']]} "
          f"upstream BC {bc0['label']} peak={bc0['peak']} n={bc0['n_values']} ras={info['ras_version']}")

    call("ras_project_copy", project=SRC, dest=base_dir, overwrite=True)
    call("ras_project_copy", project=SRC, dest=scen_dir, overwrite=True)
    edit = call("ras_flow_set_hydrograph", project=scen_dir, plan=PLAN, boundary_index=0, multiplier=1.2)
    print(f"   edit: peak {edit['edit']['old_peak']} -> {edit['edit']['new_peak']} (x{edit['edit']['multiplier']})")

    run_a = call("ras_run", project=base_dir, plan=PLAN, num_cores=4)
    run_b = call("ras_run", project=scen_dir, plan=PLAN, num_cores=4)
    for tag, r in (("baseline", run_a), ("scenario", run_b)):
        print(f"   {tag}: status={r['status']} usable={r['usable']} elapsed={r['elapsed_s']} s "
              f"maxWSELerr={r['metrics']['max_wsel_error']} volErr%={r['metrics']['volume_error_pct']} hdf={os.path.basename(r['hdf'] or '')}")
    if not (run_a["usable"] and run_b["usable"]):
        print("!! a run is not usable; stopping"); return 1

    summ = call("ras_results_summary", hdf=run_a["hdf"], top_n=3)
    xs = summ["cross_sections"]
    ds_label = xs["downstream"]["label"]
    print(f"   summary: {xs['n']} XS in {xs['reaches']}, downstream {ds_label} maxQ={xs['downstream']['maximum_flow']:.0f} "
          f"{summ['units']['flow']}, mesh={summ['mesh_areas']}")

    ts = call("ras_results_timeseries", hdf=run_b["hdf"], kind="xsec", location=ds_label, variable="flow", max_points=50)
    print(f"   scenario downstream flow: peak={ts['peak']:.0f} {ts['unit']} at {ts['peak_time']} (n={ts['n']}, dt={ts['dt_seconds']} s)")

    ranked = call("ras_results_compare", hdf_a=run_a["hdf"], hdf_b=run_b["hdf"], kind="xsec", variable="flow", top_n=3)
    rk = ranked["ranked"]
    print(f"   compare (all XS, peak flow): increased={rk['n_increased']} decreased={rk['n_decreased']} unchanged={rk['n_unchanged']}; "
          f"largest {ranked['largest_change']['location']}: {ranked['largest_change']['delta_peak']:+.0f} {rk['unit']} ({ranked['largest_change']['delta_peak_pct']:+.1f} %)")
    wse = call("ras_results_compare", hdf_a=run_a["hdf"], hdf_b=run_b["hdf"], kind="xsec", location=ds_label, variable="water_surface")
    c = wse["compare"]
    print(f"   downstream WSE: {c['peak_a']:.2f} -> {c['peak_b']:.2f} {c['unit']} (delta {c['delta_peak']:+.2f}, shift {c['peak_time_shift_min']} min, aligned={c['aligned']})")

    p1 = call("ras_plot", plot="hydrograph", hdfs=[run_a["hdf"], run_b["hdf"]], labels=["baseline", "+20% inflow"],
              kind="xsec", location=ds_label, variable="flow", out_png=os.path.join(figs, "downstream_flow.png"))
    p2 = call("ras_plot", plot="profile", hdfs=[run_a["hdf"], run_b["hdf"]], labels=["baseline", "+20% inflow"],
              variable="water_surface", out_png=os.path.join(figs, "max_wse_profile.png"))
    p3 = call("ras_plot", plot="mesh_max", hdf=run_b["hdf"], out_png=os.path.join(figs, "max_depth_map.png"))
    print(f"   figures: {[os.path.basename(p['png']) for p in (p1, p2, p3)]} mesh: {p3['n_wet_cells']}/{p3['n_cells']} wet cells, max depth {p3['max']:.2f} {p3['unit']} ({p3['geometry']})")

    man = call("ras_manifest_write", out_json=os.path.join(RUN, "manifest.json"), case="muncie_q120",
               project=os.path.join(scen_dir, "Muncie.prj"), plan=PLAN,
               inputs=[edit["flow_file"]], results=[run_a["hdf"], run_b["hdf"]],
               figures=[p1["png"], p2["png"], p3["png"]], run=run_b, edits=[edit], tool_calls=list(CALLS),
               notes="Muncie 2D example: baseline vs +20% upstream inflow (QMult-free, values scaled in .u01)")
    print(f"   manifest: {man['manifest']} missing_files={man['missing_files']}")

    report = {"info": {k: info[k] for k in ("project", "ras_version")}, "edit": edit["edit"], "run_a": run_a, "run_b": run_b,
              "summary": summ, "timeseries_peak": {k: ts[k] for k in ("location", "variable", "unit", "peak", "peak_time")},
              "ranked": ranked, "wse": wse, "plots": [p1, p2, p3], "manifest": man, "calls": CALLS}
    with open(os.path.join(RUN, "report.json"), "w", encoding="utf-8") as fh:
        json.dump(report, fh, indent=2, default=str)
    print("E2E OK")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

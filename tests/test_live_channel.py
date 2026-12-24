"""Local end-to-end test: real MCP client, real HEC-RAS, uniform channel checked against Manning's equation."""
import asyncio
import json
import os
import sys
from pathlib import Path

import pytest
from mcp import ClientSession, StdioServerParameters, stdio_client

RAS = Path(os.environ.get("HECRAS_EXE") or r"C:\Program Files (x86)\HEC\HEC-RAS\7.0\Ras.exe")
B, N, S, DX, COUNT = 100.0, 0.03, 0.001, 500, 11  # rectangular channel, US units


def normal_depth(q):
    lo, hi = 0.01, 40.0
    for _ in range(80):
        y = (lo + hi) / 2
        area, wet = B * y, B + 2 * y
        lo, hi = (y, hi) if 1.486 / N * area * (area / wet) ** (2 / 3) * S ** 0.5 < q else (lo, y)
    return y


def write_project(folder):
    folder.mkdir(parents=True)
    river, reach = f"{'Test River':<16}", f"{'Main':<16}"
    length = DX * (COUNT - 1)
    geom = ["Geom Title=Uniform channel", "Program Version=7.00", f"Viewing Rectangle= 0 , {length} , 1000 ,-1000 ", "",
            f"River Reach={river},{reach}", "Reach XY= 2 ",
            f"{0:16.1f}{0:16.1f}{length:16.1f}{0:16.1f}", "Rch Text X Y=2500,0", "Reverse River Text= 0 ", ""]
    for i in range(COUNT):
        rs, z = length - i * DX, 100 + (length - i * DX) * S
        gap = DX if i < COUNT - 1 else 0
        geom += [f"Type RM Length L Ch R = 1 ,{rs:<8},{gap},{gap},{gap}", "#Sta/Elev= 4 ",
                 f"{0:8g}{z + 20:8g}{0:8g}{z:8g}{B:8g}{z:8g}{B:8g}{z + 20:8g}",
                 "#Mann= 3 , 0 , 0 ", f"{0:8g}{N:8g}{0:8g}{0:8g}{N:8g}{0:8g}{B:8g}{N:8g}{0:8g}",
                 f"Bank Sta=0,{B:g}", "XS Rating Curve= 0 ,0", f"XS HTab Starting El and Incr={z + 0.5:g},0.25, 78 ",
                 "Exp/Cntr=0.3,0.1", ""]
    blank = ",        ,                ,                ,                ,                "
    flow = ["Flow Title=Constant", "Program Version=7.00", "Use Restart= 0 ",
            f"Initial Flow Loc={river},{reach},{length:<8},1000",
            f"Boundary Location={river},{reach},{length:<8}{blank}", "Interval=1HOUR", "Flow Hydrograph= 13 ",
            f"{1000:8d}" * 10, f"{1000:8d}" * 3, "Stage Hydrograph TW Check=0", "Flow Hydrograph Slope= 0.001 ",
            "DSS Path=", "Use DSS=False", "Use Fixed Start Time=False", "Fixed Start Date/Time=,",
            "Is Critical Boundary=False", "Critical Boundary Flow=",
            f"Boundary Location={river},{reach},{0:<8}{blank}", f"Friction Slope={S},0"]
    plan = ["Plan Title=Constant flow", "Program Version=7.00", "Short Identifier=Constant",
            "Simulation Date=01JAN2000,0000,01JAN2000,1200", "Geom File=g01", "Flow File=u01", "Subcritical Flow",
            "Computation Interval=1MIN", "Output Interval=1HOUR", "Instantaneous Interval=1HOUR",
            "Mapping Interval=1HOUR", "Run HTab=-1 ", "Run UNet=-1 ", "Run Sediment= 0 ", "Run PostProcess=-1 ",
            "Run WQNet= 0 ", "UNET Theta= 1 ", "UNET Theta Warmup= 1 ", "UNET ZTol= 0.02 "]
    prj = ["Proj Title=Channel", "Current Plan=p01", "Default Exp/Contr=0.3,0.1", "English Units", "Geom File=g01",
           "Unsteady File=u01", "Plan File=p01"]
    for ext, lines in (("g01", geom), ("u01", flow), ("p01", plan), ("prj", prj)):
        (folder / f"Channel.{ext}").write_bytes(("\r\n".join(lines) + "\r\n").encode("ascii"))


def with_server(root, steps):
    async def go():
        env = {**os.environ, "HECRAS_MCP_ROOT": str(root), "HECRAS_EXE": str(RAS)}
        params = StdioServerParameters(command=sys.executable, args=["-m", "hecras_mcp.server"], env=env)
        async with stdio_client(params) as (r, w), ClientSession(r, w) as client:
            await client.initialize()

            async def call(name, **args):
                return json.loads((await client.call_tool(name, args)).content[0].text)
            await steps(client, call)
    asyncio.run(go())


def test_guard_rules(tmp_path):
    root = tmp_path / "root"
    write_project(root / "chan")
    write_project(tmp_path / "issued")
    (root / "keep").mkdir()
    (root / "keep" / "important.txt").write_text("x")
    before = {p: p.read_bytes() for p in tmp_path.rglob("*") if p.is_file()}

    async def steps(client, call):
        tools = (await client.list_tools()).tools
        assert len(tools) == 10
        assert not any({"ras_exe", "overwrite", "accept_tcu"} & set(t.input_schema["properties"]) for t in tools)
        issued = str(tmp_path / "issued")
        for name, args, message in [
            ("ras_run", dict(project="chan", plan="01", run_dir="keep"), "already exists"),
            ("ras_run", dict(project="chan", plan="01", overwrite=True), "not allowed"),
            ("ras_run", dict(project="chan", plan="01", accept_tcu=True), "not allowed"),
            ("ras_run", dict(project="chan", plan="01", ras_exe="x.exe"), "not allowed"),
            ("ras_run", dict(project=issued, plan="01"), "outside"),
            ("ras_run", dict(project="chan", plan="01", run_dir="../new"), "outside"),
            ("ras_plan_set", dict(project=issued, plan="01", title="x"), "outside"),
            ("ras_flow_set_hydrograph", dict(project=issued, plan="01", multiplier=2), "outside"),
            ("ras_project_copy", dict(project="chan", dest=str(tmp_path / "elsewhere")), "outside"),
            ("ras_plot", dict(hdf="chan/x.hdf", out_png="chan/Channel.g01"), "must end in"),
        ]:
            result = await call(name, **args)
            assert result["ok"] is False and message in result["error"], result
        assert before == {p: p.read_bytes() for p in tmp_path.rglob("*") if p.is_file()}

        copied = await call("ras_project_copy", project=issued, dest="copied")
        assert copied["ok"] and (root / "copied" / "Channel.prj").is_file()
        edit = await call("ras_plan_set", project="copied", plan="01", title="Changed")
        assert edit["ok"], edit
        assert "Plan Title=Constant flow" in (Path(edit["backup"]) / "Channel.p01").read_text()
        assert "Plan Title=Changed" in (root / "copied" / "Channel.p01").read_text()
        assert all(p.read_bytes() == b for p, b in before.items() if "issued" in p.parts)
    with_server(root, steps)


@pytest.mark.skipif(not RAS.is_file(), reason="HEC-RAS is not installed")
def test_uniform_channel_matches_manning(tmp_path):
    root = tmp_path / "root"
    write_project(root / "chan")

    async def steps(_client, call):
        info = await call("ras_project_info", project="chan", plan="01")
        assert info["ok"], info
        assert (await call("ras_project_copy", project="chan", dest="more"))["ok"]
        edit = await call("ras_flow_set_hydrograph", project="more", plan="01", boundary_index=0, multiplier=1.5)
        assert edit["ok"], edit
        for project, q in (("chan", 1000), ("more", 1500)):
            run = await call("ras_run", project=project, plan="01", timeout_s=50)
            print(json.dumps(run, indent=1))
            assert run["usable"], run["reasons"]
            stage = await call("ras_results_timeseries", hdf=run["hdf"], kind="xsec", location="2500",
                               variable="water_surface")
            print(json.dumps(stage)[:1500])
            assert stage["ok"], stage
            last = stage["values"][-1]
            assert last - 102.5 == pytest.approx(normal_depth(q), abs=0.05)
    with_server(root, steps)

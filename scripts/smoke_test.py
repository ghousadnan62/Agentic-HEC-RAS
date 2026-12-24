"""Smoke test: discover tools in-process, then start the real MCP server over stdio and
list its tools through an MCP client (works with mcp 1.x and 2.x).

Run:  .venv\\Scripts\\python.exe scripts\\smoke_test.py
Exits nonzero if discovery or the stdio round-trip fails. Needs no HEC-RAS.
"""
import asyncio
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from hecras_mcp.registry import discover_tools  # noqa: E402

EXPECTED = {
    "ras_project_info", "ras_project_copy", "ras_plan_set", "ras_flow_set_hydrograph", "ras_run",
    "ras_results_summary", "ras_results_timeseries", "ras_results_compare", "ras_plot", "ras_manifest_write",
}


async def _stdio_roundtrip() -> set:
    from mcp.client.session import ClientSession
    from mcp.client.stdio import StdioServerParameters, stdio_client

    import tempfile
    env = {**os.environ, "HECRAS_MCP_ROOT": tempfile.gettempdir()}  # the server only works inside this folder
    params = StdioServerParameters(command=sys.executable, args=["-m", "hecras_mcp.server"], cwd=ROOT, env=env)
    async with stdio_client(params) as (read, write):
        async with ClientSession(read, write) as session:
            await session.initialize()
            listed = await session.list_tools()
            names = {t.name for t in listed.tools}
            # one cheap live call: manifest write into a temp file
            out = os.path.join(tempfile.gettempdir(), "hecras_mcp_smoke_manifest.json")
            res = await session.call_tool("ras_manifest_write", {"out_json": out, "case": "smoke", "notes": "smoke test"})
            text = res.content[0].text if getattr(res, "content", None) else ""
            if '"ok": true' not in text:
                raise RuntimeError(f"ras_manifest_write over stdio failed: {text[:300]}")
            return names


def main() -> int:
    tools = {t.name for t in discover_tools()}
    print("discovered tools:", ", ".join(sorted(tools)))
    missing = EXPECTED - tools
    if missing:
        print("MISSING tools:", missing)
        return 1
    try:
        names = asyncio.run(_stdio_roundtrip())
    except Exception as exc:  # noqa: BLE001
        print(f"stdio round-trip FAILED: {type(exc).__name__}: {exc}")
        return 1
    if names != tools:
        print("stdio server lists a different tool set:", names ^ tools)
        return 1
    print(f"stdio round-trip OK ({len(names)} tools listed, ras_manifest_write called)")
    print("SMOKE OK")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

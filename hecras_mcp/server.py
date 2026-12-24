"""Single MCP server for HEC-RAS. Exposes auto-discovered tools over stdio.

Run:  python -m hecras_mcp.server        (venv python; cwd anywhere)

Works with both the ``mcp`` 1.x decorator API and the 2.x ``add_request_handler``
API. Tool handlers are plain functions returning JSON-able dicts; every failure is
coerced to the same ``{ok: false, error: ...}`` shape so agents see one contract.
"""
from __future__ import annotations

import asyncio
import json
import sys

import mcp.types as types
from mcp.server import Server
from mcp.server.stdio import stdio_server

from . import guard
from .registry import discover_tools

_TOOLS = {t.name: t for t in discover_tools()}

server = Server("hec-ras")


def _safe_invoke(tool, arguments: dict | None) -> dict:
    """Run a tool handler, coercing any failure to the ``{ok:false}`` shape the
    handlers already use for logic errors, so the agent sees one failure shape."""
    try:
        safe, extra = guard.check(tool.name, arguments or {})
        return {**tool.handler(safe), **extra}
    except Exception as exc:  # noqa: BLE001 - deliberately broad: it is the contract
        return {"ok": False, "error": f"{type(exc).__name__}: {exc}"}


def _tool_specs() -> list[types.Tool]:
    return [
        types.Tool(name=t.name, description=t.description + guard.NOTE,
                   inputSchema=guard.public_schema(t.input_schema))
        for t in _TOOLS.values()
    ]


async def _dispatch(name: str, arguments: dict | None) -> str:
    tool = _TOOLS.get(name)
    if tool is None:
        result = {"ok": False, "error": f"Unknown tool: {name}"}
    else:
        # handlers may block for minutes (Ras.exe run) - keep them off the event loop
        result = await asyncio.to_thread(_safe_invoke, tool, arguments)
    return json.dumps(result, ensure_ascii=False, default=str, indent=2)


if hasattr(server, "list_tools"):  # mcp 1.x decorator API
    @server.list_tools()
    async def _list_tools() -> list[types.Tool]:
        return _tool_specs()

    @server.call_tool()
    async def _call_tool(name: str, arguments: dict | None) -> list[types.TextContent]:
        return [types.TextContent(type="text", text=await _dispatch(name, arguments))]

else:  # mcp 2.x low-level API
    async def _on_list_tools(_ctx, _params):
        return types.ListToolsResult(tools=_tool_specs())

    async def _on_call_tool(_ctx, params):
        text = await _dispatch(params.name, params.arguments or {})
        return types.CallToolResult(content=[types.TextContent(type="text", text=text)])

    server.add_request_handler("tools/list", types.PaginatedRequestParams, _on_list_tools)
    server.add_request_handler("tools/call", types.CallToolRequestParams, _on_call_tool)


async def _main() -> None:
    async with stdio_server() as (read, write):
        # stdout is the MCP wire: send any stray print() from tools / ras-commander to stderr
        sys.stdout = sys.stderr
        await server.run(read, write, server.create_initialization_options())


def run() -> None:
    asyncio.run(_main())


if __name__ == "__main__":
    run()

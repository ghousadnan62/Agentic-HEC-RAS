"""CLI to invoke one HEC-RAS MCP tool by name (for agents / testing, no MCP client needed).

Usage:
  python scripts/call_tool.py --list
  python scripts/call_tool.py <tool_name> '<json-args>'
  python scripts/call_tool.py <tool_name> @args.json
Examples:
  python scripts/call_tool.py ras_project_info "{\"project\": \"C:/models/Muncie\", \"plan\": \"03\"}"
  python scripts/call_tool.py ras_results_summary "{\"hdf\": \"C:/models/Muncie/Muncie.p03.hdf\"}"
"""
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from hecras_mcp.registry import discover_tools  # noqa: E402


def main() -> int:
    tools = {t.name: t for t in discover_tools()}

    if len(sys.argv) < 2 or sys.argv[1] in ("--list", "-l"):
        for t in tools.values():
            req = t.input_schema.get("required", [])
            print(f"{t.name:26} required={req}")
            print(f"  {t.description}")
        return 0

    name = sys.argv[1]
    raw = sys.argv[2] if len(sys.argv) > 2 else "{}"
    try:
        if raw.startswith("@"):
            with open(raw[1:], encoding="utf-8") as fh:
                args = json.load(fh)
        else:
            args = json.loads(raw)
    except (json.JSONDecodeError, OSError) as exc:
        print(json.dumps({"ok": False, "error": f"bad JSON args: {exc}"}))
        return 2
    if name not in tools:
        print(json.dumps({"ok": False, "error": f"unknown tool {name!r}; try --list"}))
        return 2

    result = tools[name].handler(args)
    print(json.dumps(result, ensure_ascii=False, default=str, indent=2))
    return 0 if result.get("ok", True) else 1


if __name__ == "__main__":
    raise SystemExit(main())

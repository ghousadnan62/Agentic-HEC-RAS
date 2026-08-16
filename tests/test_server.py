"""The server must give every failure the same {ok:false} shape the skills expect."""
from hecras_mcp._types import ToolDef
from hecras_mcp.server import _safe_invoke, _tool_specs


def _tool(handler):
    return ToolDef(name="t", description="d",
                   input_schema={"type": "object", "properties": {}}, handler=handler)


def test_passes_through_a_normal_result():
    out = _safe_invoke(_tool(lambda a: {"ok": True, "v": a.get("x")}), {"x": 1})
    assert out == {"ok": True, "v": 1}


def test_coerces_an_exception_to_ok_false():
    def boom(_):
        raise RuntimeError("Ras.exe returned exit code 1")

    out = _safe_invoke(_tool(boom), {})
    assert out["ok"] is False
    assert out["error"].startswith("RuntimeError") and "exit code" in out["error"]


def test_handles_none_arguments():
    out = _safe_invoke(_tool(lambda a: {"ok": True, "n": len(a)}), None)
    assert out == {"ok": True, "n": 0}


def test_tool_specs_expose_every_tool_with_a_schema():
    specs = _tool_specs()
    assert len(specs) >= 10
    for s in specs:
        dumped = s.model_dump(by_alias=True)
        assert dumped["name"].startswith("ras_")
        assert dumped.get("inputSchema", dumped.get("input_schema"))["type"] == "object"

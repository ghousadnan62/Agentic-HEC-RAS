"""The auto-discovery registry must surface exactly the expected tools with valid schemas.

Discovery imports the ``tools/`` modules; ras-commander / h5py are only imported lazily
inside handlers, so this stays cheap and HEC-RAS-free.
"""
from hecras_mcp.registry import discover_tools

EXPECTED = {
    "ras_project_info",
    "ras_project_copy",
    "ras_plan_set",
    "ras_flow_set_hydrograph",
    "ras_run",
    "ras_results_summary",
    "ras_results_timeseries",
    "ras_results_compare",
    "ras_plot",
    "ras_manifest_write",
}


def test_discovers_exactly_the_expected_tools():
    assert {t.name for t in discover_tools()} == EXPECTED


def test_tool_names_are_unique():
    names = [t.name for t in discover_tools()]
    assert len(names) == len(set(names))


def test_every_tool_has_a_valid_input_schema():
    for t in discover_tools():
        assert t.description.strip(), f"{t.name} has no description"
        schema = t.input_schema
        assert schema.get("type") == "object", f"{t.name} schema is not an object"
        assert "properties" in schema, f"{t.name} schema has no properties"
        for req in schema.get("required", []):
            assert req in schema["properties"], f"{t.name} requires undefined field {req!r}"

import pytest


@pytest.fixture(autouse=True)
def allowed_folder(tmp_path_factory, monkeypatch):
    """The local safety rules (hecras_mcp/guard.py) need an allowed folder."""
    monkeypatch.setenv("HECRAS_MCP_ROOT", str(tmp_path_factory.mktemp("allowed")))

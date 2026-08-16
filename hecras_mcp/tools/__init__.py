"""Tool definitions. Each module exposes ``get_tools() -> list[ToolDef]``.

Tools are thin: they declare a name + JSON input schema and call ras-commander /
h5py through ``hecras_mcp.rasapi`` and ``hecras_mcp.hdf``. Drop a new module here
to add tools — the registry discovers it automatically.
"""

"""Agentic HEC-RAS — one MCP server exposing HEC-RAS tools (project / plan / flow / run / results / plot / audit).

Layering (skill orchestrates tool):

    agent
      -> reads  skills/<name>/SKILL.md      (playbooks: when/how — the ORCHESTRATION)
      -> calls  MCP tools (this server)      (deterministic hands, JSON in / JSON out)
      -> uses   ras-commander + h5py         (Ras.exe -c headless runs, .p##/.u## edits, HDF results)

HEC-RAS itself is only needed by ``ras_run`` (and to preprocess geometry). Reading
results, comparing, plotting and writing manifests work on any machine that has the
``.p##.hdf`` files.
"""

__version__ = "0.1.0"

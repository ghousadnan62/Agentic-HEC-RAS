"""Local safety rules, added to the upstream project. Every tool call passes through ``check``.

- Only files inside HECRAS_MCP_ROOT are touched. ``ras_project_copy`` may read from elsewhere.
- Nothing that exists is replaced: copies and runs need a new folder.
- HEC-RAS's terms of use are never accepted on the user's behalf.
- The Ras.exe path comes from the configuration, not from a tool call.
- Project text files are backed up before each edit or in-place run.
"""
from __future__ import annotations

import os
import re
import shutil
from datetime import datetime
from pathlib import Path

BACKUP_DIR = "_ras_mcp_backups"
BLOCKED_ARGS = ("ras_exe", "overwrite", "accept_tcu")
PATH_ARGS = ("project", "dest", "run_dir", "hdf", "hdf_a", "hdf_b", "out_png", "out_json")
PATH_LISTS = ("hdfs", "inputs", "results", "figures")
NEW_FOLDERS = ("dest", "run_dir")
OUTPUTS = {"out_png": ".png", "out_json": ".json"}
MODEL_FILE = re.compile(r"\.(prj|rasmap|[gpufqs]\d\d)$", re.I)
NOTE = (" LOCAL RULES: paths must be inside the allowed folder (only the source of ras_project_copy may be outside); "
        "dest and run_dir must be new folders; model text files are backed up before edits.")


def root() -> Path:
    value = os.environ.get("HECRAS_MCP_ROOT", "").strip()
    if not value or not Path(value).is_dir():
        raise ValueError("HECRAS_MCP_ROOT must be set to the folder that holds your HEC-RAS working copies")
    return Path(value).resolve()


def _inside(value: str, base: Path) -> Path:
    path = (base / value).resolve()  # an absolute value replaces base, and is checked below
    if path == base or not path.is_relative_to(base):
        raise ValueError(f"'{value}' is outside the allowed folder {base}")
    return path


def _backup(project: Path, base: Path) -> str:
    folder = project.parent if project.is_file() else project
    target = base / BACKUP_DIR / folder.relative_to(base) / datetime.now().strftime("%Y%m%d-%H%M%S-%f")
    target.mkdir(parents=True)
    for p in folder.iterdir():
        if p.is_file() and MODEL_FILE.search(p.name):
            shutil.copy2(p, target / p.name)
    return str(target)


def check(name: str, arguments: dict) -> tuple[dict, dict]:
    """Return safe arguments and extra fields for the result, or raise ValueError."""
    args = dict(arguments)
    for key in BLOCKED_ARGS:
        if key in args:
            raise ValueError(f"'{key}' is not allowed by the local safety rules")
    base = root()
    for key in PATH_ARGS:
        if args.get(key) is None:
            continue
        if name == "ras_project_copy" and key == "project":
            args[key] = str((base / str(args[key])).resolve())
            continue
        path = _inside(str(args[key]), base)
        if key in NEW_FOLDERS and path.exists():
            raise ValueError(f"{path} already exists; give a new folder name")
        if key in OUTPUTS and path.suffix.lower() != OUTPUTS[key]:
            raise ValueError(f"{key} must end in {OUTPUTS[key]}")
        args[key] = str(path)
    for key in PATH_LISTS:
        if isinstance(args.get(key), list):
            args[key] = [str(_inside(str(v), base)) for v in args[key]]
    extra: dict = {}
    if name in ("ras_plan_set", "ras_flow_set_hydrograph") or (name == "ras_run" and not args.get("run_dir")):
        extra["backup"] = _backup(Path(args["project"]), base)
    if name == "ras_run":
        args["overwrite"] = False
        args["accept_tcu"] = False
    return args, extra


def public_schema(schema: dict) -> dict:
    """The tool's schema without the blocked arguments."""
    return {**schema, "properties": {k: v for k, v in schema["properties"].items() if k not in BLOCKED_ARGS}}

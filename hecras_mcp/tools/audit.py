"""Provenance manifest tool (pure Python, no HEC-RAS needed)."""
import json
from pathlib import Path

from .._types import ToolDef
from ..contracts import manifest as mf


def _write_manifest(a: dict) -> dict:
    try:
        from importlib.metadata import version
        pkg_version = version("hecras-mcp")
    except Exception:  # noqa: BLE001
        pkg_version = None
    doc = mf.build_manifest(
        case=a.get("case"), project=a.get("project"), plan=a.get("plan"), inputs=a.get("inputs"),
        results=a.get("results"), figures=a.get("figures"), run=a.get("run"),
        edits=a.get("edits"), tool_calls=a.get("tool_calls"), notes=a.get("notes"),
        version=pkg_version,
    )
    out = Path(a["out_json"])
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(doc, indent=2, default=str), encoding="utf-8")
    missing = mf.missing_files(doc)
    return {"ok": True, "manifest": str(out), "missing_files": missing,
            "n_files": len(doc["inputs"]) + len(doc["results"]) + len(doc["figures"]) + (1 if doc["project"] else 0),
            "run_status": doc["run"].get("status"), "created_utc": doc["created_utc"]}


def get_tools():
    return [
        ToolDef(
            name="ras_manifest_write",
            description=(
                "Write a provenance manifest (JSON) for one modelling step: the project .prj + input + result "
                "(.p##.hdf) + figure files each with a sha256, the ras_run QA status, the edits made "
                "(ras_plan_set / ras_flow_set_hydrograph returns), the tool calls, and free notes. Call it at "
                "the end of a run so the run can be audited or re-compared later. Reports any referenced file "
                "that is missing. No HEC-RAS needed."
            ),
            input_schema={
                "type": "object",
                "properties": {
                    "out_json": {"type": "string", "description": "Where to write the manifest (e.g. runs/<case>/manifest.json)."},
                    "case": {"type": "string", "description": "Short case name."},
                    "project": {"type": "string", "description": "The .prj that was run (the copy)."},
                    "plan": {"type": "string", "description": "Plan number that was run."},
                    "inputs": {"type": "array", "items": {"type": "string"}, "description": "Input files (.u##, .p##, rainfall CSV ...)."},
                    "results": {"type": "array", "items": {"type": "string"}, "description": "Result files (.p##.hdf) from ras_run."},
                    "figures": {"type": "array", "items": {"type": "string"}, "description": "PNG figures produced."},
                    "run": {"type": "object", "description": "The ras_run return value (its QA fields are kept)."},
                    "edits": {"type": "array", "items": {"type": "object"}, "description": "ras_plan_set / ras_flow_set_hydrograph returns."},
                    "tool_calls": {"type": "array", "items": {"type": "object"}, "description": "Ordered {tool, args, ok} records."},
                    "notes": {"type": "string", "description": "Free-text notes / the plain-language goal."},
                },
                "required": ["out_json"],
            },
            handler=_write_manifest,
        )
    ]

"""Parse and rewrite boundary-condition tables in HEC-RAS unsteady flow files (``.u##``).

File layout (HEC-RAS 5.x-7.x, text):

    Boundary Location=<river>,<reach>,<RS>,<DS RS>,<SA conn>,<SA / 2D area>,<pump>,<BC line>,<blank>
    Interval=1HOUR
    Flow Hydrograph= 65
       13500   14000   14500 ...          <- 8-char fixed-width fields, 10 per line, NO separators
    Flow Hydrograph QMult= 1.2            <- optional multiplier line (may be absent)
    ...next Boundary Location= ...

Values can touch (``1500014583.33``) so tables are sliced by width, never split
on whitespace. Rewriting a table updates the count line and re-flows the data
lines, so the new series may be longer or shorter than the old one.
Everything here is pure Python so it is unit-tested without HEC-RAS.
"""
from __future__ import annotations

import math
import re
from dataclasses import dataclass, field

WIDTH = 8
PER_LINE = 10

# table headers we know how to (re)write; order matters only for detection
TABLE_KINDS = (
    "Flow Hydrograph",
    "Stage Hydrograph",
    "Lateral Inflow Hydrograph",
    "Uniform Lateral Inflow",
    "Precipitation Hydrograph",
    "Gate Openings",
    "Rating Curve",
)
# lines that carry a single value we may want to report / edit for a boundary
_SCALAR_KEYS = ("Interval", "Flow Hydrograph QMult", "Friction Slope", "Flow Hydrograph Slope",
                "Use DSS", "DSS Path", "Use Fixed Start Time", "Fixed Start Date/Time", "Gate Name")
_LOC_FIELDS = ("river", "reach", "rs", "ds_rs", "sa_connection", "area", "pump_station", "bc_line", "blank")


@dataclass
class Boundary:
    index: int                    # 0-based order in the file
    line_start: int               # index of the 'Boundary Location=' line
    line_end: int                 # exclusive end (start of next boundary or EOF)
    river: str | None = None
    reach: str | None = None
    rs: str | None = None
    ds_rs: str | None = None
    area: str | None = None       # storage area / 2D flow area name
    bc_line: str | None = None    # 2D BC line name
    kind: str | None = None       # table kind, 'Normal Depth', 'Rating Curve', ... or None
    interval: str | None = None
    n_values: int = 0
    values: list[float] = field(default_factory=list)
    qmult: float | None = None
    scalars: dict = field(default_factory=dict)
    table_line: int | None = None  # index of the '<Kind>= N' line

    def label(self) -> str:
        if self.area or self.bc_line:
            return f"{self.area or ''}/{self.bc_line or ''}".strip("/")
        return f"{self.river or ''}/{self.reach or ''}/{self.rs or ''}".strip("/")

    def to_dict(self, include_values: bool = False) -> dict:
        d = {
            "index": self.index, "label": self.label(), "river": self.river, "reach": self.reach,
            "rs": self.rs, "ds_rs": self.ds_rs, "area": self.area, "bc_line": self.bc_line,
            "kind": self.kind, "interval": self.interval, "n_values": self.n_values,
            "qmult": self.qmult,
        }
        if self.values:
            d["peak"] = max(self.values)
            d["min"] = min(self.values)
            d["first"] = self.values[0]
            d["last"] = self.values[-1]
        if include_values:
            d["values"] = list(self.values)
        for k in ("Friction Slope", "Use DSS", "DSS Path", "Gate Name"):
            if k in self.scalars:
                d[k.lower().replace(" ", "_")] = self.scalars[k]
        return d


def _split_location(text: str) -> dict:
    parts = [p.strip() for p in text.split(",")]
    parts += [""] * (len(_LOC_FIELDS) - len(parts))
    return {k: (v or None) for k, v in zip(_LOC_FIELDS, parts)}


def parse_fixed(lines: list[str]) -> list[float]:
    """Slice fixed-width numeric lines into floats (blank fields skipped)."""
    out: list[float] = []
    for ln in lines:
        s = ln.rstrip("\r\n")
        for i in range(0, len(s), WIDTH):
            tok = s[i:i + WIDTH].strip()
            if tok:
                out.append(float(tok))
    return out


def data_line_count(n: int) -> int:
    return math.ceil(n / PER_LINE) if n > 0 else 0


def parse_boundaries(text: str) -> list[Boundary]:
    lines = text.splitlines()
    starts = [i for i, ln in enumerate(lines) if ln.startswith("Boundary Location=")]
    bcs: list[Boundary] = []
    for k, s in enumerate(starts):
        e = starts[k + 1] if k + 1 < len(starts) else len(lines)
        loc = _split_location(lines[s][len("Boundary Location="):])
        bc = Boundary(index=k, line_start=s, line_end=e, river=loc["river"], reach=loc["reach"],
                      rs=loc["rs"], ds_rs=loc["ds_rs"], area=loc["area"], bc_line=loc["bc_line"])
        i = s + 1
        while i < e:
            ln = lines[i]
            key, _, val = ln.partition("=")
            key = key.strip()
            if key in TABLE_KINDS:
                n = int(val.strip() or 0)
                bc.kind, bc.n_values, bc.table_line = key, n, i
                nl = data_line_count(n)
                bc.values = parse_fixed(lines[i + 1:i + 1 + nl])[:n]
                i += 1 + nl
                continue
            if key in _SCALAR_KEYS:
                bc.scalars[key] = val.strip()
                if key == "Interval":
                    bc.interval = val.strip()
                elif key == "Flow Hydrograph QMult":
                    try:
                        bc.qmult = float(val)
                    except ValueError:
                        bc.qmult = None
                elif key == "Friction Slope" and bc.kind is None:
                    bc.kind = "Normal Depth"
            i += 1
        bcs.append(bc)
    return bcs


def match_boundary(bcs: list[Boundary], *, index: int | None = None, river: str | None = None,
                   reach: str | None = None, rs: str | None = None, area: str | None = None,
                   bc_line: str | None = None, kind: str | None = None) -> Boundary:
    """Exactly one boundary matching the given (case-insensitive, stripped) fields, or raise."""
    if index is not None:
        for b in bcs:
            if b.index == int(index):
                return b
        raise ValueError(f"no boundary with index {index}; file has {len(bcs)} boundaries")

    def eq(a, b):
        return (a or "").strip().lower() == (b or "").strip().lower()

    def near(a, b):  # river stations: '15696.24' vs '15696.240' / 15696.24
        try:
            return abs(float(a) - float(b)) < 1e-6
        except (TypeError, ValueError):
            return eq(a, b)

    hits = []
    for b in bcs:
        if river is not None and not eq(b.river, river):
            continue
        if reach is not None and not eq(b.reach, reach):
            continue
        if rs is not None and not near(b.rs, rs):
            continue
        if area is not None and not eq(b.area, area):
            continue
        if bc_line is not None and not eq(b.bc_line, bc_line):
            continue
        if kind is not None and not eq(b.kind, kind):
            continue
        hits.append(b)
    if len(hits) == 1:
        return hits[0]
    labels = [f"#{b.index} {b.label()} [{b.kind}]" for b in bcs]
    if not hits:
        raise ValueError(f"no boundary matches; boundaries in file: {labels}")
    raise ValueError(f"{len(hits)} boundaries match, be more specific: {[f'#{b.index} {b.label()}' for b in hits]}")


def fmt_value(v: float) -> str:
    """One 8-char right-justified field the way HEC-RAS writes it (never wider than 8)."""
    if v is None or not math.isfinite(float(v)):
        raise ValueError("hydrograph values must be finite numbers")
    v = float(v)
    if v.is_integer() and abs(v) < 1e8:
        return f"{int(v):{WIDTH}d}"
    best = None
    for ndp in range(0, 7):  # fewest decimals that reproduce the value to 1e-6 relative
        s = f"{v:.{ndp}f}"
        if len(s) > WIDTH:
            break
        best = s
        if abs(float(s) - v) <= max(1e-9, abs(v) * 1e-6):
            break
    if best is None:
        for fmt in ("{:.3g}", "{:.2g}"):
            s = fmt.format(v)
            if len(s) <= WIDTH:
                best = s
                break
    if best is None:
        raise ValueError(f"value {v!r} does not fit an {WIDTH}-character HEC-RAS field")
    return best.rjust(WIDTH)


def format_fixed(values: list[float]) -> list[str]:
    """Values -> fixed-width data lines (10 per line, no trailing newline)."""
    lines = []
    for i in range(0, len(values), PER_LINE):
        lines.append("".join(fmt_value(v) for v in values[i:i + PER_LINE]))
    return lines


def set_table(text: str, bc: Boundary, values: list[float] | None = None, *,
              multiplier: float | None = None, interval: str | None = None,
              qmult: float | None = None, kind: str | None = None) -> tuple[str, dict]:
    """Return ``(new_text, summary)`` with the boundary's table replaced.

    - ``values``: the new series (any length; count line + data lines are rewritten)
    - ``multiplier``: scale the EXISTING values in place (mutually exclusive with values)
    - ``interval``: new ``Interval=`` string (e.g. '15MIN'); must already exist for the boundary
    - ``qmult``: write/update ``Flow Hydrograph QMult=`` (HEC-RAS flow multiplier) — leaves the
      table values as they are, HEC-RAS applies it at run time
    - ``kind``: table header when the boundary has no table yet (e.g. 'Flow Hydrograph')
    """
    if values is not None and multiplier is not None:
        raise ValueError("give either values or multiplier, not both")
    lines = text.splitlines()
    nl_char = "\r\n" if "\r\n" in text else "\n"
    old_values = list(bc.values)
    table_kind = bc.kind if bc.kind in TABLE_KINDS else kind
    summary = {"boundary": bc.label(), "index": bc.index, "kind": table_kind,
               "old_n": len(old_values), "old_peak": max(old_values) if old_values else None}

    if multiplier is not None:
        if not old_values:
            raise ValueError("boundary has no table to scale")
        values = [v * float(multiplier) for v in old_values]
        summary["multiplier"] = float(multiplier)

    if values is not None:
        vals = [float(v) for v in values]
        if not vals:
            raise ValueError("values must not be empty")
        if table_kind is None:
            raise ValueError("boundary has no table; pass kind='Flow Hydrograph' (or another table kind)")
        new_block = [f"{table_kind}= {len(vals)} "] + format_fixed(vals)
        if bc.table_line is not None:
            old_len = 1 + data_line_count(bc.n_values)
            lines[bc.table_line:bc.table_line + old_len] = new_block
        else:  # no table yet: insert right after Interval= (or after the location line)
            at = bc.line_start + 1
            for i in range(bc.line_start + 1, bc.line_end):
                if lines[i].startswith("Interval="):
                    at = i + 1
                    break
            lines[at:at] = new_block
        summary.update({"new_n": len(vals), "new_peak": max(vals)})

    trailing = nl_char if text.endswith(("\n", "\r")) else ""

    def join(ls: list[str]) -> str:
        return nl_char.join(ls) + trailing

    # each scalar edit re-parses first, so line numbers are always current
    text2 = join(lines)
    if interval is not None:
        lines = text2.splitlines()
        bc2 = parse_boundaries(text2)[bc.index]
        _set_scalar(lines, bc2, "Interval", str(interval).upper(), insert_after=bc2.line_start)
        summary["interval"] = str(interval).upper()
        text2 = join(lines)
    if qmult is not None:
        lines = text2.splitlines()
        bc2 = parse_boundaries(text2)[bc.index]
        if bc2.table_line is not None:
            anchor = bc2.table_line + data_line_count(bc2.n_values)  # last data line
        else:
            anchor = bc2.line_start
        _set_scalar(lines, bc2, "Flow Hydrograph QMult", f" {float(qmult):g} ", insert_after=anchor)
        summary["qmult"] = float(qmult)
        text2 = join(lines)
    return text2, summary


def _set_scalar(lines: list[str], bc: Boundary, key: str, value: str, *, insert_after: int) -> None:
    """Update ``key=`` inside the boundary block, or insert it right after line ``insert_after``."""
    for i in range(bc.line_start, min(bc.line_end, len(lines))):
        if lines[i].startswith(key + "="):
            lines[i] = f"{key}={value}"
            return
    lines.insert(min(insert_after + 1, len(lines)), f"{key}={value}")


_FLOW_TITLE = re.compile(r"^Flow Title=(.*)$", re.M)


def flow_title(text: str) -> str | None:
    m = _FLOW_TITLE.search(text)
    return m.group(1).strip() if m else None

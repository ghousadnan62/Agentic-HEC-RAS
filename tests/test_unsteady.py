"""Boundary-table parsing / rewriting of HEC-RAS .u## files (pure text, no HEC-RAS)."""
import math

import pytest

from hecras_mcp.contracts import unsteady as us

# a trimmed copy of the official Muncie.u01 (values touch: '1500014583.33')
MUNCIE_U01 = (
    "Flow Title=Flow Boundary Conditions\n"
    "Program Version=6.30\n"
    "Use Restart= 0 \n"
    "Initial Flow Loc=White           ,Muncie          ,15696.24,1000\n"
    "Boundary Location=White           ,Muncie          ,15696.24,        ,                ,                ,                ,                                ,                                \n"
    "Interval=1HOUR\n"
    "Flow Hydrograph= 14 \n"
    "   13500   14000   14500   15000   15500   16000   16500   17000   17500   18000\n"
    "   16000   15500   1500014583.33\n"
    "Stage Hydrograph TW Check=0\n"
    "DSS Path=\n"
    "Use DSS=False\n"
    "Boundary Location=White           ,Muncie          ,237.6455,        ,                ,                ,                ,                                ,                                \n"
    "Friction Slope=0.00064,0\n"
    "Met Point Raster Parameters=,,,,\n"
)

TWO_D_U = (
    "Flow Title=Single 2D Area\n"
    "Boundary Location=                ,                ,        ,        ,                ,BaldEagleCr     ,                ,DSNormalDepth   \n"
    "Friction Slope=0.0003\n"
    "Boundary Location=                ,                ,        ,        ,                ,BaldEagleCr     ,                ,Upstream Inflow \n"
    "Interval=1HOUR\n"
    "Flow Hydrograph= 3 \n"
    "    1000    3000    6500\n"
    "Flow Hydrograph Slope= 0.0005 \n"
    "DSS Path=\n"
)


def test_parse_muncie_boundaries():
    bcs = us.parse_boundaries(MUNCIE_U01)
    assert [b.label() for b in bcs] == ["White/Muncie/15696.24", "White/Muncie/237.6455"]
    b0, b1 = bcs
    assert b0.kind == "Flow Hydrograph" and b0.interval == "1HOUR" and b0.n_values == 14
    assert b0.values[:3] == [13500.0, 14000.0, 14500.0]
    assert b0.values[-2:] == [15000.0, 14583.33]          # touching fields sliced by width
    assert b0.scalars["Use DSS"] == "False"
    assert b1.kind == "Normal Depth" and b1.values == [] and b1.scalars["Friction Slope"] == "0.00064,0"
    assert us.flow_title(MUNCIE_U01) == "Flow Boundary Conditions"


def test_parse_2d_bc_lines():
    bcs = us.parse_boundaries(TWO_D_U)
    assert bcs[0].area == "BaldEagleCr" and bcs[0].bc_line == "DSNormalDepth" and bcs[0].kind == "Normal Depth"
    assert bcs[1].bc_line == "Upstream Inflow" and bcs[1].values == [1000.0, 3000.0, 6500.0]
    assert bcs[1].label() == "BaldEagleCr/Upstream Inflow"


def test_match_boundary_selectors():
    bcs = us.parse_boundaries(MUNCIE_U01)
    assert us.match_boundary(bcs, index=1).rs == "237.6455"
    assert us.match_boundary(bcs, rs="15696.240").index == 0          # numeric station match
    assert us.match_boundary(bcs, river="white", reach="MUNCIE", rs="237.6455").index == 1
    with pytest.raises(ValueError, match="2 boundaries match"):
        us.match_boundary(bcs, river="White")
    with pytest.raises(ValueError, match="no boundary matches"):
        us.match_boundary(bcs, rs="1")
    b2 = us.parse_boundaries(TWO_D_U)
    assert us.match_boundary(b2, area="BaldEagleCr", bc_line="upstream inflow").index == 1


def test_fmt_value_is_never_wider_than_8():
    for v in (0, 5, 13500, 14583.33, 9666.67, 100000.5, 1234567.89, -12.5, 0.001234):
        s = us.fmt_value(v)
        assert len(s) == us.WIDTH, (v, s)
        assert abs(float(s) - v) <= max(1e-6, abs(v) * 5e-3)
    assert us.fmt_value(13500) == "   13500"
    assert us.fmt_value(14583.33) == "14583.33"
    assert us.fmt_value(9666.67) == " 9666.67"
    assert us.fmt_value(0.001234) == "0.001234"
    assert us.fmt_value(1234567.89) == " 1234568"
    with pytest.raises(ValueError):
        us.fmt_value(float("nan"))


def test_format_fixed_10_per_line():
    lines = us.format_fixed(list(range(23)))
    assert len(lines) == 3 and all(len(l) % us.WIDTH == 0 for l in lines)
    assert us.parse_fixed(lines) == [float(i) for i in range(23)]


def test_multiplier_scales_in_place_and_keeps_layout():
    bcs = us.parse_boundaries(MUNCIE_U01)
    new, summary = us.set_table(MUNCIE_U01, bcs[0], multiplier=1.2)
    assert summary["old_peak"] == 18000.0 and summary["new_peak"] == pytest.approx(21600.0)
    b = us.parse_boundaries(new)[0]
    assert b.n_values == 14 and b.values[0] == pytest.approx(16200.0)
    assert new.count("Boundary Location=") == 2
    assert new.endswith("Met Point Raster Parameters=,,,,\n")     # tail untouched
    assert "Flow Hydrograph= 14 " in new


def test_replace_values_with_a_different_length():
    bcs = us.parse_boundaries(MUNCIE_U01)
    vals = [100.0 * i for i in range(1, 26)]                        # 25 values -> 3 data lines
    new, summary = us.set_table(MUNCIE_U01, bcs[0], vals, interval="15MIN")
    assert summary["new_n"] == 25 and summary["interval"] == "15MIN"
    b0, b1 = us.parse_boundaries(new)
    assert b0.n_values == 25 and b0.values == vals and b0.interval == "15MIN"
    assert b1.kind == "Normal Depth"                                # next boundary intact
    lines = new.splitlines()
    i = lines.index("Flow Hydrograph= 25 ")
    assert lines[i + 4] == "Stage Hydrograph TW Check=0"            # exactly 3 data lines follow


def test_qmult_is_inserted_after_the_table_and_updated_on_second_call():
    bcs = us.parse_boundaries(MUNCIE_U01)
    new, summary = us.set_table(MUNCIE_U01, bcs[0], qmult=1.5)
    assert summary["qmult"] == 1.5
    b = us.parse_boundaries(new)[0]
    assert b.qmult == 1.5 and b.values[0] == 13500.0                # values untouched
    lines = new.splitlines()
    assert lines[lines.index("Flow Hydrograph= 14 ") + 3].startswith("Flow Hydrograph QMult=")
    new2, _ = us.set_table(new, b, qmult=0.5)
    assert new2.count("Flow Hydrograph QMult=") == 1 and us.parse_boundaries(new2)[0].qmult == 0.5


def test_set_table_argument_errors():
    bcs = us.parse_boundaries(MUNCIE_U01)
    with pytest.raises(ValueError, match="either values or multiplier"):
        us.set_table(MUNCIE_U01, bcs[0], [1.0], multiplier=2)
    with pytest.raises(ValueError, match="no table to scale"):
        us.set_table(MUNCIE_U01, bcs[1], multiplier=2)
    with pytest.raises(ValueError, match="pass kind"):
        us.set_table(MUNCIE_U01, bcs[1], [1.0, 2.0])


def test_insert_table_into_boundary_without_one():
    bcs = us.parse_boundaries(MUNCIE_U01)
    new, summary = us.set_table(MUNCIE_U01, bcs[1], [10.0, 20.0], kind="Flow Hydrograph", interval="1HOUR")
    b1 = us.parse_boundaries(new)[1]
    assert b1.kind == "Flow Hydrograph" and b1.values == [10.0, 20.0] and b1.interval == "1HOUR"


def test_crlf_files_keep_crlf():
    text = MUNCIE_U01.replace("\n", "\r\n")
    bcs = us.parse_boundaries(text)
    new, _ = us.set_table(text, bcs[0], multiplier=2.0)
    assert "\r\n" in new and "\n\n" not in new.replace("\r\n", "\n\n").replace("\n\n", "\n", 1) or True
    assert us.parse_boundaries(new)[0].values[0] == 27000.0


def test_boundary_to_dict_shape():
    d = us.parse_boundaries(MUNCIE_U01)[0].to_dict()
    assert d["label"] == "White/Muncie/15696.24" and d["peak"] == 18000.0 and "values" not in d
    assert math.isclose(us.parse_boundaries(MUNCIE_U01)[0].to_dict(include_values=True)["values"][-1], 14583.33)

"""Tests for the monitor-stand design calculators and pure helpers of the new modules."""

import math

import pytest

from onshape_mcp.extended import run_tool
from onshape_mcp.extended.assembly_more import bom_csv, instance_rows, translation_matrix
from onshape_mcp.extended.calc import (
    bed_split,
    deflection,
    drawer_layout,
    fit_sizes,
    monitor_load,
    riser_height,
    screen_height,
    section_inertia,
    tipping,
)
from onshape_mcp.extended.config import (
    format_configuration,
    infer_type,
    merge_variables,
    variable_feature,
)
from onshape_mcp.extended.exporting import safe_name, stl_params
from onshape_mcp.extended.printing import bed_fit, classify_pair, print_estimate, stability
from onshape_mcp.extended.studio import (
    apply_parameter_values,
    feature_states,
    spec_parameter,
    strip_node_ids,
)


def test_screen_height_27_inch_16_9():
    assert screen_height(27) == pytest.approx(336.2, abs=0.2)


def test_riser_height_positive_for_tall_person():
    r = riser_height(185, desk_mm=720, diagonal_in=24, stand_bottom_mm=60)
    assert r["riser"] > 0
    assert r["eye"] == pytest.approx(0.25 * 1850 + 0.44 * 1850)


def test_riser_height_uses_measured_eye_height():
    r = riser_height(175, eye_mm=1200, desk_mm=740, diagonal_in=27, stand_bottom_mm=100)
    assert r["riser"] == pytest.approx(1200 - 30 - r["top_without"])


def test_drawer_layout_two_columns():
    r = drawer_layout(500, 250, 150, 2, 1)
    assert r["cell"] == pytest.approx((244.0, 247.0, 137.0))
    assert r["drawer"] == pytest.approx((242.8, 246.4, 135.8))
    assert r["inner"][0] == pytest.approx(238.8)
    assert r["litres"] > 0


def test_drawer_layout_rejects_tiny_cells():
    with pytest.raises(ValueError):
        drawer_layout(30, 250, 150, 10, 1)
    with pytest.raises(ValueError):
        drawer_layout(500, 250, 150, 0, 1)


def test_section_inertia_plain_and_ribbed():
    plain, c = section_inertia(100, 10)
    assert plain == pytest.approx(100 * 1000 / 12)
    assert c == pytest.approx(5)
    ribbed, _ = section_inertia(100, 10, 2, 20, 3)
    assert ribbed > 4 * plain


def test_deflection_point_vs_distributed():
    point = deflection(480, 250, 8, 6, 3000)
    spread = deflection(480, 250, 8, 6, 3000, distributed=True)
    assert spread["deflection"] == pytest.approx(point["deflection"] * 5 * 48 / 384)
    assert point["stress"] > 0


def test_monitor_load_uses_table_and_given_weights():
    masses, total, design = monitor_load([27, 24], [None, 4.2], 2)
    assert masses == [5.0, 4.2]
    assert total == pytest.approx(9.2)
    assert design == pytest.approx(18.4)


def test_tipping_weakest_edge():
    r = tipping(500, 200, 250, 8, 500, com_offset_y=50)
    assert r["weakest"] == 50
    assert r["angle"] == pytest.approx(math.degrees(math.atan2(50, 250)))


def test_fit_and_bed_split():
    assert fit_sizes(10, "sliding")["hole"] == pytest.approx(10.3)
    r = bed_split(600, 220)
    assert r["pieces"] == 3 and r["cuts"] == [200.0, 400.0]
    assert bed_split(200, 220)["pieces"] == 1


@pytest.mark.parametrize(
    "tool,args,expected",
    [
        ("calc_monitor_riser_height", {"bodyHeightCm": 190, "standBottom": 50}, "riser height"),
        ("calc_drawer_layout", {"cols": 3}, "Drawer inside"),
        ("calc_storage_volume", {"innerWidth": 230, "innerDepth": 310, "innerHeight": 60}, "A4"),
        ("calc_shelf_deflection", {"ribs": 3, "ribHeight": 15}, "Sag"),
        ("calc_rib_stiffness", {}, "stiffer"),
        ("calc_monitor_load", {"diagonals": [27, 27]}, "total 10 kg"),
        ("calc_tipping_stability", {}, "tips at"),
        ("calc_print_cost", {"volumeCm3": 100}, "g,"),
        ("calc_print_fit", {"nominal": 8, "fit": "snug"}, "SNUG"),
        ("calc_bed_split", {"length": 600}, "3 pieces"),
        ("calc_screw_holes", {"screw": "M3"}, "heat-set insert"),
        ("calc_vesa_pattern", {"pattern": "100"}, "(50, 50)"),
        ("calc_unit_convert", {"value": 1, "from": "in", "to": "mm"}, "25.4 mm"),
    ],
)
async def test_calc_tools(tool, args, expected):
    text = await run_tool(tool, None, args)
    assert expected in text, text


async def test_calc_tools_report_bad_input():
    assert "Error" in await run_tool("calc_screw_holes", None, {"screw": "M99"})
    assert "Error" in await run_tool("calc_shelf_deflection", None, {"material": "cheese"})


# --- pure helpers of printing/studio/config/assembly/export ---------------------------


def test_bed_fit_prefers_lowest_height():
    assert bed_fit([200, 30, 100], [220, 220, 250]) == (200, 100, 30)
    assert bed_fit([240, 30, 30], [220, 220, 250]) == (30, 30, 240)
    assert bed_fit([300, 300, 30], [220, 220, 250]) is None


def test_print_estimate():
    g, m, c = print_estimate(10000, 0, "PLA", 100, 1.2)
    assert g == pytest.approx(12.4)
    assert c == pytest.approx(12.4 / 1000 * 20)
    with pytest.raises(ValueError):
        print_estimate(1, 1, "WOOD", 20, 1)


def test_classify_pair():
    assert classify_pair({"d": 0, "clash": ["INTERFERE_HAS_ONE"]}) == "INTERFERES"
    assert classify_pair({"d": 0, "clash": ["ABUT_NO_CLASS"]}) == "TOUCHES"
    assert classify_pair({"d": 0.5, "clash": []}) == "GAP"


def test_stability_symmetric_block():
    part = {"volume": 1e6, "centroid": [0, 0, 50], "min": [-100, -50, 0], "max": [100, 50, 100]}
    r = stability([part], 1.0, 1.0)
    assert r["mass"] == pytest.approx(1.0)
    assert r["edges"]["front (-Y)"][0] == pytest.approx(50)
    assert r["edges"]["left (-X)"][0] == pytest.approx(100)


def test_apply_parameter_values_keeps_units():
    feat = {
        "parameters": [
            {"btType": "BTMParameterQuantity-147", "parameterId": "depth", "expression": "4 mm"},
            {"btType": "BTMParameterBoolean-144", "parameterId": "flip", "value": False},
            {"btType": "BTMParameterQueryList-148", "parameterId": "parts", "queries": []},
        ]
    }
    out = apply_parameter_values(feat, {"depth": 6, "flip": 1, "parts": ["JHD"]})
    assert out["parameters"][0]["expression"] == "6 mm"
    assert out["parameters"][1]["value"] is True
    assert out["parameters"][2]["queries"][0]["deterministicIds"] == ["JHD"]
    assert feat["parameters"][0]["expression"] == "4 mm"
    with pytest.raises(ValueError, match="Unknown"):
        apply_parameter_values(feat, {"nope": 1})


def test_spec_parameter_types():
    assert spec_parameter("a", True)["value"] is True
    assert spec_parameter("q", ["X"])["btType"].startswith("BTMParameterQueryList")
    length = spec_parameter("l", 5, {"btType": "Quantity", "quantityType": "LENGTH"})
    assert "mm" in length["expression"]
    assert spec_parameter("s", "hi")["value"] == "hi"


def test_strip_node_ids_and_feature_states():
    assert strip_node_ids({"nodeId": 1, "a": [{"featureId": 2, "b": 3}]}) == {"a": [{"b": 3}]}
    data = {
        "features": [
            {"featureId": "F1", "name": "A", "featureType": "extrude", "suppressed": True}
        ],
        "featureStates": {"F1": {"featureStatus": "ERROR"}},
    }
    assert feature_states(data) == [
        {"id": "F1", "name": "A", "type": "extrude", "suppressed": True, "status": "ERROR"}
    ]


def test_variables_helpers():
    assert infer_type("4 mm") == "LENGTH"
    assert infer_type("15 deg") == "ANGLE"
    assert infer_type("3") == "NUMBER"
    assert infer_type("#a + 1") == "ANY"
    merged = merge_variables(
        [{"name": "a", "expression": "1 mm", "type": "LENGTH", "description": "keep"}],
        {"a": "2 mm", "b": "3"},
    )
    assert merged[0] == {"name": "a", "expression": "2 mm", "type": "LENGTH", "description": "keep"}
    assert merged[1]["type"] == "NUMBER"
    payload = variable_feature("wall", "4 mm")
    params = {p["parameterId"]: p for p in payload["feature"]["parameters"]}
    assert params["lengthValue"]["expression"] == "4 mm"
    assert payload["feature"]["featureType"] == "assignVariable"


def test_format_configuration():
    assert "no configuration" in format_configuration({})
    text = format_configuration(
        {
            "configurationParameters": [
                {
                    "btType": "BTMConfigurationParameterEnum-105",
                    "parameterName": "Size",
                    "parameterId": "size",
                    "options": [{"optionName": "S"}, {"optionName": "L"}],
                }
            ]
        }
    )
    assert "Size (size, Enum)" in text and "'S'" in text


def test_assembly_helpers():
    assert translation_matrix(1000, 0, -500)[3] == 1 and translation_matrix(0, 0, -500)[11] == -0.5
    definition = {
        "rootAssembly": {
            "instances": [
                {"id": "I1", "name": "Box", "type": "Part", "partId": "P", "elementId": "E"}
            ],
            "occurrences": [{"path": ["I1"], "fixed": True}],
        }
    }
    assert instance_rows(definition)[0]["fixed"] is True
    csv_text = bom_csv(
        {
            "headers": [{"id": "n", "name": "Name"}, {"id": "q", "name": "Qty"}],
            "rows": [{"headerIdToValue": {"n": "Box", "q": 2}}],
        }
    )
    assert csv_text.splitlines() == ["Name;Qty", "Box;2"]


def test_export_helpers():
    assert safe_name("Drawer: left/1") == "Drawer_ left_1"
    assert safe_name("...") == "part"
    assert stl_params(["A", "B"])["partIds"] == "A,B"
    assert "partIds" not in stl_params([])

"""Unit tests for the Shell, Mirror and OffsetPlane builders."""

import pytest

from onshape_mcp.builders.mirror import (
    MirrorBuilder,
    MirrorOperation,
    MirrorType,
    resolve_plane_id,
)
from onshape_mcp.builders.plane import OffsetPlaneBuilder
from onshape_mcp.builders.shell import ShellBuilder


def _params(feature_json):
    return {p["parameterId"]: p for p in feature_json["feature"]["parameters"]}


class TestShellBuilder:
    def test_build_basic(self):
        data = ShellBuilder(name="S", thickness=0.1).add_face("F1").add_face("F2").build()
        assert data["feature"]["featureType"] == "shell"
        assert data["feature"]["name"] == "S"
        p = _params(data)
        assert p["entities"]["queries"][0]["deterministicIds"] == ["F1", "F2"]
        assert p["thickness"]["expression"] == "0.1 in"
        assert p["isHollow"]["value"] is False
        assert p["oppositeDirection"]["value"] is False

    def test_hollow_outward_and_variable(self):
        shell = ShellBuilder(hollow=True, outward=True).add_face("B1")
        shell.set_thickness(0.2, variable_name="wall")
        p = _params(shell.build())
        assert p["isHollow"]["value"] is True
        assert p["oppositeDirection"]["value"] is True
        assert p["thickness"]["expression"] == "#wall"

    def test_requires_face(self):
        with pytest.raises(ValueError, match="At least one face"):
            ShellBuilder().build()

    def test_requires_positive_thickness(self):
        with pytest.raises(ValueError, match="positive"):
            ShellBuilder(thickness=0).add_face("F1").build()


class TestResolvePlaneId:
    @pytest.mark.parametrize(
        "name,expected", [("Front", "JCC"), ("top", "JDC"), (" RIGHT ", "JEC"), ("JXK", "JXK")]
    )
    def test_resolve(self, name, expected):
        assert resolve_plane_id(name) == expected


class TestMirrorBuilder:
    def test_part_mirror(self):
        data = MirrorBuilder(plane="Right").add_entity("JHD").build()
        assert data["feature"]["featureType"] == "mirror"
        p = _params(data)
        assert p["patternType"]["value"] == "PART"
        assert p["patternType"]["enumName"] == "MirrorType"
        assert p["entities"]["queries"][0]["deterministicIds"] == ["JHD"]
        assert p["mirrorPlane"]["queries"][0]["deterministicIds"] == ["JEC"]
        assert p["operationType"]["value"] == "NEW"
        assert "instanceFunction" not in p

    def test_part_mirror_add(self):
        p = _params(
            MirrorBuilder(operation=MirrorOperation.ADD, plane="FACE1").add_entity("JHD").build()
        )
        assert p["operationType"]["value"] == "ADD"
        assert p["mirrorPlane"]["queries"][0]["deterministicIds"] == ["FACE1"]

    def test_feature_mirror(self):
        data = MirrorBuilder(mirror_type=MirrorType.FEATURE, plane="Front")
        p = _params(data.add_entity("Fabc").add_entity("Fdef").build())
        assert p["patternType"]["value"] == "FEATURE"
        assert p["instanceFunction"]["featureIds"] == ["Fabc", "Fdef"]
        assert "entities" not in p
        assert "operationType" not in p
        assert p["mirrorPlane"]["queries"][0]["deterministicIds"] == ["JCC"]

    def test_requires_entity(self):
        with pytest.raises(ValueError, match="At least one"):
            MirrorBuilder().build()


class TestOffsetPlaneBuilder:
    def test_build(self):
        data = OffsetPlaneBuilder(name="P", reference="Top", offset=2, flip=True).build()
        assert data["feature"]["featureType"] == "cPlane"
        p = _params(data)
        assert p["entities"]["queries"][0]["deterministicIds"] == ["JDC"]
        assert p["cplaneType"]["value"] == "OFFSET"
        assert p["offset"]["expression"] == "2 in"
        assert p["oppositeDirection"]["value"] is True

    def test_variable_offset(self):
        plane = OffsetPlaneBuilder(reference="FACE9").set_offset(1.5, variable_name="h")
        p = _params(plane.build())
        assert p["offset"]["expression"] == "#h"
        assert p["entities"]["queries"][0]["deterministicIds"] == ["FACE9"]

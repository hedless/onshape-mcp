"""Construction plane feature builder for Onshape."""

from typing import Any, Dict, Optional

from .mirror import resolve_plane_id


class OffsetPlaneBuilder:
    """Builder for an Onshape construction plane offset from a plane or planar face."""

    def __init__(
        self,
        name: str = "Plane",
        reference: str = "Top",
        offset: float = 1.0,
        flip: bool = False,
    ):
        """Initialize offset plane builder.

        Args:
            name: Name of the plane feature
            reference: "Front", "Top", "Right" or a planar face deterministic ID
            offset: Offset distance in inches
            flip: Offset in the opposite direction of the reference normal
        """
        self.name = name
        self.reference_id = resolve_plane_id(reference)
        self.offset = offset
        self.offset_variable: Optional[str] = None
        self.flip = flip

    def set_offset(
        self, offset: float, variable_name: Optional[str] = None
    ) -> "OffsetPlaneBuilder":
        """Set the offset in inches, optionally driven by a variable."""
        self.offset = offset
        self.offset_variable = variable_name
        return self

    def build(self) -> Dict[str, Any]:
        """Build the construction plane feature JSON."""
        offset_expression = (
            f"#{self.offset_variable}" if self.offset_variable else f"{self.offset} in"
        )
        return {
            "btType": "BTFeatureDefinitionCall-1406",
            "feature": {
                "btType": "BTMFeature-134",
                "featureType": "cPlane",
                "name": self.name,
                "suppressed": False,
                "namespace": "",
                "parameters": [
                    {
                        "btType": "BTMParameterQueryList-148",
                        "queries": [
                            {
                                "btType": "BTMIndividualQuery-138",
                                "deterministicIds": [self.reference_id],
                            }
                        ],
                        "parameterId": "entities",
                        "parameterName": "",
                    },
                    {
                        "btType": "BTMParameterEnum-145",
                        "namespace": "",
                        "enumName": "CPlaneType",
                        "value": "OFFSET",
                        "parameterId": "cplaneType",
                        "parameterName": "",
                    },
                    {
                        "btType": "BTMParameterQuantity-147",
                        "isInteger": False,
                        "value": self.offset,
                        "units": "",
                        "expression": offset_expression,
                        "parameterId": "offset",
                        "parameterName": "",
                    },
                    {
                        "btType": "BTMParameterBoolean-144",
                        "value": self.flip,
                        "parameterId": "oppositeDirection",
                        "parameterName": "",
                    },
                ],
            },
        }

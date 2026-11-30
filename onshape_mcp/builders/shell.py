"""Shell feature builder for Onshape."""

from typing import Any, Dict, List, Optional


class ShellBuilder:
    """Builder for Onshape shell features (hollow out a part).

    Faces added with ``add_face`` are removed (left open); the remaining walls get
    the given thickness. With ``hollow=True`` no face is removed and the part becomes
    a closed hollow body — then a body ID must be given instead of faces.
    """

    def __init__(
        self,
        name: str = "Shell",
        thickness: float = 0.1,
        hollow: bool = False,
        outward: bool = False,
    ):
        """Initialize shell builder.

        Args:
            name: Name of the shell feature
            thickness: Wall thickness in inches
            hollow: Create a closed hollow body instead of removing faces
            outward: Add the wall thickness outside of the original geometry
        """
        self.name = name
        self.thickness = thickness
        self.thickness_variable: Optional[str] = None
        self.hollow = hollow
        self.outward = outward
        self.entity_queries: List[str] = []

    def set_thickness(
        self, thickness: float, variable_name: Optional[str] = None
    ) -> "ShellBuilder":
        """Set wall thickness in inches, optionally driven by a variable."""
        self.thickness = thickness
        self.thickness_variable = variable_name
        return self

    def add_face(self, face_id: str) -> "ShellBuilder":
        """Add a face (or, for hollow shells, a body) by deterministic ID."""
        self.entity_queries.append(face_id)
        return self

    def build(self) -> Dict[str, Any]:
        """Build the shell feature JSON.

        Raises:
            ValueError: If no faces/bodies were added or thickness is not positive
        """
        if not self.entity_queries:
            raise ValueError("At least one face (or body for a hollow shell) must be added")
        if self.thickness <= 0:
            raise ValueError("Shell thickness must be positive")

        thickness_expression = (
            f"#{self.thickness_variable}" if self.thickness_variable else f"{self.thickness} in"
        )

        return {
            "btType": "BTFeatureDefinitionCall-1406",
            "feature": {
                "btType": "BTMFeature-134",
                "featureType": "shell",
                "name": self.name,
                "suppressed": False,
                "namespace": "",
                "parameters": [
                    {
                        "btType": "BTMParameterQueryList-148",
                        "queries": [
                            {
                                "btType": "BTMIndividualQuery-138",
                                "deterministicIds": list(self.entity_queries),
                            }
                        ],
                        "parameterId": "entities",
                        "parameterName": "",
                    },
                    {
                        "btType": "BTMParameterBoolean-144",
                        "value": self.hollow,
                        "parameterId": "isHollow",
                        "parameterName": "",
                    },
                    {
                        "btType": "BTMParameterQuantity-147",
                        "isInteger": False,
                        "value": self.thickness,
                        "units": "",
                        "expression": thickness_expression,
                        "parameterId": "thickness",
                        "parameterName": "",
                    },
                    {
                        "btType": "BTMParameterBoolean-144",
                        "value": self.outward,
                        "parameterId": "oppositeDirection",
                        "parameterName": "",
                    },
                ],
            },
        }

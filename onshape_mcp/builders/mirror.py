"""Mirror feature builder for Onshape."""

from enum import Enum
from typing import Any, Dict, List

# Deterministic IDs of the default planes, identical in every Part Studio.
STANDARD_PLANE_IDS = {"FRONT": "JCC", "TOP": "JDC", "RIGHT": "JEC"}


def resolve_plane_id(plane: str) -> str:
    """Map "Front"/"Top"/"Right" to its deterministic ID; pass any other ID through."""
    return STANDARD_PLANE_IDS.get(plane.strip().upper(), plane)


class MirrorType(Enum):
    """What the mirror operates on."""

    PART = "PART"
    FEATURE = "FEATURE"


class MirrorOperation(Enum):
    """How mirrored parts combine with existing parts (PART mirror only)."""

    NEW = "NEW"
    ADD = "ADD"


class MirrorBuilder:
    """Builder for Onshape mirror features."""

    def __init__(
        self,
        name: str = "Mirror",
        mirror_type: MirrorType = MirrorType.PART,
        plane: str = "Right",
        operation: MirrorOperation = MirrorOperation.NEW,
    ):
        """Initialize mirror builder.

        Args:
            name: Name of the mirror feature
            mirror_type: Mirror parts (bodies) or features
            plane: "Front", "Top", "Right" or a planar face deterministic ID
            operation: NEW keeps the mirrored body separate, ADD unites it with the source
        """
        self.name = name
        self.mirror_type = mirror_type
        self.plane_id = resolve_plane_id(plane)
        self.operation = operation
        self.entity_ids: List[str] = []

    def add_entity(self, entity_id: str) -> "MirrorBuilder":
        """Add a body deterministic ID (PART) or a feature ID (FEATURE)."""
        self.entity_ids.append(entity_id)
        return self

    def _query(self, parameter_id: str, ids: List[str]) -> Dict[str, Any]:
        return {
            "btType": "BTMParameterQueryList-148",
            "queries": [{"btType": "BTMIndividualQuery-138", "deterministicIds": ids}],
            "parameterId": parameter_id,
            "parameterName": "",
        }

    def build(self) -> Dict[str, Any]:
        """Build the mirror feature JSON.

        Raises:
            ValueError: If nothing to mirror was added
        """
        if not self.entity_ids:
            raise ValueError("At least one body or feature must be added")

        parameters: List[Dict[str, Any]] = [
            {
                "btType": "BTMParameterEnum-145",
                "namespace": "",
                "enumName": "MirrorType",
                "value": self.mirror_type.value,
                "parameterId": "patternType",
                "parameterName": "",
            }
        ]
        if self.mirror_type == MirrorType.PART:
            parameters.append(self._query("entities", list(self.entity_ids)))
        else:
            parameters.append(
                {
                    "btType": "BTMParameterFeatureList-1749",
                    "featureIds": list(self.entity_ids),
                    "parameterId": "instanceFunction",
                    "parameterName": "",
                }
            )
        parameters.append(self._query("mirrorPlane", [self.plane_id]))
        if self.mirror_type == MirrorType.PART:
            parameters.append(
                {
                    "btType": "BTMParameterEnum-145",
                    "namespace": "",
                    "enumName": "NewBodyOperationType",
                    "value": self.operation.value,
                    "parameterId": "operationType",
                    "parameterName": "",
                }
            )

        return {
            "btType": "BTFeatureDefinitionCall-1406",
            "feature": {
                "btType": "BTMFeature-134",
                "featureType": "mirror",
                "name": self.name,
                "suppressed": False,
                "namespace": "",
                "parameters": parameters,
            },
        }

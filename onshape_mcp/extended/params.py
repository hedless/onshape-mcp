"""Builders for Onshape feature JSON (``BTFeatureDefinitionCall`` and its parameters)."""

from typing import Any, Dict, List


def p_query(parameter_id: str, det_ids: List[str]) -> Dict[str, Any]:
    return {
        "btType": "BTMParameterQueryList-148",
        "queries": [{"btType": "BTMIndividualQuery-138", "deterministicIds": list(det_ids)}],
        "parameterId": parameter_id,
        "parameterName": "",
    }


def p_quantity(parameter_id: str, value: float, unit: str = "in") -> Dict[str, Any]:
    """Quantity parameter; ``unit=""`` gives a unitless real."""
    return {
        "btType": "BTMParameterQuantity-147",
        "isInteger": False,
        "value": value,
        "units": "",
        "expression": f"{value} {unit}".strip(),
        "parameterId": parameter_id,
        "parameterName": "",
    }


def p_enum(parameter_id: str, enum_name: str, value: str) -> Dict[str, Any]:
    return {
        "btType": "BTMParameterEnum-145",
        "namespace": "",
        "enumName": enum_name,
        "value": value,
        "parameterId": parameter_id,
        "parameterName": "",
    }


def p_bool(parameter_id: str, value: bool) -> Dict[str, Any]:
    return {
        "btType": "BTMParameterBoolean-144",
        "value": bool(value),
        "parameterId": parameter_id,
        "parameterName": "",
    }


def p_string(parameter_id: str, value: str) -> Dict[str, Any]:
    return {
        "btType": "BTMParameterString-149",
        "value": value,
        "parameterId": parameter_id,
        "parameterName": "",
    }


def feature(
    feature_type: str, name: str, parameters: List[Dict[str, Any]], namespace: str = ""
) -> Dict[str, Any]:
    """Payload for ``add_feature``; ``namespace`` selects a custom (Feature Studio) feature."""
    return {
        "btType": "BTFeatureDefinitionCall-1406",
        "feature": {
            "btType": "BTMFeature-134",
            "featureType": feature_type,
            "name": name,
            "suppressed": False,
            "namespace": namespace,
            "parameters": parameters,
        },
    }

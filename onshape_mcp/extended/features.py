"""Extended Part Studio feature tools: sketches, transforms, body/face edits, rollback."""

import math
from typing import Any, Dict, List, Optional

from ..builders.mirror import resolve_plane_id
from ..builders.sketch import SketchBuilder, SketchPlane
from .fs import evaluate
from .registry import (
    PS,
    PS_REQ,
    boolean,
    dwe,
    feature_id_of,
    ids,
    num,
    register,
    string,
)

# --- JSON parameter helpers --------------------------------------------------


def p_query(parameter_id: str, det_ids: List[str]) -> Dict[str, Any]:
    return {
        "btType": "BTMParameterQueryList-148",
        "queries": [{"btType": "BTMIndividualQuery-138", "deterministicIds": list(det_ids)}],
        "parameterId": parameter_id,
        "parameterName": "",
    }


def p_quantity(parameter_id: str, value: float, unit: str = "in") -> Dict[str, Any]:
    return {
        "btType": "BTMParameterQuantity-147",
        "isInteger": False,
        "value": value,
        "units": "",
        "expression": f"{value} {unit}",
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


def feature(feature_type: str, name: str, parameters: List[Dict[str, Any]]) -> Dict[str, Any]:
    return {
        "btType": "BTFeatureDefinitionCall-1406",
        "feature": {
            "btType": "BTMFeature-134",
            "featureType": feature_type,
            "name": name,
            "suppressed": False,
            "namespace": "",
            "parameters": parameters,
        },
    }


# --- Feature payload builders (pure, unit tested) ------------------------------


def build_translate(name, body_ids, dx, dy, dz, copy=False) -> Dict[str, Any]:
    if not body_ids:
        raise ValueError("At least one body ID is required")
    return feature(
        "transform",
        name,
        [
            p_enum("transformType", "TransformType", "TRANSLATION_3D"),
            p_query("entities", body_ids),
            p_quantity("dx", dx),
            p_quantity("dy", dy),
            p_quantity("dz", dz),
            p_bool("makeCopy", copy),
        ],
    )


def build_rotate(name, body_ids, axis_edge_id, angle, copy=False) -> Dict[str, Any]:
    if not body_ids:
        raise ValueError("At least one body ID is required")
    return feature(
        "transform",
        name,
        [
            p_enum("transformType", "TransformType", "ROTATION"),
            p_query("entities", body_ids),
            p_query("transformAxis", [axis_edge_id]),
            p_quantity("angle", angle, "deg"),
            p_bool("makeCopy", copy),
        ],
    )


def build_delete_bodies(name, body_ids) -> Dict[str, Any]:
    if not body_ids:
        raise ValueError("At least one body ID is required")
    return feature("deleteBodies", name, [p_query("entities", body_ids)])


def build_offset_face(name, face_ids, distance) -> Dict[str, Any]:
    if not face_ids:
        raise ValueError("At least one face ID is required")
    return feature(
        "moveFace",
        name,
        [
            p_enum("moveFaceType", "MoveFaceType", "OFFSET"),
            p_query("moveFaces", face_ids),
            p_quantity("offsetDistance", abs(distance)),
            p_bool("oppositeDirection", distance < 0),
        ],
    )


def build_split_part(name, body_ids, tool_id, keep_tools=True) -> Dict[str, Any]:
    if not body_ids:
        raise ValueError("At least one body ID is required")
    return feature(
        "splitPart",
        name,
        [
            p_enum("splitType", "SplitType", "PART"),
            p_query("targets", body_ids),
            p_query("tool", [resolve_plane_id(tool_id)]),
            p_bool("keepTools", keep_tools),
        ],
    )


def add_slot(sketch: SketchBuilder, start, end, width: float) -> None:
    """Straight slot (two lines, two end arcs) from ``start`` to ``end`` centres."""
    (sx, sy), (ex, ey) = start, end
    length = math.hypot(ex - sx, ey - sy)
    if length == 0:
        raise ValueError("Slot start and end must differ")
    if width <= 0:
        raise ValueError("Slot width must be positive")
    r = width / 2
    theta = math.degrees(math.atan2(ey - sy, ex - sx))
    nx, ny = -(ey - sy) / length * r, (ex - sx) / length * r
    sketch.add_line((sx + nx, sy + ny), (ex + nx, ey + ny))
    sketch.add_line((ex - nx, ey - ny), (sx - nx, sy - ny))
    sketch.add_arc((ex, ey), r, theta - 90, theta + 90)
    sketch.add_arc((sx, sy), r, theta + 90, theta + 270)


def add_sketch_entity(sketch: SketchBuilder, entity: Dict[str, Any]) -> None:
    kind = str(entity.get("type", "")).lower()
    construction = bool(entity.get("construction", False))
    if kind == "rectangle":
        sketch.add_rectangle(corner1=tuple(entity["corner1"]), corner2=tuple(entity["corner2"]))
    elif kind == "circle":
        sketch.add_circle(tuple(entity["center"]), entity["radius"], is_construction=construction)
    elif kind == "line":
        sketch.add_line(tuple(entity["start"]), tuple(entity["end"]), is_construction=construction)
    elif kind == "arc":
        sketch.add_arc(
            tuple(entity["center"]),
            entity["radius"],
            entity.get("startAngle", 0.0),
            entity.get("endAngle", 180.0),
            is_construction=construction,
        )
    elif kind == "polygon":
        sketch.add_polygon(
            tuple(entity["center"]), int(entity["sides"]), entity["radius"], construction
        )
    elif kind == "slot":
        add_slot(sketch, tuple(entity["start"]), tuple(entity["end"]), entity["width"])
    else:
        raise ValueError(
            f"Unknown sketch entity type {entity.get('type')!r} "
            "(use rectangle, circle, line, arc, polygon or slot)"
        )


async def resolve_sketch_plane(ctx, arguments: Dict[str, Any]) -> str:
    """Plane ID from ``planeFeatureId`` (e.g. an offset plane) or ``plane``."""
    if arguments.get("planeFeatureId"):
        d, w, e = dwe(arguments)
        result = await evaluate(
            ctx,
            d,
            w,
            e,
            "function(context is Context, queries) { return transientQueriesToStrings("
            f'evaluateQuery(context, qCreatedBy(makeId("{arguments["planeFeatureId"]}"), '
            "EntityType.FACE))); }",
        )
        if not result:
            raise ValueError(f"Feature {arguments['planeFeatureId']} has no plane/face")
        return result[0]
    return resolve_plane_id(arguments.get("plane", "Front"))


async def _add(ctx, arguments: Dict[str, Any], payload: Dict[str, Any]) -> str:
    d, w, e = dwe(arguments)
    return feature_id_of(await ctx.partstudio.add_feature(d, w, e, payload))


async def _add_sketch(ctx, arguments, entities: List[Dict[str, Any]], default_name: str) -> str:
    plane_id = await resolve_sketch_plane(ctx, arguments)
    name = arguments.get("name", default_name)
    sketch = SketchBuilder(name=name, plane=SketchPlane.FRONT, plane_id=plane_id)
    for entity in entities:
        add_sketch_entity(sketch, entity)
    feature_id = await _add(ctx, arguments, sketch.build())
    return f"Created sketch '{name}' with {len(entities)} entities. Feature ID: {feature_id}"


PLANE_PROPS = {
    "plane": string(
        "Front, Top, Right or the deterministic ID of a planar face/plane", default="Front"
    ),
    "planeFeatureId": string(
        "Optional feature ID of a construction plane (e.g. from create_offset_plane); "
        "overrides 'plane'"
    ),
}

# --- Tools ---------------------------------------------------------------------


@register(
    "create_sketch",
    "Create one sketch with several entities on a default plane, a planar face or a "
    "construction plane. Entity types: rectangle {corner1, corner2}, circle {center, radius}, "
    "line {start, end}, arc {center, radius, startAngle, endAngle}, polygon {center, sides, "
    "radius}, slot {start, end, width}. Points are [x, y] in inches; optional "
    "'construction': true.",
    {
        **PS,
        "name": string("Sketch name", default="Sketch"),
        **PLANE_PROPS,
        "entities": {
            "type": "array",
            "items": {"type": "object"},
            "description": "Sketch entities, e.g. [{type: 'circle', center: [0,0], radius: 0.5}]",
        },
    },
    PS_REQ + ["entities"],
)
async def create_sketch(ctx, a):
    if not a["entities"]:
        raise ValueError("At least one entity is required")
    return await _add_sketch(ctx, a, a["entities"], "Sketch")


@register(
    "create_sketch_polygon",
    "Create a sketch with a regular polygon (e.g. hexagon for a nut), inscribed in a circle "
    "of the given radius.",
    {
        **PS,
        "name": string("Sketch name", default="Polygon"),
        **PLANE_PROPS,
        "center": {"type": "array", "items": {"type": "number"}, "description": "[x, y] in"},
        "sides": {"type": "integer", "description": "Number of sides (>= 3)"},
        "radius": num("Circumscribed radius in inches"),
    },
    PS_REQ + ["center", "sides", "radius"],
)
async def create_sketch_polygon(ctx, a):
    entity = {"type": "polygon", "center": a["center"], "sides": a["sides"], "radius": a["radius"]}
    return await _add_sketch(ctx, a, [entity], "Polygon")


@register(
    "create_sketch_slot",
    "Create a sketch with a straight slot (oblong hole) between two centre points.",
    {
        **PS,
        "name": string("Sketch name", default="Slot"),
        **PLANE_PROPS,
        "start": {"type": "array", "items": {"type": "number"}, "description": "[x, y] in"},
        "end": {"type": "array", "items": {"type": "number"}, "description": "[x, y] in"},
        "width": num("Slot width in inches"),
    },
    PS_REQ + ["start", "end", "width"],
)
async def create_sketch_slot(ctx, a):
    entity = {"type": "slot", "start": a["start"], "end": a["end"], "width": a["width"]}
    return await _add_sketch(ctx, a, [entity], "Slot")


@register(
    "create_transform",
    "Move (translate) parts by dx/dy/dz in inches, optionally as a copy.",
    {
        **PS,
        "name": string("Feature name", default="Transform"),
        "bodyIds": ids("Part/body deterministic IDs (from get_parts/get_body_details)"),
        "dx": num("X distance in inches", 0),
        "dy": num("Y distance in inches", 0),
        "dz": num("Z distance in inches", 0),
        "copy": boolean("Keep the original and move a copy"),
    },
    PS_REQ + ["bodyIds"],
)
async def create_transform(ctx, a):
    payload = build_translate(
        a.get("name", "Transform"),
        a["bodyIds"],
        a.get("dx", 0),
        a.get("dy", 0),
        a.get("dz", 0),
        a.get("copy", False),
    )
    return f"Created transform. Feature ID: {await _add(ctx, a, payload)}"


@register(
    "create_rotate_part",
    "Rotate parts about the global X, Y or Z axis through the origin, optionally as a copy.",
    {
        **PS,
        "name": string("Feature name", default="Rotate"),
        "bodyIds": ids("Part/body deterministic IDs"),
        "axis": string("Rotation axis", default="Z", enum=["X", "Y", "Z"]),
        "angle": num("Angle in degrees"),
        "copy": boolean("Keep the original and rotate a copy"),
    },
    PS_REQ + ["bodyIds", "angle"],
)
async def create_rotate_part(ctx, a):
    d, w, e = dwe(a)
    axis_edge = await ctx.axis_edge(d, w, e, a.get("axis", "Z"))
    payload = build_rotate(
        a.get("name", "Rotate"), a["bodyIds"], axis_edge, a["angle"], a.get("copy", False)
    )
    return f"Created rotation. Feature ID: {await _add(ctx, a, payload)}"


@register(
    "create_delete_bodies",
    "Delete parts/bodies from the Part Studio (as a feature, can be undone by deleting it).",
    {**PS, "name": string("Feature name", default="Delete part"), "bodyIds": ids("Body IDs")},
    PS_REQ + ["bodyIds"],
)
async def create_delete_bodies(ctx, a):
    payload = build_delete_bodies(a.get("name", "Delete part"), a["bodyIds"])
    return f"Deleted bodies. Feature ID: {await _add(ctx, a, payload)}"


@register(
    "create_offset_face",
    "Offset (move) faces along their normal by a distance in inches; negative values move "
    "inward. Useful to lengthen/shorten parts without editing sketches.",
    {
        **PS,
        "name": string("Feature name", default="Offset face"),
        "faceIds": ids("Face deterministic IDs"),
        "distance": num("Offset in inches (negative = inward)"),
    },
    PS_REQ + ["faceIds", "distance"],
)
async def create_offset_face(ctx, a):
    payload = build_offset_face(a.get("name", "Offset face"), a["faceIds"], a["distance"])
    return f"Offset faces. Feature ID: {await _add(ctx, a, payload)}"


@register(
    "create_split_part",
    "Split parts with a plane (Front/Top/Right), a construction plane face or a planar face.",
    {
        **PS,
        "name": string("Feature name", default="Split"),
        "bodyIds": ids("Body IDs to split"),
        "tool": string("Front, Top, Right or a plane/face deterministic ID"),
        "toolFeatureId": string("Optional construction plane feature ID (overrides 'tool')"),
    },
    PS_REQ + ["bodyIds"],
)
async def create_split_part(ctx, a):
    if a.get("toolFeatureId"):
        tool = await resolve_sketch_plane(ctx, {**a, "planeFeatureId": a["toolFeatureId"]})
    elif a.get("tool"):
        tool = a["tool"]
    else:
        raise ValueError("Give 'tool' or 'toolFeatureId'")
    payload = build_split_part(a.get("name", "Split"), a["bodyIds"], tool)
    return f"Split parts. Feature ID: {await _add(ctx, a, payload)}"


def rollback_index(features: List[Dict[str, Any]], before: Optional[str]) -> int:
    """Index for the rollback bar: before ``before`` feature, or the end."""
    if not before:
        return len(features)
    for i, f in enumerate(features):
        if f.get("featureId") == before:
            return i
    raise ValueError(f"Feature '{before}' not found")


@register(
    "set_rollback",
    "Move the Part Studio rollback bar before a feature (to inspect or insert earlier), "
    "or back to the end when no feature is given.",
    {**PS, "beforeFeatureId": string("Feature ID to roll back before; omit for the end")},
    PS_REQ,
)
async def set_rollback(ctx, a):
    d, w, e = dwe(a)
    data = await ctx.partstudio.get_features(d, w, e)
    index = rollback_index(data.get("features", []), a.get("beforeFeatureId"))
    await ctx.client.post(
        f"/api/v9/partstudios/d/{d}/w/{w}/e/{e}/features/rollback",
        data={"rollbackIndex": index},
    )
    where = f"before {a['beforeFeatureId']}" if a.get("beforeFeatureId") else "to the end"
    return f"Rollback bar moved {where} (index {index})."

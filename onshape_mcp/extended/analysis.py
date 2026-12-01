"""Geometry analysis tools based on FeatureScript evaluation (read-only)."""

from typing import Any, Dict, List

from .fs import evaluate, q_ids
from .registry import INCH, PS, PS_REQ, dwe, fmt_len, fmt_point, ids, register, string

AXES = {"X": (1, 0, 0), "Y": (0, 1, 0), "Z": (0, 0, 1)}
AXIS_ENUM = list(AXES)


def _vec(name: str) -> str:
    return f"[{name}[0] / meter, {name}[1] / meter, {name}[2] / meter]"


def edges_script(query: str) -> str:
    return (
        "function(context is Context, queries) {\n"
        "  var out = [];\n"
        f"  for (var e in evaluateQuery(context, {query})) {{\n"
        '    var def = try silent(evCurveDefinition(context, {"edge": e}));\n'
        '    var kind = "OTHER";\n'
        "    var radius = 0;\n"
        '    if (def is Line) kind = "LINE";\n'
        '    else if (def is Circle) { kind = "CIRCLE"; radius = def.radius / meter; }\n'
        '    else if (def is Ellipse) kind = "ELLIPSE";\n'
        '    var a = evEdgeTangentLine(context, {"edge": e, "parameter": 0});\n'
        '    var b = evEdgeTangentLine(context, {"edge": e, "parameter": 1}).origin;\n'
        '    var m = evEdgeTangentLine(context, {"edge": e, "parameter": 0.5}).origin;\n'
        "    var s = a.origin;\n"
        "    var d = a.direction;\n"
        '    out = append(out, {"id": transientQueriesToStrings(e), "type": kind,\n'
        '      "radius": radius, "length": evLength(context, {"entities": e}) / meter,\n'
        f'      "start": {_vec("s")}, "end": {_vec("b")}, "mid": {_vec("m")},\n'
        '      "dir": [d[0], d[1], d[2]]});\n'
        "  }\n"
        "  return out;\n"
        "}"
    )


def faces_script(query: str) -> str:
    return (
        "function(context is Context, queries) {\n"
        "  var out = [];\n"
        f"  for (var f in evaluateQuery(context, {query})) {{\n"
        '    var s = try silent(evSurfaceDefinition(context, {"face": f}));\n'
        '    var kind = "OTHER";\n'
        "    var normal = undefined;\n"
        "    var radius = 0;\n"
        '    if (s is Plane) { kind = "PLANE"; normal = [s.normal[0], s.normal[1], s.normal[2]]; }\n'
        '    else if (s is Cylinder) { kind = "CYLINDER"; radius = s.radius / meter;\n'
        "      var z = s.coordSystem.zAxis; normal = [z[0], z[1], z[2]]; }\n"
        '    else if (s is Cone) kind = "CONE";\n'
        '    else if (s is Sphere) { kind = "SPHERE"; radius = s.radius / meter; }\n'
        '    else if (s is Torus) kind = "TORUS";\n'
        '    var c = evApproximateCentroid(context, {"entities": f});\n'
        '    out = append(out, {"id": transientQueriesToStrings(f), "type": kind,\n'
        '      "area": evArea(context, {"entities": f}) / (meter * meter),\n'
        f'      "centroid": {_vec("c")}, "normal": normal, "radius": radius}});\n'
        "  }\n"
        "  return out;\n"
        "}"
    )


def distance_script(a: str, b: str) -> str:
    return (
        "function(context is Context, queries) {\n"
        f'  var r = evDistance(context, {{"side0": {q_ids([a])}, "side1": {q_ids([b])}}});\n'
        "  var p = r.sides[0].point;\n"
        "  var q = r.sides[1].point;\n"
        f'  return {{"distance": r.distance / meter, "p0": {_vec("p")}, "p1": {_vec("q")}}};\n'
        "}"
    )


def edge_query(arguments: Dict[str, Any]) -> str:
    if arguments.get("faceIds"):
        return f"qAdjacent({q_ids(arguments['faceIds'])}, AdjacencyType.EDGE, EntityType.EDGE)"
    bodies = q_ids(arguments["bodyIds"]) if arguments.get("bodyIds") else None
    return f"qOwnedByBody({bodies or 'qAllModifiableSolidBodies()'}, EntityType.EDGE)"


def face_query(arguments: Dict[str, Any]) -> str:
    bodies = q_ids(arguments["bodyIds"]) if arguments.get("bodyIds") else None
    return f"qOwnedByBody({bodies or 'qAllModifiableSolidBodies()'}, EntityType.FACE)"


def _id(entry: Dict[str, Any]) -> str:
    value = entry.get("id")
    return value[0] if isinstance(value, list) and value else str(value)


def _dot(u, v) -> float:
    return sum(a * b for a, b in zip(u or (0, 0, 0), v))


def _parallel(direction, axis: str) -> bool:
    return abs(_dot(direction, AXES[axis.upper()])) > 0.999


def _fmt_dir(v) -> str:
    return "(" + ", ".join(f"{c:.3f}" for c in v) + ")"


def filter_edges(edges: List[Dict[str, Any]], arguments: Dict[str, Any]) -> List[Dict[str, Any]]:
    result = edges
    if arguments.get("edgeType"):
        result = [e for e in result if e.get("type") == arguments["edgeType"].upper()]
    if arguments.get("parallelTo"):
        result = [
            e
            for e in result
            if e.get("type") == "LINE" and _parallel(e.get("dir"), arguments["parallelTo"])
        ]
    return result


def format_edges(edges: List[Dict[str, Any]]) -> str:
    if not edges:
        return "No matching edges."
    lines = [f"{len(edges)} edge(s):"]
    for e in edges:
        text = f"- {_id(e)} {e.get('type')} length {fmt_len(e.get('length', 0))}"
        if e.get("type") == "CIRCLE":
            text += f", radius {fmt_len(e.get('radius', 0))}"
        text += f", mid {fmt_point(e.get('mid', [0, 0, 0]))}"
        if e.get("type") == "LINE":
            text += f", dir {_fmt_dir(e.get('dir', []))}"
        lines.append(text)
    return "\n".join(lines)


def filter_faces(faces: List[Dict[str, Any]], arguments: Dict[str, Any]) -> List[Dict[str, Any]]:
    result = faces
    if arguments.get("faceType"):
        result = [f for f in result if f.get("type") == arguments["faceType"].upper()]
    if arguments.get("normalAlong"):
        axis = arguments["normalAlong"].upper()
        sign = -1 if axis.startswith("-") else 1
        ax = AXES[axis.lstrip("+-")]
        result = [
            f
            for f in result
            if f.get("type") == "PLANE" and f.get("normal") and _dot(f["normal"], ax) * sign > 0.999
        ]
    return result


def format_faces(faces: List[Dict[str, Any]]) -> str:
    if not faces:
        return "No matching faces."
    lines = [f"{len(faces)} face(s):"]
    for f in faces:
        area_in2 = f.get("area", 0) / INCH**2
        text = (
            f"- {_id(f)} {f.get('type')} area {area_in2:.4f} in² "
            f"({f.get('area', 0) * 1e6:.2f} mm²), centroid {fmt_point(f.get('centroid', [0] * 3))}"
        )
        if f.get("normal") is not None:
            label = "normal" if f.get("type") == "PLANE" else "axis"
            text += f", {label} {_fmt_dir(f['normal'])}"
        if f.get("radius"):
            text += f", radius {fmt_len(f['radius'])}"
        lines.append(text)
    return "\n".join(lines)


@register(
    "get_edges",
    "List edges with deterministic IDs (for fillet/chamfer), type, length, radius, midpoint "
    "and direction. Filter by bodies, by adjacent faces, by type or by direction.",
    {
        **PS,
        "bodyIds": ids("Only edges of these bodies"),
        "faceIds": ids("Only edges bounding these faces (overrides bodyIds)"),
        "edgeType": string("Only this edge type", enum=["LINE", "CIRCLE", "ELLIPSE", "OTHER"]),
        "parallelTo": string("Only straight edges parallel to this axis", enum=AXIS_ENUM),
    },
    PS_REQ,
)
async def get_edges(ctx, a):
    d, w, e = dwe(a)
    edges = await evaluate(ctx, d, w, e, edges_script(edge_query(a))) or []
    return format_edges(filter_edges(edges, a))


@register(
    "get_faces",
    "List faces with deterministic IDs, surface type, area, centroid, normal (planes) or "
    "axis/radius (cylinders). Filter by bodies, type or normal direction (e.g. '+Z').",
    {
        **PS,
        "bodyIds": ids("Only faces of these bodies"),
        "faceType": string(
            "Only this surface type", enum=["PLANE", "CYLINDER", "CONE", "SPHERE", "TORUS"]
        ),
        "normalAlong": string(
            "Only planar faces whose normal points along this axis",
            enum=["+X", "-X", "+Y", "-Y", "+Z", "-Z"],
        ),
    },
    PS_REQ,
)
async def get_faces(ctx, a):
    d, w, e = dwe(a)
    faces = await evaluate(ctx, d, w, e, faces_script(face_query(a))) or []
    return format_faces(filter_faces(faces, a))


@register(
    "measure_distance",
    "Minimum distance between two entities (faces, edges, vertices or bodies) by "
    "deterministic ID, with the closest points.",
    {
        **PS,
        "entityId1": string("First entity deterministic ID"),
        "entityId2": string("Second entity deterministic ID"),
    },
    PS_REQ + ["entityId1", "entityId2"],
)
async def measure_distance(ctx, a):
    d, w, e = dwe(a)
    r = await evaluate(ctx, d, w, e, distance_script(a["entityId1"], a["entityId2"]))
    return (
        f"Distance: {fmt_len(r['distance'])}\n"
        f"  closest point on {a['entityId1']}: {fmt_point(r['p0'])}\n"
        f"  closest point on {a['entityId2']}: {fmt_point(r['p1'])}"
    )


def summarize_feature_states(data: Dict[str, Any]) -> str:
    features = data.get("features", [])
    states = data.get("featureStates", {}) or {}
    problems, suppressed = [], []
    for f in features:
        fid = f.get("featureId")
        if f.get("suppressed"):
            suppressed.append(f"- {f.get('name')} ({fid})")
        status = (states.get(fid) or {}).get("featureStatus", "OK")
        if status != "OK" and not f.get("suppressed"):
            problems.append(f"- {f.get('name')} ({fid}): {status}")
    lines = [f"{len(features)} feature(s), {len(problems)} with problems."]
    if problems:
        lines += ["Problems:"] + problems
    if suppressed:
        lines += ["Suppressed:"] + suppressed
    if not problems:
        lines.append("All active features regenerate OK.")
    return "\n".join(lines)


@register(
    "check_part_studio_errors",
    "Check which Part Studio features fail to regenerate (ERROR/WARNING/INFO) and which "
    "are suppressed.",
    PS,
    PS_REQ,
)
async def check_part_studio_errors(ctx, a):
    d, w, e = dwe(a)
    return summarize_feature_states(await ctx.partstudio.get_features(d, w, e))

"""3D-printing and fit analysis of Part Studio parts (read-only FeatureScript evaluation).

All results are in millimetres. Parts default to every solid part of the Part Studio.
"""

import itertools
import math
from typing import Any, Dict, List, Optional, Tuple

from .fs import evaluate, q_ids
from .library_fs import HELPERS
from .registry import PS, PS_REQ, boolean, dwe, ids, num, register, string
from .tables import FILAMENTS

MM = "millimeter"


def bodies_query(part_ids: Optional[List[str]]) -> str:
    return q_ids(part_ids) if part_ids else "qAllModifiableSolidBodies()"


def _v(expr: str) -> str:
    return f"[{expr}[0] / {MM}, {expr}[1] / {MM}, {expr}[2] / {MM}]"


def part_data_script(query: str) -> str:
    return (
        "function(context is Context, queries) {\n"
        "  var out = [];\n"
        f"  for (var b in evaluateQuery(context, {query})) {{\n"
        '    var bb = evBox3d(context, { "topology" : b, "tight" : true });\n'
        '    var c = evApproximateCentroid(context, { "entities" : b });\n'
        '    out = append(out, { "id" : transientQueriesToStrings(b),\n'
        f'      "min" : {_v("bb.minCorner")}, "max" : {_v("bb.maxCorner")}, "centroid" : {_v("c")},\n'
        f'      "volume" : evVolume(context, {{ "entities" : b }}) / {MM} ^ 3,\n'
        f'      "area" : evArea(context, {{ "entities" : qOwnedByBody(b, EntityType.FACE) }}) / {MM} ^ 2 }});\n'
        "  }\n  return out;\n}"
    )


def faces_data_script(query: str) -> str:
    return (
        "function(context is Context, queries) {\n"
        "  var out = [];\n"
        f"  for (var b in evaluateQuery(context, {query})) {{\n"
        '    var bb = evBox3d(context, { "topology" : b, "tight" : true });\n'
        "    var faces = [];\n"
        "    for (var f in evaluateQuery(context, qOwnedByBody(b, EntityType.FACE))) {\n"
        '      var tp = evFaceTangentPlane(context, { "face" : f, "parameter" : vector(0.5, 0.5) });\n'
        '      var pl = try silent(evPlane(context, { "face" : f }));\n'
        '      var c = evApproximateCentroid(context, { "entities" : f });\n'
        "      var n = pl != undefined ? pl.normal : tp.normal;\n"
        '      faces = append(faces, { "id" : transientQueriesToStrings(f), "n" : [n[0], n[1], n[2]],\n'
        f'        "a" : evArea(context, {{ "entities" : f }}) / {MM} ^ 2, "c" : {_v("c")}, "planar" : pl != undefined }});\n'
        "    }\n"
        '    out = append(out, { "id" : transientQueriesToStrings(b),\n'
        f'      "min" : {_v("bb.minCorner")}, "max" : {_v("bb.maxCorner")}, "faces" : faces }});\n'
        "  }\n  return out;\n}"
    )


async def part_names(ctx, d: str, w: str, e: str) -> Dict[str, str]:
    try:
        parts = await ctx.partstudio.get_parts(d, w, e)
        return {p.get("partId"): p.get("name") for p in parts or []}
    except Exception:
        return {}


def with_names(script: str, query: str) -> str:
    """Wrap an evaluation script so the same call also returns the part names
    ({"data": ..., "names": {partId: name}}), saving a separate get_parts call."""
    return (
        "function(context is Context, queries) {\n  var names = {};\n"
        f"  for (var b in evaluateQuery(context, {query}))\n"
        "    names[transientQueriesToStrings(b)] = try silent(getProperty(context, "
        '{ "entity" : b, "propertyType" : PropertyType.NAME }));\n'
        f"  var inner = {script};\n"
        '  return { "data" : inner(context, queries), "names" : names };\n}'
    )


async def _part_data(ctx, a, script_fn) -> Tuple[List[Dict[str, Any]], Dict[str, str]]:
    d, w, e = dwe(a)
    query = bodies_query(a.get("partIds"))
    try:
        result = await evaluate(ctx, d, w, e, with_names(script_fn(query), query)) or {}
        data, names = result.get("data"), result.get("names") or {}
    except RuntimeError:
        # Fallback (two API calls) in case the combined script is rejected.
        data = await evaluate(ctx, d, w, e, script_fn(query))
        names = await part_names(ctx, d, w, e)
    if not data:
        raise ValueError("No solid parts found")
    return data, {k: v for k, v in names.items() if v}


def _label(p: Dict[str, Any], names: Dict[str, str]) -> str:
    name = names.get(p["id"])
    return f"{name} ({p['id']})" if name else p["id"]


def size_of(p: Dict[str, Any]) -> List[float]:
    return [p["max"][i] - p["min"][i] for i in range(3)]


PARTS_ARG = {"partIds": ids("Part IDs (default: all solid parts)")}

# --- Dimensions, volumes, topology ------------------------------------------------


@register(
    "get_part_dimensions",
    "Bounding-box size (X x Y x Z mm), position, volume and surface area of every part.",
    {**PS, **PARTS_ARG},
    PS_REQ,
)
async def get_part_dimensions(ctx, a):
    data, names = await _part_data(ctx, a, part_data_script)
    lines = [f"{len(data)} part(s), sizes in mm (X x Y x Z):"]
    for p in sorted(data, key=lambda p: -p["volume"]):
        sx, sy, sz = size_of(p)
        lines.append(
            f"- {_label(p, names)}: {sx:.1f} x {sy:.1f} x {sz:.1f}, from "
            f"({p['min'][0]:.1f}, {p['min'][1]:.1f}, {p['min'][2]:.1f}), "
            f"volume {p['volume'] / 1000:.1f} cm³, area {p['area'] / 100:.1f} cm²"
        )
    return "\n".join(lines)


@register(
    "get_part_volumes",
    "Volume, surface area and estimated weight of parts for a given density (g/cm³) and "
    "fill fraction (1 = solid).",
    {
        **PS,
        **PARTS_ARG,
        "density": num("Density in g/cm³ (PLA 1.24, PETG 1.27, wood 0.7)", 1.24),
        "fill": num("Fraction of the volume that is material (printed parts ~0.3-0.5)", 1.0),
    },
    PS_REQ,
)
async def get_part_volumes(ctx, a):
    data, names = await _part_data(ctx, a, part_data_script)
    density, fill = a.get("density", 1.24), a.get("fill", 1.0)
    total_v = total_m = 0.0
    lines = ["Part volumes:"]
    for p in data:
        cm3 = p["volume"] / 1000
        grams = cm3 * density * fill
        total_v += cm3
        total_m += grams
        lines.append(
            f"- {_label(p, names)}: {cm3:.1f} cm³, {p['area'] / 100:.1f} cm², ~{grams:.0f} g"
        )
    lines.append(f"Total: {total_v:.1f} cm³, ~{total_m:.0f} g")
    return "\n".join(lines)


def topology_script(query: str) -> str:
    return (
        "function(context is Context, queries) {\n  var out = [];\n"
        f"  for (var b in evaluateQuery(context, {query})) {{\n"
        "    var kinds = {};\n"
        "    for (var f in evaluateQuery(context, qOwnedByBody(b, EntityType.FACE))) {\n"
        '      var s = try silent(evSurfaceDefinition(context, { "face" : f }));\n'
        '      var k = s is Plane ? "plane" : s is Cylinder ? "cylinder" : s is Cone ? "cone" : s is Sphere ? "sphere" : s is Torus ? "torus" : "other";\n'
        "      kinds[k] = (kinds[k] == undefined ? 0 : kinds[k]) + 1;\n"
        "    }\n"
        '    out = append(out, { "id" : transientQueriesToStrings(b), "kinds" : kinds,\n'
        '      "faces" : size(evaluateQuery(context, qOwnedByBody(b, EntityType.FACE))),\n'
        '      "edges" : size(evaluateQuery(context, qOwnedByBody(b, EntityType.EDGE))),\n'
        '      "vertices" : size(evaluateQuery(context, qOwnedByBody(b, EntityType.VERTEX))) });\n'
        "  }\n  return out;\n}"
    )


@register(
    "get_topology_summary",
    "Count faces, edges and vertices per part and the face types (plane, cylinder, ...).",
    {**PS, **PARTS_ARG},
    PS_REQ,
)
async def get_topology_summary(ctx, a):
    data, names = await _part_data(ctx, a, topology_script)
    lines = ["Topology:"]
    for p in data:
        kinds = ", ".join(f"{v} {k}" for k, v in sorted((p.get("kinds") or {}).items()))
        lines.append(
            f"- {_label(p, names)}: {p['faces']} faces ({kinds}), {p['edges']} edges, "
            f"{p['vertices']} vertices"
        )
    return "\n".join(lines)


# --- Printability --------------------------------------------------------------------


def bed_fit(size: List[float], bed: List[float]) -> Optional[Tuple[float, float, float]]:
    """An axis-aligned orientation (part size along bed X, Y, Z) that fits, or None.

    Prefers the orientation with the lowest height."""
    fits = [p for p in itertools.permutations(size) if all(p[i] <= bed[i] + 1e-6 for i in range(3))]
    return min(fits, key=lambda p: p[2]) if fits else None


@register(
    "check_print_bed_fit",
    "Check whether each part fits the printer's build volume in some axis-aligned "
    "orientation, and how many pieces an oversized part needs.",
    {
        **PS,
        **PARTS_ARG,
        "bedX": num("Build volume X (mm)", 220),
        "bedY": num("Build volume Y (mm)", 220),
        "bedZ": num("Build volume Z (mm)", 250),
    },
    PS_REQ,
)
async def check_print_bed_fit(ctx, a):
    data, names = await _part_data(ctx, a, part_data_script)
    bed = [a.get("bedX", 220), a.get("bedY", 220), a.get("bedZ", 250)]
    lines = [f"Build volume {bed[0]:g} x {bed[1]:g} x {bed[2]:g} mm:"]
    for p in data:
        size = size_of(p)
        fit = bed_fit(size, bed)
        if fit:
            lines.append(
                f"- OK  {_label(p, names)}: print as {fit[0]:.0f} x {fit[1]:.0f} x {fit[2]:.0f}"
            )
        else:
            longest = max(size)
            pieces = math.ceil(longest / max(bed[0], bed[1]))
            lines.append(
                f"- TOO BIG {_label(p, names)} ({size[0]:.0f} x {size[1]:.0f} x {size[2]:.0f}): "
                f"split into ~{pieces} pieces (create_split_for_print_bed)"
            )
    return "\n".join(lines)


DOWNS = {
    "-Z": (0, 0, -1),
    "+Z": (0, 0, 1),
    "-Y": (0, -1, 0),
    "+Y": (0, 1, 0),
    "-X": (-1, 0, 0),
    "+X": (1, 0, 0),
}


def orientation_report(part: Dict[str, Any], down: Tuple[int, int, int], max_angle: float):
    """(contact area, overhang area, height) when the part rests on side ``down``."""
    axis = [i for i in range(3) if down[i]][0]
    sign = down[axis]
    extreme = part["min"][axis] if sign < 0 else part["max"][axis]
    limit = math.sin(math.radians(max_angle))
    contact = overhang = 0.0
    for f in part["faces"]:
        dot = sum(f["n"][i] * down[i] for i in range(3))
        on_bed = f["planar"] and dot > 0.999 and abs(f["c"][axis] - extreme) < 0.01
        if on_bed:
            contact += f["a"]
        elif dot > limit:
            overhang += f["a"]
    height = part["max"][axis] - part["min"][axis]
    return contact, overhang, height


@register(
    "check_overhangs",
    "Find down-facing surfaces steeper than the printable overhang angle (default 45° from "
    "vertical) in the current orientation (Z up), excluding the faces on the print bed.",
    {**PS, **PARTS_ARG, "maxAngle": num("Largest printable overhang from vertical (deg)", 45)},
    PS_REQ,
)
async def check_overhangs(ctx, a):
    data, names = await _part_data(ctx, a, faces_data_script)
    angle = a.get("maxAngle", 45)
    lines = [f"Overhangs beyond {angle:g}° (Z up):"]
    for p in data:
        contact, overhang, _ = orientation_report(p, DOWNS["-Z"], angle)
        limit = math.sin(math.radians(angle))
        faces = [
            f["id"]
            for f in p["faces"]
            if f["n"][2] < -limit and not (f["planar"] and abs(f["c"][2] - p["min"][2]) < 0.01)
        ]
        state = "needs support" if overhang > 0 else "OK"
        lines.append(
            f"- {_label(p, names)}: {state}, overhang area {overhang:.0f} mm², bed contact "
            f"{contact:.0f} mm²" + (f", faces {faces[:12]}" if faces else "")
        )
    return "\n".join(lines)


@register(
    "suggest_print_orientation",
    "For each part, compare the six axis-aligned resting sides by bed contact area, "
    "overhang area and height, and recommend the best one.",
    {**PS, **PARTS_ARG, "maxAngle": num("Largest printable overhang from vertical (deg)", 45)},
    PS_REQ,
)
async def suggest_print_orientation(ctx, a):
    data, names = await _part_data(ctx, a, faces_data_script)
    angle = a.get("maxAngle", 45)
    lines = ["Print orientation (resting side = face direction pointing to the bed):"]
    for p in data:
        options = []
        for key, down in DOWNS.items():
            contact, overhang, height = orientation_report(p, down, angle)
            options.append((key, contact, overhang, height))
        best = max(options, key=lambda o: (o[1] > 0, -round(o[2]), o[1], -o[3]))
        lines.append(
            f"- {_label(p, names)}: rest on {best[0]} side (contact {best[1]:.0f} mm², "
            f"overhang {best[2]:.0f} mm², height {best[3]:.0f} mm)"
        )
        for o in options:
            lines.append(f"    {o[0]}: contact {o[1]:.0f}, overhang {o[2]:.0f}, height {o[3]:.0f}")
    return "\n".join(lines)


def print_estimate(
    volume_mm3: float,
    area_mm2: float,
    material: str,
    infill: float,
    wall: float,
    price: Optional[float] = None,
    diameter: float = 1.75,
):
    """(grams, metres of filament, cost) for a part printed with shells + infill."""
    mat = FILAMENTS.get(material.upper())
    if mat is None:
        raise ValueError(f"Unknown material {material}; use one of {', '.join(FILAMENTS)}")
    shell = min(volume_mm3, area_mm2 * wall)
    solid = shell + (volume_mm3 - shell) * infill / 100
    grams = solid / 1000 * mat["density"]
    metres = solid / (math.pi * (diameter / 2) ** 2) / 1000
    cost = grams / 1000 * (price if price is not None else mat["price"])
    return grams, metres, cost


PRINT_ARGS = {
    "material": string("Filament", "PLA", list(FILAMENTS)),
    "infill": num("Infill percentage", 20),
    "wall": num("Shell thickness in mm (perimeters x line width)", 1.2),
    "pricePerKg": num("Filament price per kg (default: typical price)"),
}


def estimate_from(a: Dict[str, Any], volume_mm3: float, area_mm2: float):
    """print_estimate with the PRINT_ARGS of a tool call."""
    return print_estimate(
        volume_mm3, area_mm2, a["material"], a["infill"], a["wall"], a.get("pricePerKg")
    )


@register(
    "estimate_print_material",
    "Estimate filament weight, length and cost per part from its volume and surface "
    "(shell thickness + infill).",
    {
        **PS,
        **PARTS_ARG,
        **PRINT_ARGS,
    },
    PS_REQ,
)
async def estimate_print_material(ctx, a):
    data, names = await _part_data(ctx, a, part_data_script)
    tg = tm = tc = 0.0
    lines = [f"{a['material']}, {a['infill']:g}% infill, {a['wall']:g} mm shells:"]
    for p in data:
        g, m, c = estimate_from(a, p["volume"], p["area"])
        tg, tm, tc = tg + g, tm + m, tc + c
        lines.append(f"- {_label(p, names)}: {g:.0f} g, {m:.1f} m, {c:.2f} €")
    lines.append(f"Total: {tg:.0f} g, {tm:.1f} m filament, {tc:.2f} €")
    return "\n".join(lines)


def thickness_script(query: str) -> str:
    return (
        "function(context is Context, queries) {\n  var out = [];\n"
        f"  for (var b in evaluateQuery(context, {query})) {{\n"
        "    for (var f in evaluateQuery(context, qOwnedByBody(b, EntityType.FACE))) {\n"
        '      var pl = try silent(evPlane(context, { "face" : f }));\n'
        "      if (pl == undefined) continue;\n"
        '      var tp = evFaceTangentPlane(context, { "face" : f, "parameter" : vector(0.5, 0.5) });\n'
        "      var start = tp.origin - pl.normal * 0.001 * millimeter;\n"
        '      var hits = try silent(evRaycast(context, { "entities" : b, "ray" : line(start, -pl.normal) }));\n'
        "      if (hits == undefined || size(hits) == 0) continue;\n"
        "      var t = hits[0].distance;\n"
        "      for (var h in hits) if (h.distance > 0.0005 * millimeter && h.distance < t) t = h.distance;\n"
        '      out = append(out, { "body" : transientQueriesToStrings(b), "face" : transientQueriesToStrings(f),\n'
        f'        "t" : t / {MM}, "at" : {_v("tp.origin")} }});\n'
        "    }\n  }\n  return out;\n}"
    )


@register(
    "check_wall_thickness",
    "Measure wall thickness behind planar faces (ray from the face centre inwards) and list "
    "walls thinner than a minimum, e.g. 2 extrusion widths (0.8 mm) or a structural limit.",
    {**PS, **PARTS_ARG, "minThickness": num("Minimum wall thickness (mm)", 1.2)},
    PS_REQ,
)
async def check_wall_thickness(ctx, a):
    data, names = await _part_data(ctx, a, thickness_script)
    limit = a.get("minThickness", 1.2)
    by_body: Dict[str, List[Dict[str, Any]]] = {}
    for r in data:
        by_body.setdefault(r["body"], []).append(r)
    lines = [f"Wall thickness (minimum {limit:g} mm):"]
    for body, rows in by_body.items():
        thinnest = min(rows, key=lambda r: r["t"])
        thin = [r for r in rows if r["t"] < limit - 1e-6]
        label = f"{names[body]} ({body})" if names.get(body) else body
        lines.append(
            f"- {label}: thinnest {thinnest['t']:.2f} mm at face {thinnest['face']}"
            + (f"; {len(thin)} face(s) below the minimum" if thin else "; OK")
        )
        for r in sorted(thin, key=lambda r: r["t"])[:10]:
            at = ", ".join(f"{c:.1f}" for c in r["at"])
            lines.append(f"    {r['t']:.2f} mm behind face {r['face']} at ({at})")
    return "\n".join(lines)


def small_features_script(query: str, min_edge: float, min_area: float) -> str:
    return (
        "function(context is Context, queries) {\n  var out = [];\n"
        f"  for (var b in evaluateQuery(context, {query})) {{\n"
        "    var edges = [];\n"
        "    for (var e in evaluateQuery(context, qOwnedByBody(b, EntityType.EDGE))) {\n"
        f'      var l = evLength(context, {{ "entities" : e }}) / {MM};\n'
        f"      if (l < {min_edge}) edges = append(edges, [transientQueriesToStrings(e), l]);\n"
        "    }\n    var faces = [];\n"
        "    for (var f in evaluateQuery(context, qOwnedByBody(b, EntityType.FACE))) {\n"
        f'      var ar = evArea(context, {{ "entities" : f }}) / {MM} ^ 2;\n'
        f"      if (ar < {min_area}) faces = append(faces, [transientQueriesToStrings(f), ar]);\n"
        "    }\n"
        '    out = append(out, { "id" : transientQueriesToStrings(b), "edges" : edges, "faces" : faces });\n'
        "  }\n  return out;\n}"
    )


@register(
    "check_small_features",
    "Find edges shorter and faces smaller than what the printer can resolve (default 0.4 mm "
    "/ 0.2 mm²), e.g. slivers left by booleans or tiny gaps.",
    {
        **PS,
        **PARTS_ARG,
        "minEdge": num("Shortest acceptable edge (mm)", 0.4),
        "minArea": num("Smallest acceptable face area (mm²)", 0.2),
    },
    PS_REQ,
)
async def check_small_features(ctx, a):
    min_edge, min_area = float(a.get("minEdge", 0.4)), float(a.get("minArea", 0.2))
    data, names = await _part_data(ctx, a, lambda q: small_features_script(q, min_edge, min_area))
    lines = [f"Edges < {min_edge:g} mm, faces < {min_area:g} mm²:"]
    for p in data:
        if not p["edges"] and not p["faces"]:
            lines.append(f"- {_label(p, names)}: OK")
            continue
        lines.append(
            f"- {_label(p, names)}: {len(p['edges'])} short edge(s), {len(p['faces'])} tiny face(s)"
        )
        for eid, length in p["edges"][:10]:
            lines.append(f"    edge {eid}: {length:.3f} mm")
        for fid, area in p["faces"][:10]:
            lines.append(f"    face {fid}: {area:.3f} mm²")
    return "\n".join(lines)


# --- Clearance and fit ---------------------------------------------------------------


def pairs_script(query: str) -> str:
    return (
        "function(context is Context, queries) {\n"
        f"  var bs = evaluateQuery(context, {query});\n  var out = [];\n"
        "  for (var i = 0; i < size(bs); i += 1)\n"
        "    for (var j = i + 1; j < size(bs); j += 1) {\n"
        '      var r = evDistance(context, { "side0" : bs[i], "side1" : bs[j] });\n'
        "      var kinds = [];\n"
        "      if (r.distance < 1e-9 * meter) {\n"
        '        var clashes = try silent(evCollision(context, { "tools" : bs[i], "targets" : bs[j] }));\n'
        '        if (clashes != undefined) for (var k in clashes) kinds = append(kinds, k["type"]);\n'
        "      }\n"
        '      out = append(out, { "a" : transientQueriesToStrings(bs[i]), "b" : transientQueriesToStrings(bs[j]),\n'
        f'        "d" : r.distance / {MM}, "clash" : kinds }});\n'
        "    }\n  return out;\n}"
    )


def classify_pair(row: Dict[str, Any]) -> str:
    kinds = [str(k) for k in row.get("clash") or []]
    if any(k.startswith("INTERFERE") or "IN_" in k for k in kinds):
        return "INTERFERES"
    if row["d"] < 1e-6:
        return "TOUCHES"
    return "GAP"


async def _pairs(ctx, a):
    ids_ = a.get("partIds")
    if ids_ and len(ids_) < 2:
        raise ValueError("Give at least two part IDs")
    data, names = await _part_data(ctx, a, pairs_script)
    return data, names


@register(
    "check_part_clearances",
    "Minimum distance between every pair of parts; lists pairs closer than the required "
    "clearance (e.g. 0.3-0.6 mm for printed drawers), touching or interfering.",
    {**PS, **PARTS_ARG, "minClearance": num("Required clearance (mm)", 0.3)},
    PS_REQ,
)
async def check_part_clearances(ctx, a):
    data, names = await _pairs(ctx, a)
    limit = a.get("minClearance", 0.3)
    lab = lambda i: f"{names[i]} ({i})" if names.get(i) else i  # noqa: E731
    problems = [r for r in data if r["d"] < limit]
    lines = [f"{len(data)} pair(s) checked, {len(problems)} closer than {limit:g} mm:"]
    for r in sorted(problems, key=lambda r: r["d"]):
        lines.append(
            f"- {classify_pair(r)}: {lab(r['a'])} / {lab(r['b'])}, distance {r['d']:.3f} mm"
        )
    if not problems:
        closest = min(data, key=lambda r: r["d"]) if data else None
        if closest:
            lines.append(
                f"Closest pair: {lab(closest['a'])} / {lab(closest['b'])} at {closest['d']:.3f} mm"
            )
    return "\n".join(lines)


@register(
    "check_part_collisions",
    "Detect parts in a Part Studio that overlap (interfere) rather than just touch, e.g. a "
    "drawer that is larger than its opening.",
    {**PS, **PARTS_ARG},
    PS_REQ,
)
async def check_part_collisions(ctx, a):
    data, names = await _pairs(ctx, a)
    lab = lambda i: f"{names[i]} ({i})" if names.get(i) else i  # noqa: E731
    bad = [r for r in data if classify_pair(r) == "INTERFERES"]
    touching = [r for r in data if classify_pair(r) == "TOUCHES"]
    lines = [f"{len(bad)} interfering and {len(touching)} touching pair(s):"]
    lines += [f"- INTERFERES: {lab(r['a'])} / {lab(r['b'])}" for r in bad]
    lines += [f"- touches: {lab(r['a'])} / {lab(r['b'])}" for r in touching]
    return "\n".join(lines) if bad or touching else "No parts touch or overlap."


def fit_script(drawer: str, housing: str) -> str:
    rays = ", ".join(
        f'"{k}" : vector({x}, {y}, {z})'
        for k, (x, y, z) in {
            "+X": (1, 0, 0),
            "-X": (-1, 0, 0),
            "+Y": (0, 1, 0),
            "+Z": (0, 0, 1),
            "-Z": (0, 0, -1),
        }.items()
    )
    return (
        "function(context is Context, queries) {\n"
        f"  var dr = {q_ids([drawer])};\n  var hs = {q_ids([housing])};\n"
        '  var bb = evBox3d(context, { "topology" : dr, "tight" : true });\n'
        "  var c = (bb.minCorner + bb.maxCorner) / 2;\n"
        f"  var dirs = {{ {rays} }};\n  var gaps = {{}};\n"
        "  for (var k, v in dirs) {\n"
        '    var hits = try silent(evRaycast(context, { "entities" : hs, "ray" : line(c, v) }));\n'
        "    if (hits != undefined && size(hits) > 0) {\n"
        "      var half = abs(dot(bb.maxCorner - c, v));\n"
        f"      gaps[k] = (hits[0].distance - half) / {MM};\n"
        "    }\n  }\n"
        '  var r = evDistance(context, { "side0" : dr, "side1" : hs });\n'
        "  var kinds = [];\n"
        '  var clashes = try silent(evCollision(context, { "tools" : dr, "targets" : hs }));\n'
        '  if (clashes != undefined) for (var k in clashes) kinds = append(kinds, k["type"]);\n'
        f'  return {{ "gaps" : gaps, "d" : r.distance / {MM}, "clash" : kinds,\n'
        f'    "size" : {_v("(bb.maxCorner - bb.minCorner)")} }};\n'
        "}"
    )


@register(
    "check_drawer_fit",
    "Check how a drawer sits in its housing: gap to the housing to the left/right (X), "
    "back (+Y), top and bottom (Z), minimum distance, and whether they touch or interfere.",
    {
        **PS,
        "drawerPartId": string("Part ID of the drawer"),
        "housingPartId": string("Part ID of the housing/cabinet"),
        "minClearance": num("Required gap per side (mm)", 0.3),
    },
    PS_REQ + ["drawerPartId", "housingPartId"],
)
async def check_drawer_fit(ctx, a):
    d, w, e = dwe(a)
    r = await evaluate(ctx, d, w, e, fit_script(a["drawerPartId"], a["housingPartId"]))
    if not r:
        raise ValueError("Could not evaluate the parts; check both part IDs")
    limit = a.get("minClearance", 0.3)
    size = r.get("size") or [0, 0, 0]
    lines = [f"Drawer {size[0]:.1f} x {size[1]:.1f} x {size[2]:.1f} mm in the housing:"]
    for key, label in (
        ("-X", "left"),
        ("+X", "right"),
        ("+Y", "back"),
        ("-Z", "bottom"),
        ("+Z", "top"),
    ):
        gap = (r.get("gaps") or {}).get(key)
        if gap is None:
            lines.append(f"- {label}: open (no housing wall)")
        else:
            flag = "OK" if gap >= limit - 1e-6 else "TOO TIGHT"
            lines.append(f"- {label}: {gap:.2f} mm {flag}")
    state = classify_pair({"d": r.get("d", 0), "clash": r.get("clash")})
    lines.append(f"Minimum distance {r.get('d', 0):.3f} mm ({state})")
    if state != "GAP":
        lines.append(
            "The drawer touches or overlaps the housing somewhere: check the front "
            "(flush faces), the grip and the drawer stop positions."
        )
    return "\n".join(lines)


# --- Selection helpers -----------------------------------------------------------------


def edge_filter_script(query: str, filter_: str, exclude_bottom: bool) -> str:
    return (
        "function(context is Context, queries) {\n"
        + HELPERS
        + f"\n  var sel = mcpEdges(context, {query}, {filter_!r}, {str(exclude_bottom).lower()});\n".replace(
            "'", '"'
        )
        + "  var out = [];\n"
        "  for (var e in evaluateQuery(context, sel)) {\n"
        '    var m = evEdgeTangentLine(context, { "edge" : e, "parameter" : 0.5 }).origin;\n'
        '    out = append(out, { "id" : transientQueriesToStrings(e),\n'
        f'      "l" : evLength(context, {{ "entities" : e }}) / {MM}, "m" : {_v("m")} }});\n'
        "  }\n  return out;\n}"
    )


@register(
    "find_edges",
    "Find edge IDs of parts by rule (ALL, VERTICAL, HORIZONTAL, TOP, BOTTOM, FRONT, BACK, "
    "CONVEX, CONCAVE) and length range, e.g. for create_fillet or create_chamfer.",
    {
        **PS,
        **PARTS_ARG,
        "filter": string(
            "Edge rule",
            "ALL",
            [
                "ALL",
                "VERTICAL",
                "HORIZONTAL",
                "TOP",
                "BOTTOM",
                "FRONT",
                "BACK",
                "CONVEX",
                "CONCAVE",
            ],
        ),
        "excludeBottom": boolean("Leave out the edges of the bottom face"),
        "minLength": num("Minimum edge length (mm)", 0),
        "maxLength": num("Maximum edge length (mm, 0 = no limit)", 0),
    },
    PS_REQ,
)
async def find_edges(ctx, a):
    d, w, e = dwe(a)
    script = edge_filter_script(
        bodies_query(a.get("partIds")), a.get("filter", "ALL"), bool(a.get("excludeBottom"))
    )
    rows = await evaluate(ctx, d, w, e, script) or []
    lo, hi = a.get("minLength", 0) or 0, a.get("maxLength", 0) or 0
    rows = [r for r in rows if r["l"] >= lo and (not hi or r["l"] <= hi)]
    if not rows:
        return "No matching edges."
    lines = [f"{len(rows)} edge(s): {[r['id'] for r in rows]}"]
    for r in rows[:60]:
        lines.append(
            f"- {r['id']}: {r['l']:.2f} mm, mid ({r['m'][0]:.1f}, {r['m'][1]:.1f}, {r['m'][2]:.1f})"
        )
    return "\n".join(lines)


@register(
    "find_faces",
    "Find face IDs of parts by normal direction (+X..-Z), planarity and area, e.g. the top "
    "face to sketch on or the front faces of drawers.",
    {
        **PS,
        **PARTS_ARG,
        "normal": string("Face normal direction", None, list(DOWNS)),
        "planarOnly": boolean("Only planar faces", False),
        "minArea": num("Minimum area (mm²)", 0),
        "extreme": boolean("Only the outermost faces along the normal (e.g. the very top)", False),
    },
    PS_REQ,
)
async def find_faces(ctx, a):
    data, names = await _part_data(ctx, a, faces_data_script)
    want = DOWNS.get(a.get("normal") or "")
    out = []
    for p in data:
        for f in p["faces"]:
            if a.get("planarOnly") and not f["planar"]:
                continue
            if f["a"] < (a.get("minArea") or 0):
                continue
            if want:
                if sum(f["n"][i] * want[i] for i in range(3)) < 0.999:
                    continue
                if a.get("extreme"):
                    axis = [i for i in range(3) if want[i]][0]
                    edge = p["max"][axis] if want[axis] > 0 else p["min"][axis]
                    if abs(f["c"][axis] - edge) > 0.01:
                        continue
            out.append((p, f))
    if not out:
        return "No matching faces."
    lines = [f"{len(out)} face(s): {[f['id'] for _, f in out]}"]
    for p, f in out[:60]:
        c = f["c"]
        lines.append(
            f"- {f['id']} on {_label(p, names)}: {f['a']:.0f} mm², centre ({c[0]:.1f}, {c[1]:.1f}, {c[2]:.1f})"
        )
    return "\n".join(lines)


# --- Stability -----------------------------------------------------------------------


def stability(
    parts: List[Dict[str, Any]],
    density: float,
    fill: float,
    load_kg: float = 0.0,
    load_at: Optional[List[float]] = None,
):
    """Centre of mass, footprint and tipping angles of a free-standing assembly of parts."""
    g = 9.81
    masses = [p["volume"] / 1000 * density * fill / 1000 for p in parts]  # kg
    total = sum(masses)
    com = [sum(m * p["centroid"][i] for m, p in zip(masses, parts)) for i in range(3)]
    if load_kg and load_at:
        com = [com[i] + load_kg * load_at[i] for i in range(3)]
        total += load_kg
    com = [c / total for c in com]
    floor = min(p["min"][2] for p in parts)
    feet = [p for p in parts if p["min"][2] <= floor + 1.0]
    x0 = min(p["min"][0] for p in feet)
    x1 = max(p["max"][0] for p in feet)
    y0 = min(p["min"][1] for p in feet)
    y1 = max(p["max"][1] for p in feet)
    top = max(p["max"][2] for p in parts)
    h = max(com[2] - floor, 1e-9)
    edges = {
        "front (-Y)": com[1] - y0,
        "back (+Y)": y1 - com[1],
        "left (-X)": com[0] - x0,
        "right (+X)": x1 - com[0],
    }
    result = {"mass": total, "com": com, "footprint": (x0, x1, y0, y1), "edges": {}}
    for name, dist in edges.items():
        angle = math.degrees(math.atan2(dist, h))
        force = total * g * dist / max(top - floor, 1e-9)  # horizontal push at the top
        result["edges"][name] = (dist, angle, force)
    return result


@register(
    "check_stability",
    "Tipping check for a free-standing stand: centre of mass (parts + optional monitor load), "
    "footprint, tipping angle and the horizontal push at the top that tips it over each edge.",
    {
        **PS,
        **PARTS_ARG,
        "density": num("Material density g/cm³", 1.24),
        "fill": num("Material fraction of printed parts (0..1)", 0.4),
        "loadKg": num("Extra load, e.g. monitor weight in kg", 0),
        "loadAt": {
            "type": "array",
            "items": {"type": "number"},
            "description": "Load centre [x, y, z] in mm",
        },
    },
    PS_REQ,
)
async def check_stability(ctx, a):
    data, _ = await _part_data(ctx, a, part_data_script)
    r = stability(
        data, a.get("density", 1.24), a.get("fill", 0.4), a.get("loadKg", 0), a.get("loadAt")
    )
    c = r["com"]
    x0, x1, y0, y1 = r["footprint"]
    lines = [
        f"Total mass {r['mass']:.2f} kg, centre of mass ({c[0]:.1f}, {c[1]:.1f}, {c[2]:.1f}) mm",
        f"Footprint X {x0:.0f}..{x1:.0f}, Y {y0:.0f}..{y1:.0f} mm",
    ]
    for name, (dist, angle, force) in r["edges"].items():
        state = "UNSTABLE" if dist <= 0 else ("low" if angle < 10 else "OK")
        lines.append(
            f"- {name}: {dist:.0f} mm inside, tips at {angle:.1f}°, push {force:.1f} N at top ({state})"
        )
    return "\n".join(lines)

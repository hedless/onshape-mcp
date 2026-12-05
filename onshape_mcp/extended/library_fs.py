"""FeatureScript source of the "MCP Library" Feature Studio.

The library holds parametric generators for furniture-like 3D printed parts such as a
monitor riser with drawers: boxes, trays, drawer cabinets, drawers, hole/slot/pocket
patterns, ribs, rims, rails, bosses, filter-based fillets and print-bed splitting.

Every feature is described once (:class:`LibFeature`); from that description this module
generates

* the Feature Studio source (``library_source``),
* the feature payload sent to a Part Studio (``library_payload``), and
* a self-contained evaluation script (``eval_script``) that runs features through
  ``defineFeature`` in a throw-away context, used to check the code live without
  changing a document.

All lengths are millimetres. World axes: X = width (left/right), Y = depth (front at the
smaller Y), Z = height.
"""

import json
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional

from .params import feature, p_bool, p_quantity, p_query, p_string

FS_VERSION = "3132"
LIBRARY_STUDIO = "MCP Library"
LIBRARY_REVISION = 1
LIBRARY_MARKER = f"// MCP library revision {LIBRARY_REVISION}"

LENGTH, COUNT, REAL, ANGLE, BOOL, STRING, PARTS = (
    "length",
    "count",
    "real",
    "angle",
    "bool",
    "string",
    "parts",
)

DIRECTIONS = ["+X", "-X", "+Y", "-Y", "+Z", "-Z"]


@dataclass
class LP:
    """A library feature parameter."""

    id: str
    kind: str
    doc: str
    default: Any = None
    enum: Optional[List[str]] = None


@dataclass
class LibFeature:
    name: str
    title: str
    params: List[LP]
    body: str
    doc: str = ""
    param_map: Dict[str, LP] = field(init=False)

    def __post_init__(self):
        self.param_map = {p.id: p for p in self.params}


# --- Shared helper functions (top-level consts, also valid inside a lambda) ----------

HELPERS = r"""
const mcpBox = function(context is Context, id is Id, a is Vector, b is Vector)
{
    fCuboid(context, id, {
            "corner1" : vector(min(a[0], b[0]), min(a[1], b[1]), min(a[2], b[2])),
            "corner2" : vector(max(a[0], b[0]), max(a[1], b[1]), max(a[2], b[2])) });
    return qCreatedBy(id, EntityType.BODY);
};

const mcpCyl = function(context is Context, id is Id, bottom is Vector, top is Vector, r)
{
    fCylinder(context, id, { "bottomCenter" : bottom, "topCenter" : top, "radius" : r });
    return qCreatedBy(id, EntityType.BODY);
};

const mcpCut = function(context is Context, id is Id, targets is Query, tools is Query)
{
    if (size(evaluateQuery(context, tools)) == 0)
        return;
    if (size(evaluateQuery(context, targets)) == 0)
        throw regenError("No target parts selected");
    opBoolean(context, id, { "tools" : tools, "targets" : targets,
                "operationType" : BooleanOperationType.SUBTRACTION });
};

const mcpJoin = function(context is Context, id is Id, bodies is Query)
{
    if (size(evaluateQuery(context, bodies)) > 1)
        opBoolean(context, id, { "tools" : bodies, "operationType" : BooleanOperationType.UNION });
};

const mcpAddTo = function(context is Context, id is Id, targets is Query, tools is Query)
{
    if (size(evaluateQuery(context, targets)) == 0 || size(evaluateQuery(context, tools)) == 0)
        return;
    opBoolean(context, id, { "tools" : tools, "targets" : targets,
                "operationType" : BooleanOperationType.UNION,
                "targetsAndToolsNeedGrouping" : true });
};

const mcpDir = function(s is string)
{
    if (s == "+X" || s == "X")
        return vector(1, 0, 0);
    if (s == "-X")
        return vector(-1, 0, 0);
    if (s == "+Y" || s == "Y")
        return vector(0, 1, 0);
    if (s == "-Y")
        return vector(0, -1, 0);
    if (s == "+Z" || s == "Z")
        return vector(0, 0, 1);
    if (s == "-Z")
        return vector(0, 0, -1);
    throw regenError("Direction must be +X, -X, +Y, -Y, +Z or -Z, not " ~ s);
};

const mcpAxes = function(dir is Vector)
{
    if (abs(dir[0]) > 0.5)
        return [vector(0, 1, 0), vector(0, 0, 1)];
    if (abs(dir[1]) > 0.5)
        return [vector(1, 0, 0), vector(0, 0, 1)];
    return [vector(1, 0, 0), vector(0, 1, 0)];
};

const mcpRoundVertical = function(context is Context, id is Id, body is Query, dir is Vector, r)
{
    if (r > 0 * meter)
        opFillet(context, id, { "entities" : qParallelEdges(qOwnedByBody(body, EntityType.EDGE), dir),
                    "radius" : r });
};

const mcpHoleTool = function(context is Context, id is Id, entry is Vector, dir is Vector, dia, depth,
    holeType is string, headDia, headDepth, csAngle)
{
    var back = entry - dir * millimeter;
    mcpCyl(context, id + "hole", back, entry + dir * depth, dia / 2);
    if (holeType == "CBORE" && headDia > dia && headDepth > 0 * meter)
        mcpCyl(context, id + "cbore", back, entry + dir * headDepth, headDia / 2);
    if (holeType == "CSINK" && headDia > dia)
    {
        var h = (headDia - dia) / 2 / tan(csAngle / 2);
        fCone(context, id + "csink", { "topCenter" : back, "bottomCenter" : entry + dir * h,
                    "topRadius" : headDia / 2 + millimeter * tan(csAngle / 2), "bottomRadius" : dia / 2 });
    }
};

const mcpSlotTool = function(context is Context, id is Id, c is Vector, dir is Vector, u is Vector, len, w, depth)
{
    var p = cross(dir, u);
    var half = (len - w) / 2;
    var back = c - dir * millimeter;
    var front = c + dir * depth;
    if (half > 0 * meter)
    {
        mcpBox(context, id + "box", back - u * half - p * (w / 2), front + u * half + p * (w / 2));
        mcpCyl(context, id + "end1", back - u * half, front - u * half, w / 2);
        mcpCyl(context, id + "end2", back + u * half, front + u * half, w / 2);
    }
    else
        mcpCyl(context, id + "end1", back, front, w / 2);
};

const mcpDrawerBody = function(context is Context, id is Id, p is Vector, s is Vector, wall, bottom, front,
    grip, gripType is string)
{
    if (s[0] <= 2 * wall || s[1] <= front + wall || s[2] <= bottom)
        throw regenError("Drawer too small for its wall thicknesses");
    var outer = mcpBox(context, id + "outer", p, p + s);
    mcpBox(context, id + "tool" + "inner", vector(p[0] + wall, p[1] + front, p[2] + bottom),
        vector(p[0] + s[0] - wall, p[1] + s[1] - wall, p[2] + s[2] + millimeter));
    if (grip > 0 * meter && gripType != "NONE")
    {
        var cx = p[0] + s[0] / 2;
        var cz = gripType == "HOLE" ? p[2] + s[2] * 0.65 : p[2] + s[2];
        mcpCyl(context, id + "tool" + "grip", vector(cx, p[1] - millimeter, cz),
            vector(cx, p[1] + front + millimeter, cz), grip / 2);
    }
    mcpCut(context, id + "cut", outer, qCreatedBy(id + "tool", EntityType.BODY));
    return outer;
};

const mcpEdges = function(context is Context, parts is Query, filter is string, excludeBottom is boolean)
{
    var all = [];
    for (var body in evaluateQuery(context, parts))
    {
        var edges = qOwnedByBody(body, EntityType.EDGE);
        var faces = qOwnedByBody(body, EntityType.FACE);
        var bb = evBox3d(context, { "topology" : body, "tight" : true });
        var sel = edges;
        if (filter == "VERTICAL")
            sel = qParallelEdges(edges, vector(0, 0, 1));
        else if (filter == "HORIZONTAL")
            sel = qSubtraction(edges, qParallelEdges(edges, vector(0, 0, 1)));
        else if (filter == "TOP")
            sel = qAdjacent(qCoincidesWithPlane(faces, plane(bb.maxCorner, vector(0, 0, 1))), AdjacencyType.EDGE, EntityType.EDGE);
        else if (filter == "BOTTOM")
            sel = qAdjacent(qCoincidesWithPlane(faces, plane(bb.minCorner, vector(0, 0, 1))), AdjacencyType.EDGE, EntityType.EDGE);
        else if (filter == "FRONT")
            sel = qAdjacent(qCoincidesWithPlane(faces, plane(bb.minCorner, vector(0, 1, 0))), AdjacencyType.EDGE, EntityType.EDGE);
        else if (filter == "BACK")
            sel = qAdjacent(qCoincidesWithPlane(faces, plane(bb.maxCorner, vector(0, 1, 0))), AdjacencyType.EDGE, EntityType.EDGE);
        else if (filter == "CONVEX" || filter == "CONCAVE")
        {
            var keep = [];
            for (var e in evaluateQuery(context, edges))
            {
                var cv = try silent(evEdgeConvexity(context, { "edge" : e }));
                if ((filter == "CONVEX" && cv == EdgeConvexityType.CONVEX) ||
                    (filter == "CONCAVE" && cv == EdgeConvexityType.CONCAVE))
                    keep = append(keep, e);
            }
            sel = qUnion(keep);
        }
        else if (filter != "ALL")
            throw regenError("Unknown edge filter " ~ filter);
        if (excludeBottom)
            sel = qSubtraction(sel, qAdjacent(qCoincidesWithPlane(faces, plane(bb.minCorner, vector(0, 0, 1))),
                        AdjacencyType.EDGE, EntityType.EDGE));
        all = append(all, sel);
    }
    return qUnion(all);
};

const mcpGridPoint = function(base is Vector, ax is array, i is number, j is number, pu, pv)
{
    return base + ax[0] * (i * pu) + ax[1] * (j * pv);
};
"""

# --- Feature definitions ------------------------------------------------------------

POS = [
    LP("x", LENGTH, "X position", 0),
    LP("y", LENGTH, "Y position", 0),
    LP("z", LENGTH, "Z position", 0),
]
PARTS_P = LP("parts", PARTS, "Target part IDs")
DIR_P = LP("direction", STRING, "Cut direction into the material", "-Z", DIRECTIONS)
GRID = [
    LP("countU", COUNT, "Number along the first in-plane axis", 1),
    LP("countV", COUNT, "Number along the second in-plane axis", 1),
    LP("pitchU", LENGTH, "Spacing along the first in-plane axis", 0),
    LP("pitchV", LENGTH, "Spacing along the second in-plane axis", 0),
]

FEATURES: Dict[str, LibFeature] = {}


def _add(f: LibFeature) -> None:
    FEATURES[f.name] = f


_add(
    LibFeature(
        "mcpCuboid",
        "MCP box",
        [
            *POS,
            LP("sx", LENGTH, "Size in X"),
            LP("sy", LENGTH, "Size in Y"),
            LP("sz", LENGTH, "Size in Z"),
            LP("radius", LENGTH, "Radius of the vertical edges (0 = sharp)", 0),
            LP("centered", BOOL, "Centre the box on x/y (z stays the bottom)", False),
        ],
        r"""
        var p = vector(d.x, d.y, d.z);
        if (d.centered)
            p = p - vector(d.sx / 2, d.sy / 2, 0 * meter);
        var b = mcpBox(context, id + "body", p, p + vector(d.sx, d.sy, d.sz));
        mcpRoundVertical(context, id + "round", b, vector(0, 0, 1), d.radius);
        """,
    )
)

_add(
    LibFeature(
        "mcpCylinder",
        "MCP cylinder",
        [
            *POS,
            LP("radius", LENGTH, "Radius"),
            LP("height", LENGTH, "Height"),
            LP("direction", STRING, "Axis direction from the base point", "+Z", DIRECTIONS),
        ],
        r"""
        var p = vector(d.x, d.y, d.z);
        mcpCyl(context, id + "body", p, p + mcpDir(d.direction) * d.height, d.radius);
        """,
    )
)

_add(
    LibFeature(
        "mcpTray",
        "MCP tray",
        [
            *POS,
            LP("sx", LENGTH, "Outer size in X"),
            LP("sy", LENGTH, "Outer size in Y"),
            LP("sz", LENGTH, "Outer height"),
            LP("wall", LENGTH, "Wall thickness", 2),
            LP("bottom", LENGTH, "Bottom thickness", 2),
            LP("radius", LENGTH, "Outer radius of the vertical edges", 0),
            LP("centered", BOOL, "Centre on x/y", False),
        ],
        r"""
        var p = vector(d.x, d.y, d.z);
        if (d.centered)
            p = p - vector(d.sx / 2, d.sy / 2, 0 * meter);
        var s = vector(d.sx, d.sy, d.sz);
        var b = mcpBox(context, id + "body", p, p + s);
        mcpRoundVertical(context, id + "round", b, vector(0, 0, 1), d.radius);
        var inner = mcpBox(context, id + "tool", p + vector(d.wall, d.wall, d.bottom),
            p + s - vector(d.wall, d.wall, -1 * millimeter));
        mcpRoundVertical(context, id + "roundInner", inner, vector(0, 0, 1), d.radius - d.wall);
        mcpCut(context, id + "cut", b, inner);
        """,
    )
)

_add(
    LibFeature(
        "mcpRiser",
        "MCP monitor riser",
        [
            LP("x", LENGTH, "X of the centre", 0),
            LP("y", LENGTH, "Y of the front edge", 0),
            LP("z", LENGTH, "Z of the bottom", 0),
            LP("width", LENGTH, "Overall width (X)", 500),
            LP("depth", LENGTH, "Overall depth (Y)", 250),
            LP("height", LENGTH, "Overall height (Z)", 120),
            LP("deck", LENGTH, "Thickness of the top deck", 8),
            LP("leg", LENGTH, "Thickness of the side legs", 8),
            LP("middleLeg", BOOL, "Add a centre leg", False),
            LP("backWall", LENGTH, "Back wall thickness between the legs (0 = open)", 0),
            LP(
                "cableWidth",
                LENGTH,
                "Width of a cable cutout at the back of the deck (0 = none)",
                0,
            ),
            LP("cableDepth", LENGTH, "Depth of the cable cutout from the back edge", 0),
            LP("radius", LENGTH, "Radius of the vertical outer edges", 0),
        ],
        r"""
        var x0 = d.x - d.width / 2;
        var y0 = d.y;
        var z0 = d.z;
        var top = z0 + d.height;
        var under = top - d.deck;
        if (d.deck >= d.height || 2 * d.leg >= d.width)
            throw regenError("Deck or legs too thick for the riser size");
        mcpBox(context, id + "body" + "deck", vector(x0, y0, under), vector(x0 + d.width, y0 + d.depth, top));
        mcpBox(context, id + "body" + "legL", vector(x0, y0, z0), vector(x0 + d.leg, y0 + d.depth, under));
        mcpBox(context, id + "body" + "legR", vector(x0 + d.width - d.leg, y0, z0), vector(x0 + d.width, y0 + d.depth, under));
        if (d.middleLeg)
            mcpBox(context, id + "body" + "legM", vector(d.x - d.leg / 2, y0, z0), vector(d.x + d.leg / 2, y0 + d.depth, under));
        if (d.backWall > 0 * meter)
            mcpBox(context, id + "body" + "back", vector(x0 + d.leg, y0 + d.depth - d.backWall, z0),
                vector(x0 + d.width - d.leg, y0 + d.depth, under));
        var body = qCreatedBy(id + "body", EntityType.BODY);
        mcpJoin(context, id + "join", body);
        mcpRoundVertical(context, id + "round", body, vector(0, 0, 1), d.radius);
        if (d.cableWidth > 0 * meter && d.cableDepth > 0 * meter)
        {
            var t = mcpBox(context, id + "tool", vector(d.x - d.cableWidth / 2, y0 + d.depth - d.cableDepth, under - millimeter),
                vector(d.x + d.cableWidth / 2, y0 + d.depth + millimeter, top + millimeter));
            mcpCut(context, id + "cable", body, t);
        }
        """,
    )
)

DRAWER_PARAMS = [
    LP("clearance", LENGTH, "Gap between drawer and opening on each side", 0.6),
    LP("drawerWall", LENGTH, "Drawer side/back wall thickness", 2),
    LP("drawerBottom", LENGTH, "Drawer bottom thickness", 2),
    LP("front", LENGTH, "Drawer front thickness", 4),
    LP("grip", LENGTH, "Grip diameter (0 = none)", 40),
    LP("gripType", STRING, "Grip shape", "NOTCH", ["NOTCH", "HOLE", "NONE"]),
    LP("pullOut", LENGTH, "How far the drawers are pulled out", 0),
]

_add(
    LibFeature(
        "mcpCabinet",
        "MCP drawer cabinet",
        [
            LP("x", LENGTH, "X of the centre", 0),
            LP("y", LENGTH, "Y of the front face", 0),
            LP("z", LENGTH, "Z of the bottom", 0),
            LP("width", LENGTH, "Outer width (X)", 500),
            LP("depth", LENGTH, "Outer depth (Y)", 250),
            LP("height", LENGTH, "Outer height (Z)", 150),
            LP("cols", COUNT, "Columns of cells", 2),
            LP("rows", COUNT, "Rows of cells", 1),
            LP(
                "cellTypes",
                STRING,
                "One letter per cell, row by row from the top left: D = drawer, F = open "
                "compartment (missing letters = D)",
                "",
            ),
            LP("wall", LENGTH, "Outer side wall thickness", 4),
            LP("deck", LENGTH, "Top deck thickness", 8),
            LP("bottom", LENGTH, "Bottom plate thickness", 5),
            LP("back", LENGTH, "Back wall thickness", 3),
            LP("divider", LENGTH, "Divider wall thickness", 4),
            *DRAWER_PARAMS,
        ],
        r"""
        var x0 = d.x - d.width / 2;
        var y0 = d.y;
        var z0 = d.z;
        var cw = (d.width - 2 * d.wall - (d.cols - 1) * d.divider) / d.cols;
        var ch = (d.height - d.deck - d.bottom - (d.rows - 1) * d.divider) / d.rows;
        var cd = d.depth - d.back;
        if (cw <= 2 * d.clearance || ch <= 2 * d.clearance || cd <= d.clearance)
            throw regenError("Cells too small for the given wall thicknesses");
        var housing = mcpBox(context, id + "housing", vector(x0, y0, z0), vector(x0 + d.width, y0 + d.depth, z0 + d.height));
        var types = splitIntoCharacters(d.cellTypes);
        var n = 0;
        for (var r = 0; r < d.rows; r += 1)
        {
            for (var c = 0; c < d.cols; c += 1)
            {
                var cx = x0 + d.wall + c * (cw + d.divider);
                var cz = z0 + d.height - d.deck - (r + 1) * ch - r * d.divider;
                mcpBox(context, id + "tool" + ("cell" ~ n), vector(cx, y0 - millimeter, cz), vector(cx + cw, y0 + cd, cz + ch));
                n += 1;
            }
        }
        mcpCut(context, id + "cells", housing, qCreatedBy(id + "tool", EntityType.BODY));
        n = 0;
        for (var r = 0; r < d.rows; r += 1)
        {
            for (var c = 0; c < d.cols; c += 1)
            {
                var cx = x0 + d.wall + c * (cw + d.divider);
                var cz = z0 + d.height - d.deck - (r + 1) * ch - r * d.divider;
                var t = n < size(types) ? types[n] : "D";
                if (t == "D" || t == "d")
                    mcpDrawerBody(context, id + ("drawer" ~ n),
                        vector(cx + d.clearance, y0 - d.pullOut, cz + d.clearance),
                        vector(cw - 2 * d.clearance, cd - d.clearance, ch - 2 * d.clearance),
                        d.drawerWall, d.drawerBottom, d.front, d.grip, d.gripType);
                n += 1;
            }
        }
        """,
        "Housing with a grid of open cells; drawers fill the cells marked D.",
    )
)

_add(
    LibFeature(
        "mcpDrawer",
        "MCP drawer",
        [
            LP("x", LENGTH, "X of the opening's left side"),
            LP("y", LENGTH, "Y of the opening's front"),
            LP("z", LENGTH, "Z of the opening's bottom"),
            LP("width", LENGTH, "Opening width (X)"),
            LP("depth", LENGTH, "Opening depth (Y)"),
            LP("height", LENGTH, "Opening height (Z)"),
            *DRAWER_PARAMS,
        ],
        r"""
        var c = d.clearance;
        mcpDrawerBody(context, id + "drawer", vector(d.x + c, d.y - d.pullOut, d.z + c),
            vector(d.width - 2 * c, d.depth - c, d.height - 2 * c),
            d.drawerWall, d.drawerBottom, d.front, d.grip, d.gripType);
        """,
    )
)

_add(
    LibFeature(
        "mcpEdgeFinish",
        "MCP edge finish",
        [
            PARTS_P,
            LP(
                "filter",
                STRING,
                "Which edges",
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
            LP("size", LENGTH, "Fillet radius or chamfer width", 1),
            LP("chamfer", BOOL, "Chamfer instead of fillet", False),
            LP("excludeBottom", BOOL, "Keep the edges of the bottom face sharp (print bed)", False),
        ],
        r"""
        var edges = mcpEdges(context, d.parts, d.filter, d.excludeBottom);
        if (size(evaluateQuery(context, edges)) == 0)
            throw regenError("No edges match filter " ~ d.filter);
        if (d.chamfer)
            opChamfer(context, id + "chamfer", { "entities" : edges, "chamferType" : ChamferType.EQUAL_OFFSETS, "width" : d.size });
        else
            opFillet(context, id + "fillet", { "entities" : edges, "radius" : d.size });
        """,
        "Fillet or chamfer edges chosen by a rule that is re-evaluated on every rebuild.",
    )
)

_add(
    LibFeature(
        "mcpHoles",
        "MCP holes",
        [
            PARTS_P,
            *POS,
            DIR_P,
            *GRID,
            LP("diameter", LENGTH, "Hole diameter"),
            LP("depth", LENGTH, "Hole depth (0 = through all)", 0),
            LP("holeType", STRING, "Hole type", "SIMPLE", ["SIMPLE", "CBORE", "CSINK"]),
            LP("headDiameter", LENGTH, "Counterbore / countersink diameter", 0),
            LP("headDepth", LENGTH, "Counterbore depth", 0),
            LP("csinkAngle", ANGLE, "Countersink angle", 90),
        ],
        r"""
        var dir = mcpDir(d.direction);
        var ax = mcpAxes(dir);
        var depth = d.depth > 0 * meter ? d.depth : 2 * meter;
        for (var i = 0; i < d.countU; i += 1)
            for (var j = 0; j < d.countV; j += 1)
                mcpHoleTool(context, id + "tool" + ("h" ~ i ~ "x" ~ j),
                    mcpGridPoint(vector(d.x, d.y, d.z), ax, i, j, d.pitchU, d.pitchV), dir,
                    d.diameter, depth, d.holeType, d.headDiameter, d.headDepth, d.csinkAngle);
        mcpCut(context, id + "cut", d.parts, qCreatedBy(id + "tool", EntityType.BODY));
        """,
        "Grid of simple, counterbored or countersunk holes starting at x/y/z on the surface.",
    )
)

_add(
    LibFeature(
        "mcpFootPockets",
        "MCP foot pockets",
        [
            PARTS_P,
            LP("inset", LENGTH, "Distance of the pocket centres from the outer edges", 15),
            LP("diameter", LENGTH, "Pocket diameter", 10),
            LP("depth", LENGTH, "Pocket depth", 1.5),
        ],
        r"""
        var bb = evBox3d(context, { "topology" : d.parts, "tight" : true });
        var a = bb.minCorner;
        var b = bb.maxCorner;
        var pts = [vector(a[0] + d.inset, a[1] + d.inset, a[2]), vector(b[0] - d.inset, a[1] + d.inset, a[2]),
                vector(a[0] + d.inset, b[1] - d.inset, a[2]), vector(b[0] - d.inset, b[1] - d.inset, a[2])];
        for (var k = 0; k < 4; k += 1)
            mcpHoleTool(context, id + "tool" + ("f" ~ k), pts[k], vector(0, 0, 1), d.diameter, d.depth,
                "SIMPLE", 0 * meter, 0 * meter, 90 * degree);
        mcpCut(context, id + "cut", d.parts, qCreatedBy(id + "tool", EntityType.BODY));
        """,
        "Four round recesses in the bottom face for rubber feet.",
    )
)

_add(
    LibFeature(
        "mcpSlots",
        "MCP slots",
        [
            PARTS_P,
            *POS,
            DIR_P,
            *GRID,
            LP("along", STRING, "In-plane axis the slot length runs along", "U", ["U", "V"]),
            LP("length", LENGTH, "Slot length (end to end)"),
            LP("width", LENGTH, "Slot width"),
            LP("depth", LENGTH, "Depth (0 = through all)", 0),
        ],
        r"""
        var dir = mcpDir(d.direction);
        var ax = mcpAxes(dir);
        var u = d.along == "V" ? ax[1] : ax[0];
        var depth = d.depth > 0 * meter ? d.depth : 2 * meter;
        for (var i = 0; i < d.countU; i += 1)
            for (var j = 0; j < d.countV; j += 1)
                mcpSlotTool(context, id + "tool" + ("s" ~ i ~ "x" ~ j),
                    mcpGridPoint(vector(d.x, d.y, d.z), ax, i, j, d.pitchU, d.pitchV), dir, u, d.length, d.width, depth);
        mcpCut(context, id + "cut", d.parts, qCreatedBy(id + "tool", EntityType.BODY));
        """,
        "Grid of rounded slots (x/y/z = centre of the first slot on the surface).",
    )
)

_add(
    LibFeature(
        "mcpPocket",
        "MCP pocket",
        [
            PARTS_P,
            *POS,
            DIR_P,
            *GRID,
            LP("sizeU", LENGTH, "Pocket size along the first in-plane axis"),
            LP("sizeV", LENGTH, "Pocket size along the second in-plane axis"),
            LP("depth", LENGTH, "Depth (0 = through all)", 0),
            LP("radius", LENGTH, "Corner radius", 0),
        ],
        r"""
        var dir = mcpDir(d.direction);
        var ax = mcpAxes(dir);
        var depth = d.depth > 0 * meter ? d.depth : 2 * meter;
        for (var i = 0; i < d.countU; i += 1)
            for (var j = 0; j < d.countV; j += 1)
            {
                var c = mcpGridPoint(vector(d.x, d.y, d.z), ax, i, j, d.pitchU, d.pitchV);
                var half = ax[0] * (d.sizeU / 2) + ax[1] * (d.sizeV / 2);
                var t = mcpBox(context, id + "tool" + ("p" ~ i ~ "x" ~ j) + "box", c - half - dir * millimeter, c + half + dir * depth);
                mcpRoundVertical(context, id + "tool" + ("p" ~ i ~ "x" ~ j) + "round", t, dir, d.radius);
            }
        mcpCut(context, id + "cut", d.parts, qCreatedBy(id + "tool", EntityType.BODY));
        """,
        "Grid of rectangular pockets or cutouts (x/y/z = centre on the surface).",
    )
)

_add(
    LibFeature(
        "mcpGrip",
        "MCP grip cutout",
        [
            PARTS_P,
            *POS,
            LP("direction", STRING, "Cut direction through the front", "+Y", DIRECTIONS),
            LP(
                "shape",
                STRING,
                "NOTCH: half-round at the top edge (z = edge); HOLE: round hole (z = centre); SLOT: horizontal slot",
                "NOTCH",
                ["NOTCH", "HOLE", "SLOT"],
            ),
            LP("width", LENGTH, "Grip width / diameter", 40),
            LP("height", LENGTH, "Slot height (SLOT only)", 20),
            LP("depth", LENGTH, "Cut depth (0 = through all)", 0),
        ],
        r"""
        var dir = mcpDir(d.direction);
        var c = vector(d.x, d.y, d.z);
        var depth = d.depth > 0 * meter ? d.depth : 2 * meter;
        if (d.shape == "SLOT")
            mcpSlotTool(context, id + "tool", c, dir, mcpAxes(dir)[0], d.width, d.height, depth);
        else
            mcpCyl(context, id + "tool", c - dir * millimeter, c + dir * depth, d.width / 2);
        mcpCut(context, id + "cut", d.parts, qCreatedBy(id + "tool", EntityType.BODY));
        """,
    )
)

_add(
    LibFeature(
        "mcpDividers",
        "MCP dividers",
        [
            PARTS_P,
            LP("x", LENGTH, "X of the interior's left side"),
            LP("y", LENGTH, "Y of the interior's front"),
            LP("z", LENGTH, "Z of the interior floor"),
            LP("sx", LENGTH, "Interior width (X)"),
            LP("sy", LENGTH, "Interior depth (Y)"),
            LP("height", LENGTH, "Divider height"),
            LP("cols", COUNT, "Compartments in X", 2),
            LP("rows", COUNT, "Compartments in Y", 1),
            LP("thickness", LENGTH, "Divider thickness", 1.6),
        ],
        r"""
        var t = d.thickness / 2;
        for (var c = 1; c < d.cols; c += 1)
        {
            var x = d.x + c * d.sx / d.cols;
            mcpBox(context, id + "tool" + ("c" ~ c), vector(x - t, d.y, d.z), vector(x + t, d.y + d.sy, d.z + d.height));
        }
        for (var r = 1; r < d.rows; r += 1)
        {
            var y = d.y + r * d.sy / d.rows;
            mcpBox(context, id + "tool" + ("r" ~ r), vector(d.x, y - t, d.z), vector(d.x + d.sx, y + t, d.z + d.height));
        }
        mcpAddTo(context, id + "join", d.parts, qCreatedBy(id + "tool", EntityType.BODY));
        """,
        "Divider walls inside a tray or drawer, joined to the part.",
    )
)

_add(
    LibFeature(
        "mcpRibs",
        "MCP ribs",
        [
            PARTS_P,
            LP("x", LENGTH, "X of the first rib's start"),
            LP("y", LENGTH, "Y of the first rib's start"),
            LP("z", LENGTH, "Z of the rib top (e.g. the deck underside)"),
            LP("direction", STRING, "Axis the ribs run along", "Y", ["X", "Y"]),
            LP("length", LENGTH, "Rib length"),
            LP("count", COUNT, "Number of ribs", 3),
            LP("pitch", LENGTH, "Rib spacing", 50),
            LP("thickness", LENGTH, "Rib thickness", 3),
            LP("height", LENGTH, "Rib height (downwards from z)", 10),
        ],
        r"""
        for (var k = 0; k < d.count; k += 1)
        {
            var a = vector(d.x, d.y, d.z - d.height);
            var b = vector(d.x, d.y, d.z);
            if (d.direction == "X")
            {
                a = a + vector(0 * meter, k * d.pitch - d.thickness / 2, 0 * meter);
                b = b + vector(d.length, k * d.pitch + d.thickness / 2, 0 * meter);
            }
            else
            {
                a = a + vector(k * d.pitch - d.thickness / 2, 0 * meter, 0 * meter);
                b = b + vector(k * d.pitch + d.thickness / 2, d.length, 0 * meter);
            }
            mcpBox(context, id + "tool" + ("k" ~ k), a, b);
        }
        mcpAddTo(context, id + "join", d.parts, qCreatedBy(id + "tool", EntityType.BODY));
        """,
        "Stiffening ribs hanging below a deck, joined to the part.",
    )
)

_add(
    LibFeature(
        "mcpRim",
        "MCP raised rim",
        [
            PARTS_P,
            LP("height", LENGTH, "Rim height above the top face", 3),
            LP("width", LENGTH, "Rim width", 3),
        ],
        r"""
        var n = 0;
        for (var body in evaluateQuery(context, d.parts))
        {
            var bb = evBox3d(context, { "topology" : body, "tight" : true });
            var a = bb.minCorner;
            var b = bb.maxCorner;
            var ring = mcpBox(context, id + "tool" + ("o" ~ n) + "ring", vector(a[0], a[1], b[2]), vector(b[0], b[1], b[2] + d.height));
            var hole = mcpBox(context, id + "tool" + ("o" ~ n) + "hole", vector(a[0] + d.width, a[1] + d.width, b[2] - millimeter),
                vector(b[0] - d.width, b[1] - d.width, b[2] + d.height + millimeter));
            mcpCut(context, id + "tool" + ("o" ~ n) + "cut", ring, hole);
            n += 1;
        }
        mcpAddTo(context, id + "join", d.parts, qCreatedBy(id + "tool", EntityType.BODY));
        """,
        "Raised rim around the top face so items cannot roll off.",
    )
)

_add(
    LibFeature(
        "mcpAddBox",
        "MCP add box",
        [
            LP("parts", PARTS, "Parts to join the box to (empty = new part)"),
            *POS,
            LP("sx", LENGTH, "Size in X"),
            LP("sy", LENGTH, "Size in Y"),
            LP("sz", LENGTH, "Size in Z"),
            LP("radius", LENGTH, "Radius of the vertical edges", 0),
            LP("centered", BOOL, "Centre on x/y", False),
        ],
        r"""
        var p = vector(d.x, d.y, d.z);
        if (d.centered)
            p = p - vector(d.sx / 2, d.sy / 2, 0 * meter);
        var t = mcpBox(context, id + "tool", p, p + vector(d.sx, d.sy, d.sz));
        mcpRoundVertical(context, id + "round", t, vector(0, 0, 1), d.radius);
        mcpAddTo(context, id + "join", d.parts, t);
        """,
    )
)

_add(
    LibFeature(
        "mcpRails",
        "MCP drawer rails",
        [
            PARTS_P,
            LP("x", LENGTH, "X of the centre between the rails"),
            LP("gap", LENGTH, "Distance between the rails' inner faces"),
            LP("y", LENGTH, "Y of the rail start"),
            LP("length", LENGTH, "Rail length (Y)"),
            LP("z", LENGTH, "Z of the rail bottom"),
            LP("width", LENGTH, "Rail width (X)", 3),
            LP("height", LENGTH, "Rail height (Z)", 3),
        ],
        r"""
        var g = d.gap / 2;
        mcpBox(context, id + "tool" + "left", vector(d.x - g - d.width, d.y, d.z), vector(d.x - g, d.y + d.length, d.z + d.height));
        mcpBox(context, id + "tool" + "right", vector(d.x + g, d.y, d.z), vector(d.x + g + d.width, d.y + d.length, d.z + d.height));
        mcpAddTo(context, id + "join", d.parts, qCreatedBy(id + "tool", EntityType.BODY));
        """,
        "Pair of guide rails, symmetric about x, joined to the part.",
    )
)

_add(
    LibFeature(
        "mcpBosses",
        "MCP screw bosses",
        [
            PARTS_P,
            *POS,
            LP("direction", STRING, "Direction the bosses grow from x/y/z", "+Z", DIRECTIONS),
            *GRID,
            LP("outerDiameter", LENGTH, "Boss diameter", 8),
            LP("height", LENGTH, "Boss height", 8),
            LP("holeDiameter", LENGTH, "Hole diameter (0 = none)", 4),
            LP("holeDepth", LENGTH, "Hole depth from the boss top", 6),
        ],
        r"""
        var dir = mcpDir(d.direction);
        var ax = mcpAxes(dir);
        for (var i = 0; i < d.countU; i += 1)
            for (var j = 0; j < d.countV; j += 1)
            {
                var p = mcpGridPoint(vector(d.x, d.y, d.z), ax, i, j, d.pitchU, d.pitchV);
                mcpCyl(context, id + "tool" + ("b" ~ i ~ "x" ~ j), p, p + dir * d.height, d.outerDiameter / 2);
            }
        mcpAddTo(context, id + "join", d.parts, qCreatedBy(id + "tool", EntityType.BODY));
        if (d.holeDiameter > 0 * meter)
        {
            for (var i = 0; i < d.countU; i += 1)
                for (var j = 0; j < d.countV; j += 1)
                {
                    var p = mcpGridPoint(vector(d.x, d.y, d.z), ax, i, j, d.pitchU, d.pitchV) + dir * d.height;
                    mcpHoleTool(context, id + "holes" + ("h" ~ i ~ "x" ~ j), p, -dir, d.holeDiameter, d.holeDepth,
                        "SIMPLE", 0 * meter, 0 * meter, 90 * degree);
                }
            mcpCut(context, id + "cut", d.parts, qCreatedBy(id + "holes", EntityType.BODY));
        }
        """,
        "Cylindrical screw bosses with a pilot or heat-set insert hole.",
    )
)

_add(
    LibFeature(
        "mcpPins",
        "MCP alignment pins",
        [
            PARTS_P,
            LP("axis", STRING, "Normal of the joint plane", "X", ["X", "Y", "Z"]),
            LP("position", LENGTH, "Coordinate of the joint plane along the axis"),
            LP("u", LENGTH, "First in-plane coordinate of the first pin", 0),
            LP("v", LENGTH, "Second in-plane coordinate of the first pin", 0),
            *GRID,
            LP("diameter", LENGTH, "Pin diameter", 4),
            LP("length", LENGTH, "Pin length", 12),
            LP("clearance", LENGTH, "Extra hole diameter", 0.3),
            LP("makePins", BOOL, "Also create the pins as parts", True),
        ],
        r"""
        var a = mcpDir(d.axis);
        var ax = mcpAxes(a);
        var base = a * d.position + ax[0] * d.u + ax[1] * d.v;
        var reach = d.length / 2 + 0.5 * millimeter;
        for (var i = 0; i < d.countU; i += 1)
            for (var j = 0; j < d.countV; j += 1)
            {
                var p = mcpGridPoint(base, ax, i, j, d.pitchU, d.pitchV);
                mcpCyl(context, id + "tool" + ("h" ~ i ~ "x" ~ j), p - a * reach, p + a * reach, (d.diameter + d.clearance) / 2);
            }
        mcpCut(context, id + "cut", d.parts, qCreatedBy(id + "tool", EntityType.BODY));
        if (d.makePins)
            for (var i = 0; i < d.countU; i += 1)
                for (var j = 0; j < d.countV; j += 1)
                {
                    var p = mcpGridPoint(base, ax, i, j, d.pitchU, d.pitchV);
                    mcpCyl(context, id + "pin" + ("p" ~ i ~ "x" ~ j), p - a * (d.length / 2), p + a * (d.length / 2), d.diameter / 2);
                }
        """,
        "Holes across a joint plane (and optional pins) to align split parts.",
    )
)

_add(
    LibFeature(
        "mcpSplitBed",
        "MCP split for print bed",
        [
            PARTS_P,
            LP("axis", STRING, "Axis to split along", "X", ["X", "Y", "Z"]),
            LP("bedSize", LENGTH, "Maximum piece length along the axis", 220),
        ],
        r"""
        var a = mcpDir(d.axis);
        var bb = evBox3d(context, { "topology" : d.parts, "tight" : true });
        var lo = dot(bb.minCorner, a);
        var len = dot(bb.maxCorner, a) - lo;
        var n = ceil(len / d.bedSize - 1e-9);
        if (n <= 1)
            throw regenError("The parts already fit (" ~ roundToPrecision(len / millimeter, 1) ~ " mm)");
        for (var i = 1; i < n; i += 1)
            opPlane(context, id + "tool" + ("p" ~ i), { "plane" : plane(bb.minCorner + a * (i * len / n), a) });
        for (var i = 1; i < n; i += 1)
        {
            var origin = bb.minCorner + a * (i * len / n);
            var solids = qBodyType(qUnion([d.parts, qCreatedBy(id + "split", EntityType.BODY)]), BodyType.SOLID);
            opSplitPart(context, id + "split" + ("s" ~ i), { "targets" : qIntersectsPlane(solids, plane(origin, a)),
                        "tool" : qCreatedBy(id + "tool" + ("p" ~ i), EntityType.FACE), "keepTools" : false });
        }
        try silent(opDeleteBodies(context, id + "clean", { "entities" : qCreatedBy(id + "tool", EntityType.BODY) }));
        """,
        "Split parts into equal pieces that fit the print bed.",
    )
)

_add(
    LibFeature(
        "mcpDeviceSlot",
        "MCP device slot",
        [
            PARTS_P,
            LP("x", LENGTH, "X of the slot centre"),
            LP("y", LENGTH, "Y of the slot's front edge"),
            LP("z", LENGTH, "Z of the top surface"),
            LP("length", LENGTH, "Slot length (X)", 120),
            LP("width", LENGTH, "Slot width (Y) for the device thickness", 12),
            LP("depth", LENGTH, "Slot depth", 10),
            LP("angle", ANGLE, "Lean-back angle of the device", 15),
        ],
        r"""
        var t = mcpBox(context, id + "tool", vector(d.x - d.length / 2, d.y, d.z - d.depth),
            vector(d.x + d.length / 2, d.y + d.width, d.z + 50 * millimeter));
        opTransform(context, id + "lean", { "bodies" : t,
                    "transform" : rotationAround(line(vector(0 * meter, d.y, d.z), vector(1, 0, 0)), -d.angle) });
        mcpCut(context, id + "cut", d.parts, t);
        """,
        "Angled groove in a deck that holds a phone or tablet.",
    )
)

_add(
    LibFeature(
        "mcpPenTray",
        "MCP pen tray",
        [
            PARTS_P,
            LP("x", LENGTH, "X of the groove centre"),
            LP("y", LENGTH, "Y of the groove centre line"),
            LP("z", LENGTH, "Z of the top surface"),
            LP("length", LENGTH, "Groove length (X)", 150),
            LP("width", LENGTH, "Groove width (Y)", 20),
            LP("depth", LENGTH, "Groove depth", 6),
        ],
        r"""
        if (d.depth <= 0 * meter || d.depth > d.width / 2)
            throw regenError("Depth must be between 0 and half the width");
        var r = (d.width * d.width / 4 + d.depth * d.depth) / (2 * d.depth);
        var cz = d.z - d.depth + r;
        var t = mcpCyl(context, id + "tool", vector(d.x - d.length / 2, d.y, cz), vector(d.x + d.length / 2, d.y, cz), r);
        mcpCut(context, id + "cut", d.parts, t);
        """,
        "Round-bottomed groove for pens in the top deck.",
    )
)

_add(
    LibFeature(
        "mcpHandle",
        "MCP bar handle",
        [
            PARTS_P,
            LP("x", LENGTH, "X of the handle centre"),
            LP("y", LENGTH, "Y of the front face the handle sits on"),
            LP("z", LENGTH, "Z of the handle centre"),
            LP("span", LENGTH, "Overall handle length (X)", 80),
            LP("gap", LENGTH, "Finger gap between bar and front", 15),
            LP("barHeight", LENGTH, "Bar height (Z)", 10),
            LP("thickness", LENGTH, "Post and bar thickness", 6),
        ],
        r"""
        var h = d.barHeight / 2;
        var s = d.span / 2;
        var front = d.y - d.gap;
        mcpBox(context, id + "tool" + "postL", vector(d.x - s, front, d.z - h), vector(d.x - s + d.thickness, d.y + 0.5 * millimeter, d.z + h));
        mcpBox(context, id + "tool" + "postR", vector(d.x + s - d.thickness, front, d.z - h), vector(d.x + s, d.y + 0.5 * millimeter, d.z + h));
        mcpBox(context, id + "tool" + "bar", vector(d.x - s, front - d.thickness, d.z - h), vector(d.x + s, front, d.z + h));
        mcpAddTo(context, id + "join", d.parts, qCreatedBy(id + "tool", EntityType.BODY));
        """,
        "Bar handle standing off a drawer front (front face at y, handle towards -Y).",
    )
)

_add(
    LibFeature(
        "mcpGridCopy",
        "MCP grid copy",
        [
            PARTS_P,
            LP("countX", COUNT, "Copies in X (including the original)", 2),
            LP("countY", COUNT, "Copies in Y", 1),
            LP("countZ", COUNT, "Copies in Z", 1),
            LP("dx", LENGTH, "Spacing in X", 0),
            LP("dy", LENGTH, "Spacing in Y", 0),
            LP("dz", LENGTH, "Spacing in Z", 0),
        ],
        r"""
        var transforms = [];
        var names = [];
        for (var i = 0; i < d.countX; i += 1)
            for (var j = 0; j < d.countY; j += 1)
                for (var k = 0; k < d.countZ; k += 1)
                    if (i + j + k > 0)
                    {
                        transforms = append(transforms, transform(vector(i * d.dx, j * d.dy, k * d.dz)));
                        names = append(names, "c" ~ i ~ "x" ~ j ~ "x" ~ k);
                    }
        if (size(transforms) == 0)
            throw regenError("Nothing to copy: all counts are 1");
        opPattern(context, id + "pattern", { "entities" : d.parts, "transforms" : transforms, "instanceNames" : names });
        """,
        "Copy parts in a 3-D grid (e.g. identical drawers).",
    )
)


# --- Code generation ----------------------------------------------------------------


def _precondition(p: LP) -> str:
    name = json.dumps(p.id)
    if p.kind == PARTS:
        return (
            f'annotation {{ "Name" : {name}, "Filter" : EntityType.BODY && BodyType.SOLID }}\n'
            f"definition.{p.id} is Query;"
        )
    line = {
        LENGTH: f"isLength(definition.{p.id}, LENGTH_BOUNDS);",
        COUNT: f"isInteger(definition.{p.id}, {{ (unitless) : [0, 1, 100000] }} as IntegerBoundSpec);",
        REAL: f"isReal(definition.{p.id}, {{ (unitless) : [-1e9, 0, 1e9] }} as RealBoundSpec);",
        ANGLE: f"isAngle(definition.{p.id}, ANGLE_360_BOUNDS);",
        BOOL: f"definition.{p.id} is boolean;",
        STRING: f"definition.{p.id} is string;",
    }[p.kind]
    return f'annotation {{ "Name" : {name} }}\n{line}'


def feature_function(f: LibFeature, precondition: bool = True) -> str:
    """``defineFeature(...)`` expression of one feature."""
    pre = "\n".join(_precondition(p) for p in f.params)
    head = "    precondition\n    {\n" + _indent(pre, 8) + "\n    }\n" if precondition else ""
    return (
        "defineFeature(function(context is Context, id is Id, definition is map)\n"
        + head
        + "    {\n        var d = definition;\n"
        + _indent(_dedent(f.body), 8)
        + "\n    })"
    )


def _dedent(text: str) -> str:
    lines = [ln for ln in text.strip("\n").splitlines()]
    pad = min((len(ln) - len(ln.lstrip()) for ln in lines if ln.strip()), default=0)
    return "\n".join(ln[pad:] for ln in lines)


def _indent(text: str, n: int) -> str:
    return "\n".join((" " * n + ln) if ln.strip() else "" for ln in text.splitlines())


def library_source() -> str:
    """Complete Feature Studio source."""
    parts = [
        f"FeatureScript {FS_VERSION};",
        f'import(path : "onshape/std/geometry.fs", version : "{FS_VERSION}.0");',
        LIBRARY_MARKER,
        "// Generated by onshape-mcp. Changes are overwritten when the library is updated.",
        HELPERS.strip(),
    ]
    for f in FEATURES.values():
        parts.append(
            f'annotation {{ "Feature Type Name" : {json.dumps(f.title)} }}\n'
            f"export const {f.name} = {feature_function(f)};"
        )
    return "\n\n".join(parts) + "\n"


def _fs_literal(p: LP, value: Any) -> str:
    if p.kind == LENGTH:
        return f"{float(value)} * millimeter"
    if p.kind == ANGLE:
        return f"{float(value)} * degree"
    if p.kind == COUNT:
        return str(int(value))
    if p.kind == REAL:
        return str(float(value))
    if p.kind == BOOL:
        return "true" if value else "false"
    if p.kind == STRING:
        return json.dumps(str(value))
    return value  # PARTS: a FeatureScript query expression


def resolve_values(f: LibFeature, values: Dict[str, Any]) -> Dict[str, Any]:
    """Values for every parameter (defaults filled in).

    Raises:
        ValueError: For unknown parameters, missing required ones or bad enum values
    """
    unknown = set(values) - set(f.param_map)
    if unknown:
        raise ValueError(f"Unknown parameter(s) for {f.name}: {', '.join(sorted(unknown))}")
    out = {}
    for p in f.params:
        value = values.get(p.id, p.default)
        if value is None:
            if p.kind == PARTS:
                value = []
            else:
                raise ValueError(f"Missing parameter '{p.id}' ({p.doc})")
        if p.enum and value not in p.enum:
            raise ValueError(f"'{p.id}' must be one of {', '.join(p.enum)}, not {value!r}")
        if p.kind == COUNT and (int(value) != value or value < 0):
            raise ValueError(f"'{p.id}' must be a whole number >= 0")
        out[p.id] = value
    return out


def library_payload(
    name: str, values: Dict[str, Any], feature_name: str, namespace: str
) -> Dict[str, Any]:
    """Part Studio feature payload for library feature ``name``."""
    f = FEATURES[name]
    resolved = resolve_values(f, values)
    params = []
    for p in f.params:
        v = resolved[p.id]
        if p.kind == LENGTH:
            params.append(p_quantity(p.id, float(v), "mm"))
        elif p.kind == ANGLE:
            params.append(p_quantity(p.id, float(v), "deg"))
        elif p.kind == COUNT:
            params.append({**p_quantity(p.id, int(v), ""), "isInteger": True})
        elif p.kind == REAL:
            params.append(p_quantity(p.id, float(v), ""))
        elif p.kind == BOOL:
            params.append(p_bool(p.id, bool(v)))
        elif p.kind == STRING:
            params.append(p_string(p.id, str(v)))
        else:
            ids = list(v)
            params.append(p_query(p.id, ids) if ids else {**p_query(p.id, []), "queries": []})
    return feature(name, feature_name, params, namespace)


def eval_script(calls: List[Dict[str, Any]], setup: str = "", precondition: bool = True) -> str:
    """Evaluation lambda that defines the library features and runs ``calls``.

    Each call is ``{"feature": name, "values": {...}}``; PARTS values are FeatureScript
    query expressions. ``setup`` runs first (e.g. creates target bodies). Returns, per
    call, the feature error (or undefined) and the number of solid bodies afterwards.
    """
    lines = ["function(context is Context, queries) {", HELPERS.strip()]
    used = []
    for call in calls:
        if call["feature"] not in used:
            used.append(call["feature"])
    for name in used:
        lines.append(f"const {name} = {feature_function(FEATURES[name], precondition)};")
    lines.append(setup)
    lines.append("var results = [];")
    for k, call in enumerate(calls):
        f = FEATURES[call["feature"]]
        vals = resolve_values(f, call.get("values", {}))
        definition = ", ".join(
            f"{json.dumps(p.id)} : {_fs_literal(p, vals[p.id]) if p.kind != PARTS else (vals[p.id] or 'qNothing()')}"
            for p in f.params
        )
        fid = f'makeId("t{k}")'
        lines.append(f"{f.name}(context, {fid}, {{ {definition} }});")
        lines.append(
            'results = append(results, { "call" : '
            + str(k)
            + ', "feature" : '
            + json.dumps(f.name)
            + f', "error" : getFeatureError(context, {fid}), "solids" : '
            "size(evaluateQuery(context, qAllModifiableSolidBodies())) });"
        )
    lines.append("return results;\n}")
    return "\n".join(ln.strip() for ln in "\n".join(lines).splitlines() if ln.strip())

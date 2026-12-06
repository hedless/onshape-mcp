"""Tools that insert features of the generated "MCP Library" Feature Studio.

The library (see :mod:`.library_fs`) is created once per workspace and updated when its
revision changes. All lengths of these tools are millimetres; X = width, Y = depth (front
at the smaller Y), Z = height.
"""

import json
import os
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple

from loguru import logger

from .library_fs import (
    ANGLE,
    BOOL,
    COUNT,
    FEATURES,
    LENGTH,
    LIBRARY_MARKER,
    LIBRARY_STUDIO,
    PARTS,
    LP,
    library_payload,
    library_source,
)
from .registry import (
    DW,
    DW_REQ,
    PS,
    PS_REQ,
    boolean,
    dwe,
    feature_id_of,
    feature_status,
    ids,
    num,
    register,
    string,
)
from .studio import _studios, studio_path, write_source
from .tables import INSERTS, SCREWS, VESA

# --- Library Feature Studio --------------------------------------------------------


# (documentId, workspaceId) -> namespace of an up-to-date library, so repeated library
# tools skip the Feature Studio checks. Dropped on install and whenever a feature fails.
# Kept in a small file so it survives server restarts (each check costs 2-4 API calls).
_NAMESPACES: Dict[Tuple[str, str], str] = {}
CACHE_FILE = (
    Path(os.environ.get("ONSHAPE_MCP_CACHE_DIR") or Path.home() / ".onshape-mcp")
    / "library_namespaces.json"
)
_loaded = False


def _load_namespaces() -> None:
    """Fill _NAMESPACES from the cache file once; entries of another library revision
    are ignored."""
    global _loaded
    if _loaded:
        return
    _loaded = True
    try:
        data = json.loads(CACHE_FILE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return
    if data.get("marker") == LIBRARY_MARKER:
        for key, namespace in (data.get("namespaces") or {}).items():
            d, _, w = key.partition("/")
            _NAMESPACES.setdefault((d, w), namespace)


def _save_namespaces() -> None:
    data = {
        "marker": LIBRARY_MARKER,
        "namespaces": {f"{d}/{w}": ns for (d, w), ns in _NAMESPACES.items()},
    }
    try:
        CACHE_FILE.parent.mkdir(parents=True, exist_ok=True)
        CACHE_FILE.write_text(json.dumps(data, indent=1), encoding="utf-8")
    except OSError as e:
        logger.warning(f"Could not save the library namespace cache: {e}")


def forget_namespace(d: str, w: str) -> None:
    if _NAMESPACES.pop((d, w), None) is not None:
        _save_namespaces()


async def library_namespace(ctx, d: str, w: str, force: bool = False) -> str:
    """Namespace of the MCP Library, creating or updating its Feature Studio as needed."""
    _load_namespaces()
    if not force and (d, w) in _NAMESPACES:
        return _NAMESPACES[(d, w)]
    studio = next((s for s in await _studios(ctx, d, w) if s.get("name") == LIBRARY_STUDIO), None)
    if studio is None:
        studio = await ctx.client.post(studio_path(d, w), data={"name": LIBRARY_STUDIO})
        force = True
    sid = studio["id"]
    if not force:
        current = await ctx.client.get(studio_path(d, w, sid))
        force = LIBRARY_MARKER not in (current.get("contents") or "")
    if force:
        await write_source(ctx, d, w, sid, library_source())
    if force or not studio.get("microversionId"):
        elements = await ctx.client.get(
            f"/api/v9/documents/d/{d}/w/{w}/elements", params={"elementId": sid}
        )
        studio = elements[0]
    _NAMESPACES[(d, w)] = f"e{sid}::m{studio['microversionId']}"
    _save_namespaces()
    return _NAMESPACES[(d, w)]


async def run_library_feature(ctx, a: Dict[str, Any], name: str, values: Dict[str, Any]) -> str:
    d, w, e = dwe(a)
    namespace = await library_namespace(ctx, d, w)
    feature_name = a.get("name") or FEATURES[name].title.replace("MCP ", "").capitalize()
    payload = library_payload(name, values, feature_name, namespace)
    try:
        result = await ctx.partstudio.add_feature(d, w, e, payload)
    except Exception:
        forget_namespace(d, w)
        raise
    fid = feature_id_of(result)
    status = feature_status(result)
    if status != "OK":
        forget_namespace(d, w)
        return (
            f"Warning: '{feature_name}' (feature {fid}) regenerated with status {status}. "
            "Check the values (positions, sizes, target parts) and fix it with "
            "set_feature_parameters or remove it with delete_feature."
        )
    return f"Created '{feature_name}'. Feature ID: {fid}"


# --- Tool generation ---------------------------------------------------------------


def _schema(p: LP) -> Dict[str, Any]:
    if p.kind == LENGTH:
        return num(f"{p.doc} (mm)", p.default)
    if p.kind == ANGLE:
        return num(f"{p.doc} (degrees)", p.default)
    if p.kind == COUNT:
        d: Dict[str, Any] = {"type": "integer", "description": p.doc}
        if p.default is not None:
            d["default"] = p.default
        return d
    if p.kind == BOOL:
        return boolean(p.doc, bool(p.default))
    if p.kind == PARTS:
        return ids(f"{p.doc} (part IDs from get_parts)")
    return string(p.doc, p.default, p.enum)


Mapper = Callable[[Dict[str, Any], Dict[str, Any]], Dict[str, Any]]


def lib_tool(
    tool_name: str,
    description: str,
    feature_name: str,
    hide: tuple = (),
    fixed: Optional[Dict[str, Any]] = None,
    extra: Optional[Dict[str, Any]] = None,
    mapper: Optional[Mapper] = None,
    defaults: Optional[Dict[str, Any]] = None,
    required: Optional[List[str]] = None,
) -> None:
    """Register a tool that inserts library feature ``feature_name``.

    ``hide`` keeps parameters out of the schema (set by ``fixed`` or ``mapper``),
    ``defaults`` overrides schema defaults, ``extra`` adds tool-only arguments and
    ``mapper(arguments, values)`` returns the final feature values.
    """
    f = FEATURES[feature_name]
    fixed = fixed or {}
    defaults = defaults or {}
    # Library features with target parts need them, except mcpAddBox (new part without).
    parts_required = feature_name != "mcpAddBox" and any(p.kind == PARTS for p in f.params)
    props: Dict[str, Any] = {**PS, "name": string("Feature name (optional)")}
    req = list(PS_REQ)
    for p in f.params:
        if p.id in hide or p.id in fixed:
            continue
        key = "partIds" if p.kind == PARTS else p.id
        schema = _schema(p)
        if p.id in defaults:
            if defaults[p.id] is None:
                schema.pop("default", None)
            else:
                schema["default"] = defaults[p.id]
        props[key] = schema
        if p.default is None and p.id not in defaults and p.kind != PARTS:
            req.append(key)
        if p.kind == PARTS and parts_required:
            req.append(key)
    props.update(extra or {})
    if required:
        req = list(PS_REQ) + required

    async def handler(ctx, a):
        values: Dict[str, Any] = {}
        for p in f.params:
            key = "partIds" if p.kind == PARTS else p.id
            if key in a and a[key] is not None and p.id not in hide:
                values[p.id] = a[key]
            elif defaults.get(p.id) is not None:
                values[p.id] = defaults[p.id]
        values.update(fixed)
        if mapper:
            values = mapper(a, values)
        if parts_required:
            if not values.get("parts"):
                raise ValueError("At least one part ID is required (partIds)")
        return await run_library_feature(ctx, a, feature_name, values)

    register(tool_name, description, props, req)(handler)


DIRECTION_NOTE = (
    " Positions are world coordinates in mm on the surface where the cut starts; "
    "'direction' points into the material (e.g. -Z from a top face, +Y from the front)."
)

# --- Library management tools ------------------------------------------------------


@register(
    "install_mcp_library",
    "Create or update the 'MCP Library' Feature Studio in a workspace. The library tools "
    "do this automatically; call it to refresh after a server update or a manual edit.",
    {**DW},
    DW_REQ,
)
async def install_mcp_library(ctx, a):
    namespace = await library_namespace(ctx, a["documentId"], a["workspaceId"], force=True)
    return f"MCP Library installed ({len(FEATURES)} features). Namespace: {namespace}"


@register(
    "list_mcp_library_features",
    "List the parametric features of the MCP Library with their parameters (mm).",
    {},
    [],
)
async def list_mcp_library_features(ctx, a):
    lines = [f"MCP Library ({len(FEATURES)} features, lengths in mm):"]
    for f in FEATURES.values():
        params = ", ".join(p.id + ("" if p.default is None else f"={p.default}") for p in f.params)
        lines.append(f"- {f.name} ({f.title}): {f.doc or ''} [{params}]".replace(":  [", ": ["))
    return "\n".join(lines)


# --- Bodies ------------------------------------------------------------------------

lib_tool(
    "create_box",
    "Create a solid box (mm), optionally centred on x/y and with rounded vertical edges.",
    "mcpCuboid",
)
lib_tool(
    "create_cylinder",
    "Create a solid cylinder (mm) from a base point along +/-X, +/-Y or +/-Z.",
    "mcpCylinder",
)
lib_tool(
    "create_tray",
    "Create an open-top tray/box with wall and bottom thickness and rounded corners (mm).",
    "mcpTray",
)
lib_tool(
    "create_monitor_riser",
    "Create a monitor riser (mm): top deck on two side legs, optional centre leg, back "
    "wall and cable cutout at the back of the deck. x = centre, y = front edge, z = floor.",
    "mcpRiser",
)
lib_tool(
    "create_drawer_cabinet",
    "Create a drawer cabinet / monitor stand with drawers (mm): an outer housing split into "
    "cols x rows cells with dividers; cells marked D in cellTypes get a fitted drawer "
    "(clearance, wall, bottom, front, grip notch/hole), F cells stay open compartments. "
    "pullOut shows the drawers pulled out. Creates the housing and one part per drawer.",
    "mcpCabinet",
)
lib_tool(
    "create_drawer",
    "Create one drawer that fits an opening (mm): opening's front-bottom-left corner x/y/z "
    "and its size; the drawer is smaller by 'clearance' on every side.",
    "mcpDrawer",
)

# --- Edges -------------------------------------------------------------------------

lib_tool(
    "create_fillet_edges_by_filter",
    "Fillet edges of parts chosen by a rule (ALL, VERTICAL, HORIZONTAL, TOP, BOTTOM, FRONT, "
    "BACK, CONVEX, CONCAVE) that is re-evaluated whenever the model changes, so it survives "
    "parameter edits. excludeBottom keeps the print-bed edges sharp.",
    "mcpEdgeFinish",
    fixed={"chamfer": False},
)
lib_tool(
    "create_chamfer_edges_by_filter",
    "Chamfer edges chosen by a rule (same filters as create_fillet_edges_by_filter); a "
    "bottom chamfer of ~0.4 mm counters elephant's foot on printed parts.",
    "mcpEdgeFinish",
    fixed={"chamfer": True},
    defaults={"size": 0.5},
)

# --- Holes -------------------------------------------------------------------------

lib_tool(
    "create_holes",
    "Cut a grid of simple, counterbored or countersunk holes (mm)." + DIRECTION_NOTE,
    "mcpHoles",
)


def _screw(size: str) -> Dict[str, float]:
    if size not in SCREWS:
        raise ValueError(f"Unknown screw size {size}; use one of {', '.join(SCREWS)}")
    return SCREWS[size]


SCREW_ARG = {"screw": string("Metric screw size", "M4", list(SCREWS))}


def _cbore(a, v):
    s = _screw(a.get("screw", "M4"))
    v.setdefault("diameter", s["clearance"])
    v.setdefault("headDiameter", s["cbore"])
    v.setdefault("headDepth", s["cboreDepth"])
    v["holeType"] = "CBORE"
    return v


def _csink(a, v):
    s = _screw(a.get("screw", "M4"))
    v.setdefault("diameter", s["clearance"])
    v.setdefault("headDiameter", s["csink"])
    v["holeType"] = "CSINK"
    v["csinkAngle"] = 90
    return v


lib_tool(
    "create_counterbore_holes",
    "Cut counterbored holes for socket head screws (ISO 4762); sizes come from the screw "
    "size unless given." + DIRECTION_NOTE,
    "mcpHoles",
    hide=("holeType", "csinkAngle"),
    defaults={"diameter": None},
    extra=SCREW_ARG,
    mapper=_cbore,
    required=["partIds", "x", "y", "z"],
)
lib_tool(
    "create_countersunk_holes",
    "Cut 90° countersunk holes for flat head screws (ISO 10642)." + DIRECTION_NOTE,
    "mcpHoles",
    hide=("holeType", "csinkAngle", "headDepth"),
    extra=SCREW_ARG,
    mapper=_csink,
    required=["partIds", "x", "y", "z"],
)


def _magnet(a, v):
    v["diameter"] = a.get("magnetDiameter", 6) + a.get("tolerance", 0.2)
    v["depth"] = a.get("magnetHeight", 3) + a.get("tolerance", 0.2)
    v["holeType"] = "SIMPLE"
    return v


lib_tool(
    "create_magnet_pockets",
    "Cut blind pockets for round magnets (e.g. drawer catches); pocket = magnet size + "
    "tolerance." + DIRECTION_NOTE,
    "mcpHoles",
    hide=("diameter", "depth", "holeType", "headDiameter", "headDepth", "csinkAngle"),
    extra={
        "magnetDiameter": num("Magnet diameter (mm)", 6),
        "magnetHeight": num("Magnet height (mm)", 3),
        "tolerance": num("Extra size for the pocket (mm)", 0.2),
    },
    mapper=_magnet,
    required=["partIds", "x", "y", "z"],
)


def _insert(a, v):
    size = a.get("insert", "M3")
    if size not in INSERTS:
        raise ValueError(f"Unknown insert size {size}; use one of {', '.join(INSERTS)}")
    v["diameter"] = a.get("holeDiameter") or INSERTS[size]["hole"]
    v["depth"] = a.get("holeDepth") or INSERTS[size]["depth"]
    v["holeType"] = "SIMPLE"
    return v


lib_tool(
    "create_heat_insert_holes",
    "Cut holes for brass heat-set threaded inserts (M2..M5, standard short inserts)."
    + DIRECTION_NOTE,
    "mcpHoles",
    hide=("diameter", "depth", "holeType", "headDiameter", "headDepth", "csinkAngle"),
    extra={
        "insert": string("Insert thread size", "M3", list(INSERTS)),
        "holeDiameter": num("Override the hole diameter (mm)"),
        "holeDepth": num("Override the hole depth (mm)"),
    },
    mapper=_insert,
    required=["partIds", "x", "y", "z"],
)


def axes_for(direction: str):
    """In-plane (u, v) world axes for a cut direction, as in the FeatureScript library."""
    axis = direction[-1].upper()
    return {"X": ("Y", "Z"), "Y": ("X", "Z"), "Z": ("X", "Y")}[axis]


def centered_grid(a: Dict[str, Any], v: Dict[str, Any], pu: float, pv: float) -> Dict[str, Any]:
    """Shift x/y/z so that a 2x2 grid of pitch (pu, pv) is centred on the given point."""
    u, w = axes_for(a.get("direction", "-Z"))
    v[u.lower()] = v.get(u.lower(), 0) - pu / 2
    v[w.lower()] = v.get(w.lower(), 0) - pv / 2
    return v


def _vesa(a, v):
    pattern = str(a.get("pattern", "100"))
    if pattern not in VESA:
        raise ValueError(f"Unknown VESA pattern {pattern}; use one of {', '.join(VESA)}")
    pitch, screw = VESA[pattern]
    pu, pv = pitch if isinstance(pitch, tuple) else (pitch, pitch)
    v.update(countU=2, countV=2, pitchU=pu, pitchV=pv, holeType="SIMPLE")
    v["diameter"] = a.get("diameter") or SCREWS[screw]["clearance"]
    return centered_grid(a, v, pu, pv)


lib_tool(
    "create_vesa_holes",
    "Cut a VESA mounting hole pattern (75, 100, 200 or 100x200) centred on x/y/z." + DIRECTION_NOTE,
    "mcpHoles",
    hide=(
        "countU",
        "countV",
        "pitchU",
        "pitchV",
        "holeType",
        "headDiameter",
        "headDepth",
        "csinkAngle",
        "diameter",
    ),
    extra={
        "pattern": string("VESA pattern", "100", list(VESA)),
        "diameter": num("Hole diameter (mm); default = clearance of the pattern's screw"),
    },
    mapper=_vesa,
    required=["partIds", "x", "y", "z"],
)


def _cable_hole(a, v):
    v.update(holeType="SIMPLE", countU=1, countV=1)
    return v


lib_tool(
    "create_cable_hole",
    "Cut one round cable pass-through hole (e.g. 30 mm grommet) through a deck or back wall."
    + DIRECTION_NOTE,
    "mcpHoles",
    hide=(
        "countU",
        "countV",
        "pitchU",
        "pitchV",
        "holeType",
        "headDiameter",
        "headDepth",
        "csinkAngle",
    ),
    defaults={"diameter": 30},
    mapper=_cable_hole,
)
lib_tool(
    "create_foot_pockets",
    "Cut four round recesses into the bottom face for self-adhesive rubber feet.",
    "mcpFootPockets",
)

# --- Slots, pockets, grips -----------------------------------------------------------

lib_tool(
    "create_ventilation_slots",
    "Cut a grid of rounded ventilation slots (mm); x/y/z = centre of the first slot."
    + DIRECTION_NOTE,
    "mcpSlots",
    defaults={"length": 40, "width": 4},
)


def _single(a, v):
    v.update(countU=1, countV=1)
    return v


lib_tool(
    "create_cable_cutout",
    "Cut one rounded slot for cables (mm), e.g. in the back wall; x/y/z = slot centre."
    + DIRECTION_NOTE,
    "mcpSlots",
    hide=("countU", "countV", "pitchU", "pitchV"),
    defaults={"length": 60, "width": 20},
    mapper=_single,
)
lib_tool(
    "create_rect_pocket",
    "Cut rectangular pockets or through cutouts with corner radius in a grid (mm); x/y/z = "
    "centre on the surface." + DIRECTION_NOTE,
    "mcpPocket",
)
lib_tool(
    "create_label_recess",
    "Cut a shallow rectangular recess for a label on a drawer front (default 50 x 15 x 0.6 "
    "mm, direction +Y into the front)." + DIRECTION_NOTE,
    "mcpPocket",
    hide=("countU", "countV", "pitchU", "pitchV"),
    defaults={"sizeU": 50, "sizeV": 15, "depth": 0.6, "radius": 1, "direction": "+Y"},
    mapper=_single,
)
lib_tool(
    "create_grip_cutout",
    "Cut a finger grip into a drawer front (mm): NOTCH = half-round notch with z at the top "
    "edge, HOLE = round finger hole with z at its centre, SLOT = horizontal slot.",
    "mcpGrip",
)

# --- Additive details ----------------------------------------------------------------

lib_tool(
    "create_compartment_dividers",
    "Add divider walls inside a tray or drawer (mm), dividing the interior into cols x rows.",
    "mcpDividers",
)
lib_tool(
    "create_ribs",
    "Add stiffening ribs below a deck (mm) so it carries a monitor without sagging; z is the "
    "deck underside, ribs grow downwards.",
    "mcpRibs",
)
lib_tool(
    "create_raised_rim",
    "Add a raised rim around the top face of parts so items cannot slide off (mm).",
    "mcpRim",
)
lib_tool(
    "create_add_box",
    "Add a box joined to parts (or as a new part if no partIds), e.g. stops, lips, spacers.",
    "mcpAddBox",
)


def _stop(a, v):
    v.setdefault("sx", 10)
    v.setdefault("sy", 3)
    v.setdefault("sz", 1.2)
    v["centered"] = True
    v["radius"] = 0
    return v


lib_tool(
    "create_drawer_stop",
    "Add a small bump that stops a drawer from sliding out (default 10 x 3 x 1.2 mm, "
    "centred on x/y, bottom at z).",
    "mcpAddBox",
    hide=("centered", "radius"),
    defaults={"sx": 10, "sy": 3, "sz": 1.2},
    mapper=_stop,
    required=["partIds", "x", "y", "z"],
)
lib_tool(
    "create_drawer_rails",
    "Add a pair of guide rails, symmetric about x, for a drawer to run on (mm).",
    "mcpRails",
)


def _boss(a, v):
    size = a.get("insert")
    if size:
        if size not in INSERTS:
            raise ValueError(f"Unknown insert size {size}; use one of {', '.join(INSERTS)}")
        v.setdefault("holeDiameter", INSERTS[size]["hole"])
        v.setdefault("holeDepth", INSERTS[size]["depth"])
        v.setdefault("outerDiameter", INSERTS[size]["boss"])
    return v


lib_tool(
    "create_screw_bosses",
    "Add cylindrical screw bosses with a pilot or heat-set insert hole (mm); 'insert' "
    "picks hole and boss sizes for M2..M5 inserts.",
    "mcpBosses",
    defaults={"outerDiameter": None, "holeDiameter": None, "holeDepth": None},
    extra={"insert": string("Heat-set insert size (optional)", None, list(INSERTS))},
    mapper=lambda a, v: _boss_defaults(_boss(a, v)),
    required=["partIds", "x", "y", "z"],
)


def _boss_defaults(v):
    v.setdefault("outerDiameter", 8)
    v.setdefault("holeDiameter", 4)
    v.setdefault("holeDepth", 6)
    return v


lib_tool(
    "create_alignment_pins",
    "Cut aligned holes across a joint plane (e.g. after create_split_for_print_bed) and "
    "optionally create matching pins, so the pieces of a long riser line up when glued.",
    "mcpPins",
)
lib_tool(
    "create_split_for_print_bed",
    "Split parts into equal pieces no longer than the print bed (mm) along X, Y or Z.",
    "mcpSplitBed",
)
lib_tool(
    "create_device_slot",
    "Cut an angled groove into a deck that holds a phone or tablet (mm, lean-back angle).",
    "mcpDeviceSlot",
)
lib_tool(
    "create_pen_tray",
    "Cut a round-bottomed pen groove into the top of a deck (mm).",
    "mcpPenTray",
)
lib_tool(
    "create_drawer_handle",
    "Add a bar handle on a drawer front (front face at y, handle sticks out towards -Y).",
    "mcpHandle",
)
lib_tool(
    "create_grid_copy",
    "Copy parts in a 3-D grid (mm spacing), e.g. several identical drawers.",
    "mcpGridCopy",
)

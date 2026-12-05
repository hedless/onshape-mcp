"""Design calculators for a monitor stand with drawers (no Onshape call needed).

Pure functions do the maths (unit tested); the tools format the results. All lengths are
millimetres, loads kilograms.
"""

import math
from typing import Any, Dict, List, Optional, Tuple

from .printing import print_estimate
from .registry import boolean, num, register, string
from .tables import FILAMENTS, FITS, INSERTS, MODULI, MONITOR_WEIGHTS, SCREWS, VESA

G = 9.81

# --- Ergonomics ----------------------------------------------------------------------


def screen_height(diagonal_in: float, aspect_w: float = 16, aspect_h: float = 9) -> float:
    """Visible panel height in mm."""
    return diagonal_in * 25.4 * aspect_h / math.hypot(aspect_w, aspect_h)


def riser_height(
    body_height_cm: float,
    desk_mm: float = 740,
    diagonal_in: float = 27,
    aspect: Tuple[float, float] = (16, 9),
    stand_bottom_mm: float = 100,
    bezel_mm: float = 10,
    below_eye_mm: float = 30,
    seat_mm: Optional[float] = None,
    eye_mm: Optional[float] = None,
) -> Dict[str, float]:
    """Riser height so the top of the screen sits ``below_eye_mm`` under eye level."""
    stature = body_height_cm * 10
    seat = seat_mm if seat_mm is not None else 0.25 * stature
    eye = eye_mm if eye_mm is not None else seat + 0.44 * stature
    panel = screen_height(diagonal_in, *aspect) + bezel_mm
    top_without = desk_mm + stand_bottom_mm + panel
    riser = eye - below_eye_mm - top_without
    return {"eye": eye, "seat": seat, "panel": panel, "top_without": top_without, "riser": riser}


@register(
    "calc_monitor_riser_height",
    "Ergonomic monitor riser height: the top edge of the screen should be slightly below eye "
    "level. Uses body height (or a measured eye height), desk height, screen size and the "
    "monitor's own stand height.",
    {
        "bodyHeightCm": num("Body height in cm", 175),
        "deskHeight": num("Desk height (mm)", 740),
        "diagonal": num("Screen diagonal (inches)", 27),
        "aspect": string("Aspect ratio", "16:9", ["16:9", "16:10", "21:9", "32:9", "4:3"]),
        "standBottom": num("Desk to bottom of the panel with the monitor's own stand (mm)", 100),
        "belowEye": num("Top of screen below eye level (mm)", 30),
        "seatHeight": num("Seat height (mm, default 25% of body height)"),
        "eyeHeight": num("Measured seated eye height above the floor (mm, overrides)"),
    },
    [],
)
async def calc_monitor_riser_height(ctx, a):
    w, h = (float(x) for x in a.get("aspect", "16:9").split(":"))
    r = riser_height(
        a.get("bodyHeightCm", 175),
        a.get("deskHeight", 740),
        a.get("diagonal", 27),
        (w, h),
        a.get("standBottom", 100),
        10,
        a.get("belowEye", 30),
        a.get("seatHeight"),
        a.get("eyeHeight"),
    )
    lines = [
        f"Seated eye height ~{r['eye']:.0f} mm above the floor (seat {r['seat']:.0f} mm).",
        f"Panel height incl. bezel {r['panel']:.0f} mm; screen top without riser at {r['top_without']:.0f} mm.",
    ]
    if r["riser"] <= 0:
        lines.append(
            f"No riser needed: the screen top is already {-r['riser']:.0f} mm below the target."
        )
    else:
        lines.append(
            f"Recommended riser height: {r['riser']:.0f} mm (round to {5 * round(r['riser'] / 5):.0f} mm)."
        )
    return "\n".join(lines)


# --- Drawer layout -------------------------------------------------------------------


def drawer_layout(
    width: float,
    depth: float,
    height: float,
    cols: int,
    rows: int,
    wall: float = 4,
    deck: float = 8,
    bottom: float = 5,
    back: float = 3,
    divider: float = 4,
    clearance: float = 0.6,
    drawer_wall: float = 2,
    drawer_bottom: float = 2,
    front: float = 4,
) -> Dict[str, Any]:
    """Cell and drawer sizes of a cabinet (same rules as the library's mcpCabinet)."""
    if cols < 1 or rows < 1:
        raise ValueError("cols and rows must be at least 1")
    cw = (width - 2 * wall - (cols - 1) * divider) / cols
    ch = (height - deck - bottom - (rows - 1) * divider) / rows
    cd = depth - back
    if min(cw, ch, cd) <= 2 * clearance:
        raise ValueError("Cells too small for the given wall thicknesses")
    outer = (cw - 2 * clearance, cd - clearance, ch - 2 * clearance)
    inner = (outer[0] - 2 * drawer_wall, outer[1] - front - drawer_wall, outer[2] - drawer_bottom)
    if min(inner) <= 0:
        raise ValueError("Drawer walls too thick for the cell")
    return {
        "cell": (cw, cd, ch),
        "drawer": outer,
        "inner": inner,
        "litres": inner[0] * inner[1] * inner[2] / 1e6,
    }


LAYOUT_ARGS = {
    "width": num("Outer width (mm)", 500),
    "depth": num("Outer depth (mm)", 250),
    "height": num("Outer height (mm)", 150),
    "cols": {"type": "integer", "default": 2, "description": "Columns"},
    "rows": {"type": "integer", "default": 1, "description": "Rows"},
    "wall": num("Side wall (mm)", 4),
    "deck": num("Top deck (mm)", 8),
    "bottom": num("Bottom (mm)", 5),
    "back": num("Back wall (mm)", 3),
    "divider": num("Dividers (mm)", 4),
    "clearance": num("Gap per side (mm)", 0.6),
    "drawerWall": num("Drawer wall (mm)", 2),
    "drawerBottom": num("Drawer bottom (mm)", 2),
    "front": num("Drawer front (mm)", 4),
}


def _layout(a):
    return drawer_layout(
        a.get("width", 500),
        a.get("depth", 250),
        a.get("height", 150),
        int(a.get("cols", 2)),
        int(a.get("rows", 1)),
        a.get("wall", 4),
        a.get("deck", 8),
        a.get("bottom", 5),
        a.get("back", 3),
        a.get("divider", 4),
        a.get("clearance", 0.6),
        a.get("drawerWall", 2),
        a.get("drawerBottom", 2),
        a.get("front", 4),
    )


def _xyz(t) -> str:
    return " x ".join(f"{v:.1f}" for v in t)


@register(
    "calc_drawer_layout",
    "Compute cell, drawer and usable inner sizes (W x D x H mm) and volume for a cabinet "
    "with cols x rows drawers, before modelling it (same rules as create_drawer_cabinet).",
    LAYOUT_ARGS,
    [],
)
async def calc_drawer_layout(ctx, a):
    r = _layout(a)
    return (
        f"Cell opening: {_xyz(r['cell'])} mm (W x D x H)\n"
        f"Drawer outside: {_xyz(r['drawer'])} mm\n"
        f"Drawer inside: {_xyz(r['inner'])} mm = {r['litres']:.2f} l per drawer"
    )


PAPER = {
    "A4": (210, 297),
    "A5": (148, 210),
    "A6": (105, 148),
    "CD case": (125, 142),
    "Post-it 76": (76, 76),
}


@register(
    "calc_storage_volume",
    "Usable volume of a drawer interior and which common items lie flat in it (A4, A5, A6, "
    "CD case, Post-it pad).",
    {
        "innerWidth": num("Inner width (mm)"),
        "innerDepth": num("Inner depth (mm)"),
        "innerHeight": num("Inner height (mm)"),
    },
    ["innerWidth", "innerDepth", "innerHeight"],
)
async def calc_storage_volume(ctx, a):
    w, d, h = a["innerWidth"], a["innerDepth"], a["innerHeight"]
    fits = [n for n, (x, y) in PAPER.items() if (x <= w and y <= d) or (y <= w and x <= d)]
    return (
        f"Inner volume {w * d * h / 1e6:.2f} l ({w:.0f} x {d:.0f} x {h:.0f} mm). "
        f"Lies flat: {', '.join(fits) if fits else 'none of A4/A5/A6/CD/Post-it'}."
    )


# --- Structure -----------------------------------------------------------------------


def section_inertia(
    width: float, thickness: float, ribs: int = 0, rib_height: float = 0, rib_thickness: float = 0
) -> Tuple[float, float]:
    """(second moment of area mm^4, distance from neutral axis to the outer fibre mm) of a
    plate with ribs below it."""
    parts = [(width * thickness, thickness / 2, width * thickness**3 / 12)]
    if ribs and rib_height > 0:
        area = ribs * rib_thickness * rib_height
        parts.append((area, thickness + rib_height / 2, ribs * rib_thickness * rib_height**3 / 12))
    total = sum(p[0] for p in parts)
    y = sum(p[0] * p[1] for p in parts) / total
    inertia = sum(p[2] + p[0] * (p[1] - y) ** 2 for p in parts)
    c = max(y, thickness + (rib_height if ribs else 0) - y)
    return inertia, c


def deflection(
    span: float,
    width: float,
    thickness: float,
    load_kg: float,
    modulus: float,
    distributed: bool = False,
    ribs: int = 0,
    rib_height: float = 0,
    rib_thickness: float = 0,
    solid_fraction: float = 1.0,
) -> Dict[str, float]:
    """Simply supported deck: deflection (mm) and bending stress (MPa)."""
    inertia, c = section_inertia(width, thickness, ribs, rib_height, rib_thickness)
    e = modulus * solid_fraction
    force = load_kg * G
    if distributed:
        delta = 5 * force * span**3 / (384 * e * inertia)
        moment = force * span / 8
    else:
        delta = force * span**3 / (48 * e * inertia)
        moment = force * span / 4
    return {
        "deflection": delta,
        "stress": moment * c / inertia,
        "inertia": inertia,
        "ratio": span / delta if delta else math.inf,
    }


DEFLECTION_ARGS = {
    "span": num("Free span between the supports (mm)", 480),
    "width": num("Deck width across the span, i.e. depth (mm)", 250),
    "thickness": num("Deck thickness (mm)", 8),
    "loadKg": num("Load (kg), e.g. monitor weight", 6),
    "material": string("Material", "PLA", sorted(MODULI)),
    "distributed": boolean("Load spread over the span (else a point load in the middle)", False),
    "ribs": {"type": "integer", "default": 0, "description": "Number of ribs under the deck"},
    "ribHeight": num("Rib height (mm)", 0),
    "ribThickness": num("Rib thickness (mm)", 3),
    "solidFraction": num("Effective solid fraction for printed parts (0..1)", 1.0),
}


def _deflection(a):
    mat = a.get("material", "PLA").upper()
    if mat not in MODULI:
        raise ValueError(f"Unknown material {mat}")
    return deflection(
        a.get("span", 480),
        a.get("width", 250),
        a.get("thickness", 8),
        a.get("loadKg", 6),
        MODULI[mat],
        bool(a.get("distributed")),
        int(a.get("ribs", 0)),
        a.get("ribHeight", 0),
        a.get("ribThickness", 3),
        a.get("solidFraction", 1.0),
    )


@register(
    "calc_shelf_deflection",
    "Sag and bending stress of a riser deck carrying a monitor (simply supported beam), "
    "optionally with ribs underneath. Aim for sag below span/300; PLA creeps under constant "
    "load, so keep stress well below ~10 MPa.",
    DEFLECTION_ARGS,
    [],
)
async def calc_shelf_deflection(ctx, a):
    r = _deflection(a)
    verdict = "OK" if r["ratio"] >= 300 else "too flexible (add ribs, thickness or a middle leg)"
    return (
        f"Sag {r['deflection']:.2f} mm (span/{r['ratio']:.0f}), bending stress {r['stress']:.1f} MPa, "
        f"I = {r['inertia']:.0f} mm⁴: {verdict}"
    )


@register(
    "calc_rib_stiffness",
    "Compare a plain deck with the same deck plus ribs: stiffness gain and extra material.",
    {
        "width": num("Deck width across the span (mm)", 250),
        "thickness": num("Deck thickness (mm)", 6),
        "ribs": {"type": "integer", "default": 3, "description": "Number of ribs"},
        "ribHeight": num("Rib height (mm)", 12),
        "ribThickness": num("Rib thickness (mm)", 3),
    },
    [],
)
async def calc_rib_stiffness(ctx, a):
    w, t = a.get("width", 250), a.get("thickness", 6)
    n, rh, rt = int(a.get("ribs", 3)), a.get("ribHeight", 12), a.get("ribThickness", 3)
    plain, _ = section_inertia(w, t)
    ribbed, _ = section_inertia(w, t, n, rh, rt)
    extra = n * rh * rt / (w * t) * 100
    equal_t = (12 * ribbed / w) ** (1 / 3)
    return (
        f"Plain: I = {plain:.0f} mm⁴; with {n} ribs {rh:g} x {rt:g} mm: I = {ribbed:.0f} mm⁴ "
        f"({ribbed / plain:.1f}x stiffer) for {extra:.0f}% more material. A solid deck would "
        f"need {equal_t:.1f} mm for the same stiffness."
    )


def monitor_load(
    diagonals: List[float], weights: Optional[List[float]] = None, safety: float = 2.0
):
    masses = []
    for i, d in enumerate(diagonals):
        if weights and i < len(weights) and weights[i]:
            masses.append(float(weights[i]))
        else:
            nearest = min(MONITOR_WEIGHTS, key=lambda k: abs(k - d))
            masses.append(MONITOR_WEIGHTS[nearest])
    total = sum(masses)
    return masses, total, total * safety


@register(
    "calc_monitor_load",
    "Estimate the load on the riser from the monitor sizes (typical panel weights) or "
    "given weights, with a safety factor for design.",
    {
        "diagonals": {
            "type": "array",
            "items": {"type": "number"},
            "description": "Screen diagonals (inches)",
        },
        "weights": {
            "type": "array",
            "items": {"type": "number"},
            "description": "Known weights (kg), optional",
        },
        "safety": num("Safety factor", 2.0),
    },
    ["diagonals"],
)
async def calc_monitor_load(ctx, a):
    masses, total, design = monitor_load(a["diagonals"], a.get("weights"), a.get("safety", 2.0))
    parts = ", ".join(f'{d:g}" ~{m:g} kg' for d, m in zip(a["diagonals"], masses))
    return f"{parts}; total {total:g} kg, design load {design:g} kg ({design * G:.0f} N)."


def tipping(
    base_w: float,
    base_d: float,
    com_height: float,
    mass: float,
    push_height: float,
    com_offset_y: float = 0.0,
) -> Dict[str, float]:
    """Tipping angle (deg) and horizontal push (N) at ``push_height`` for the weakest edge."""
    to_front = base_d / 2 + com_offset_y
    to_back = base_d / 2 - com_offset_y
    weakest = min(base_w / 2, to_front, to_back)
    return {
        "angle": math.degrees(math.atan2(weakest, com_height)),
        "force": mass * G * weakest / push_height if push_height else math.inf,
        "weakest": weakest,
    }


@register(
    "calc_tipping_stability",
    "Quick tipping check from footprint, centre-of-mass height and mass (no model needed); "
    "use check_stability for the real geometry.",
    {
        "baseWidth": num("Footprint width (mm)", 500),
        "baseDepth": num("Footprint depth (mm)", 250),
        "comHeight": num("Centre of mass above the floor (mm)", 250),
        "massKg": num("Total mass incl. monitor (kg)", 8),
        "pushHeight": num("Height of a sideways push (mm), e.g. screen top", 550),
        "comOffsetY": num(
            "Centre of mass behind the footprint centre (mm, negative = in front)", 0
        ),
    },
    [],
)
async def calc_tipping_stability(ctx, a):
    r = tipping(
        a.get("baseWidth", 500),
        a.get("baseDepth", 250),
        a.get("comHeight", 250),
        a.get("massKg", 8),
        a.get("pushHeight", 550),
        a.get("comOffsetY", 0),
    )
    verdict = (
        "stable"
        if r["angle"] >= 15
        else "tips easily - widen/deepen the base or add weight low down"
    )
    return (
        f"Weakest edge {r['weakest']:.0f} mm from the centre of mass: tips at {r['angle']:.1f}° "
        f"or with {r['force']:.0f} N push: {verdict}."
    )


# --- Printing --------------------------------------------------------------------------


@register(
    "calc_print_cost",
    "Filament weight, length and cost from a part volume and surface (e.g. from "
    "get_part_volumes), for shells plus infill.",
    {
        "volumeCm3": num("Part volume (cm³)"),
        "areaCm2": num("Surface area (cm²)", 0),
        "material": string("Filament", "PLA", list(FILAMENTS)),
        "infill": num("Infill percentage", 20),
        "wall": num("Shell thickness (mm)", 1.2),
        "pricePerKg": num("Price per kg (default: typical)"),
    },
    ["volumeCm3"],
)
async def calc_print_cost(ctx, a):
    area = a.get("areaCm2") or 6 * (a["volumeCm3"] ** (2 / 3))
    g, m, c = print_estimate(
        a["volumeCm3"] * 1000,
        area * 100,
        a.get("material", "PLA"),
        a.get("infill", 20),
        a.get("wall", 1.2),
        a.get("pricePerKg"),
    )
    return f"~{g:.0f} g, {m:.1f} m of 1.75 mm filament, ~{c:.2f} €."


def fit_sizes(nominal: float, fit: str) -> Dict[str, float]:
    gap = FITS[fit.upper()]
    return {"hole": nominal + gap, "shaft": nominal - gap / 2, "slot": nominal + gap, "gap": gap}


@register(
    "calc_print_fit",
    "Printed-part fit sizes for a nominal dimension: PRESS, TIGHT, SNUG, SLIDING (drawers, "
    "lids), FREE or LOOSE; gives hole/slot and pin sizes.",
    {"nominal": num("Nominal size (mm)"), "fit": string("Fit", "SLIDING", list(FITS))},
    ["nominal"],
)
async def calc_print_fit(ctx, a):
    fit = a.get("fit", "SLIDING").upper()
    if fit not in FITS:
        raise ValueError(f"Unknown fit {fit}")
    r = fit_sizes(a["nominal"], fit)
    return (
        f"{fit} fit for {a['nominal']:g} mm: hole/slot {r['hole']:.2f} mm, pin/tongue "
        f"{r['shaft']:.2f} mm (total gap {r['gap']:.2f} mm). For a drawer use {r['gap'] / 2 + 0.3:.1f} mm per side."
    )


def bed_split(length: float, bed: float, overlap: float = 0.0) -> Dict[str, Any]:
    if bed <= 0:
        raise ValueError("Bed size must be positive")
    pieces = max(1, math.ceil((length - overlap) / (bed - overlap) - 1e-9)) if bed > overlap else 1
    piece = length / pieces
    cuts = [round(piece * i, 2) for i in range(1, pieces)]
    return {"pieces": pieces, "piece": piece, "cuts": cuts}


@register(
    "calc_bed_split",
    "How many pieces a long part (e.g. a 600 mm riser) needs for the print bed, piece length "
    "and cut positions from the start.",
    {
        "length": num("Part length (mm)"),
        "bedSize": num("Usable bed length (mm, use the diagonal if it fits)", 220),
    },
    ["length"],
)
async def calc_bed_split(ctx, a):
    r = bed_split(a["length"], a.get("bedSize", 220))
    if r["pieces"] == 1:
        return f"Fits in one piece ({a['length']:g} mm ≤ {a.get('bedSize', 220):g} mm)."
    return f"{r['pieces']} pieces of {r['piece']:.1f} mm; cut at {r['cuts']} mm. Add alignment pins at each cut."


@register(
    "calc_screw_holes",
    "Hole sizes for a metric screw in printed parts: clearance, pilot (self-tapping), "
    "counterbore, countersink, and the heat-set insert hole and boss.",
    {"screw": string("Screw size", "M4", list(SCREWS))},
    [],
)
async def calc_screw_holes(ctx, a):
    size = a.get("screw", "M4")
    if size not in SCREWS:
        raise ValueError(f"Unknown screw {size}")
    s = SCREWS[size]
    text = (
        f"{size}: clearance Ø{s['clearance']}, pilot for screwing into plastic Ø{s['pilot']}, "
        f"counterbore Ø{s['cbore']} x {s['cboreDepth']} deep (head Ø{s['head']} x {s['headHeight']}), "
        f"countersink Ø{s['csink']} at 90°"
    )
    if size in INSERTS:
        i = INSERTS[size]
        text += f"; heat-set insert: hole Ø{i['hole']} x {i['depth']} deep, boss ≥ Ø{i['boss']}"
    return text + " (mm)."


@register(
    "calc_vesa_pattern",
    "Hole coordinates of a VESA pattern (75, 100, 200, 100x200) around a centre point and "
    "the screw size.",
    {
        "pattern": string("VESA pattern", "100", list(VESA)),
        "centerX": num("Centre X (mm)", 0),
        "centerY": num("Centre Y (mm)", 0),
    },
    [],
)
async def calc_vesa_pattern(ctx, a):
    pattern = str(a.get("pattern", "100"))
    if pattern not in VESA:
        raise ValueError(f"Unknown VESA pattern {pattern}")
    pitch, screw = VESA[pattern]
    pu, pv = pitch if isinstance(pitch, tuple) else (pitch, pitch)
    cx, cy = a.get("centerX", 0), a.get("centerY", 0)
    pts = [(cx + sx * pu / 2, cy + sy * pv / 2) for sx in (-1, 1) for sy in (-1, 1)]
    return f"VESA {pattern}: {screw} screws (hole Ø{SCREWS[screw]['clearance']}) at " + ", ".join(
        f"({x:g}, {y:g})" for x, y in pts
    )


UNITS = {"mm": 1.0, "cm": 10.0, "m": 1000.0, "in": 25.4, "ft": 304.8}


@register(
    "calc_unit_convert",
    "Convert lengths between mm, cm, m, in and ft (Onshape tools of this server use inches "
    "for the older tools and mm for the monitor-stand tools).",
    {
        "value": num("Value"),
        "from": string("Unit", "in", list(UNITS)),
        "to": string("Unit", "mm", list(UNITS)),
    },
    ["value"],
)
async def calc_unit_convert(ctx, a):
    src, dst = a.get("from", "in"), a.get("to", "mm")
    if src not in UNITS or dst not in UNITS:
        raise ValueError(f"Units must be one of {', '.join(UNITS)}")
    result = a["value"] * UNITS[src] / UNITS[dst]
    return f"{a['value']:g} {src} = {result:.4g} {dst}"

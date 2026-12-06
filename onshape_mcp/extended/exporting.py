"""File exports for printing and backup: STL per part, translated files (STEP, ...),
feature and variable backups, screenshots of all views, and a complete print kit."""

import asyncio
import json
import re
from pathlib import Path
from typing import Any, Dict, List, Tuple

from .fs import evaluate
from .printing import PRINT_ARGS, bodies_query, estimate_from, part_data_script, size_of
from .registry import DW, PS, PS_REQ, dwe, feature_id_of, feature_status, ids, register, string
from .studio import strip_node_ids


def safe_name(name: str) -> str:
    """File-system safe version of a part name."""
    cleaned = re.sub(r"[^\w\-. ]+", "_", str(name)).strip(" .")
    return cleaned or "part"


def stl_path(d: str, w: str, e: str) -> str:
    return f"/api/v9/partstudios/d/{d}/w/{w}/e/{e}/stl"


def stl_params(part_ids: List[str], units: str = "millimeter") -> Dict[str, Any]:
    params: Dict[str, Any] = {"mode": "binary", "units": units, "grouping": "true", "scale": 1}
    if part_ids:
        params["partIds"] = ",".join(part_ids)
    return params


async def download_stl(ctx, d, w, e, part_ids: List[str], path: Path) -> int:
    data = await ctx.client.get_bytes(
        stl_path(d, w, e), params=stl_params(part_ids), accept="application/vnd.ms-pki.stl"
    )
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    return len(data)


@register(
    "export_part_stl",
    "Download parts as one binary STL file in millimetres (for the slicer). Without partIds "
    "the whole Part Studio is exported.",
    {**PS, "partIds": ids("Part IDs (default: all)"), "outputPath": string("Local .stl file")},
    PS_REQ + ["outputPath"],
)
async def export_part_stl(ctx, a):
    size = await download_stl(ctx, *dwe(a), a.get("partIds") or [], Path(a["outputPath"]))
    return f"Saved STL ({size / 1024:.0f} KB) to {a['outputPath']}."


# Concurrent downloads (STL, screenshots) per tool call, kept small for Onshape's rate limits.
STL_CONCURRENCY = 3


async def _export_each(ctx, a, folder: Path) -> Tuple[List[str], List[Dict[str, Any]]]:
    """Download every (selected) part as its own STL; returns the file notes and parts."""
    d, w, e = dwe(a)
    parts = await ctx.partstudio.get_parts(d, w, e)
    if a.get("partIds"):
        parts = [p for p in parts if p.get("partId") in a["partIds"]]
    if not parts:
        raise ValueError("No parts to export")
    used: Dict[str, int] = {}
    paths = []
    for p in parts:
        base = safe_name(p.get("name") or p.get("partId"))
        used[base] = used.get(base, 0) + 1
        if used[base] > 1:
            base = f"{base}_{used[base]}"
        paths.append(folder / f"{base}.stl")
    limit = asyncio.Semaphore(STL_CONCURRENCY)

    async def one(p, path):
        async with limit:
            size = await download_stl(ctx, d, w, e, [p["partId"]], path)
        return f"{path.name} ({size / 1024:.0f} KB)"

    written = await asyncio.gather(*(one(p, path) for p, path in zip(parts, paths)))
    return list(written), parts


@register(
    "export_all_parts_stl",
    "Download every part (or the given ones) as its own STL file named after the part, "
    "into a local folder, ready to load into the slicer.",
    {**PS, "partIds": ids("Part IDs (default: all)"), "outputFolder": string("Local folder")},
    PS_REQ + ["outputFolder"],
)
async def export_all_parts_stl(ctx, a):
    written, _ = await _export_each(ctx, a, Path(a["outputFolder"]))
    return f"Saved {len(written)} STL file(s) to {a['outputFolder']}:\n" + "\n".join(
        f"- {n}" for n in written
    )


TRANSLATION_FORMATS = ["STEP", "IGES", "PARASOLID", "OBJ", "GLTF", "SOLIDWORKS", "ACIS", "3MF"]


def poll_delays(first: float = 1.0, factor: float = 2.0, cap: float = 10.0):
    """Endless backoff delays (1, 2, 4, 8, 10, 10, ... s): every status poll is an API
    call that counts against the Onshape plan quota."""
    delay = first
    while True:
        yield delay
        delay = min(delay * factor, cap)


async def translate_and_download(ctx, d, w, e, fmt: str, part_id: str = "", timeout: float = 120):
    data: Dict[str, Any] = {"formatName": fmt, "storeInDocument": False}
    if part_id:
        data["partIds"] = part_id
    job = await ctx.client.post(f"/api/v11/partstudios/d/{d}/w/{w}/e/{e}/translations", data=data)
    tid = job.get("id")
    waited = 0.0
    for delay in poll_delays():
        if job.get("requestState") in ("DONE", "FAILED"):
            break
        if waited >= timeout:
            raise RuntimeError(f"Translation {tid} still running after {timeout:.0f} s")
        await asyncio.sleep(delay)
        waited += delay
        job = await ctx.client.get(f"/api/v6/translations/{tid}")
    if job.get("requestState") == "FAILED":
        raise RuntimeError(f"Translation failed: {job.get('failureReason', 'unknown reason')}")
    file_ids = job.get("resultExternalDataIds") or []
    if not file_ids:
        raise RuntimeError("Translation finished without a result file")
    return await ctx.client.get_bytes(f"/api/v6/documents/d/{d}/externaldata/{file_ids[0]}")


@register(
    "export_to_file",
    "Export a Part Studio or one part to STEP, IGES, Parasolid, OBJ, GLTF, ... and save the "
    "file locally (waits for Onshape's translation, up to 2 minutes).",
    {
        **PS,
        "format": string("File format", "STEP", TRANSLATION_FORMATS),
        "partId": string("Single part ID (optional)"),
        "outputPath": string("Local file path"),
    },
    PS_REQ + ["outputPath"],
)
async def export_to_file(ctx, a):
    fmt = a["format"].upper()
    content = await translate_and_download(ctx, *dwe(a), fmt, a.get("partId", ""))
    Path(a["outputPath"]).write_bytes(content)
    return f"Saved {fmt} ({len(content) / 1024:.0f} KB) to {a['outputPath']}."


@register(
    "export_features_json",
    "Save the complete feature list of a Part Studio as JSON (backup, diff between "
    "versions, or input for copy_features).",
    {**PS, "outputPath": string("Local .json file")},
    PS_REQ + ["outputPath"],
)
async def export_features_json(ctx, a):
    data = await ctx.partstudio.get_features(*dwe(a))
    Path(a["outputPath"]).write_text(
        json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8"
    )
    return f"Saved {len(data.get('features', []))} feature(s) to {a['outputPath']}."


@register(
    "export_variables_json",
    "Save the variables of a Variable Studio (name, expression, type) as JSON.",
    {
        **DW,
        "elementId": string("Variable Studio element ID"),
        "outputPath": string("Local .json file"),
    },
    PS_REQ + ["outputPath"],
)
async def export_variables_json(ctx, a):
    variables = await ctx.variables.get_variables(*dwe(a))
    rows = [v if isinstance(v, dict) else v.model_dump() for v in variables]
    Path(a["outputPath"]).write_text(json.dumps(rows, indent=2, default=str), encoding="utf-8")
    return f"Saved {len(rows)} variable(s) to {a['outputPath']}."


VIEWS = ["iso", "front", "back", "left", "right", "top", "bottom"]


@register(
    "export_screenshots",
    "Render a Part Studio from several views (iso, front, back, left, right, top, bottom) "
    "and save PNGs into a folder, e.g. for documentation.",
    {
        **PS,
        "outputFolder": string("Local folder"),
        "views": {
            "type": "array",
            "items": {"type": "string", "enum": VIEWS},
            "description": "Views (default: all)",
        },
        "width": {"type": "integer", "default": 1200},
        "height": {"type": "integer", "default": 900},
    },
    PS_REQ + ["outputFolder"],
)
async def export_screenshots(ctx, a):
    folder = Path(a["outputFolder"])
    folder.mkdir(parents=True, exist_ok=True)
    views = a.get("views") or VIEWS
    limit = asyncio.Semaphore(STL_CONCURRENCY)

    async def one(view):
        async with limit:
            await ctx.visuals.capture_part_studio(
                *dwe(a),
                view=view,
                output_width=a["width"],
                output_height=a["height"],
                show_all_parts=True,
                output_path=str(folder / f"{view}.png"),
            )

    await asyncio.gather(*(one(v) for v in views))
    return f"Saved {len(views)} screenshot(s) to {folder}: " + ", ".join(f"{v}.png" for v in views)


@register(
    "copy_features",
    "Copy features (by ID, in order) from one Part Studio to another in the same workspace, "
    "e.g. to reuse a custom drawer feature. Selections that point at geometry of the source "
    "Part Studio must be re-selected afterwards.",
    {
        **DW,
        "sourceElementId": string("Source Part Studio element ID"),
        "targetElementId": string("Target Part Studio element ID"),
        "featureIds": ids("Feature IDs to copy (default: all)"),
    },
    ["documentId", "workspaceId", "sourceElementId", "targetElementId"],
)
async def copy_features(ctx, a):
    d, w = a["documentId"], a["workspaceId"]
    data = await ctx.partstudio.get_features(d, w, a["sourceElementId"])
    feats = data.get("features", [])
    if a.get("featureIds"):
        order = {fid: i for i, fid in enumerate(a["featureIds"])}
        feats = sorted(
            (f for f in feats if f.get("featureId") in order), key=lambda f: order[f["featureId"]]
        )
    if not feats:
        raise ValueError("No features to copy")
    lines = []
    for f in feats:
        payload = {"btType": "BTFeatureDefinitionCall-1406", "feature": strip_node_ids(f)}
        result = await ctx.partstudio.add_feature(d, w, a["targetElementId"], payload)
        status = feature_status(result)
        lines.append(f"- {f.get('name')} -> {feature_id_of(result)} ({status})")
    return f"Copied {len(feats)} feature(s):\n" + "\n".join(lines)


@register(
    "export_print_kit",
    "One-stop export for printing: every part as STL in a folder plus a summary.txt with "
    "sizes and filament estimates per part.",
    {
        **PS,
        "partIds": ids("Part IDs (default: all)"),
        "outputFolder": string("Local folder"),
        **PRINT_ARGS,
    },
    PS_REQ + ["outputFolder"],
)
async def export_print_kit(ctx, a):
    folder = Path(a["outputFolder"])
    written, parts = await _export_each(ctx, a, folder)
    names = {p.get("partId"): p.get("name") for p in parts}
    query = bodies_query([p["partId"] for p in parts])
    data = await evaluate(ctx, *dwe(a), part_data_script(query)) or []
    material = a["material"]
    lines = [f"Print kit - {material}, {a['infill']:g}% infill, {a['wall']:g} mm shells", ""]
    total = 0.0
    for p in data:
        g, m, c = estimate_from(a, p["volume"], p["area"])
        total += g
        sx, sy, sz = size_of(p)
        lines.append(
            f"{names.get(p['id'], p['id'])}: {sx:.1f} x {sy:.1f} x {sz:.1f} mm, "
            f"~{g:.0f} g, {m:.1f} m, {c:.2f} EUR"
        )
    lines += ["", f"Total ~{total:.0f} g", "", "Files:"] + written
    (folder / "summary.txt").write_text("\n".join(lines), encoding="utf-8")
    return f"Saved {len(written)} STL file(s) and summary.txt to {folder} (total ~{total:.0f} g {material})."

"""More assembly tools: build an assembly from a Part Studio, list/duplicate/move
instances, delete mates and export the BOM as CSV."""

import csv
import io
from pathlib import Path
from typing import Any, Dict, List

from .assembly import format_value
from .registry import ASM, DW, DW_REQ, PS_REQ, dwe, ids, num, register, string


def translation_matrix(dx_mm: float, dy_mm: float, dz_mm: float) -> List[float]:
    """Row-major 4x4 translation in metres."""
    return [1, 0, 0, dx_mm / 1000, 0, 1, 0, dy_mm / 1000, 0, 0, 1, dz_mm / 1000, 0, 0, 0, 1]


async def _insert_parts(ctx, d, w, asm, ps, part_ids=None) -> List[str]:
    parts = await ctx.partstudio.get_parts(d, w, ps)
    wanted = [p for p in parts if not part_ids or p.get("partId") in part_ids]
    if not wanted:
        raise ValueError("No matching parts in the Part Studio")
    for p in wanted:
        await ctx.assembly.add_instance(d, w, asm, ps, p.get("partId"))
    return [f"{p.get('name')} ({p.get('partId')})" for p in wanted]


@register(
    "create_assembly_from_part_studio",
    "Create an assembly and insert every part of a Part Studio as its own instance (ready "
    "for mates, e.g. drawers sliding in the cabinet). The first instance is grounded.",
    {
        **DW,
        "partStudioElementId": string("Part Studio element ID"),
        "name": string("Assembly name", "Assembly"),
    },
    DW_REQ + ["partStudioElementId"],
)
async def create_assembly_from_part_studio(ctx, a):
    d, w = a["documentId"], a["workspaceId"]
    created = await ctx.assembly.create_assembly(d, w, a.get("name", "Assembly"))
    asm = created.get("id")
    names = await _insert_parts(ctx, d, w, asm, a["partStudioElementId"])
    return (
        f"Created assembly '{a.get('name', 'Assembly')}' (ID {asm}) with {len(names)} instance(s): "
        + ", ".join(names)
    )


@register(
    "insert_part_studio_parts",
    "Insert parts of a Part Studio into an existing assembly, one instance per part (all "
    "parts or the given IDs).",
    {
        **ASM,
        "partStudioElementId": string("Part Studio element ID"),
        "partIds": ids("Part IDs (default: all parts)"),
    },
    PS_REQ + ["partStudioElementId"],
)
async def insert_part_studio_parts(ctx, a):
    d, w, e = dwe(a)
    names = await _insert_parts(ctx, d, w, e, a["partStudioElementId"], a.get("partIds"))
    return f"Inserted {len(names)} instance(s): " + ", ".join(names)


def instance_rows(definition: Dict[str, Any]) -> List[Dict[str, Any]]:
    root = definition.get("rootAssembly", {})
    fixed = {tuple(o.get("path", [])): o.get("fixed", False) for o in root.get("occurrences", [])}
    rows = []
    for inst in root.get("instances", []):
        rows.append(
            {
                "id": inst.get("id"),
                "name": inst.get("name"),
                "type": inst.get("type"),
                "partId": inst.get("partId", ""),
                "elementId": inst.get("elementId", ""),
                "suppressed": inst.get("suppressed", False),
                "fixed": fixed.get((inst.get("id"),), False),
            }
        )
    return rows


@register(
    "list_assembly_instances",
    "List the instances of an assembly with IDs, part IDs, source element, fixed and "
    "suppressed state.",
    ASM,
    PS_REQ,
)
async def list_assembly_instances(ctx, a):
    rows = instance_rows(await ctx.assembly.get_assembly_definition(*dwe(a)))
    if not rows:
        return "The assembly has no instances."
    lines = [f"{len(rows)} instance(s):"]
    for r in rows:
        flags = [f for f, on in (("fixed", r["fixed"]), ("suppressed", r["suppressed"])) if on]
        lines.append(
            f"- {r['name']} (ID {r['id']}, {r['type']}, part {r['partId'] or '-'}, element "
            f"{r['elementId']})" + (f" [{', '.join(flags)}]" if flags else "")
        )
    return "\n".join(lines)


@register(
    "delete_assembly_feature",
    "Delete an assembly feature such as a mate or mate connector (IDs from get_assembly_features).",
    {**ASM, "featureId": string("Assembly feature ID")},
    PS_REQ + ["featureId"],
)
async def delete_assembly_feature(ctx, a):
    await ctx.assembly.delete_feature(*dwe(a), a["featureId"])
    return f"Deleted assembly feature {a['featureId']}."


@register(
    "duplicate_assembly_instance",
    "Insert more instances of the same part as an existing instance, each moved by "
    "(dx, dy, dz) mm from the previous one (e.g. several identical drawers).",
    {
        **ASM,
        "instanceId": string("Instance to copy"),
        "count": {"type": "integer", "description": "Number of copies", "default": 1},
        "dx": num("Offset per copy in X (mm)", 0),
        "dy": num("Offset per copy in Y (mm)", 0),
        "dz": num("Offset per copy in Z (mm)", 0),
    },
    PS_REQ + ["instanceId"],
)
async def duplicate_assembly_instance(ctx, a):
    d, w, e = dwe(a)
    rows = instance_rows(await ctx.assembly.get_assembly_definition(d, w, e))
    src = next((r for r in rows if r["id"] == a["instanceId"]), None)
    if src is None:
        raise ValueError(f"Instance {a['instanceId']} not found")
    if src["type"] != "Part":
        raise ValueError("Only part instances can be duplicated")
    count = int(a.get("count", 1))
    if count < 1:
        raise ValueError("count must be at least 1")
    before = {r["id"] for r in rows}
    for _ in range(count):
        await ctx.assembly.add_instance(d, w, e, src["elementId"], src["partId"])
    new = [
        r
        for r in instance_rows(await ctx.assembly.get_assembly_definition(d, w, e))
        if r["id"] not in before
    ]
    for k, r in enumerate(new, start=1):
        if any(a.get(k2) for k2 in ("dx", "dy", "dz")):
            m = translation_matrix(a.get("dx", 0) * k, a.get("dy", 0) * k, a.get("dz", 0) * k)
            await ctx.assembly.transform_occurrences(d, w, e, [{"path": [r["id"]], "transform": m}])
    return f"Added {len(new)} instance(s) of {src['name']}: " + ", ".join(r["id"] for r in new)


@register(
    "translate_instances",
    "Move assembly instances by dx/dy/dz in mm (relative), e.g. to pull drawers out for a "
    "screenshot. Fixed instances cannot be moved.",
    {
        **ASM,
        "instanceIds": ids("Instance IDs"),
        "dx": num("X (mm)", 0),
        "dy": num("Y (mm)", 0),
        "dz": num("Z (mm)", 0),
    },
    PS_REQ + ["instanceIds"],
)
async def translate_instances(ctx, a):
    if not a["instanceIds"]:
        raise ValueError("Give at least one instance ID")
    m = translation_matrix(a.get("dx", 0), a.get("dy", 0), a.get("dz", 0))
    occurrences = [{"path": [i], "transform": m} for i in a["instanceIds"]]
    await ctx.assembly.transform_occurrences(*dwe(a), occurrences)
    return (
        f"Moved {len(occurrences)} instance(s) by ({a.get('dx', 0)}, {a.get('dy', 0)}, "
        f"{a.get('dz', 0)}) mm."
    )


def bom_csv(bom: Dict[str, Any]) -> str:
    headers = [(h.get("id"), h.get("name")) for h in bom.get("headers", [])]
    buf = io.StringIO()
    writer = csv.writer(buf, delimiter=";")
    writer.writerow([name for _, name in headers])
    for row in bom.get("rows", []):
        values = row.get("headerIdToValue", {})
        writer.writerow([format_value(values.get(hid)) for hid, _ in headers])
    return buf.getvalue()


@register(
    "export_assembly_bom_csv",
    "Save the bill of materials of an assembly as a CSV file (semicolon separated, opens "
    "in Excel/LibreOffice).",
    {**ASM, "outputPath": string("Local CSV file path")},
    PS_REQ + ["outputPath"],
)
async def export_assembly_bom_csv(ctx, a):
    d, w, e = dwe(a)
    bom = await ctx.client.get(f"/api/v9/assemblies/d/{d}/w/{w}/e/{e}/bom")
    text = bom_csv(bom)
    Path(a["outputPath"]).write_text(text, encoding="utf-8-sig")
    return f"Saved BOM with {len(bom.get('rows', []))} row(s) to {a['outputPath']}."

"""Assembly tools (instances, feature state, mass properties, BOM) and variable deletion."""

from typing import Any, Dict, List

from .massprops import format_mass_properties
from .parts import format_value
from .registry import ASM, DW, PS_REQ, boolean, dwe, register, string


@register(
    "delete_assembly_instance",
    "Remove an instance (part or sub-assembly) from an assembly. Mates that reference it "
    "will show errors afterwards.",
    {**ASM, "instanceId": string("Instance ID (from get_assembly)")},
    PS_REQ + ["instanceId"],
)
async def delete_assembly_instance(ctx, a):
    d, w, e = dwe(a)
    await ctx.assembly.delete_instance(d, w, e, a["instanceId"])
    return f"Deleted instance {a['instanceId']}."


def modify_feature_payload(
    data: Dict[str, Any], feature_id: str, suppressed=None, new_name=None
) -> Dict[str, Any]:
    """Feature update payload with changed suppression/name.

    Raises:
        ValueError: If nothing changes or the feature does not exist
    """
    if suppressed is None and not new_name:
        raise ValueError("Nothing to change: give 'suppressed' and/or 'newName'")
    feature = next((f for f in data.get("features", []) if f.get("featureId") == feature_id), None)
    if feature is None:
        raise ValueError(f"Feature '{feature_id}' not found")
    feature = dict(feature)
    if suppressed is not None:
        feature["suppressed"] = suppressed
    if new_name:
        feature["name"] = new_name
    payload: Dict[str, Any] = {"feature": feature}
    for key in ("serializationVersion", "sourceMicroversion"):
        if key in data:
            payload[key] = data[key]
    return payload


@register(
    "update_assembly_feature",
    "Suppress, unsuppress and/or rename an assembly feature such as a mate or mate "
    "connector (IDs from get_assembly_features).",
    {
        **ASM,
        "featureId": string("Assembly feature ID"),
        "suppressed": boolean("true = suppress, false = unsuppress"),
        "newName": string("New name"),
    },
    PS_REQ + ["featureId"],
)
async def update_assembly_feature(ctx, a):
    d, w, e = dwe(a)
    data = await ctx.assembly.get_features(d, w, e)
    payload = modify_feature_payload(data, a["featureId"], a.get("suppressed"), a.get("newName"))
    await ctx.client.post(
        f"/api/v9/assemblies/d/{d}/w/{w}/e/{e}/features/featureid/{a['featureId']}",
        data=payload,
    )
    changes = []
    if a.get("suppressed") is not None:
        changes.append("suppressed" if a["suppressed"] else "unsuppressed")
    if a.get("newName"):
        changes.append(f"renamed to '{a['newName']}'")
    return f"Assembly feature {a['featureId']} {' and '.join(changes)}."


@register(
    "get_assembly_mass_properties",
    "Total volume, surface area, mass, centroid and inertia of an assembly (mass needs "
    "materials on the parts).",
    ASM,
    PS_REQ,
)
async def get_assembly_mass_properties(ctx, a):
    d, w, e = dwe(a)
    result = await ctx.client.get(f"/api/v9/assemblies/d/{d}/w/{w}/e/{e}/massproperties")
    if "bodies" not in result:
        result = {"bodies": {"assembly": result}}
    return format_mass_properties(result).replace("Part assembly", "Assembly total")


BOM_COLUMNS = ["Item", "Quantity", "Part number", "Name", "Material", "Description"]


def format_bom(bom: Dict[str, Any]) -> str:
    headers = {h.get("id"): h.get("name") for h in bom.get("headers", [])}
    rows: List[Dict[str, Any]] = []
    for row in bom.get("rows", []):
        values = row.get("headerIdToValue", {})
        rows.append({headers.get(k, k): format_value(v) for k, v in values.items()})
    if not rows:
        return "Bill of materials is empty."
    present = [c for c in BOM_COLUMNS if any(r.get(c) for r in rows)]
    lines = ["| " + " | ".join(present) + " |", "|" + "---|" * len(present)]
    for r in rows:
        lines.append("| " + " | ".join(r.get(c, "") for c in present) + " |")
    return f"Bill of materials ({len(rows)} rows):\n" + "\n".join(lines)


@register(
    "get_assembly_bom",
    "Bill of materials of an assembly: item, quantity, part number, name, material.",
    {**ASM, "indented": boolean("Include sub-assembly contents as an indented BOM")},
    PS_REQ,
)
async def get_assembly_bom(ctx, a):
    d, w, e = dwe(a)
    bom = await ctx.client.get(
        f"/api/v9/assemblies/d/{d}/w/{w}/e/{e}/bom",
        params={"indented": str(bool(a.get("indented", False))).lower()},
    )
    return format_bom(bom)


@register(
    "delete_variable",
    "Delete a variable from a Variable Studio; the other variables are kept.",
    {
        **DW,
        "elementId": string("Variable Studio element ID"),
        "name": string("Variable name"),
    },
    PS_REQ + ["name"],
)
async def delete_variable(ctx, a):
    d, w, e = dwe(a)
    await ctx.variables.delete_variable(d, w, e, a["name"])
    return f"Deleted variable '{a['name']}'."

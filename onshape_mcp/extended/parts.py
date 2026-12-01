"""Part metadata tools: properties, appearance and material."""

from typing import Any, Dict, List, Optional
from urllib.parse import quote

from .registry import PS, PS_REQ, dwe, num, register, string

PART_PROPS = {**PS, "partId": string("Part ID (from get_parts)")}
PART_REQ = PS_REQ + ["partId"]


def metadata_path(d: str, w: str, e: str, part_id: str) -> str:
    return f"/api/v9/metadata/d/{d}/w/{w}/e/{e}/p/{quote(part_id, safe='')}"


def find_property(properties: List[Dict[str, Any]], name: str) -> Optional[Dict[str, Any]]:
    wanted = name.lower()
    for prop in properties:
        if str(prop.get("name", "")).lower() == wanted:
            return prop
    return None


def property_updates(properties: List[Dict[str, Any]], values: Dict[str, Any]) -> List[Dict]:
    """[{propertyId, value}] for the given property names.

    Raises:
        ValueError: If a property does not exist or is read-only
    """
    updates = []
    for name, value in values.items():
        prop = find_property(properties, name)
        if prop is None:
            raise ValueError(f"Part has no property '{name}'")
        if prop.get("editable") is False:
            raise ValueError(f"Property '{name}' is read-only")
        updates.append({"propertyId": prop["propertyId"], "value": value})
    return updates


def format_value(value: Any) -> str:
    if isinstance(value, dict):
        if "color" in value:
            c = value["color"]
            return f"RGB({c.get('red')}, {c.get('green')}, {c.get('blue')}) opacity {value.get('opacity')}"
        return str(value.get("displayName") or value.get("id") or value)
    return "" if value is None else str(value)


async def _properties(ctx, a) -> List[Dict[str, Any]]:
    d, w, e = dwe(a)
    data = await ctx.client.get(metadata_path(d, w, e, a["partId"]))
    return data.get("properties", [])


async def _update(ctx, a, values: Dict[str, Any]) -> None:
    d, w, e = dwe(a)
    updates = property_updates(await _properties(ctx, a), values)
    await ctx.client.post(
        metadata_path(d, w, e, a["partId"]),
        data={"jsonType": "metadata-part", "partId": a["partId"], "properties": updates},
    )


@register(
    "get_part_properties",
    "Read a part's metadata properties (name, description, part number, revision, "
    "material, appearance, ...).",
    PART_PROPS,
    PART_REQ,
)
async def get_part_properties(ctx, a):
    props = await _properties(ctx, a)
    lines = [f"Properties of part {a['partId']}:"]
    for prop in props:
        value = format_value(prop.get("value"))
        if value:
            lock = "" if prop.get("editable", True) else " (read-only)"
            lines.append(f"- {prop.get('name')}: {value}{lock}")
    return "\n".join(lines)


@register(
    "set_part_properties",
    "Set part metadata: name, description, part number, revision, vendor, project. Only "
    "the given fields change.",
    {
        **PART_PROPS,
        "name": string("New part name"),
        "description": string("Description"),
        "partNumber": string("Part number"),
        "revision": string("Revision"),
        "vendor": string("Vendor"),
        "project": string("Project"),
    },
    PART_REQ,
)
async def set_part_properties(ctx, a):
    mapping = {
        "name": "Name",
        "description": "Description",
        "partNumber": "Part number",
        "revision": "Revision",
        "vendor": "Vendor",
        "project": "Project",
    }
    values = {prop: a[arg] for arg, prop in mapping.items() if a.get(arg) is not None}
    if not values:
        raise ValueError("Give at least one property to set")
    await _update(ctx, a, values)
    return f"Updated part {a['partId']}: " + ", ".join(f"{k} = {v}" for k, v in values.items())


def parse_color(color: str) -> Dict[str, int]:
    """'#RRGGBB' or 'r,g,b' to an Onshape colour dict."""
    text = color.strip()
    if text.startswith("#") and len(text) == 7:
        r, g, b = (int(text[i : i + 2], 16) for i in (1, 3, 5))
    else:
        parts = [int(float(p)) for p in text.split(",")]
        if len(parts) != 3:
            raise ValueError("Color must be '#RRGGBB' or 'r,g,b'")
        r, g, b = parts
    if not all(0 <= c <= 255 for c in (r, g, b)):
        raise ValueError("Color components must be 0..255")
    return {"red": r, "green": g, "blue": b}


@register(
    "set_part_appearance",
    "Set a part's colour ('#RRGGBB' or 'r,g,b') and optional opacity (0-255).",
    {
        **PART_PROPS,
        "color": string("Colour, e.g. '#FF8800' or '255,136,0'"),
        "opacity": {"type": "integer", "description": "0 (clear) .. 255 (opaque)", "default": 255},
    },
    PART_REQ + ["color"],
)
async def set_part_appearance(ctx, a):
    opacity = int(a.get("opacity", 255))
    if not 0 <= opacity <= 255:
        raise ValueError("Opacity must be 0..255")
    value = {"color": parse_color(a["color"]), "opacity": opacity}
    await _update(ctx, a, {"Appearance": value})
    return f"Set appearance of part {a['partId']} to {format_value(value)}."


# Densities in kg/m³ for common materials (used when no density is given).
MATERIAL_DENSITIES = {
    "steel": 7850,
    "stainless steel": 8000,
    "aluminum": 2700,
    "aluminum - 6061": 2700,
    "aluminium": 2700,
    "brass": 8500,
    "copper": 8960,
    "titanium": 4430,
    "cast iron": 7200,
    "abs": 1050,
    "pla": 1240,
    "petg": 1270,
    "nylon": 1150,
    "acrylic": 1180,
    "pom": 1410,
    "polycarbonate": 1200,
    "wood": 700,
    "plywood": 600,
}

MATERIAL_FEATURE_STUDIO = "MCP Material"
MATERIAL_FEATURE_TYPE = "mcpMaterial"
# Feature that assigns a material with density via setProperty. Unlike a material set
# through the metadata API, this one feeds mass properties.
MATERIAL_FEATURE_CODE = """FeatureScript 3132;
import(path : "onshape/std/geometry.fs", version : "3132.0");

annotation { "Feature Type Name" : "MCP material" }
export const mcpMaterial = defineFeature(function(context is Context, id is Id, definition is map)
    precondition
    {
        annotation { "Name" : "Parts", "Filter" : EntityType.BODY && BodyType.SOLID }
        definition.parts is Query;
        annotation { "Name" : "Material name" }
        definition.materialName is string;
        annotation { "Name" : "Density (kg/m^3)" }
        isReal(definition.density, { (unitless) : [0.001, 1000, 1e6] } as RealBoundSpec);
    }
    {
        setProperty(context, { "entities" : definition.parts, "propertyType" : PropertyType.MATERIAL,
                "value" : material(definition.materialName, definition.density * kilogram / meter ^ 3) });
    });
"""


def material_density(name: str, density: Optional[float]) -> float:
    """Density in kg/m³: the given one, else from the built-in table.

    Raises:
        ValueError: If the density is not positive or the material is unknown
    """
    if density is not None:
        if density <= 0:
            raise ValueError("Density must be positive")
        return float(density)
    known = MATERIAL_DENSITIES.get(name.strip().lower())
    if known is None:
        raise ValueError(
            f"Unknown material '{name}'. Give a density in kg/m³ or use one of: "
            + ", ".join(sorted(MATERIAL_DENSITIES))
        )
    return float(known)


def material_feature(name: str, part_ids: List[str], density: float, namespace: str):
    return {
        "btType": "BTFeatureDefinitionCall-1406",
        "feature": {
            "btType": "BTMFeature-134",
            "featureType": MATERIAL_FEATURE_TYPE,
            "name": f"Material {name}",
            "suppressed": False,
            "namespace": namespace,
            "parameters": [
                {
                    "btType": "BTMParameterQueryList-148",
                    "queries": [
                        {"btType": "BTMIndividualQuery-138", "deterministicIds": list(part_ids)}
                    ],
                    "parameterId": "parts",
                },
                {"btType": "BTMParameterString-149", "value": name, "parameterId": "materialName"},
                {
                    "btType": "BTMParameterQuantity-147",
                    "isInteger": False,
                    "value": density,
                    "units": "",
                    "expression": f"{density}",
                    "parameterId": "density",
                },
            ],
        },
    }


async def material_namespace(ctx, d: str, w: str) -> str:
    """Namespace of the MCP material feature, creating its Feature Studio if needed."""
    base = f"/api/v9/documents/d/{d}/w/{w}/elements"
    studios = await ctx.client.get(base, params={"elementType": "FEATURESTUDIO"})
    studio = next((s for s in studios if s.get("name") == MATERIAL_FEATURE_STUDIO), None)
    if studio is None:
        created = await ctx.client.post(
            f"/api/v9/featurestudios/d/{d}/w/{w}", data={"name": MATERIAL_FEATURE_STUDIO}
        )
        studio_id = created["id"]
        current = await ctx.client.get(f"/api/v9/featurestudios/d/{d}/w/{w}/e/{studio_id}")
        await ctx.client.post(
            f"/api/v9/featurestudios/d/{d}/w/{w}/e/{studio_id}",
            data={
                "contents": MATERIAL_FEATURE_CODE,
                "serializationVersion": current.get("serializationVersion"),
                "sourceMicroversion": current.get("sourceMicroversion"),
            },
        )
        studio = (await ctx.client.get(base, params={"elementId": studio_id}))[0]
    return f"e{studio['id']}::m{studio['microversionId']}"


@register(
    "set_part_material",
    "Assign a material with density to parts so mass, centroid and inertia become "
    "available. Known names: steel, stainless steel, aluminum, brass, copper, titanium, cast "
    "iron, abs, pla, petg, nylon, acrylic, pom, polycarbonate, wood, plywood; any other "
    "name needs a density in kg/m³. Adds an 'MCP material' feature (Feature Studio is "
    "created once per workspace).",
    {
        **PS,
        "partIds": {"type": "array", "items": {"type": "string"}, "description": "Part IDs"},
        "material": string("Material name"),
        "density": num("Density in kg/m³ (optional for known materials)"),
    },
    PS_REQ + ["partIds", "material"],
)
async def set_part_material(ctx, a):
    if not a["partIds"]:
        raise ValueError("At least one part ID is required")
    density = material_density(a["material"], a.get("density"))
    d, w, e = dwe(a)
    namespace = await material_namespace(ctx, d, w)
    payload = material_feature(a["material"], a["partIds"], density, namespace)
    result = await ctx.partstudio.add_feature(d, w, e, payload)
    status = result.get("featureState", {}).get("featureStatus", "OK")
    if status != "OK":
        raise RuntimeError(f"material feature regenerated with status {status}")
    fid = result.get("feature", {}).get("featureId", "unknown")
    return (
        f"Assigned '{a['material']}' ({density:g} kg/m³) to {len(a['partIds'])} part(s). "
        f"Feature ID: {fid}"
    )

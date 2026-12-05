"""Variables, configurations and element management."""

import json
from typing import Any, Dict, List

from .fs import evaluate
from .params import feature, p_enum, p_quantity, p_string
from .registry import DW, DW_REQ, PS, PS_REQ, dwe, feature_id_of, register, string

VS_PROPS = {**DW, "elementId": string("Variable Studio element ID")}


def infer_type(expression: str) -> str:
    text = str(expression).strip().lower()
    if text.endswith(("deg", "rad")):
        return "ANGLE"
    for unit in ("mm", "cm", "in", "ft", "m", "yd"):
        if text.endswith(unit):
            return "LENGTH"
    try:
        float(text)
        return "NUMBER"
    except ValueError:
        return "ANY"


def merge_variables(existing: List[Dict[str, Any]], values: Dict[str, str]) -> List[Dict[str, Any]]:
    """Flat variable list for the Variables POST with ``values`` updated or added."""
    out = [dict(v) for v in existing]
    index = {v["name"]: i for i, v in enumerate(out)}
    for name, expression in values.items():
        entry = {"name": name, "expression": str(expression), "type": infer_type(expression)}
        if name in index:
            old = out[index[name]]
            if old.get("description"):
                entry["description"] = old["description"]
            out[index[name]] = entry
        else:
            out.append(entry)
    return out


@register(
    "set_variables",
    "Set several Variable Studio variables at once, e.g. {breite: '500 mm', spalten: '3'}; "
    "one update, so dependent features rebuild only once. Other variables are kept.",
    {**VS_PROPS, "values": {"type": "object", "description": "{name: expression}"}},
    PS_REQ + ["values"],
)
async def set_variables(ctx, a):
    if not a["values"]:
        raise ValueError("Give at least one variable")
    d, w, e = dwe(a)
    path = f"/api/variables/d/{d}/w/{w}/e/{e}/variables"
    groups = await ctx.client.get(path)
    existing = [
        {k: v[k] for k in ("name", "expression", "type", "description") if v.get(k) is not None}
        for g in groups or []
        for v in g.get("variables", [])
    ]
    await ctx.client.post(path, data=merge_variables(existing, a["values"]))
    return "Set " + ", ".join(f"#{k} = {v}" for k, v in a["values"].items())


@register(
    "list_variable_studios",
    "List the Variable Studios of a workspace (shared #variables).",
    {**DW},
    DW_REQ,
)
async def list_variable_studios(ctx, a):
    studios = await ctx.client.get(
        f"/api/v9/documents/d/{a['documentId']}/w/{a['workspaceId']}/elements",
        params={"elementType": "VARIABLESTUDIO"},
    )
    if not studios:
        return "No Variable Studios in this workspace."
    return "Variable Studios:\n" + "\n".join(
        f"- {s.get('name')} (ID: {s.get('id')})" for s in studios
    )


@register(
    "get_variable_value",
    "Evaluate a #variable as the Part Studio sees it at the end of its feature list (value "
    "with units), e.g. to check what a formula resolves to.",
    {**PS, "name": string("Variable name without #")},
    PS_REQ + ["name"],
)
async def get_variable_value(ctx, a):
    name = a["name"].lstrip("#")
    script = (
        "function(context is Context, queries) {\n"
        f"  var v = try silent(getVariable(context, {json.dumps(name)}));\n"
        "  if (v == undefined) return undefined;\n"
        '  if (isLength(v)) return { "kind" : "length", "value" : v / millimeter };\n'
        '  if (isAngle(v)) return { "kind" : "angle", "value" : v / degree };\n'
        '  return { "kind" : "other", "value" : toString(v) };\n'
        "}"
    )
    result = await evaluate(ctx, *dwe(a), script)
    if result is None:
        return f"#{name} is not defined in this Part Studio."
    unit = {"length": " mm", "angle": "°"}.get(result.get("kind"), "")
    return f"#{name} = {result.get('value')}{unit}"


VAR_PARAM = {
    "LENGTH": ("lengthValue", "mm"),
    "ANGLE": ("angleValue", "deg"),
    "NUMBER": ("numberValue", ""),
    "ANY": ("anyValue", ""),
}


def variable_feature(name: str, expression: str, description: str = "") -> Dict[str, Any]:
    vtype = infer_type(expression)
    pid, _ = VAR_PARAM[vtype]
    value = p_quantity(pid, 0, "")
    value["expression"] = str(expression)
    return feature(
        "assignVariable",
        f"#{name}",
        [
            p_enum("variableType", "VariableType", vtype),
            p_string("name", name),
            value,
            p_string("description", description),
        ],
    )


@register(
    "create_part_studio_variable",
    "Add a #variable feature to a Part Studio (e.g. wall = '4 mm', cols = '3'); later "
    "features can use it in expressions such as '#wall * 2'.",
    {
        **PS,
        "name": string("Variable name without #"),
        "expression": string("Value expression, e.g. '4 mm', '15 deg', '3', '#a + 2 mm'"),
        "description": string("Description", ""),
    },
    PS_REQ + ["name", "expression"],
)
async def create_part_studio_variable(ctx, a):
    name = a["name"].lstrip("#")
    if not name.isidentifier():
        raise ValueError(
            "Variable names must start with a letter and contain only letters, digits, _"
        )
    payload = variable_feature(name, a["expression"], a.get("description", ""))
    result = await ctx.partstudio.add_feature(*dwe(a), payload)
    return f"Created #{name} = {a['expression']}. Feature ID: {feature_id_of(result)}"


def format_configuration(data: Dict[str, Any]) -> str:
    params = data.get("configurationParameters", []) or []
    if not params:
        return "This element has no configuration inputs."
    lines = [f"{len(params)} configuration input(s):"]
    for p in params:
        kind = str(p.get("btType", "")).replace("BTMConfigurationParameter", "").split("-")[0]
        options = [o.get("optionName") or o.get("option") for o in p.get("options", []) or []]
        extra = f", options {options}" if options else ""
        default = p.get("defaultValue")
        if isinstance(default, dict):
            default = default.get("expression") or default.get("value")
        lines.append(
            f"- {p.get('parameterName')} ({p.get('parameterId')}, {kind}){extra}"
            + (f", default {default}" if default not in (None, "") else "")
        )
    current = data.get("currentConfiguration") or []
    if current:
        lines.append(
            "Current: "
            + ", ".join(
                f"{c.get('parameterId')}={c.get('value', c.get('expression', ''))}" for c in current
            )
        )
    return "\n".join(lines)


@register(
    "get_configuration",
    "Show the configuration inputs of a Part Studio or assembly (lists, checkboxes, "
    "quantities) with their options and defaults.",
    {**DW, "elementId": string("Part Studio or assembly element ID")},
    PS_REQ,
)
async def get_configuration(ctx, a):
    return format_configuration(await ctx.variables.get_configuration_definition(*dwe(a)))


async def _metadata_update(ctx, d, w, e, prop_name: str, value: Any) -> None:
    path = f"/api/v9/metadata/d/{d}/w/{w}/e/{e}"
    data = await ctx.client.get(path)
    prop = next(
        (
            p
            for p in data.get("properties", [])
            if str(p.get("name", "")).lower() == prop_name.lower()
        ),
        None,
    )
    if prop is None:
        raise ValueError(f"Element has no '{prop_name}' property")
    await ctx.client.post(
        path,
        data={
            "jsonType": "metadata-element",
            "properties": [{"propertyId": prop["propertyId"], "value": value}],
        },
    )


@register(
    "rename_element",
    "Rename a tab (Part Studio, assembly, Feature Studio, ...) of a document.",
    {**DW, "elementId": string("Element ID"), "name": string("New name")},
    PS_REQ + ["name"],
)
async def rename_element(ctx, a):
    await _metadata_update(ctx, *dwe(a), "Name", a["name"])
    return f"Renamed element {a['elementId']} to '{a['name']}'."


@register(
    "copy_element",
    "Copy a tab (e.g. a Part Studio or Feature Studio) into a document's workspace, from "
    "the same or another document, for variants such as 'Monitorständer V3'.",
    {
        **DW,
        "sourceDocumentId": string("Document containing the element (default: same document)"),
        "sourceWorkspaceId": string("Workspace of the source (default: same workspace)"),
        "sourceElementId": string("Element to copy"),
    },
    DW_REQ + ["sourceElementId"],
)
async def copy_element(ctx, a):
    d, w = a["documentId"], a["workspaceId"]
    body = {
        "documentIdSource": a.get("sourceDocumentId") or d,
        "workspaceIdSource": a.get("sourceWorkspaceId") or w,
        "elementIdSource": a["sourceElementId"],
    }
    result = await ctx.client.post(f"/api/v9/elements/copyelement/{d}/workspace/{w}", data=body)
    new_id = result.get("newElementId") or result.get("id") or "unknown"
    return f"Copied element {a['sourceElementId']}. New element ID: {new_id}"


@register(
    "get_document_history",
    "Recent changes of a workspace (time, description, microversion), newest first.",
    {**DW, "limit": {"type": "integer", "default": 20, "description": "Number of entries"}},
    DW_REQ,
)
async def get_document_history(ctx, a):
    d, w = a["documentId"], a["workspaceId"]
    history = await ctx.client.get(f"/api/v9/documents/d/{d}/w/{w}/documenthistory")
    rows = history if isinstance(history, list) else history.get("items", [])
    rows = sorted(rows, key=lambda r: str(r.get("date", "")), reverse=True)[
        : int(a.get("limit", 20))
    ]
    if not rows:
        return "No history entries."
    return "History:\n" + "\n".join(
        f"- {str(r.get('date', ''))[:19]}: {r.get('description', '')} (microversion {r.get('microversionId', '')})"
        for r in rows
    )

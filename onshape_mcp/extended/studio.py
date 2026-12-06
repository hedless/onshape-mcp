"""Feature Studio and feature-level tools: FeatureScript source, custom features and
editing the parameters of existing features (e.g. columns of a custom drawer feature)."""

import copy
import re
from pathlib import Path
from typing import Any, Dict, List, Optional

from .params import feature, p_bool, p_enum, p_quantity, p_query, p_string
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
    register,
    string,
)

FS_PROPS = {**DW, "elementId": string("Feature Studio element ID")}
FS_REQ = ["documentId", "workspaceId", "elementId"]


def studio_path(d: str, w: str, e: str = "") -> str:
    return f"/api/v9/featurestudios/d/{d}/w/{w}" + (f"/e/{e}" if e else "")


async def _studios(ctx, d: str, w: str) -> List[Dict[str, Any]]:
    return await ctx.client.get(
        f"/api/v9/documents/d/{d}/w/{w}/elements", params={"elementType": "FEATURESTUDIO"}
    )


async def write_source(ctx, d: str, w: str, e: str, code: str) -> Dict[str, Any]:
    current = await ctx.client.get(studio_path(d, w, e))
    return await ctx.client.post(
        studio_path(d, w, e),
        data={
            "contents": code,
            "serializationVersion": current.get("serializationVersion"),
            "sourceMicroversion": current.get("sourceMicroversion"),
        },
    )


def _code_from(a: Dict[str, Any]) -> Optional[str]:
    if a.get("code"):
        return a["code"]
    if a.get("filePath"):
        return Path(a["filePath"]).read_text(encoding="utf-8")
    return None


def notices_text(result: Dict[str, Any]) -> str:
    """Compile errors/warnings from a Feature Studio update response."""
    lines = []
    for n in result.get("notices", []) or []:
        message = n.get("message") if isinstance(n, dict) else str(n)
        if isinstance(message, dict):
            message = message.get("message")
        level = n.get("level", "") if isinstance(n, dict) else ""
        if message:
            lines.append(f"- {level} {message}".strip())
    return "\n".join(lines)


@register(
    "list_feature_studios",
    "List the Feature Studios (FeatureScript files) of a workspace.",
    {**DW},
    DW_REQ,
)
async def list_feature_studios(ctx, a):
    studios = await _studios(ctx, a["documentId"], a["workspaceId"])
    if not studios:
        return "No Feature Studios in this workspace."
    lines = [f"{len(studios)} Feature Studio(s):"]
    lines += [f"- {s.get('name')} (ID: {s.get('id')})" for s in studios]
    return "\n".join(lines)


@register(
    "create_feature_studio",
    "Create a Feature Studio, optionally with FeatureScript code (from 'code' or a local "
    "'filePath').",
    {
        **DW,
        "name": string("Name of the new Feature Studio"),
        "code": string("FeatureScript source (optional)"),
        "filePath": string("Local .fs file to upload instead of 'code' (optional)"),
    },
    DW_REQ + ["name"],
)
async def create_feature_studio(ctx, a):
    d, w = a["documentId"], a["workspaceId"]
    created = await ctx.client.post(studio_path(d, w), data={"name": a["name"]})
    e = created["id"]
    text = f"Created Feature Studio '{a['name']}'. Element ID: {e}"
    code = _code_from(a)
    if code:
        notes = notices_text(await write_source(ctx, d, w, e, code))
        text += "\nUploaded the code." + (f"\nNotices:\n{notes}" if notes else "")
    return text


@register(
    "get_feature_studio_source",
    "Read the FeatureScript source of a Feature Studio; optionally save it to a local file.",
    {**FS_PROPS, "outputPath": string("Local file to save the source to (optional)")},
    FS_REQ,
)
async def get_feature_studio_source(ctx, a):
    d, w, e = dwe(a)
    contents = (await ctx.client.get(studio_path(d, w, e))).get("contents") or ""
    if a.get("outputPath"):
        Path(a["outputPath"]).write_text(contents, encoding="utf-8")
        return f"Saved {len(contents.splitlines())} lines to {a['outputPath']}."
    return contents or "(empty Feature Studio)"


@register(
    "set_feature_studio_source",
    "Replace the FeatureScript source of a Feature Studio with 'code' or a local file. "
    "Part Studios using its features pick up the change on their next update.",
    {
        **FS_PROPS,
        "code": string("New FeatureScript source"),
        "filePath": string("Local .fs file to upload instead of 'code'"),
    },
    FS_REQ,
)
async def set_feature_studio_source(ctx, a):
    code = _code_from(a)
    if not code:
        raise ValueError("Give 'code' or 'filePath'")
    result = await write_source(ctx, *dwe(a), code)
    notes = notices_text(result)
    return f"Updated the Feature Studio ({len(code.splitlines())} lines)." + (
        f"\nNotices:\n{notes}" if notes else ""
    )


def format_specs(data: Dict[str, Any]) -> str:
    specs = data.get("featureSpecs", []) or []
    if not specs:
        return "The Feature Studio exports no features (or does not compile)."
    lines = [f"{len(specs)} feature(s):"]
    for spec in specs:
        name = spec.get("featureTypeName") or spec.get("featureType")
        lines.append(f"- {spec.get('featureType')} ('{name}')")
        for p in spec.get("parameters", []) or []:
            kind = str(p.get("btType", "")).replace("BTParameterSpec", "").split("-")[0]
            extra = p.get("quantityType") or p.get("enumName") or ""
            lines.append(
                f"    {p.get('parameterId')}: {kind} {extra} ({p.get('parameterName', '')})".rstrip()
            )
    return "\n".join(lines)


@register(
    "get_feature_studio_specs",
    "List the features a Feature Studio exports and their parameters (IDs, kinds, units), "
    "as needed for add_custom_feature.",
    FS_PROPS,
    FS_REQ,
)
async def get_feature_studio_specs(ctx, a):
    d, w, e = dwe(a)
    return format_specs(await ctx.client.get(studio_path(d, w, e) + "/featurespecs"))


def spec_parameter(pid: str, value: Any, spec: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """Feature parameter JSON for a value, guided by the parameter spec if known.

    Numbers become quantities (mm for lengths, deg for angles), lists become queries,
    booleans booleans; strings stay strings unless the spec says quantity/enum.
    """
    kind = str((spec or {}).get("btType", ""))
    if "Boolean" in kind or isinstance(value, bool):
        return p_bool(pid, bool(value))
    if "Query" in kind or isinstance(value, list):
        return p_query(pid, [str(v) for v in value or []])
    if "Enum" in kind:
        p = p_enum(pid, spec.get("enumName", ""), str(value))
        p["namespace"] = spec.get("namespace", "")
        return p
    if "Quantity" in kind or isinstance(value, (int, float)):
        qtype = str((spec or {}).get("quantityType", "")).upper()
        if isinstance(value, str):
            p = p_quantity(pid, 0, "")
            p["expression"] = value
            p["value"] = 0
        else:
            unit = {"LENGTH": "mm", "ANGLE": "deg"}.get(qtype, "")
            p = p_quantity(pid, value, unit)
        if qtype == "INTEGER":
            p["isInteger"] = True
        return p
    return p_string(pid, str(value))


async def resolve_studio(ctx, d: str, w: str, a: Dict[str, Any]) -> Dict[str, Any]:
    studios = await _studios(ctx, d, w)
    if a.get("featureStudioId"):
        studio = next((s for s in studios if s.get("id") == a["featureStudioId"]), None)
    elif a.get("featureStudioName"):
        studio = next((s for s in studios if s.get("name") == a["featureStudioName"]), None)
    else:
        raise ValueError("Give 'featureStudioId' or 'featureStudioName'")
    if studio is None:
        raise ValueError("Feature Studio not found in this workspace")
    return studio


@register(
    "add_custom_feature",
    "Insert a feature defined in a Feature Studio of the same workspace (e.g. a custom "
    "'Monitorstaender' feature) into a Part Studio. Parameters are {parameterId: value}: "
    "numbers use mm/deg (or give an expression string such as '4 mm' or '#wall'), lists "
    "are part/face/edge IDs, booleans and enum names as is.",
    {
        **PS,
        "featureStudioId": string("Feature Studio element ID"),
        "featureStudioName": string("Feature Studio name (instead of the ID)"),
        "featureType": string("Exported feature name, e.g. 'monitorstaender'"),
        "parameters": {"type": "object", "description": "{parameterId: value}"},
        "name": string("Feature name in the feature list"),
    },
    PS_REQ + ["featureType"],
)
async def add_custom_feature(ctx, a):
    d, w, e = dwe(a)
    studio = await resolve_studio(ctx, d, w, a)
    specs = await ctx.client.get(studio_path(d, w, studio["id"]) + "/featurespecs")
    spec = next(
        (s for s in specs.get("featureSpecs", []) if s.get("featureType") == a["featureType"]),
        None,
    )
    pspecs = {p.get("parameterId"): p for p in (spec or {}).get("parameters", []) or []}
    if spec is not None:
        unknown = set(a.get("parameters") or {}) - set(pspecs)
        if unknown:
            raise ValueError(
                "Unknown parameter(s): "
                + ", ".join(sorted(unknown))
                + ". Known: "
                + ", ".join(pspecs)
            )
    params = [spec_parameter(k, v, pspecs.get(k)) for k, v in (a.get("parameters") or {}).items()]
    namespace = f"e{studio['id']}::m{studio['microversionId']}"
    payload = feature(a["featureType"], a.get("name") or a["featureType"], params, namespace)
    result = await ctx.partstudio.add_feature(d, w, e, payload)
    status = feature_status(result)
    return f"Added custom feature '{a['featureType']}' (status {status}). Feature ID: {feature_id_of(result)}"


def _find_feature(data: Dict[str, Any], feature_id: str) -> Dict[str, Any]:
    f = next((f for f in data.get("features", []) if f.get("featureId") == feature_id), None)
    if f is None:
        raise ValueError(f"Feature '{feature_id}' not found")
    return f


def describe_parameter(p: Dict[str, Any]) -> str:
    if "queries" in p:
        found = []
        for q in p.get("queries") or []:
            found += q.get("deterministicIds") or []
        return f"query {found}" if found else f"query ({len(p.get('queries') or [])} item(s))"
    if "expression" in p:
        return str(p["expression"])
    if "items" in p:
        return f"array of {len(p['items'])}"
    return repr(p.get("value"))


@register(
    "get_feature_parameters",
    "Show all parameters of a Part Studio feature (IDs and current values/expressions), "
    "e.g. of a custom 'Monitorstaender' feature, before changing them.",
    {**PS, "featureId": string("Feature ID (from get_features / find_features)")},
    PS_REQ + ["featureId"],
)
async def get_feature_parameters(ctx, a):
    f = _find_feature(await ctx.partstudio.get_features(*dwe(a)), a["featureId"])
    lines = [f"{f.get('name')} ({f.get('featureType')}), suppressed={f.get('suppressed')}:"]
    for p in f.get("parameters", []):
        lines.append(f"- {p.get('parameterId')}: {describe_parameter(p)}")
    return "\n".join(lines)


UNIT_RE = re.compile(r"^\s*-?[\d.]+(?:e-?\d+)?\s*([a-zA-Z°]+)\s*$")


def apply_parameter_values(feat: Dict[str, Any], values: Dict[str, Any]) -> Dict[str, Any]:
    """Copy of ``feat`` with new parameter values.

    Numbers keep the unit of the current expression ('4 mm' + 5 -> '5 mm'); strings are
    used as expressions for quantities; lists replace query selections.

    Raises:
        ValueError: For unknown parameter IDs
    """
    feat = copy.deepcopy(feat)
    params = {p.get("parameterId"): p for p in feat.get("parameters", [])}
    unknown = set(values) - set(params)
    if unknown:
        raise ValueError(
            "Unknown parameter(s): " + ", ".join(sorted(unknown)) + ". Known: " + ", ".join(params)
        )
    for pid, value in values.items():
        p = params[pid]
        bt = str(p.get("btType", ""))
        if "Quantity" in bt:
            if isinstance(value, str):
                p["expression"] = value
            else:
                m = UNIT_RE.match(str(p.get("expression", "")))
                p["expression"] = f"{value} {m.group(1)}" if m else f"{value}"
        elif "QueryList" in bt:
            p["queries"] = [
                {"btType": "BTMIndividualQuery-138", "deterministicIds": [str(v) for v in value]}
            ]
        elif "Boolean" in bt:
            p["value"] = bool(value)
        else:
            p["value"] = value
    return feat


async def update_feature_json(ctx, a, data: Dict[str, Any], feat: Dict[str, Any]):
    d, w, e = dwe(a)
    payload: Dict[str, Any] = {"btType": "BTFeatureDefinitionCall-1406", "feature": feat}
    for key in ("serializationVersion", "sourceMicroversion"):
        if key in data:
            payload[key] = data[key]
    return await ctx.client.post(
        f"/api/v9/partstudios/d/{d}/w/{w}/e/{e}/features/featureid/{feat['featureId']}",
        data=payload,
    )


@register(
    "set_feature_parameters",
    "Change parameters of an existing Part Studio feature, e.g. {spalten: 3, wand: 5} on "
    "a custom drawer feature or {depth: '40 mm'} on an extrude. Numbers keep the current "
    "unit; strings are expressions ('#wall + 1 mm'); lists replace selections.",
    {
        **PS,
        "featureId": string("Feature ID"),
        "values": {"type": "object", "description": "{parameterId: new value}"},
    },
    PS_REQ + ["featureId", "values"],
)
async def set_feature_parameters(ctx, a):
    if not a["values"]:
        raise ValueError("Give at least one value")
    data = await ctx.partstudio.get_features(*dwe(a))
    feat = apply_parameter_values(_find_feature(data, a["featureId"]), a["values"])
    result = await update_feature_json(ctx, a, data, feat)
    status = feature_status(result)
    changed = ", ".join(f"{k} = {v}" for k, v in a["values"].items())
    return f"Updated {feat.get('name')} ({changed}); regeneration status {status}."


def strip_node_ids(value: Any) -> Any:
    if isinstance(value, dict):
        return {k: strip_node_ids(v) for k, v in value.items() if k not in ("nodeId", "featureId")}
    if isinstance(value, list):
        return [strip_node_ids(v) for v in value]
    return value


@register(
    "duplicate_feature",
    "Copy an existing Part Studio feature (same type and parameters) to the end of the "
    "feature list, optionally with changed parameter values.",
    {
        **PS,
        "featureId": string("Feature ID to copy"),
        "newName": string("Name of the copy"),
        "values": {"type": "object", "description": "Optional {parameterId: value} changes"},
    },
    PS_REQ + ["featureId"],
)
async def duplicate_feature(ctx, a):
    d, w, e = dwe(a)
    data = await ctx.partstudio.get_features(d, w, e)
    feat = _find_feature(data, a["featureId"])
    if a.get("values"):
        feat = apply_parameter_values(feat, a["values"])
    feat = strip_node_ids(feat)
    feat["name"] = a.get("newName") or f"{feat.get('name')} (copy)"
    result = await ctx.partstudio.add_feature(
        d, w, e, {"btType": "BTFeatureDefinitionCall-1406", "feature": feat}
    )
    return f"Copied '{a['featureId']}' as '{feat['name']}'. Feature ID: {feature_id_of(result)}"


def feature_states(data: Dict[str, Any]) -> List[Dict[str, Any]]:
    states = data.get("featureStates", {}) or {}
    out = []
    for f in data.get("features", []):
        state = states.get(f.get("featureId"), {}) or {}
        out.append(
            {
                "id": f.get("featureId"),
                "name": f.get("name"),
                "type": f.get("featureType"),
                "suppressed": bool(f.get("suppressed")),
                "status": state.get("featureStatus", "OK"),
            }
        )
    return out


@register(
    "get_feature_states",
    "List all features of a Part Studio with type, suppression and regeneration status "
    "(OK, WARNING, ERROR, INFO), with problems first.",
    PS,
    PS_REQ,
)
async def get_feature_states(ctx, a):
    rows = feature_states(await ctx.partstudio.get_features(*dwe(a)))
    if not rows:
        return "The Part Studio has no features."
    bad = [r for r in rows if r["status"] != "OK"]
    lines = [f"{len(rows)} feature(s), {len(bad)} with problems:"]
    for r in bad + [r for r in rows if r["status"] == "OK"]:
        sup = " [suppressed]" if r["suppressed"] else ""
        lines.append(f"- {r['status']}: {r['name']} ({r['type']}, {r['id']}){sup}")
    return "\n".join(lines)


@register(
    "find_features",
    "Find Part Studio features by (part of) their name and/or feature type, returning IDs.",
    {
        **PS,
        "name": string("Text contained in the feature name (case-insensitive)"),
        "featureType": string("Feature type, e.g. extrude, fillet, monitorstaender"),
    },
    PS_REQ,
)
async def find_features(ctx, a):
    rows = feature_states(await ctx.partstudio.get_features(*dwe(a)))
    text = (a.get("name") or "").lower()
    ftype = (a.get("featureType") or "").lower()
    hits = [
        r
        for r in rows
        if (not text or text in str(r["name"]).lower())
        and (not ftype or ftype == str(r["type"]).lower())
    ]
    if not hits:
        return "No matching features."
    return f"{len(hits)} feature(s):\n" + "\n".join(
        f"- {r['name']} ({r['type']}): {r['id']}" for r in hits
    )


@register(
    "set_features_suppressed",
    "Suppress or unsuppress several Part Studio features at once (e.g. to compare variants).",
    {
        **PS,
        "featureIds": ids("Feature IDs"),
        "suppressed": boolean("true = suppress, false = unsuppress", True),
    },
    PS_REQ + ["featureIds"],
)
async def set_features_suppressed(ctx, a):
    if not a["featureIds"]:
        raise ValueError("Give at least one feature ID")
    state = bool(a["suppressed"])
    # Read the feature list once (not once per feature) and chain the updates on the
    # microversion each update returns: N + 1 API calls instead of 2 N.
    data = await ctx.partstudio.get_features(*dwe(a))
    feats = [copy.deepcopy(_find_feature(data, fid)) for fid in a["featureIds"]]
    meta = {k: data[k] for k in ("serializationVersion", "sourceMicroversion") if k in data}
    for feat in feats:
        feat["suppressed"] = state
        result = await update_feature_json(ctx, a, meta, feat) or {}
        meta.pop("sourceMicroversion", None)
        if result.get("sourceMicroversion"):
            meta["sourceMicroversion"] = result["sourceMicroversion"]
    word = "Suppressed" if state else "Unsuppressed"
    return f"{word} {len(a['featureIds'])} feature(s): {', '.join(a['featureIds'])}."


@register(
    "delete_features",
    "Delete several Part Studio features at once (later features referencing them may fail).",
    {**PS, "featureIds": ids("Feature IDs")},
    PS_REQ + ["featureIds"],
)
async def delete_features(ctx, a):
    if not a["featureIds"]:
        raise ValueError("Give at least one feature ID")
    for fid in a["featureIds"]:
        await ctx.partstudio.delete_feature(*dwe(a), fid)
    return f"Deleted {len(a['featureIds'])} feature(s)."

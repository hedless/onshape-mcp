"""Helpers for evaluating FeatureScript and converting its JSON result to Python."""

import json
from typing import Any, Dict, List


def fs_to_py(value: Any) -> Any:
    """Convert an Onshape FeatureScript result (BTFSValue* JSON) into plain Python.

    Arrays become lists, maps become dicts, everything else its ``value``.
    """
    if not isinstance(value, dict):
        return value
    bt = value.get("btType", "")
    inner = value.get("value")
    if "BTFSValueArray" in bt:
        return [fs_to_py(v) for v in inner or []]
    if "BTFSValueMap" in bt:
        out: Dict[Any, Any] = {}
        for entry in inner or []:
            key = fs_to_py(entry.get("key"))
            if isinstance(key, (list, dict)):
                key = json.dumps(key)
            out[key] = fs_to_py(entry.get("value"))
        return out
    if "Undefined" in bt:
        return None
    return inner


def fs_string_list(ids: List[str]) -> str:
    """FeatureScript array literal of strings."""
    return "[" + ", ".join(json.dumps(i) for i in ids) + "]"


def q_ids(ids: List[str]) -> str:
    """FeatureScript query for entities given by deterministic (transient) IDs."""
    if not ids:
        return "qNothing()"
    # TransientId is not declared in the eval context, so build the query map directly
    # (this is what qTransient() does internally).
    parts = [
        f'({{"queryType": QueryType.TRANSIENT, "transientId": {json.dumps(i)}}} as Query)'
        for i in ids
    ]
    return parts[0] if len(parts) == 1 else "qUnion([" + ", ".join(parts) + "])"


async def evaluate(ctx: Any, document_id: str, workspace_id: str, element_id: str, script: str):
    """Evaluate ``script`` and return the converted result.

    Raises:
        RuntimeError: If FeatureScript reports an error (notices / undefined result)
    """
    raw = await ctx.featurescript.evaluate(document_id, workspace_id, element_id, script)
    if raw.get("result") is None:
        messages = []
        for notice in raw.get("notices", []) or []:
            message = notice.get("message") if isinstance(notice, dict) else notice
            if isinstance(message, dict):
                message = message.get("message")
            if message:
                messages.append(str(message))
        if messages:
            raise RuntimeError("FeatureScript failed: " + "; ".join(messages))
    return fs_to_py(raw.get("result"))

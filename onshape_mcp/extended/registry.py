"""Registry for the extended MCP tools.

Each tool is an async handler ``(ctx, arguments) -> str`` registered with
``@register(name, description, properties, required)``. The server lists the
registered tools and dispatches calls to them; HTTP and validation errors are
turned into readable ``Error ...`` messages in one place.
"""

from dataclasses import dataclass
from typing import Any, Awaitable, Callable, Dict, List, Optional

import httpx
from mcp.types import Tool

from ..api.client import RateLimitError

Handler = Callable[[Any, Dict[str, Any]], Awaitable[str]]


@dataclass
class ExtTool:
    tool: Tool
    handler: Handler


TOOLS: Dict[str, ExtTool] = {}


def register(
    name: str,
    description: str,
    properties: Dict[str, Any],
    required: Optional[List[str]] = None,
) -> Callable[[Handler], Handler]:
    """Register an extended tool."""

    def decorator(func: Handler) -> Handler:
        if name in TOOLS:
            raise ValueError(f"Tool {name!r} registered twice")
        schema: Dict[str, Any] = {"type": "object", "properties": properties}
        schema["required"] = list(required or [])
        TOOLS[name] = ExtTool(Tool(name=name, description=description, inputSchema=schema), func)
        return func

    return decorator


def api_error_detail(error: httpx.HTTPStatusError) -> str:
    """Short, human readable reason from an Onshape error response."""
    if isinstance(error, RateLimitError):
        return str(error)
    detail = ""
    try:
        body = error.response.json()
        if isinstance(body, dict):
            detail = body.get("message") or ""
    except Exception:
        detail = ""
    text = f"API returned {error.response.status_code}"
    return f"{text}: {detail}" if detail else f"{text}."


async def run_tool(name: str, ctx: Any, arguments: Dict[str, Any]) -> str:
    """Run a registered tool and convert failures into an error message."""
    label = name.replace("_", " ")
    tool = TOOLS[name]
    defaults = {
        k: s["default"] for k, s in tool.tool.inputSchema["properties"].items() if "default" in s
    }
    try:
        return await tool.handler(ctx, {**defaults, **(arguments or {})})
    except httpx.HTTPStatusError as e:
        return f"Error in {label}: {api_error_detail(e)}"
    except KeyError as e:
        return f"Error in {label}: missing argument {e}"
    except Exception as e:
        return f"Error in {label}: {e}"


# --- Shared schema fragments -------------------------------------------------

DOC = {"documentId": {"type": "string", "description": "Document ID"}}
DW = {**DOC, "workspaceId": {"type": "string", "description": "Workspace ID"}}
PS = {**DW, "elementId": {"type": "string", "description": "Part Studio element ID"}}
ASM = {**DW, "elementId": {"type": "string", "description": "Assembly element ID"}}
DW_REQ = ["documentId", "workspaceId"]
PS_REQ = ["documentId", "workspaceId", "elementId"]


def ids(description: str) -> Dict[str, Any]:
    return {"type": "array", "items": {"type": "string"}, "description": description}


def num(description: str, default: Any = None) -> Dict[str, Any]:
    d: Dict[str, Any] = {"type": "number", "description": description}
    if default is not None:
        d["default"] = default
    return d


def string(description: str, default: Any = None, enum: Optional[List[str]] = None):
    d: Dict[str, Any] = {"type": "string", "description": description}
    if default is not None:
        d["default"] = default
    if enum:
        d["enum"] = enum
    return d


def boolean(description: str, default: bool = False) -> Dict[str, Any]:
    return {"type": "boolean", "description": description, "default": default}


def dwe(arguments: Dict[str, Any]):
    """(documentId, workspaceId, elementId) from the arguments."""
    return arguments["documentId"], arguments["workspaceId"], arguments["elementId"]


def feature_id_of(result: Dict[str, Any]) -> str:
    return result.get("feature", {}).get("featureId", result.get("featureId", "unknown"))


def feature_status(result: Optional[Dict[str, Any]]) -> str:
    """Regeneration status of a feature add/update response ("OK" if not reported)."""
    return (result or {}).get("featureState", {}).get("featureStatus", "OK")


INCH = 0.0254


def fmt_len(meters: float) -> str:
    """Length as inches and millimetres."""
    return f'{meters / INCH:.4f}" ({meters * 1000:.3f} mm)'


def fmt_point(p) -> str:
    return "(" + ", ".join(f"{c / INCH:.4f}" for c in p) + ") in"

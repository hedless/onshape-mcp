"""Document, workspace, version and element management tools."""

from .registry import DOC, DW, DW_REQ, boolean, register, string

DOC_REQ = ["documentId"]


@register(
    "rename_document",
    "Rename a document and/or change its description.",
    {**DOC, "name": string("New name"), "description": string("New description")},
    DOC_REQ,
)
async def rename_document(ctx, a):
    data = {k: a[k] for k in ("name", "description") if a.get(k) is not None}
    if not data:
        raise ValueError("Give 'name' and/or 'description'")
    await ctx.client.post(f"/api/v9/documents/{a['documentId']}", data=data)
    return f"Updated document {a['documentId']}: " + ", ".join(
        f"{k} = {v}" for k, v in data.items()
    )


@register(
    "copy_document",
    "Copy a workspace into a new document (e.g. to experiment safely). Free Onshape plans "
    "can only create public documents.",
    {
        **DW,
        "newName": string("Name of the copy"),
        "isPublic": boolean("Make the copy public (required on free plans)", True),
    },
    DW_REQ + ["newName"],
)
async def copy_document(ctx, a):
    result = await ctx.client.post(
        f"/api/v9/documents/{a['documentId']}/workspaces/{a['workspaceId']}/copy",
        data={"newName": a["newName"], "isPublic": a.get("isPublic", True)},
    )
    new_id = result.get("newDocumentId", "unknown")
    ws = result.get("newWorkspaceId", "")
    return f"Copied to new document '{a['newName']}'. Document ID: {new_id}, workspace ID: {ws}"


@register(
    "delete_document",
    "Move a document to the Onshape trash (it can be restored from the trash).",
    DOC,
    DOC_REQ,
)
async def delete_document(ctx, a):
    await ctx.client.delete(f"/api/v9/documents/{a['documentId']}")
    return f"Moved document {a['documentId']} to the trash."


@register("list_workspaces", "List the workspaces (branches) of a document.", DOC, DOC_REQ)
async def list_workspaces(ctx, a):
    workspaces = await ctx.documents.get_workspaces(a["documentId"])
    if not workspaces:
        return "No workspaces found."
    lines = [f"{len(workspaces)} workspace(s):"]
    for ws in workspaces:
        lines.append(f"- {ws.name} (ID: {ws.id})")
    return "\n".join(lines)


@register(
    "create_version",
    "Save the current state of a workspace as a named, immutable version.",
    {**DW, "name": string("Version name, e.g. 'V1'"), "description": string("Description")},
    DW_REQ + ["name"],
)
async def create_version(ctx, a):
    data = {"documentId": a["documentId"], "workspaceId": a["workspaceId"], "name": a["name"]}
    if a.get("description"):
        data["description"] = a["description"]
    result = await ctx.client.post(f"/api/v9/documents/d/{a['documentId']}/versions", data=data)
    return f"Created version '{a['name']}'. Version ID: {result.get('id', 'unknown')}"


@register("list_versions", "List the saved versions of a document.", DOC, DOC_REQ)
async def list_versions(ctx, a):
    versions = await ctx.client.get(f"/api/v9/documents/d/{a['documentId']}/versions")
    if not versions:
        return "No versions found."
    lines = [f"{len(versions)} version(s):"]
    for v in versions:
        created = str(v.get("createdAt", ""))[:19].replace("T", " ")
        lines.append(f"- {v.get('name')} (ID: {v.get('id')}) {created}")
    return "\n".join(lines)


@register(
    "create_workspace",
    "Create a new workspace (branch) from a version, to try changes without touching "
    "the main workspace.",
    {
        **DOC,
        "versionId": string("Version to branch from (from list_versions/create_version)"),
        "name": string("Workspace name"),
        "description": string("Description"),
    },
    DOC_REQ + ["versionId", "name"],
)
async def create_workspace(ctx, a):
    data = {"name": a["name"], "versionId": a["versionId"]}
    if a.get("description"):
        data["description"] = a["description"]
    result = await ctx.client.post(f"/api/v9/documents/d/{a['documentId']}/workspaces", data=data)
    return f"Created workspace '{a['name']}'. Workspace ID: {result.get('id', 'unknown')}"


@register(
    "delete_element",
    "Delete a tab (Part Studio, Assembly, Variable Studio, ...) from a workspace.",
    {**DW, "elementId": string("Element (tab) ID to delete")},
    DW_REQ + ["elementId"],
)
async def delete_element(ctx, a):
    await ctx.client.delete(
        f"/api/v9/elements/d/{a['documentId']}/w/{a['workspaceId']}/e/{a['elementId']}"
    )
    return f"Deleted element {a['elementId']}."


# Free Onshape plans allow 2,500 API calls per year.
FREE_PLAN_CALLS = 2500


@register(
    "get_api_usage",
    "Show how many Onshape API calls this server has made since it started (or since the "
    "last reset), grouped by endpoint, and how many reads the cache saved. Every call counts "
    "against the Onshape plan quota. Reads are reused for up to 2 minutes while nothing in "
    "the document changes through this server: after editing the model in the Onshape UI, "
    "call this with clearCache=true to see the changes immediately.",
    {
        "reset": boolean("Reset the counter after reporting", False),
        "clearCache": boolean("Drop all cached reads", False),
    },
    [],
)
async def get_api_usage(ctx, a):
    client = ctx.client
    since = client.counting_since.strftime("%Y-%m-%d %H:%M")
    lines = [
        f"{client.call_count} Onshape API call(s) since {since} "
        f"({client.call_count / FREE_PLAN_CALLS:.1%} of a {FREE_PLAN_CALLS}-call free plan), "
        f"{client.cache_hits} read(s) served from the cache."
    ]
    lines += [f"- {k}: {n}" for k, n in client.calls_by_endpoint.most_common()]
    if a["reset"]:
        client.reset_usage()
        lines.append("Counter reset.")
    if a["clearCache"]:
        client.clear_cache()
        lines.append("Cache cleared.")
    return "\n".join(lines)

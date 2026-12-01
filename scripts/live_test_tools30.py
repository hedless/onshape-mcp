"""Live smoke test of the 30 tools in onshape_mcp/extended against cad.onshape.com.

Builds a small model in a fresh (public, free-plan compatible) document, calls every
extended tool, checks that features regenerate and prints a summary. The test
document and its copy are deleted at the end unless --keep is given.

Needs ONSHAPE_ACCESS_KEY / ONSHAPE_SECRET_KEY in the environment (or .env).
Usage:  python scripts/live_test_tools30.py [--keep]
"""

import asyncio
import re
import sys

from onshape_mcp import server as s
from onshape_mcp.extended import TOOLS

results = {}


async def call(name, args, expect=None):
    text = (await s.call_tool(name, args))[0].text
    ok = not text.startswith("Error") and (expect is None or re.search(expect, text))
    if name in TOOLS:
        results.setdefault(name, True)
        results[name] = results[name] and bool(ok)
    print(f"[{'OK ' if ok else 'ERR'}] {name}: {text.splitlines()[0][:150]}")
    if not ok:
        print("      " + text[:600].replace("\n", "\n      "))
    return text


def fid(text):
    m = re.search(r"Feature ID: (\S+)", text)
    return m.group(1).rstrip(".") if m else None


async def part_ids(d, w, e):
    return [p["partId"] for p in await s.partstudio_manager.get_parts(d, w, e)]


async def regen_ok(d, w, e, label):
    text = await call(
        "check_part_studio_errors", {"documentId": d, "workspaceId": w, "elementId": e}
    )
    if "0 with problems" not in text:
        print(text)
        results["check_part_studio_errors"] = False
        print(f"!! regeneration problems after {label}")


async def main(keep):
    doc = await s.client.post(
        "/api/v9/documents", data={"name": "MCP 30 tools live test", "isPublic": True}
    )
    d, w = doc["id"], doc["defaultWorkspace"]["id"]
    e = (await s.document_manager.get_elements(d, w, "PARTSTUDIO"))[0].id
    B = {"documentId": d, "workspaceId": w, "elementId": e}
    print(f"Test document: https://cad.onshape.com/documents/{d}/w/{w}/e/{e}")
    copy_id = None
    try:
        # --- sketches + bodies
        t = await call(
            "create_sketch",
            {
                **B,
                "plane": "Top",
                "entities": [{"type": "rectangle", "corner1": [0, 0], "corner2": [4, 2]}],
            },
        )
        await call("create_extrude", {**B, "sketchFeatureId": fid(t), "depth": 1})
        box = (await part_ids(d, w, e))[0]
        t = await call(
            "create_sketch_polygon",
            {**B, "plane": "Top", "center": [6, 1], "sides": 6, "radius": 0.5},
        )
        await call("create_extrude", {**B, "sketchFeatureId": fid(t), "depth": 0.5})
        t = await call(
            "create_sketch_slot", {**B, "plane": "Top", "start": [0, 4], "end": [3, 4], "width": 1}
        )
        await call("create_extrude", {**B, "sketchFeatureId": fid(t), "depth": 0.5})
        parts = await part_ids(d, w, e)
        hexagon, slot = [p for p in parts if p != box][:2]
        print("parts:", parts)
        await regen_ok(d, w, e, "sketches")

        # --- analysis
        await call("get_edges", {**B, "bodyIds": [box], "parallelTo": "Z"}, r"^4 edge")
        await call("get_edges", {**B, "bodyIds": [slot], "edgeType": "CIRCLE"})
        t = await call("get_faces", {**B, "bodyIds": [box], "normalAlong": "+Z"}, r"^1 face")
        top = re.search(r"- (\S+) PLANE", t).group(1)
        t = await call("get_faces", {**B, "bodyIds": [box], "normalAlong": "-Z"}, r"^1 face")
        bottom = re.search(r"- (\S+) PLANE", t).group(1)
        await call("measure_distance", {**B, "entityId1": top, "entityId2": bottom}, r'1\.0000"')
        await call("get_faces", {**B, "bodyIds": [slot], "faceType": "CYLINDER"}, r"^2 face")

        # --- feature edits
        t = await call("create_offset_face", {**B, "faceIds": [top], "distance": 0.25})
        offset_feature = fid(t)
        t = await call("get_faces", {**B, "bodyIds": [box], "normalAlong": "+Z"}, r"^1 face")
        top = re.search(r"- (\S+) PLANE", t).group(1)  # the offset face has a new ID
        await call("measure_distance", {**B, "entityId1": top, "entityId2": bottom}, r'1\.2500"')
        await call("create_transform", {**B, "bodyIds": [slot], "dz": 2, "copy": True})
        await call("create_rotate_part", {**B, "bodyIds": [hexagon], "axis": "Z", "angle": 15})
        t = await call("create_offset_plane", {**B, "reference": "Right", "offset": 2})
        await call("create_split_part", {**B, "bodyIds": [box], "toolFeatureId": fid(t)})
        after = await part_ids(d, w, e)
        print("parts after split/copy:", after)
        new = [p for p in after if p not in parts]
        await call("create_delete_bodies", {**B, "bodyIds": new[-1:]})
        await regen_ok(d, w, e, "feature edits")
        await call("set_rollback", {**B, "beforeFeatureId": offset_feature}, "before")
        await call("set_rollback", B, "end")
        await regen_ok(d, w, e, "rollback")

        # --- part metadata
        await call("get_part_properties", {**B, "partId": hexagon}, "Name")
        await call(
            "set_part_properties",
            {**B, "partId": hexagon, "name": "Hex nut", "partNumber": "HX-001"},
        )
        await call("get_part_properties", {**B, "partId": hexagon}, "Hex nut")
        await call(
            "set_part_appearance", {**B, "partId": hexagon, "color": "#FF8800", "opacity": 200}
        )
        await call("set_part_material", {**B, "partIds": [hexagon], "material": "Steel"}, "7850")
        await call(
            "set_part_material", {**B, "partIds": [slot], "material": "My plastic", "density": 1200}
        )
        ok_so_far = results["set_part_material"]
        t = await call("set_part_material", {**B, "partIds": [slot], "material": "Unobtainium"})
        # an unknown material without density must be rejected with a helpful message
        results["set_part_material"] = ok_so_far and "Unknown material" in t
        t = await call("get_mass_properties", {**B, "partIds": [hexagon, slot]}, "Mass: [0-9]")
        if t.count("Mass: n/a"):
            results["set_part_material"] = False
            print("!! a part still has no mass")

        # --- variables
        t = await call(
            "create_variable_studio", {"documentId": d, "workspaceId": w, "name": "Vars"}
        )
        vs = re.search(r"(?:Element|element) ID: (\w+)", t)
        vs = vs.group(1) if vs else None
        V = {"documentId": d, "workspaceId": w, "elementId": vs}
        await call("set_variable", {**V, "name": "a", "expression": "1 in"})
        await call("set_variable", {**V, "name": "b", "expression": "2 in"})
        await call("delete_variable", {**V, "name": "a"})
        t = await call("get_variables", V)
        if "b" not in t or re.search(r"\ba\b.*1 in", t):
            results["delete_variable"] = False
            print("!! delete_variable did not remove 'a'")

        # --- assembly
        asm = await s.assembly_manager.create_assembly(d, w, "Asm")
        A = {"documentId": d, "workspaceId": w, "elementId": asm["id"]}
        for pid in (hexagon, slot):
            await call("add_assembly_instance", {**A, "partStudioElementId": e, "partId": pid})
        inst = [
            i["id"]
            for i in (await s.assembly_manager.get_assembly_definition(d, w, asm["id"]))[
                "rootAssembly"
            ]["instances"]
        ]
        t = await call(
            "create_fastened_mate",
            {
                **A,
                "firstInstanceId": inst[1],
                "secondInstanceId": inst[0],
                "firstFaceId": top,
                "secondFaceId": top,
            },
        )
        mate = fid(t)
        await call(
            "update_assembly_feature",
            {**A, "featureId": mate, "suppressed": True, "newName": "Fix"},
        )
        feats = await s.assembly_manager.get_features(d, w, asm["id"])
        f = next(x for x in feats["features"] if x["featureId"] == mate)
        if not (f.get("suppressed") and f.get("name") == "Fix"):
            results["update_assembly_feature"] = False
            print("!! assembly feature not suppressed/renamed:", f.get("suppressed"), f.get("name"))
        await call("get_assembly_bom", A, "Hex nut")
        await call("get_assembly_mass_properties", A, "Mass: [0-9]")
        await call("delete_assembly_instance", {**A, "instanceId": inst[1]})
        left = (await s.assembly_manager.get_assembly_definition(d, w, asm["id"]))["rootAssembly"][
            "instances"
        ]
        if len(left) != 1:
            results["delete_assembly_instance"] = False

        # --- documents
        await call("rename_document", {"documentId": d, "name": "MCP 30 tools live test (renamed)"})
        t = await call("create_version", {"documentId": d, "workspaceId": w, "name": "V1"})
        version = re.search(r"Version ID: (\w+)", t).group(1)
        await call("list_versions", {"documentId": d}, "V1")
        await call(
            "create_workspace", {"documentId": d, "versionId": version, "name": "Experiment"}
        )
        await call("list_workspaces", {"documentId": d}, "Experiment")
        await call("delete_element", {"documentId": d, "workspaceId": w, "elementId": vs})
        t = await call(
            "copy_document", {"documentId": d, "workspaceId": w, "newName": "MCP copy test"}
        )
        copy_id = re.search(r"Document ID: (\w+)", t).group(1)
        await call("delete_document", {"documentId": copy_id}, "trash")
        copy_id = None
    except Exception as ex:
        import traceback

        traceback.print_exc()
        results["_exception"] = False
        if hasattr(ex, "response"):
            print(ex.response.text[:1000])
    finally:
        if copy_id:
            await s.client.delete(f"/api/v9/documents/{copy_id}")
        if not keep:
            await s.client.delete(f"/api/v9/documents/{d}")
            print("Test document deleted.")

    missing = [n for n in TOOLS if n not in results]
    failed = [n for n, ok in results.items() if not ok]
    print(f"\nTested {len(results)} / {len(TOOLS)} extended tools. Untested: {missing or 'none'}")
    print("FAILED:", failed or "none")
    return 1 if failed or missing else 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main("--keep" in sys.argv)))

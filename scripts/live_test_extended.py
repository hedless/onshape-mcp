"""Live smoke test for the extended tools against the real Onshape API.

Creates a (public, free-plan compatible) test document, deleted afterwards, exercises create_shell, create_offset_plane,
create_mirror, update_feature, get_mass_properties and the planar/ball/parallel
mates, prints the results and checks the feature states for regeneration errors.

Needs ONSHAPE_ACCESS_KEY / ONSHAPE_SECRET_KEY in the environment (or .env).
Usage:  python scripts/live_test_extended.py [--keep]
"""

import asyncio
import json
import sys

from onshape_mcp import server as s


def text(result) -> str:
    return result[0].text


def feature_id_from(msg: str) -> str:
    return msg.rsplit("Feature ID:", 1)[-1].strip().rstrip(".")


async def main(keep: bool) -> int:
    failures = []

    def check(label: str, msg: str):
        ok = not msg.startswith("Error")
        print(f"[{'OK ' if ok else 'ERR'}] {label}: {msg.splitlines()[0]}")
        if not ok:
            failures.append(label)
        return msg

    doc = await s.client.post(
        "/api/v9/documents",
        data={"name": "MCP extended live test", "description": "temporary", "isPublic": True},
    )
    did = doc["id"]
    wid = doc["defaultWorkspace"]["id"]
    elements = await s.document_manager.get_elements(did, wid, "PARTSTUDIO")
    eid = elements[0].id
    base = {"documentId": did, "workspaceId": wid, "elementId": eid}
    print(f"Test document: https://cad.onshape.com/documents/{did}/w/{wid}/e/{eid}")

    try:
        sk = text(
            await s.call_tool(
                "create_sketch_rectangle",
                {**base, "plane": "Top", "corner1": [1, 1], "corner2": [3, 2]},
            )
        )
        sketch_id = feature_id_from(check("sketch", sk))
        ex = text(
            await s.call_tool("create_extrude", {**base, "sketchFeatureId": sketch_id, "depth": 1})
        )
        extrude_id = feature_id_from(check("extrude", ex))

        details = await s.partstudio_manager.get_body_details(did, wid, eid)
        body = details["bodies"][0]
        part_id = body["id"]
        top_face = max(
            (f for f in body["faces"] if f.get("surface", {}).get("type", "").lower() == "plane"),
            key=lambda f: f["surface"]["normal"]["z"],
        )["id"]

        check("mass properties (before)", text(await s.call_tool("get_mass_properties", base)))
        check(
            "shell",
            text(
                await s.call_tool("create_shell", {**base, "thickness": 0.1, "faceIds": [top_face]})
            ),
        )
        check(
            "offset plane",
            text(
                await s.call_tool("create_offset_plane", {**base, "reference": "Top", "offset": 2})
            ),
        )
        check(
            "mirror part",
            text(
                await s.call_tool(
                    "create_mirror", {**base, "entityIds": [part_id], "plane": "Right"}
                )
            ),
        )
        check(
            "update_feature suppress+rename",
            text(
                await s.call_tool(
                    "update_feature",
                    {**base, "featureId": extrude_id, "suppressed": True, "newName": "Box"},
                )
            ),
        )
        check(
            "update_feature unsuppress",
            text(
                await s.call_tool(
                    "update_feature", {**base, "featureId": extrude_id, "suppressed": False}
                )
            ),
        )
        print(text(await s.call_tool("get_mass_properties", base)))

        feats = await s.partstudio_manager.get_features(did, wid, eid)
        for st_id, st in feats.get("featureStates", {}).items():
            name = next((f["name"] for f in feats["features"] if f["featureId"] == st_id), st_id)
            status = st.get("featureStatus")
            print(f"  feature '{name}': {status}")
            if status != "OK":
                failures.append(f"regen {name}")

        # Assembly mates
        asm = await s.assembly_manager.create_assembly(did, wid, "Mate test")
        aid = asm["id"]
        abase = {"documentId": did, "workspaceId": wid, "elementId": aid}
        parts = await s.partstudio_manager.get_parts(did, wid, eid)
        pid = parts[0]["partId"]
        for _ in range(2):
            await s.call_tool(
                "add_assembly_instance", {**abase, "partStudioElementId": eid, "partId": pid}
            )
        a = await s.assembly_manager.get_assembly_definition(did, wid, aid)
        inst = [i["id"] for i in a["rootAssembly"]["instances"]]
        bottom_face = min(
            (f for f in body["faces"] if f.get("surface", {}).get("type", "").lower() == "plane"),
            key=lambda f: f["surface"]["normal"]["z"],
        )["id"]
        for tool in ("create_planar_mate", "create_ball_mate", "create_parallel_mate"):
            check(
                tool,
                text(
                    await s.call_tool(
                        tool,
                        {
                            **abase,
                            "firstInstanceId": inst[1],
                            "secondInstanceId": inst[0],
                            "firstFaceId": bottom_face,
                            "secondFaceId": top_face,
                        },
                    )
                ),
            )
        afeats = await s.assembly_manager.get_features(did, wid, aid)
        for st_id, st in afeats.get("featureStates", {}).items():
            name = next((f["name"] for f in afeats["features"] if f["featureId"] == st_id), st_id)
            print(f"  assembly feature '{name}': {st.get('featureStatus')}")
    except Exception as e:
        print("Exception:", repr(e))
        if hasattr(e, "response"):
            print(json.dumps(e.response.json(), indent=1)[:1500])
        failures.append("exception")
    finally:
        if not keep:
            await s.client.delete(f"/api/v9/documents/{did}")
            print("Test document deleted.")

    print("\nFAILURES:", failures or "none")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main("--keep" in sys.argv)))

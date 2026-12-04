"""Check upgrade and downgrade in the same isolated user profile."""

import importlib
import json
import os
from pathlib import Path
import tomllib

import bpy

ext = importlib.import_module("bl_ext.user_default.agama_ai")
version = tomllib.loads(
    Path(ext.__file__).with_name("blender_manifest.toml").read_text()
)["version"]
assert version == os.environ["AGAMA_CHECK_VERSION"]
assert bpy.types.AGAMA_PT_modeling.bl_category == "Agama AI"
scene = Path.cwd() / "upgrade.blend"
proof = Path.cwd() / "upgrade-scene.json"


def signature():
    return {
        o.name: [
            list(o.location),
            [list(v.co) for v in o.data.vertices],
            [p.vertices[:] for p in o.data.polygons],
            [m.name for m in o.data.materials],
        ]
        for o in bpy.context.scene.objects
        if o.type == "MESH"
    }


if os.environ.get("AGAMA_CHECK_ROLLBACK"):
    bpy.ops.wm.open_mainfile(filepath=str(Path.cwd() / "candidate.blend"))
    assert json.loads(json.dumps(signature())) == json.loads(Path("candidate-scene.json").read_text())
    assert bpy.ops.agama.generate() == {"FINISHED"} and len(signature()) == 13
    print("ROLLBACK PASSED", version, flush=True)
elif not scene.exists():
    bpy.data.objects["Cube"].name = "Participant work"
    assert bpy.ops.agama.generate() == {"FINISHED"}
    assert len(signature()) == 5
    proof.write_text(json.dumps(signature()))
    bpy.ops.wm.save_as_mainfile(filepath=str(scene))
else:
    bpy.ops.wm.open_mainfile(filepath=str(scene))
    assert json.loads(json.dumps(signature())) == json.loads(proof.read_text())
    assert bpy.ops.agama.generate() == {"FINISHED"} and len(signature()) == 9
    Path("candidate-scene.json").write_text(json.dumps(signature()))
    bpy.ops.wm.save_as_mainfile(filepath=str(Path.cwd() / "candidate.blend"))
    print("UPGRADE PASSED", version, flush=True)

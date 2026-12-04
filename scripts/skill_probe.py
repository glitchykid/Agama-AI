"""Trusted Blender entry point in the disposable skill lab. Read bounded JSON on stdin."""

import hashlib
import json
import os
import socket
from pathlib import Path
import sys

import bpy

sys.path.insert(0, str(Path(__file__).resolve().parent))
from agama_ai import modeling, inspector  # noqa: E402

TOOLS = {
    "primitive.create": modeling.primitive_create,
    "object.transform": modeling.transform,
    "mesh.inset": lambda job, **args: modeling.edit_face(job, **args),
    "mesh.extrude": lambda job, **args: modeling.edit_face(job, **args),
    "modifier.bevel": modeling.bevel,
}


def digest(mesh, matrix):
    points = [[round(v, 6) for v in matrix @ vertex.co] for vertex in mesh.vertices]
    faces = [list(p.vertices) for p in mesh.polygons]
    return hashlib.sha256(json.dumps([points, faces]).encode()).hexdigest()


def measure(commands):
    job = modeling.Job("lab")
    bpy.context.scene.collection.children.link(job.root)
    try:
        for item in commands:
            TOOLS[item["tool"]](job, **item["args"])
        bpy.context.view_layer.update()
        result = {}
        for key, obj in job.objects.items():
            evaluated = obj.evaluated_get(bpy.context.evaluated_depsgraph_get())
            mesh = evaluated.to_mesh()
            try:
                counts = inspector.counts(mesh)
                health = inspector.geometry_health(mesh)
                if (
                    not 0 < counts["triangles"] <= 24000
                    or not health.pop("finite_coordinates")
                    or any(health.values())
                ):
                    raise ValueError("Invalid evaluated geometry")
                result[key] = [
                    digest(obj.data, obj.matrix_world),
                    digest(mesh, evaluated.matrix_world),
                    counts,
                ]
            finally:
                evaluated.to_mesh_clear()
        return result
    finally:
        job.rollback()


# Refuse to attest to a run outside the restricted worker.
assert os.getuid() != 0 and {name for _, name in socket.if_nameindex()} <= {"lo"}
assert not any(Path(name).exists() for name in ("/home", "/root", "/dev/dri"))
assert os.statvfs("/lab").f_flag & os.ST_RDONLY and os.statvfs("/blender").f_flag & os.ST_RDONLY
assert not any(name.startswith(("AGAMA_", "OPENAI_")) for name in os.environ)
data = sys.stdin.buffer.read(65537)
assert len(data) <= 65536
samples = json.loads(data)
assert len(samples) == 3
originals = set(bpy.data.objects)
rows = []
for sample in samples:
    reference, old, new = (measure(sample[key]) for key in ("reference", "previous", "candidate"))
    rows.append(
        {
            "geometry": new == reference == old,
            "baseline_commands": len(sample["previous"]),
            "candidate_commands": len(sample["candidate"]),
            "measurements": new,
        }
    )
    assert set(bpy.data.objects) == originals
assert bpy.app.version[:2] == (4, 5)
print(
    "AGAMA_SKILL_RESULT " + json.dumps({"blender": bpy.app.version_string, "cases": rows}),
    flush=True,
)

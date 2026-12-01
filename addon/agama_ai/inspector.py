"""JSON-compatible measurements from editable meshes and evaluated Blender geometry."""

import math

import bmesh


def counts(mesh):
    mesh.calc_loop_triangles()
    return {"vertices": len(mesh.vertices), "edges": len(mesh.edges),
            "polygons": len(mesh.polygons), "triangles": len(mesh.loop_triangles)}


def planning_summary(obj):
    """Only numeric statistics for one explicitly shared active base mesh."""
    if obj is None or obj.type != "MESH":
        return []
    if len(obj.data.loops) > 32768 or len(obj.data.vertices) > 32768 or len(obj.data.edges) > 32768:
        raise ValueError("Active mesh exceeds the planning inspection limit")
    return [{**counts(obj.data), "dimensions": list(obj.dimensions)}]


def geometry_health(mesh):
    bm = bmesh.new()
    try:
        bm.from_mesh(mesh)
        return {
            "finite_coordinates": all(math.isfinite(x) for v in bm.verts for x in v.co),
            "boundary_edges": sum(e.is_boundary for e in bm.edges),
            "non_manifold_edges": sum(not e.is_manifold for e in bm.edges),
            "inconsistent_winding_edges": sum(e.is_manifold and not e.is_contiguous for e in bm.edges),
            "loose_vertices": sum(not v.link_faces for v in bm.verts),
            "degenerate_faces": sum(f.calc_area() <= 1e-12 for f in bm.faces),
        }
    finally:
        bm.free()


def measured_bounds(mesh, matrix):
    if not mesh.vertices:
        return None
    coords = [matrix @ v.co for v in mesh.vertices]
    low = [min(v[i] for v in coords) for i in range(3)]
    high = [max(v[i] for v in coords) for i in range(3)]
    return {"min": low, "max": high, "dimensions": [b - a for a, b in zip(low, high)]}


def inspect_object(obj, depsgraph=None):
    """Inspect an owned mesh. Evaluated world bounds are available after scene linking."""
    mesh = obj.data
    report = {
        "id": obj["agama_id"], "job_id": obj["agama_job"], "name": obj.name, "type": obj.type,
        "location": list(obj.location), "rotation_deg": [math.degrees(v) for v in obj.rotation_euler],
        "scale": list(obj.scale), "materials": [s.material.name if s.material else None
                                                for s in obj.material_slots],
        "modifiers": [{"name": mod.name, "type": mod.type} for mod in obj.modifiers],
        "base": counts(mesh), "base_bounds": measured_bounds(mesh, obj.matrix_basis),
        "integrity": geometry_health(mesh),
    }
    if depsgraph is not None:
        evaluated = obj.evaluated_get(depsgraph)
        evaluated_mesh = evaluated.to_mesh()
        try:
            report["evaluated"] = counts(evaluated_mesh)
            report["world_bounds"] = measured_bounds(evaluated_mesh, evaluated.matrix_world)
        finally:
            evaluated.to_mesh_clear()
    return report

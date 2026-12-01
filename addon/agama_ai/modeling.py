"""Blender-side implementations of the v1 tools; all handles belong to one job."""

import math

import bmesh
import bpy

from .contract import require
from .inspector import inspect_object

# Every object has at most one bounded modifier. Cap the base before any evaluation.
MAX_BASE_CORNERS = 4096


class Job:
    def __init__(self, job_id):
        self.id = job_id
        self.objects = {}
        self.meshes = []
        self.materials = {}
        self.collections = {}
        self.root = bpy.data.collections.new("Agama AI · " + job_id[:8])
        self.root["agama_job"] = job_id

    def new_mesh(self, key):
        mesh = bpy.data.meshes.new(key.title())
        self.meshes.append(mesh)
        obj = bpy.data.objects.new(key.title(), mesh)
        self.objects[key] = obj
        obj["agama_job"] = self.id
        obj["agama_id"] = key
        self.root.objects.link(obj)
        return mesh

    def rollback(self):
        for obj in self.objects.values():
            bpy.data.objects.remove(obj, do_unlink=True)
        for mesh in self.meshes:
            bpy.data.meshes.remove(mesh)
        for material in self.materials.values():
            bpy.data.materials.remove(material)
        for collection in self.collections.values():
            bpy.data.collections.remove(collection)
        bpy.data.collections.remove(self.root)


def mesh_create(job, id, vertices, faces):
    mesh = job.new_mesh(id)
    mesh.from_pydata(vertices, [], faces)
    require(not mesh.validate(), "Blender had to correct the supplied mesh", "invalid_mesh")
    mesh.update()


def primitive_create(job, id, shape):
    mesh = job.new_mesh(id)
    bm = bmesh.new()
    try:
        if shape == "cube":
            bmesh.ops.create_cube(bm, size=1)
        else:
            bmesh.ops.create_cone(bm, cap_ends=True, cap_tris=False, segments=16,
                                  radius1=0.5, radius2=0.5, depth=1)
        bm.to_mesh(mesh)
    finally:
        bm.free()


def transform(job, object, location, rotation_deg, scale):
    obj = job.objects[object]
    obj.location = location
    obj.rotation_euler = tuple(map(math.radians, rotation_deg))
    obj.scale = scale


def edit_face(job, object, face, *, thickness=None, distance=None):
    mesh = job.objects[object].data
    require(face < len(mesh.polygons), "Face index exceeds the current base mesh", "invalid_face")
    projected = len(mesh.loops) + 4 * mesh.polygons[face].loop_total
    require(projected <= MAX_BASE_CORNERS, "Edit exceeds the mesh corner budget", "resource_limit")
    bm = bmesh.new()
    try:
        bm.from_mesh(mesh)
        bm.faces.ensure_lookup_table()
        target = bm.faces[face]
        if thickness is not None:
            bmesh.ops.inset_individual(bm, faces=[target], thickness=thickness, use_even_offset=True)
        else:
            offset = target.normal.copy() * distance
            cap = bmesh.ops.extrude_discrete_faces(bm, faces=[target])["faces"][0]
            bmesh.ops.translate(bm, verts=list(cap.verts), vec=offset)
        bm.normal_update()
        bm.to_mesh(mesh)
    finally:
        bm.free()


def bevel(job, object, width, segments):
    mod = job.objects[object].modifiers.new("Bevel", "BEVEL")
    mod.width = width
    mod.segments = segments


def mirror(job, object, axis):
    mod = job.objects[object].modifiers.new("Mirror", "MIRROR")
    mod.use_axis = tuple(a == axis for a in "XYZ")


def subdivide(job, object, levels):
    mod = job.objects[object].modifiers.new("Subdivision Surface", "SUBSURF")
    mod.levels = mod.render_levels = levels


def material_create(job, id, color, metallic, roughness):
    material = bpy.data.materials.new(id.replace("_", " ").title())
    job.materials[id] = material
    rgba = (*color, 1)
    material.diffuse_color = rgba
    material.metallic = metallic
    material.roughness = roughness
    material.use_nodes = True
    shader = next(n for n in material.node_tree.nodes if n.type == "BSDF_PRINCIPLED")
    shader.inputs["Base Color"].default_value = rgba
    shader.inputs["Metallic"].default_value = metallic
    shader.inputs["Roughness"].default_value = roughness


def material_assign(job, object, material):
    slots = job.objects[object].data.materials
    slots.clear()
    slots.append(job.materials[material])


def collection_create(job, id):
    collection = bpy.data.collections.new(id.title())
    job.collections[id] = collection
    job.root.children.link(collection)


def collect(job, object, collection):
    obj = job.objects[object]
    target = job.collections[collection]
    previous, = obj.users_collection
    if previous != target:
        target.objects.link(obj)
        previous.objects.unlink(obj)


def inspect(job, object):
    return inspect_object(job.objects[object])


HANDLERS = {
    "mesh.create": mesh_create, "primitive.create": primitive_create, "object.transform": transform,
    "mesh.extrude": edit_face, "mesh.inset": edit_face, "modifier.bevel": bevel,
    "modifier.mirror": mirror, "modifier.subdivision": subdivide, "material.create": material_create,
    "material.assign": material_assign, "collection.create": collection_create,
    "object.collect": collect, "object.inspect": inspect,
}

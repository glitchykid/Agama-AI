"""Bounded Blender-side topology repair and evaluated contact tests."""

from collections import Counter
from itertools import combinations

import bmesh
from mathutils import Vector
from mathutils.bvhtree import BVHTree
from mathutils.kdtree import KDTree

from .contract import require


def fit_mirror(job, object, source):
    dest, partner = job.objects[object], job.objects[source]
    points = [partner.matrix_world @ v.co for v in partner.data.vertices]
    require(len(points) == len(dest.data.vertices), "Mirror fit requires matching vertex counts")
    tree = KDTree(len(points))
    for i, p in enumerate(points):
        p.x = -p.x
        tree.insert(p, i)
    tree.balance()
    indices = [tree.find(dest.matrix_world @ v.co)[1] for v in dest.data.vertices]
    require(len(set(indices)) == len(indices), "Mirror fit has ambiguous correspondences")
    mapped = {frozenset(indices[i] for i in p.vertices) for p in dest.data.polygons}
    require(mapped == {frozenset(p.vertices) for p in partner.data.polygons}, "Mirror topology differs")
    inverse = dest.matrix_world.inverted()
    for v, i in zip(dest.data.vertices, indices):
        v.co = inverse @ points[i]
    dest.data.update()


def clean_mesh(job, object):
    mesh = job.objects[object].data
    bm = bmesh.new()
    try:
        bm.from_mesh(mesh)
        for face in list(bm.faces):
            if face.calc_area() <= 1e-12:
                bm.faces.remove(face)
        for edge in list(bm.edges):
            if not edge.link_faces:
                bm.edges.remove(edge)
        for vertex in list(bm.verts):
            if not vertex.link_edges:
                bm.verts.remove(vertex)
        if any(e.is_manifold and not e.is_contiguous for e in bm.edges):
            bmesh.ops.recalc_face_normals(bm, faces=list(bm.faces))
        bm.to_mesh(mesh)
        mesh.update()
    finally:
        bm.free()


def check_contacts(rows, surfaces):
    trees = {}
    closed = {}
    samples = {}

    def tree(key):
        if key not in trees:
            coords, triangles = surfaces[key]
            trees[key] = BVHTree.FromPolygons(coords, triangles, all_triangles=True)
            edges = Counter(
                tuple(sorted((face[i], face[(i + 1) % 3]))) for face in triangles for i in range(3)
            )
            closed[key] = all(n == 2 for n in edges.values())
            adjacency = {}
            for u, v in edges:
                adjacency.setdefault(u, []).append(v)
                adjacency.setdefault(v, []).append(u)
            # With disjoint surfaces, one point per connected shell is sufficient for containment.
            representatives = []
            while adjacency and len(representatives) <= 16:
                start = next(iter(adjacency))
                representatives.append(coords[start])
                stack = [start]
                while stack:
                    vertex = stack.pop()
                    stack.extend(adjacency.pop(vertex, ()))
            samples[key] = representatives
        return trees[key]

    def inside(point, key):
        if not closed[key]:
            return False
        direction = Vector((0.823, 0.347, 0.449)).normalized()
        origin = Vector(point)
        for i in range(64):
            hit, _, index, _ = trees[key].ray_cast(origin, direction)
            if index is None:
                return bool(i % 2)
            origin = hit + direction * 1e-5
        return None

    remaining = 500000
    for a, b in combinations(rows, 2):
        if any(
            (w + h) / 2 - abs(x - y) <= 1e-5
            for x, y, w, h in zip(a["center"], b["center"], a["size"], b["size"])
        ):
            continue
        x, y = a["id"], b["id"]
        _, xf = surfaces[x]
        _, yf = surfaces[y]
        work = len(xf) * len(yf)
        field = "unchecked_contacts"
        if work <= remaining:
            remaining -= work
            left, right = tree(x), tree(y)
            if left.overlap(right):
                field = "contacts"
            elif max(len(samples[x]), len(samples[y])) <= 16:
                checks = [inside(p, target) for source, target in ((x, y), (y, x)) for p in samples[source]]
                if True in checks:
                    field = "contacts"
                elif None not in checks:
                    continue
        a[field].append(y)
        b[field].append(x)

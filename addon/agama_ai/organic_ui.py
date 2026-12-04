# SPDX-License-Identifier: GPL-3.0-or-later
"""Local authoring and agent guide import for editable organic studies."""

import json
import math

import bpy

from .agent_contract import TOOLS
from .contract import MAX_BYTES, decode_json, fields, require
from .organic_design import validate
from .organic_rig import build, inspect_pose, project_sculpt
from .organic_studies import STUDIES


class AGAMA_PG_organic(bpy.types.PropertyGroup):
    study: bpy.props.EnumProperty(
        name="Starting guide",
        items=[
            ("pod", "Tapered seed pod", "Silhouette study"),
            ("runner", "Quadruped", "Canine limb study"),
            ("figure", "Humanoid", "Proportions and facial planes"),
            ("glider", "Winged glider", "Membranes and surface details"),
        ],
    )
    guide: bpy.props.PointerProperty(name="Guide text", type=bpy.types.Text)


def text_guide(state, design):
    validate(design)
    source = bpy.data.texts.new("Agama organic guide.json")
    source.write(json.dumps(design, indent=2))
    state.guide = source


def selected_guide(context):
    """Assemble original agent loft guides around the active root by nearest segment end."""
    objects = context.selected_objects
    require(
        0 < len(objects) <= 12 and context.active_object in objects,
        "Select agent lofts and an active root",
    )
    guides = {}
    job = context.active_object.get("agama_job")
    require(bool(job), "Choose an Agama asset")
    for obj in objects:
        raw = obj.get("organic_agent_guide")
        require(
            obj.get("agama_job") == job
            and isinstance(raw, str)
            and len(raw) <= MAX_BYTES,
            "Select only lofts from the same agent asset",
        )
        guide = decode_json(raw.encode())
        schema = TOOLS["organic.loft"]
        fields(guide, schema)
        for name, check in schema.items():
            check(guide[name])
        require(guide["id"] == obj.get("agama_id"), "Mismatched agent part")
        # Preserve circular station distances under uniform scale; rotated anisotropic frames need an explicit guide.
        require(
            obj.matrix_world.to_quaternion().angle < 1e-5
            and min(obj.scale) > 0
            and max(obj.scale) - min(obj.scale) < 1e-5
            and obj.parent is None,
            "Guide import supports translation and positive uniform scale",
        )
        for row in guide["nodes"]:
            row[:3] = [v * obj.scale[0] + t for v, t in zip(row[:3], obj.location)]
            row[3:] = [v * obj.scale[0] for v in row[3:]]
        key = guide["id"]
        require(key not in guides, "Duplicate agent guide")
        guides[key] = dict(guide, parent=None, mirror=False, role="free")
    root = context.active_object["agama_id"]
    parts = [guides.pop(root)]
    while guides:
        _, key, parent, seg = min(
            (math.dist(p["nodes"][0][:3], end[:3]), k, base["id"], i)
            for k, p in guides.items()
            for base in parts
            for i, end in enumerate(base["nodes"][1:])
        )
        part = guides.pop(key)
        part["parent"] = [parent, seg]
        parts.append(part)
    return dict(version=1, parts=parts, webs=[], ratios=[])


class AGAMA_OT_organic_guide(bpy.types.Operator):
    bl_idname = "agama.organic_guide"
    bl_label = "New editable guide"
    bl_options = {"REGISTER", "UNDO"}
    selected: bpy.props.BoolProperty(default=False)

    def execute(self, context):
        state = context.window_manager.agama_organic
        try:
            text_guide(
                state,
                selected_guide(context) if self.selected else STUDIES[state.study],
            )
            return {"FINISHED"}
        except (ValueError, KeyError, RuntimeError) as exc:
            self.report({"ERROR"}, str(exc))
            return {"CANCELLED"}


class AGAMA_OT_organic_build(bpy.types.Operator):
    bl_idname = "agama.organic_build"
    bl_label = "Build rigged model"
    bl_options = {"REGISTER", "UNDO"}

    @classmethod
    def poll(cls, context):
        return context.mode == "OBJECT" and context.scene.is_editable

    def execute(self, context):
        state = context.window_manager.agama_organic
        try:
            if state.guide:
                require(
                    sum(len(line.body) + 1 for line in state.guide.lines) <= MAX_BYTES,
                    "Guide exceeds text budget",
                )
                payload = state.guide.as_string().encode()
                require(len(payload) <= MAX_BYTES, "Guide exceeds byte budget")
                design = decode_json(payload)
            else:
                design = STUDIES[state.study]
            collection, rig = build(context, design)
            self.report(
                {"INFO"}, f"{collection.name} created with {len(rig.data.bones)} bones"
            )
            return {"FINISHED"}
        except (ValueError, KeyError, RuntimeError) as exc:
            self.report({"ERROR"}, str(exc))
            return {"CANCELLED"}


class AGAMA_OT_organic_project(bpy.types.Operator):
    bl_idname = "agama.organic_project"
    bl_label = "Project sculpt onto selected cage"
    bl_options = {"REGISTER", "UNDO"}

    @classmethod
    def poll(cls, context):
        return bool(
            context.mode == "OBJECT"
            and context.active_object
            and context.active_object.get("organic_kind") == "cage"
        )

    def execute(self, context):
        try:
            project_sculpt(context.active_object)
            return {"FINISHED"}
        except (ValueError, KeyError, RuntimeError) as exc:
            self.report({"ERROR"}, str(exc))
            return {"CANCELLED"}


class AGAMA_OT_organic_inspect(bpy.types.Operator):
    bl_idname = "agama.organic_inspect"
    bl_label = "Check current deformation"

    @classmethod
    def poll(cls, context):
        return bool(
            context.active_object and context.active_object.get("agama_organic")
        )

    def execute(self, context):
        try:
            stats = inspect_pose(context, context.active_object)
        except (ValueError, KeyError, RuntimeError) as exc:
            self.report({"ERROR"}, str(exc))
            return {"CANCELLED"}
        flagged = ", ".join(stats["flagged"]) or "none"
        self.report(
            {"WARNING"} if stats["flagged"] else {"INFO"},
            f"Edge ratios {stats['min_edge_ratio']:.2f} to {stats['max_edge_ratio']:.2f}. Flagged parts: {flagged}",
        )
        return {"FINISHED"}


def draw(layout, context):
    state = context.window_manager.agama_organic
    layout.prop(state, "study")
    layout.operator("agama.organic_guide")
    layout.operator(
        "agama.organic_guide", text="Guide from selected agent lofts"
    ).selected = True
    layout.prop(state, "guide")
    layout.operator("agama.organic_build")
    layout.operator("agama.organic_project")
    layout.operator("agama.organic_inspect")


CLASSES = (
    AGAMA_PG_organic,
    AGAMA_OT_organic_guide,
    AGAMA_OT_organic_build,
    AGAMA_OT_organic_project,
    AGAMA_OT_organic_inspect,
)

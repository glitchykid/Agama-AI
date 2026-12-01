"""Viewport panel and one undoable user action. All execution here is local."""

from uuid import uuid4

import bpy
from bpy.app.translations import pgettext_iface as iface

from .contract import PlanError
from .execution import execute_plan
from .provider import DEFAULT_PROMPT, DeterministicDemoProvider


class AGAMA_PG_session(bpy.types.PropertyGroup):
    prompt: bpy.props.StringProperty(name="Prompt", default=DEFAULT_PROMPT, maxlen=512,
                                     options={'SKIP_SAVE'})
    status: bpy.props.StringProperty(options={'SKIP_SAVE'})
    detail: bpy.props.StringProperty(options={'SKIP_SAVE'})
    failed: bpy.props.BoolProperty(options={'SKIP_SAVE'})


class AGAMA_OT_generate(bpy.types.Operator):
    bl_idname = "agama.generate"
    bl_label = "Generate"
    bl_description = "Create the fixed decorative dagger in a new Agama AI collection"
    bl_options = {'UNDO'}

    @classmethod
    def poll(cls, context):
        return context.mode == 'OBJECT' and context.scene is not None and context.scene.is_editable

    def execute(self, context):
        session = context.window_manager.agama_session
        session.status = iface("Generating demo")
        session.detail = ""
        session.failed = False
        try:
            payload = DeterministicDemoProvider().plan(session.prompt)
            result = execute_plan(context, uuid4().hex, payload)
            if result["status"] == "error":
                error = result["error"]
                raise PlanError(error["code"], error["message"], error["step"])
        except PlanError as exc:
            session.failed = True
            session.status = iface("Generation failed")
            session.detail = iface(str(exc))
            self.report({'WARNING'}, session.detail)
            return {'CANCELLED'}
        count = len(result["objects"])
        triangles = sum(obj["evaluated"]["triangles"] for obj in result["objects"])
        session.status = iface("{objects} objects · {triangles} triangles").format(
            objects=count, triangles=triangles)
        session.detail = result["collection"]
        self.report({'INFO'}, session.status)
        return {'FINISHED'}


class AGAMA_PT_modeling(bpy.types.Panel):
    bl_idname = "AGAMA_PT_modeling"
    bl_label = "Agama AI"
    bl_space_type = 'VIEW_3D'
    bl_region_type = 'UI'
    bl_category = "Agama AI"

    def draw(self, context):
        layout = self.layout
        session = context.window_manager.agama_session
        layout.label(text="Offline demo", icon='INFO')
        layout.label(text="Fixed asset: fantasy dagger")
        layout.prop(session, "prompt")
        layout.operator("agama.generate", icon='MESH_DATA')
        if context.mode != 'OBJECT':
            layout.label(text="Switch to Object Mode to generate.")
        if session.status:
            box = layout.box()
            box.label(text=session.status, icon='ERROR' if session.failed else 'INFO', translate=False)
            box.label(text=session.detail, translate=False)


CLASSES = (AGAMA_PG_session, AGAMA_OT_generate, AGAMA_PT_modeling)


def register():
    for cls in CLASSES:
        bpy.utils.register_class(cls)
    bpy.types.WindowManager.agama_session = bpy.props.PointerProperty(type=AGAMA_PG_session)


def unregister():
    del bpy.types.WindowManager.agama_session
    for cls in reversed(CLASSES):
        bpy.utils.unregister_class(cls)

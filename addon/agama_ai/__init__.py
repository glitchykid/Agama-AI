"""Extension entry points. Pure planning modules can also run outside Blender."""


def register():
    from . import ui
    ui.register()


def unregister():
    from . import ui
    ui.unregister()

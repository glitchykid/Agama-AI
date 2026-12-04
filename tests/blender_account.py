"""Drive the installed operator and use the browser session owned by the test harness."""

import importlib
import os
from pathlib import Path
import time
import bpy

ui = importlib.import_module("bl_ext.user_default.agama_ai.ui")
account = ui.account_ui
session = bpy.context.window_manager.agama_session
session.port = int(os.environ["AGAMA_ACCOUNT_PORT"])
assert not session.dev_pairing and not session.token
# The harness opens the same verification route with its authenticated HTTP browser.
account.open_browser = lambda port: Path(
    os.environ["AGAMA_TEST_APPROVAL_FILE"]
).write_text(account.state.code)
assert bpy.ops.agama.connect_account() == {"FINISHED"}
deadline = time.monotonic() + 35
while not account.credential(session) and time.monotonic() < deadline:
    account.tick()
    time.sleep(0.05)
assert account.credential(session), account.state.message
session.mode, session.prompt, session.share = (
    "LIVE" if os.getenv("AGAMA_TEST_METERED") == "1" else "DEMO",
    "Create the account test mesh",
    True,
)
assert bpy.ops.agama.request_plan() == {"FINISHED"}
while ui._pending and time.monotonic() < deadline:
    ui.poll_result()
    time.sleep(0.05)
assert not session.failed and not ui._pending, session.detail
mesh = list(bpy.data.collections[session.detail].all_objects)[0].data
assert len(mesh.vertices) == 12 and len(mesh.polygons) == 10
assert bpy.ops.agama.disconnect_account() == {"FINISHED"}
while account.state.process and time.monotonic() < deadline:
    account.tick()
    time.sleep(0.05)
assert (
    not account.credential(session) and account.state.message == "Device access revoked"
)
print("INSTALLED ACCOUNT FLOW PASSED: authorized mesh, disconnect and revocation")

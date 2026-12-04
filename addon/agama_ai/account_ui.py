"""Device flow UI. Token and pending codes live only in this Blender process."""

from dataclasses import dataclass
import json
import subprocess
import time

import bpy
from .remote import worker


@dataclass
class Connection:
    port: int = 0
    process: object = None
    token: str = ""
    device: str = ""
    code: str = ""
    expires: float = 0
    interval: int = 5
    next_poll: float = 0
    message: str = ""


state = Connection()


def stop():
    global state
    if state.process:
        if state.process.poll() is None:
            state.process.kill()
        state.process.wait(timeout=2)
        state.process.stdout.close()
        state.process.stdin.close()
    state = Connection()
    if bpy.app.timers.is_registered(tick):
        bpy.app.timers.unregister(tick)


def start(action, secret=""):
    proc = worker(action, subprocess.PIPE, script="device_client.py")
    state.process = proc
    proc.stdin.write(
        json.dumps({"port": state.port, "secret": secret}).encode() + b"\n"
    )
    proc.stdin.close()


def open_browser(port):
    bpy.ops.wm.url_open(url=f"http://127.0.0.1:{port}/account/oauth/device/")


def tick():
    from .ui import refresh

    now = time.monotonic()
    try:
        if not bpy.app.online_access:
            raise ValueError
        if state.process:
            if state.process.poll() is None:
                return 0.2
            with state.process.stdout as pipe:
                reply = json.loads(pipe.read(1024))
            state.process = None
            status = reply["status"]
            if status == "waiting":
                state.device, state.code = reply["device_code"], reply["user_code"]
                state.expires = now + reply["expires"]
                state.interval = reply["interval"]
                state.message = "Confirm this code in your browser"
                open_browser(state.port)
            elif status == "connected":
                state.token, state.expires = reply["token"], now + reply["expires"]
                state.device = state.code = ""
                state.message = "Account connected"
            elif status == "slow_down":
                state.interval += 5
            elif status == "revoked":
                state.message = "Device access revoked"
            elif status != "authorization_pending":
                raise ValueError
            state.next_poll = now + state.interval
            refresh()
        if state.device or state.token:
            if now >= state.expires:
                raise ValueError
            if state.device and now >= state.next_poll:
                start("poll", state.device)
            return 0.25 if state.device else 1.0
    except (KeyError, ValueError, OSError, RuntimeError):
        state.token = state.device = state.code = ""
        state.message = "Connection ended. Check device access in your account."
        refresh()
    return None


def credential(session):
    if session.dev_pairing:
        return session.token
    if state.port == session.port and time.monotonic() < state.expires:
        return state.token
    return ""


class AGAMA_OT_connect(bpy.types.Operator):
    bl_idname = "agama.connect_account"
    bl_label = "Connect account"

    def execute(self, context):
        if not bpy.app.online_access:
            self.report({"ERROR"}, "Enable Allow Online Access in Blender Preferences")
            return {"CANCELLED"}
        stop()
        state.port = context.window_manager.agama_session.port
        try:
            start("start")
        except OSError:
            stop()
            return {"CANCELLED"}
        state.message = "Requesting a device code"
        bpy.app.timers.register(tick)
        return {"FINISHED"}


class AGAMA_OT_disconnect(bpy.types.Operator):
    bl_idname = "agama.disconnect_account"
    bl_label = "Disconnect"

    def execute(self, context):
        port, token = state.port, state.token
        stop()
        if token and bpy.app.online_access:
            state.port = port
            try:
                start("revoke", token)
                bpy.app.timers.register(tick)
            except OSError:
                self.report({"WARNING"}, "Revoke this device from your account")
        return {"FINISHED"}


def draw(layout, session):
    layout.prop(session, "port")
    layout.prop(session, "dev_pairing")
    if session.dev_pairing:
        layout.prop(session, "token")
        return
    if state.message:
        layout.label(text=state.message)
    if state.code:
        layout.label(text=state.code, translate=False)
    layout.operator(
        "agama.disconnect_account"
        if state.token or state.device or state.process
        else "agama.connect_account"
    )

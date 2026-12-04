"""Launch an offline Blender worker with isolated preferences and a bounded thread count."""

from dataclasses import dataclass
import os
from pathlib import Path
import tempfile
import subprocess

import bpy


def launch(work, script):
    env = {
        k: v
        for k, v in os.environ.items()
        if k.upper()
        in {
            "SYSTEMROOT",
            "WINDIR",
            "PATH",
            "LANG",
            "LC_ALL",
            "TMP",
            "TEMP",
            "TMPDIR",
            "HOME",
            "USERPROFILE",
            "APPDATA",
            "LOCALAPPDATA",
            "LD_LIBRARY_PATH",
            "DYLD_LIBRARY_PATH",
        }
    }
    env["BLENDER_USER_RESOURCES"] = str(work / "profile")
    (work / "profile").mkdir()
    for suffix in ("CONFIG", "SCRIPTS", "EXTENSIONS", "DATAFILES"):
        path = work / "profile" / suffix.lower()
        path.mkdir()
        env["BLENDER_USER_" + suffix] = str(path)
    return subprocess.Popen(
        [
            bpy.app.binary_path,
            "--background",
            "--factory-startup",
            "--disable-autoexec",
            "--offline-mode",
            "--threads",
            "2",
            "--python-exit-code",
            "1",
            "--python",
            str(script),
            "--",
            str(work),
        ],
        cwd=work,
        env=env,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    )


@dataclass
class Task:
    process: subprocess.Popen
    temp: tempfile.TemporaryDirectory
    dest: Path
    asset: str
    digest: bytes
    scene_id: int
    started: float

    def close(self):
        try:
            if self.process.poll() is None:
                self.process.kill()
                self.process.wait(timeout=5)
        finally:
            self.temp.cleanup()


def stage(folder, message):
    tmp = folder / "progress.tmp"
    tmp.write_text(message, encoding="utf-8")
    destination = folder / "progress"
    try:
        tmp.replace(destination)
    except PermissionError:
        # A Windows reader may briefly hold the previous complete status open.
        if not destination.is_file():
            raise


def progress_message(folder):
    try:
        return (folder / "progress").read_text(encoding="utf-8")
    except (FileNotFoundError, PermissionError):
        return None

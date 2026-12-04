"""Evaluate declarative candidates in an offline, filesystem-isolated Linux Blender worker."""

from functools import cache
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

from .experience import ROOT, signature
from .skills import CREATE, IDENTITY, TRANSFORM, expand, validate

LAB_FILES = (
    "scripts/skill_probe.py",
    "backend/skills.py",
    "backend/skill_lab.py",
    "addon/agama_ai/modeling.py",
    "addon/agama_ai/inspector.py",
    "addon/agama_ai/contract.py",
    "contracts/v2/agent_contract.py",
)


@cache
def runtime():
    return signature([(ROOT / name).read_text(encoding="utf-8") for name in LAB_FILES])


def trials(recipe, previous):
    validate(recipe)
    validate(previous)
    samples = []
    for index in range(3):
        slots = []
        reference = [{"tool": CREATE, "args": {"id": "sample", "shape": recipe["shape"]}}]
        for position, op in enumerate(recipe["operations"][1:]):
            values = {
                TRANSFORM: IDENTITY
                if index == 0
                else {
                    "location": [-2.4, index * 0.13, 0.37],
                    "scale": [0.17 + position, 0.78, 1.9],
                    "rotation_deg": [0, 0, 22 * index],
                },
                "mesh.inset": {"face": index, "thickness": 0.015 * (index + 1)},
                "mesh.extrude": {"face": index, "distance": 0.03 * (index + 1)},
                "modifier.bevel": {"width": 0.015, "segments": index + 1},
            }[op]
            slots.append(values)
            reference.append({"tool": op, "args": dict(values, object="sample")})
        # Composition control: a second independently placed primitive must also survive each arm.
        control = [
            {"tool": CREATE, "args": {"id": "support", "shape": "cylinder"}},
            {
                "tool": TRANSFORM,
                "args": dict(IDENTITY, object="support", location=[2, 0, 0]),
            },
        ]
        samples.append(
            {
                "reference": reference + control,
                "previous": expand(previous, "sample", slots) + control,
                "candidate": expand(recipe, "sample", slots) + control,
            }
        )
    return samples


def experiment(recipe, previous, blender):
    if not sys.platform.startswith("linux") or not shutil.which("bwrap"):
        raise ValueError("Skill evaluation requires a Linux bubblewrap worker")
    executable = Path(blender).resolve(strict=True)
    if executable.name != "blender" or not (executable.parent / "4.5").is_dir():
        raise ValueError("Use a dedicated Blender 4.5 LTS portable distribution")
    samples = trials(recipe, previous)
    with tempfile.TemporaryDirectory(prefix="agama-skill-") as tmp:
        lab = Path(tmp)
        shutil.copyfile(ROOT / "scripts/skill_probe.py", lab / "probe.py")
        addon = lab / "agama_ai"
        addon.mkdir()
        for name in ("__init__.py", "modeling.py", "inspector.py", "contract.py"):
            shutil.copyfile(ROOT / "addon/agama_ai" / name, addon / name)
        # No credentials, repository, home, host devices, external network or writable host mount.
        command = [
            "prlimit",
            "--as=8589934592",
            "--cpu=45",
            "--fsize=16777216",
            "--nofile=512",
            "--",
        ]
        if os.getenv("AGAMA_LAB_SUDO") == "1":
            command += ["sudo", "-n", "--"]
        command += [
            "bwrap",
            "--unshare-all",
            "--die-with-parent",
            "--new-session",
            "--clearenv",
            "--cap-drop",
            "ALL",
            "--uid",
            "65534",
            "--gid",
            "65534",
            "--ro-bind",
            "/usr/lib",
            "/usr/lib",
            "--symlink",
            "usr/lib",
            "/lib",
        ]
        if Path("/usr/lib64").is_dir():
            command += [
                "--ro-bind",
                "/usr/lib64",
                "/usr/lib64",
                "--symlink",
                "usr/lib64",
                "/lib64",
            ]
        command += [
            "--ro-bind",
            str(executable.parent),
            "/blender",
            "--ro-bind",
            str(lab),
            "/lab",
            "--dev",
            "/dev",
            "--proc",
            "/proc",
            "--size",
            "100663296",
            "--tmpfs",
            "/tmp",
            "--remount-ro",
            "/",
            "--setenv",
            "HOME",
            "/tmp",
            "--setenv",
            "OMP_NUM_THREADS",
            "1",
            "--chdir",
            "/tmp",
            "/blender/blender",
            "-b",
            "-t",
            "1",
            "--offline-mode",
            "--factory-startup",
            "--disable-autoexec",
            "--python-exit-code",
            "1",
            "-P",
            "/lab/probe.py",
        ]
        lab.chmod(0o755)
        result = subprocess.run(
            command,
            input=json.dumps(samples),
            text=True,
            capture_output=True,
            timeout=60,
        )
        if result.returncode:
            raise ValueError(
                "Isolated Blender evaluation failed: " + (result.stderr + result.stdout)[-1000:]
            )
    marker = "AGAMA_SKILL_RESULT "
    output = json.loads(
        next(line[len(marker) :] for line in result.stdout.splitlines() if line.startswith(marker))
    )
    cases = output["cases"]
    passed = len(cases) == len(samples) and all(
        c["geometry"] and c["candidate_commands"] <= c["baseline_commands"] for c in cases
    )
    if recipe["optimize"] and not previous["optimize"]:
        passed = passed and any(c["candidate_commands"] < c["baseline_commands"] for c in cases)
    return dict(output, passed=passed, runtime=runtime(), candidate=signature(recipe), suite=1)

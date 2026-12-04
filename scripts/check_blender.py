"""Build, validate, install and test the ZIP in an isolated Blender profile."""

import argparse
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import tomllib
import zipfile

from planner_check import planning_server
from release_package import BETA_COMMIT, canonicalize, checksum_line

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "addon" / "agama_ai"


def check(
    blender,
    ui=False,
    planner=None,
    agent=None,
    vision=False,
    game=False,
    render=False,
    eevee=False,
    memory=False,
    skills=False,
    upgrade=False,
    organic=False,
    benchmark_smoke=False,
):
    executable = shutil.which(blender)
    if not executable:
        raise SystemExit(f"Cannot find Blender executable: {blender}")
    executable = str(Path(executable).resolve())
    manifest = tomllib.loads((SOURCE / "blender_manifest.toml").read_text(encoding="utf-8"))
    filename = f"{manifest['id']}-{manifest['version']}.zip"
    (ROOT / "dist").mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="agama-test-") as directory, planning_server(planner) as pairing:
        temp = Path(directory)
        env = {k: v for k, v in os.environ.items() if not k.startswith(("AGAMA_", "OPENAI_"))}
        env.update(pairing)
        for kind in ("resources", "extensions", "config", "scripts", "datafiles"):
            path = temp / kind
            path.mkdir()
            env["BLENDER_USER_" + kind.upper()] = str(path)
        scratch = temp / "scratch"
        scratch.mkdir()
        env.update({key: str(scratch) for key in ("TMP", "TEMP", "TMPDIR")})

        def run(*args, online=False, timeout=120, overrides=None):
            subprocess.run([executable, "--background", "--online-mode" if online else "--offline-mode",
                            *map(str, args)], check=True, env=env | (overrides or {}), cwd=temp, timeout=timeout)

        archive = temp / filename
        # Some Blender builds fall back to the real user profile if a path is missing.
        run("--factory-startup", "--python-exit-code", "1", "--python-expr",
            "import bpy, os; from pathlib import Path; "
            "assert all(Path(bpy.utils.user_resource(k)).resolve() == "
            "Path(os.environ['BLENDER_USER_' + k]).resolve() "
            "for k in ('CONFIG', 'EXTENSIONS', 'SCRIPTS'))")
        run("-c", "extension", "build", "--source-dir", SOURCE, "--output-filepath", archive)
        digest = canonicalize(archive, SOURCE, manifest["build"]["paths"])
        checksum = checksum_line(archive, digest)
        pin = ROOT / "release" / (filename + ".sha256")
        if pin.read_text(encoding="ascii") != checksum:
            raise RuntimeError("Release checksum differs from the reviewed package")
        run("-c", "extension", "validate", archive)
        run("-c", "extension", "install-file", "--repo", "user_default", "--enable", archive)
        run("--python-exit-code", "1", "--python", ROOT / "tests/blender_smoke.py")
        if benchmark_smoke:
            run("--python-exit-code", "1", "--python", ROOT / "tests/blender_benchmark.py", timeout=180)
            trace = temp / "denial-events.jsonl"
            with planning_server("live", module="research.modeling.server", overrides={
                "AGAMA_PROVIDER": "compatible", "AGAMA_MODEL": "denial-only", "AGAMA_BASE_URL": "http://127.0.0.1:9/v1",
                "AGAMA_INPUT_USD_PER_M": "1", "AGAMA_OUTPUT_USD_PER_M": "1", "AGAMA_PROVIDER_KEY": "",
                "AGAMA_BENCH_CAP": "0", "AGAMA_BENCH_TRACE": str(trace), "AGAMA_DATABASE_URL": "",
                "AGAMA_MEMORY_OWNER": "benchmark", "AGAMA_EXTRA_PAIRINGS": "{}",
            }) as local:
                run("--python-exit-code", "1", "--python", ROOT / "tests/blender_benchmark_denial.py",
                    online=True, timeout=180, overrides=local)
            if trace.exists() and trace.stat().st_size:
                raise AssertionError("Budget denial reached the provider")
        if organic:
            run("--python-exit-code", "1", "--python", ROOT / "tests/blender_organic.py")
            for name in ("organic-benchmark.json", "organic-glider.blend", "organic-studies.png"):
                shutil.copyfile(temp / name, ROOT / "dist" / name)
        if upgrade:
            # Use the immutable last beta from the local Git object store.
            old_source = temp / "old-source"
            old_zip = temp / "agama_ai-0.13.0.zip"
            git_zip = temp / "baseline-source.zip"
            subprocess.run(["git", "archive", "--format=zip", "-o", git_zip, BETA_COMMIT + ":addon/agama_ai"],
                           cwd=ROOT, check=True)
            with zipfile.ZipFile(git_zip) as source:
                source.extractall(old_source)
            run("-c", "extension", "build", "--source-dir", old_source, "--output-filepath", old_zip)
            run("-c", "extension", "install-file", "--repo", "user_default", "--enable", old_zip)
            run("--python-exit-code", "1", "--python", ROOT / "tests/blender_upgrade.py",
                overrides={"AGAMA_CHECK_VERSION": "0.13.0"})
            run("-c", "extension", "install-file", "--repo", "user_default", "--enable", archive)
            run("--python-exit-code", "1", "--python", ROOT / "tests/blender_upgrade.py",
                overrides={"AGAMA_CHECK_VERSION": manifest["version"]})
            run("-c", "extension", "install-file", "--repo", "user_default", "--enable", old_zip)
            run("--python-exit-code", "1", "--python", ROOT / "tests/blender_upgrade.py",
                overrides={"AGAMA_CHECK_VERSION": "0.13.0", "AGAMA_CHECK_ROLLBACK": "1"})
            run("-c", "extension", "install-file", "--repo", "user_default", "--enable", archive)
        if "AGAMA_TEST_APPROVAL_FILE" in os.environ and os.getenv("AGAMA_TEST_PRIVATE_DB") == "1":
            run("--python-exit-code", "1", "--python", ROOT / "tests/blender_account.py", online=True,
                overrides={k: os.environ[k] for k in ("AGAMA_TEST_APPROVAL_FILE", "AGAMA_ACCOUNT_PORT", "AGAMA_TEST_METERED")})
        if memory:
            if os.getenv("AGAMA_TEST_PRIVATE_DB") != "1":
                raise ValueError("Run scripts/check_memory.py with its disposable PostgreSQL database")
            with planning_server("demo") as memory_pairing:
                run(
                    "--python-exit-code",
                    "1",
                    "--python",
                    ROOT / "tests/blender_memory.py",
                    online=True,
                    timeout=240,
                    overrides=memory_pairing,
                )
            shutil.copyfile(temp / "memory-comparison.json", ROOT / "dist/memory-comparison.json")
        if skills:
            if os.getenv("AGAMA_TEST_PRIVATE_DB") != "1":
                raise ValueError("Run scripts/check_memory.py --skills in its disposable database")
            with planning_server("demo") as pairing:
                run("--python-exit-code", "1", "--python", ROOT / "tests/blender_skills.py", online=True,
                    overrides=pairing)
            shutil.copyfile(temp / "skill-assembly.json", ROOT / "dist/skill-assembly.json")
        if render:
            with planning_server("demo") as render_pairing:
                if eevee:
                    render_pairing["AGAMA_TEST_EEVEE"] = "1"
                run("--python-exit-code", "1", "--python", ROOT / "tests/blender_render.py",
                    online=True, timeout=540, overrides=render_pairing)
            for directory in (temp / "render acceptance").iterdir():
                report = json.loads((directory / "RenderReport.json").read_bytes())
                if report["options"]["frames"] == 1:
                    for artifact in ("Presentation.png", "Presentation.blend", "RenderReport.json"):
                        shutil.copyfile(directory / artifact, ROOT / "dist" / artifact)
                else:
                    shutil.make_archive(str(ROOT / "dist/turntable-example"), "zip", directory)
        if game:
            run("--python-exit-code", "1", "--python", ROOT / "tests" / "blender_game.py", timeout=420)
            reports = {}
            with zipfile.ZipFile(
                ROOT / "dist" / "game-ready-example.zip", "w", zipfile.ZIP_DEFLATED
            ) as output:
                for folder in (temp / "game acceptance").iterdir():
                    report = json.loads((folder / "GameReadyReport.json").read_text(encoding="utf-8"))
                    profile = report["profile"]
                    reports[profile] = report
                    for file in folder.rglob("*"):
                        if file.is_file():
                            output.write(file, Path(profile) / file.relative_to(folder))
            (ROOT / "dist/game-ready-example-report.json").write_text(
                json.dumps(reports, indent=2), encoding="utf-8"
            )
        if planner:
            run("--python-exit-code", "1", "--python", ROOT / "tests" / "blender_planning.py",
                online=True, timeout=210)
        if ui:
            subprocess.run([executable, "--online-mode" if planner == "demo" else "--offline-mode",
                            "-p", "40", "40", "1280", "800",
                            "--python-exit-code", "1", "--python", str(ROOT / "tests" / "blender_ui.py")],
                           check=True, env=env, cwd=temp, timeout=120)
            if not (temp / "ui-passed").exists():
                raise RuntimeError("Blender UI check failed")
            shutil.copyfile(temp / "viewport.png", ROOT / "dist" / "demo-viewport.png")
        if agent:
            with planning_server("demo" if agent == "brief" else "live") as agent_pairing:
                env.update(agent_pairing)
                if vision:
                    env["AGAMA_TEST_VISION"] = "1"
                run("--python-exit-code", "1", "--python", ROOT / "tests" / "blender_agent.py",
                    online=True, timeout=800 if agent == "live" else 120)
                shutil.copyfile(temp / "beta-benchmark.json", ROOT / "dist/beta-benchmark.json")
                if agent == "brief":
                    shutil.copyfile(temp / "diagnostic-sheet.png", ROOT / "dist/diagnostic-sheet.png")
            if agent == "brief":
                with planning_server("demo") as repair_pairing:
                    env.update(repair_pairing)
                    run("--python-exit-code", "1", "--python", ROOT / "tests" / "blender_quality.py", online=True)
                    shutil.copyfile(temp / "repair-probes.json", ROOT / "dist/repair-probes.json")
        shutil.copyfile(archive, ROOT / "dist" / filename)
        shutil.copyfile(pin, ROOT / "dist" / pin.name)
    print(f"Verified package: {ROOT / 'dist' / filename}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--blender", default="blender", help="Blender executable name or path")
    parser.add_argument("--ui", action="store_true", help="Also open a temporary window and verify Undo")
    parser.add_argument("--skills", action="store_true", help="Internal installed-ZIP skill composition check")
    parser.add_argument("--memory", action="store_true", help="Internal disposable PostgreSQL benchmark")
    parser.add_argument("--render", action="store_true", help="Create a prop and render a still and turntable")
    parser.add_argument("--eevee", action="store_true", help="Exercise EEVEE for the turntable in --render")
    parser.add_argument("--game", action="store_true", help="Prepare static assets, bake textures and reimport every game format")
    parser.add_argument("--planner", choices=("demo", "live"),
                        help="Test the backend over HTTP. Live sends three potentially billable prompts")
    parser.add_argument("--agent", choices=("brief", "live"),
                        help="Exercise iterative creation and refinement. Live submits four potentially billable tasks")
    parser.add_argument("--vision", action="store_true", help="Include a synthetic PNG in the first live agent task")
    parser.add_argument("--organic", action="store_true", help="Measure anatomy, contour, topology and posed cages")
    parser.add_argument("--upgrade", action="store_true", help="Upgrade the previous beta, roll back, and reopen candidate-created work")
    parser.add_argument("--benchmark-smoke", action="store_true", help="Calibrate independent evidence capture")
    args = parser.parse_args()
    if args.vision and args.agent != "live":
        parser.error("--vision requires --agent live")
    if args.eevee and not args.render:
        parser.error("--eevee requires --render")
    check(
        args.blender,
        args.ui,
        args.planner,
        args.agent,
        args.vision,
        args.game,
        args.render,
        args.eevee,
        args.memory,
        args.skills,
        args.upgrade,
        args.organic,
        args.benchmark_smoke,
    )

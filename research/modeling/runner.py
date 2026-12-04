"""Run one bounded benchmark task per invocation, against an explicitly configured model."""

from collections import Counter
from datetime import datetime, timezone
import hashlib
import json
import math
import os
from pathlib import Path
import secrets
import shutil
import subprocess
import tempfile
import tomllib
from unittest.mock import patch
from uuid import uuid4

from backend.settings import Settings
from scripts.planner_check import planning_server
from .catalog import SUITE, VERSION, VIEWS

ROOT = Path(__file__).resolve().parents[2]
FILES = ("asset.blend", *VIEWS, "technical.json", "operations.json", "provider.jsonl")


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def write(path, value):
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(value, indent=2, allow_nan=False), encoding="utf-8")
    tmp.replace(path)


def preflight(cap, memory):
    dsn = os.getenv("AGAMA_BENCHMARK_DATABASE_URL", "") if memory else ""
    if memory and not dsn:
        raise ValueError("Memory arm requires a dedicated reviewed benchmark database")
    overrides = {
        "AGAMA_DATABASE_URL": dsn,
        "AGAMA_MEMORY_OWNER": "benchmark",
        "AGAMA_EXTRA_PAIRINGS": "{}",
    }
    with patch.dict(os.environ, overrides | {"AGAMA_DEV_TOKEN": secrets.token_hex(24)}):
        cfg = Settings.from_env()
    if cfg.provider not in ("openai", "compatible"):
        raise ValueError(
            "Select and configure a real model endpoint; no benchmark was started"
        )
    local = cfg.base_url.startswith("http://")
    if not math.isfinite(cap) or not 0 <= cap <= 0.20 or (not local and cap == 0):
        raise ValueError("Enter an approved per-run estimate ceiling up to USD 0.20")
    if None in (cfg.input_rate, cfg.output_rate) or (
        not local and min(cfg.input_rate, cfg.output_rate) <= 0
    ):
        raise ValueError("Configure both model-specific token rates before running")
    return cfg, overrides


def summarize(path, cfg):
    events = [
        json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()
    ]
    count = Counter(e["event"] for e in events)
    replies = [e for e in events if e["event"] == "reply"]
    known = count["call"] == len(replies) and all(
        None not in (r["input_tokens"], r["output_tokens"]) for r in replies
    )
    inp = sum(r["input_tokens"] for r in replies) if known else None
    out = sum(r["output_tokens"] for r in replies) if known else None
    return dict(
        calls=count["call"],
        http_attempts=count["http_attempt"],
        provider_errors=count["interrupted"],
        validation_errors=count["validation_error"],
        input_tokens=inp,
        output_tokens=out,
        estimated_usd=(inp * cfg.input_rate + out * cfg.output_rate) / 1e6
        if known
        else None,
        reported_models=sorted({r["model"] for r in replies if r["model"]}),
        vision_replies=sum(e["kind"] == "vision" for e in replies),
        actual_usd=None,
    )


def run(args):
    cfg, overrides = preflight(args.cap_usd, args.memory)
    exe = shutil.which(args.blender)
    if not exe:
        raise ValueError("Blender executable not found")
    exe = str(Path(exe).resolve())
    manifest = tomllib.loads(
        (ROOT / "addon/agama_ai/blender_manifest.toml").read_text(encoding="utf-8")
    )
    archive = ROOT / "dist" / f"{manifest['id']}-{manifest['version']}.zip"
    if (
        not archive.is_file()
        or digest(archive)
        != (ROOT / "release" / (archive.name + ".sha256")).read_text().split()[0]
    ):
        raise ValueError(
            "Build and verify the pinned extension with scripts/check_blender.py first"
        )
    commit = subprocess.check_output(
        ["git", "rev-parse", "HEAD"], cwd=ROOT, text=True
    ).strip()
    if subprocess.check_output(
        ["git", "status", "--porcelain", "--untracked-files=normal"],
        cwd=ROOT,
        text=True,
    ).strip():
        raise ValueError(
            "Use a clean benchmark checkout so the source revision is reproducible"
        )
    folder = args.output.resolve() / "runs" / uuid4().hex
    folder.mkdir(parents=True)
    trace = folder / "provider.jsonl"
    trace.touch()
    record = dict(
        run=folder.name,
        case=args.case,
        suite=SUITE,
        protocol=VERSION,
        source=commit,
        package_sha256=digest(archive),
        configured_model=cfg.model,
        provider=cfg.provider,
        endpoint_sha256=hashlib.sha256(cfg.base_url.encode()).hexdigest(),
        input_rate=cfg.input_rate,
        output_rate=cfg.output_rate,
        cap_usd=args.cap_usd,
        repair=not args.no_repair,
        vision=args.vision,
        memory=args.memory,
        category=args.category,
        started=datetime.now(timezone.utc).isoformat(),
        status="started",
    )
    write(folder / "run.json", record)
    try:
        with tempfile.TemporaryDirectory(prefix="agama-evaluation-") as tmp:
            env = {
                k: v
                for k, v in os.environ.items()
                if k.upper()
                in {
                    "SYSTEMROOT",
                    "WINDIR",
                    "PATH",
                    "PATHEXT",
                    "HOME",
                    "USERPROFILE",
                    "APPDATA",
                    "LOCALAPPDATA",
                    "LANG",
                    "LC_ALL",
                    "SYSTEMDRIVE",
                    "COMSPEC",
                    "LD_LIBRARY_PATH",
                    "DYLD_LIBRARY_PATH",
                }
            }
            for kind in ("resources", "scripts", "extensions", "config", "datafiles"):
                path = Path(tmp) / kind
                path.mkdir()
                env["BLENDER_USER_" + kind.upper()] = str(path)
            env.update(dict.fromkeys(("TEMP", "TMP", "TMPDIR"), tmp))
            subprocess.run(
                [
                    exe,
                    "-b",
                    "--offline-mode",
                    "-c",
                    "extension",
                    "install-file",
                    "--repo",
                    "user_default",
                    "--enable",
                    str(archive),
                ],
                env=env,
                cwd=tmp,
                timeout=90,
                check=True,
            )
            with planning_server(
                "live",
                module="research.modeling.server",
                overrides=overrides
                | {
                    "AGAMA_BENCH_CAP": str(args.cap_usd),
                    "AGAMA_BENCH_TRACE": str(trace),
                },
            ) as pairing:
                subprocess.run(
                    [
                        exe,
                        "-b",
                        "--online-mode",
                        "--python-exit-code",
                        "1",
                        "--python",
                        str(ROOT / "research/modeling/blender_run.py"),
                        "--",
                        str(folder),
                    ],
                    env=env | pairing,
                    cwd=tmp,
                    timeout=480,
                    check=True,
                )
        tech = json.loads((folder / "technical.json").read_bytes())
        record.update(
            status="completed"
            if tech["outcome"] == "completed"
            and not tech["error"]
            and tech["triangles"]
            else "incomplete",
            blender=tech["blender"],
        )
        if any(not (folder / name).is_file() for name in FILES):
            raise ValueError("Evidence files missing")
    except BaseException as exc:
        record.update(status="interrupted", failure=type(exc).__name__)
        raise
    finally:
        record["artifacts"] = {
            name: digest(folder / name) for name in FILES if (folder / name).is_file()
        }
        record["meter"] = summarize(trace, cfg)
        write(folder / "run.json", record)
    return folder

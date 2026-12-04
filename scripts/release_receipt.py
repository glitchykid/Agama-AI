"""Bind a checksum-verified local candidate to a clean source revision. No publication."""

from hashlib import file_digest
import json
from pathlib import Path
import subprocess
import tomllib

ROOT = Path(__file__).resolve().parents[1]


def git(*args):
    return subprocess.check_output(["git", *args], cwd=ROOT, text=True).strip()


def main():
    if git("status", "--porcelain"):
        raise SystemExit(
            "Commit and review the candidate before creating the source receipt"
        )
    manifest = tomllib.loads(
        (ROOT / "addon/agama_ai/blender_manifest.toml").read_text(encoding="utf-8")
    )
    version = manifest["version"]
    if "-rc." not in version:
        raise SystemExit("This procedure is for release candidates only")
    package = ROOT / "dist" / f"{manifest['id']}-{version}.zip"
    with package.open("rb") as stream:
        digest = file_digest(stream, "sha256").hexdigest()
    expected = f"{digest}  {package.name}\n"
    for checksum in (
        ROOT / "release" / (package.name + ".sha256"),
        package.with_suffix(".zip.sha256"),
    ):
        if checksum.read_text(encoding="ascii") != expected:
            raise SystemExit("Package identity mismatch")
    receipt = {
        "component": manifest["id"],
        "version": version,
        "source_commit": git("rev-parse", "HEAD"),
        "filename": package.name,
        "bytes": package.stat().st_size,
        "sha256": digest,
        "channel": "internal-candidate",
        "commercial_launch": "on-hold",
    }
    text = json.dumps(receipt, indent=2) + "\n"
    package.with_suffix(".receipt.json").write_text(text, encoding="utf-8")
    print(text, end="")


if __name__ == "__main__":
    main()

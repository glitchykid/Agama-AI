"""Produce identical installable extension bytes from Blender's verified source archive."""

from hashlib import sha256
from pathlib import Path
from zipfile import ZIP_STORED, ZipFile, ZipInfo


BETA_COMMIT = "6375d00d076ae51a1b83282c3d8371dd20c46a1c74e280786e351dace27acaa2"


def canonicalize(archive, source, paths):
    expected = sorted([*paths, "blender_manifest.toml"])
    if "LICENSE" not in expected or len(expected) != len(set(expected)):
        raise ValueError("Invalid source inventory")
    canonical = archive.with_suffix(".canonical")
    with ZipFile(archive) as built, ZipFile(canonical, "w") as output:
        if sorted(built.namelist()) != expected or built.testzip():
            raise ValueError("Extension package does not match the manifest")
        for name in expected:
            if Path(name).name != name or not (
                name == "LICENSE" or name.endswith((".py", ".toml"))
            ):
                raise ValueError("Review the packaging policy for this new asset type")
            data = built.read(name).replace(b"\r\n", b"\n")
            if data != (source / name).read_bytes().replace(b"\r\n", b"\n"):
                raise ValueError(f"Extension source mismatch: {name}")
            data.decode("utf-8")
            entry = ZipInfo(name, date_time=(1980, 1, 1, 0, 0, 0))
            entry.create_system = 3
            entry.external_attr = 0o100644 << 16
            output.writestr(entry, data, compress_type=ZIP_STORED)
    canonical.replace(archive)
    return sha256(archive.read_bytes()).hexdigest()


def checksum_line(archive, digest):
    return f"{digest}  {archive.name}\n"


if __name__ == "__main__":
    import argparse
    import shutil
    from tempfile import TemporaryDirectory
    import tomllib

    parser = argparse.ArgumentParser(
        description="Print a proposed checksum from a Blender-built ZIP for review"
    )
    parser.add_argument("archive", type=Path)
    args = parser.parse_args()
    source = Path(__file__).resolve().parents[1] / "addon/agama_ai"
    manifest = tomllib.loads(
        (source / "blender_manifest.toml").read_text(encoding="utf-8")
    )
    with TemporaryDirectory() as folder:
        archive = Path(folder) / f"{manifest['id']}-{manifest['version']}.zip"
        shutil.copyfile(args.archive, archive)
        print(
            checksum_line(
                archive, canonicalize(archive, source, manifest["build"]["paths"])
            ),
            end="",
        )

"""Package identity must survive checkout line endings and reject unreviewed source."""

from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from zipfile import ZipFile

from scripts.release_package import canonicalize


class CandidateTests(unittest.TestCase):
    def test_repeatable_bytes_and_inventory(self):
        with TemporaryDirectory() as tmp:
            source = Path(tmp)
            paths = ["LICENSE", "sample.py"]
            names = paths + ["blender_manifest.toml"]
            digests = []
            for index, newline in enumerate((b"\n", b"\r\n")):
                archive = source / f"build{index}.zip"
                with ZipFile(archive, "w") as package:
                    for name in (names if index else reversed(names)):
                        (source / name).write_bytes(name.encode() + newline)
                        package.write(source / name, name)
                digests.append(canonicalize(archive, source, paths))
            self.assertEqual(digests[0], digests[1])
            (source / "sample.py").write_text("changed")
            with self.assertRaisesRegex(ValueError, "source mismatch"):
                canonicalize(archive, source, paths)
            with ZipFile(archive, "a") as package:
                package.writestr("extra.txt", "not in manifest")
            with self.assertRaisesRegex(ValueError, "does not match"):
                canonicalize(archive, source, paths)

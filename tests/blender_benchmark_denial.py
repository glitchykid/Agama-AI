"""Exercise the real v2 benchmark driver with a pre-call budget denial; no generation is requested upstream."""

import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from research.modeling import blender_run, catalog

folder = Path.cwd() / "denial"
folder.mkdir()
catalog.CASES["calibration"] = dict(
    prompt="Make a calibration block.", axis="z", extent=1, tolerance=0.1
)
blender_run.write(
    folder,
    "run.json",
    dict(case="calibration", vision=False, repair=True, memory=False, category="other"),
)
blender_run.run(folder)
tech = json.loads((folder / "technical.json").read_bytes())
ops = json.loads((folder / "operations.json").read_bytes())
assert not tech["triangles"] and not tech["extent_check"]["passed"] and tech["error"], (
    tech
)
assert ops[-1]["status"] == "failed" and ops[-1]["error"] == "cost_budget", ops
assert tech["usage"]["input_tokens"] == 0 and (folder / "asset.blend").is_file()
print(
    "Budget denial reached the installed live operator, with no HTTP provider call or generated geometry."
)

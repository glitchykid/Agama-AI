"""Developer actions for the isolated Linux acceptance run on fresh, synthetic Blender evidence."""

import json
import os
from pathlib import Path
import sys
from unittest.mock import patch

from backend.skill_lab import trials

from backend.experience import Store
from backend.skill_registry import Registry

assert os.environ["AGAMA_TEST_PRIVATE_DB"] == "1"
store = Store(os.environ["AGAMA_DATABASE_URL"])
owner = "benchmark"
registry = Registry(store)
sources = []
for entry in store.records(owner):
    row = store.records(owner, entry["task"])
    if (
        row["category"] == "display"
        and not row["evidence"]["retrieved"]
        and set(row["strategy"]["measured_unit_extents"]) == {"cube", "cylinder"}
    ):
        sources.append(row)
assert len(sources) == 2 and not registry.discover(owner)
for row in sources:
    store.rate(owner, row["task"], 5, row["revision"])
    store.grant_skills(owner, row["task"], True)
refs = registry.discover(owner)
assert len(refs) == 2 and not registry.discover(owner)
results = []
for ref in refs:
    first = registry.evaluate(owner, ref, sys.argv[1])
    assert first["passed"] and first["against"] is None
    registry.publish(owner, ref, "acceptance fixture")
    second = registry.optimize(owner, ref)

    def displaced(recipe, previous):
        cases = trials(recipe, previous)
        # Fault injection affects only the candidate arm. Keep its operation count unchanged.
        transform = next(c for c in cases[1]["candidate"] if c["tool"] == "object.transform")
        transform["args"]["location"] = [7, 7, 7]
        return cases

    with patch("backend.skill_lab.trials", side_effect=displaced):
        regression = registry.evaluate(owner, second, sys.argv[1])
    assert not regression["passed"] and not regression["cases"][1]["geometry"]
    try:
        registry.publish(owner, second, "acceptance fixture")
    except ValueError:
        pass
    else:
        raise AssertionError("Geometric regression was published")
    improved = registry.evaluate(owner, second, sys.argv[1])
    assert improved["passed"] and improved["against"] == ref
    registry.publish(owner, second, "acceptance fixture")
    results.append(dict(original=ref, optimized=second, before=first, rejected=regression, after=improved))
# Exercise both the restored and optimized revisions during a single held-out request.
assert registry.rollback(owner, results[0]["optimized"], "acceptance fixture") == refs[0]
path = Path("dist/skill-comparison.json")
path.write_text(json.dumps(results, indent=2), encoding="utf-8")
print(
    "ISOLATED SKILL REVISION COMPARISONS PASSED",
    [(r["original"], r["optimized"]) for r in results],
)

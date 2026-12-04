"""Paired, family-weighted benchmarks for a read-only repair recommender."""

from collections import defaultdict
import math
from statistics import mean

from .dataset import TOOLS, packed, require

SYSTEM = (
    "Recommend the next repair tool sequence for a measured Blender checkpoint. Return only a JSON "
    "array with one to eight tool names. A repeated tool denotes another operation. Allowed tools: "
    + ", ".join(TOOLS)
    + ". The provided strategies are fallible."
)


def rule(x):
    defects = {row[0] for row in x["defects"]}
    if "missing" in defects:
        return ["primitive.create", "object.transform"]
    if defects & {
        "loose_vertices",
        "degenerate_faces",
        "inconsistent_winding_edges",
        "non_manifold_interior",
    }:
        return ["mesh.clean"]
    if "proportions" in defects or any(m.startswith(("size_", "center_")) for m in defects):
        return ["object.transform"]
    if "symmetry" in defects:
        return ["mesh.fit_mirror"]
    if "triangle_budget" in defects:
        return ["modifier.decimate"]
    return ["object.measure"]


def neighbor(x, training):
    def tokens(state):
        return {tuple(d) for d in state["defects"]} | {
            ("category", state["category"]),
            ("previous", *state["previous"]),
        }

    query = tokens(x)

    def distance(row):
        other = tokens(row["input"])
        return (-len(query & other) / len(query | other), row["id"])

    closest = min(training, key=distance, default=None)
    return closest["answer"] if closest else rule(x)


def messages(x, training, assisted=True):
    prompt = {"measurements": x}
    if assisted:
        prompt.update(rule_suggestion=rule(x), retrieved_suggestion=neighbor(x, training))
    return [{"role": "system", "content": SYSTEM}, {"role": "user", "content": packed(prompt).decode()}]


def score(rows, predictions):
    families, categories = defaultdict(list), defaultdict(list)
    require(len(rows) == len(predictions) and rows, "Incomplete benchmark coverage")
    invalid = 0
    for row, answer in zip(rows, predictions):
        valid = type(answer) is list and 1 <= len(answer) <= 8 and all(t in TOOLS for t in answer)
        ok = int(valid and answer == row["answer"])
        invalid += not valid
        families[row["family"]].append(ok)
        categories[row["input"]["category"]].append(ok)
    return {
        "accuracy": mean(mean(v) for v in families.values()),
        "invalid": invalid,
        "families": {f: mean(v) for f, v in families.items()},
        "categories": {k: mean(v) for k, v in categories.items()},
    }


def controls(rows, training):
    return {
        "rules": score(rows, [rule(r["input"]) for r in rows]),
        "retrieval": score(rows, [neighbor(r["input"], training) for r in rows]),
    }


def need(baselines):
    best = max(baselines.values(), key=lambda s: s["accuracy"])
    return best["accuracy"] <= 0.90 and sum(v < 1 for v in best["families"].values()) >= 2


def compare(candidate, baselines):
    results = {}
    for name, base in baselines.items():
        differences = [v - base["families"][k] for k, v in candidate["families"].items()]
        wins, losses = sum(x > 0 for x in differences), sum(x < 0 for x in differences)
        n = wins + losses
        # One-sided exact sign test over independent asset families. Ties provide no evidence.
        p = sum(math.comb(n, k) for k in range(wins, n + 1)) / 2**n if n else 1.0
        gain = candidate["accuracy"] - base["accuracy"]
        regressions = [k for k, v in candidate["categories"].items() if v < base["categories"][k]]
        results[name] = dict(
            gain=gain,
            wins=wins,
            losses=losses,
            p=p,
            regressions=regressions,
            passed=gain >= 0.05 and p <= 0.05 and not regressions and candidate["invalid"] == 0,
        )
    return results

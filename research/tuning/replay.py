"""Blinded worksheets and paired physical acceptance on the original held-out assets."""

from collections import defaultdict
import hashlib
import json
from statistics import mean

from .dataset import digest, hash_id, read, require


def pairs(rows, baseline, candidate, run):
    require(len(rows) == len(baseline) == len(candidate), "Missing replay recommendations")
    sheet, key = [], {}
    for row, b, c in zip(rows, baseline, candidate):
        id = row["id"]
        flip = int(digest([run, id])[:2], 16) % 2
        key[id] = "A" if flip else "B"
        sheet.append(dict(id=id, family=row["family"], A=c if flip else b, B=b if flip else c))
    return sheet, key


def verify(sheet, key, results, receipt_dir):
    require(type(results) is list and len(results) == len(sheet) > 0, "Incomplete paired replay")
    by_id = {r["id"]: r for r in results}

    def ok(result):
        return int(result["accepted"] and result["open_checks"] == 0)

    families = defaultdict(list)
    for case in sheet:
        row = by_id[case["id"]]
        receipt = read(receipt_dir / hash_id(row["receipt"]), 2_000_000)
        require(hashlib.sha256(receipt).hexdigest() == row["receipt"], "Changed replay evidence")
        evidence = json.loads(receipt)
        require(
            evidence["case"] == digest(case)
            and evidence["A"] == row["A"]
            and evidence["B"] == row["B"]
            and evidence["matched_scene_and_budget"] is True
            and evidence["independent_review"] is True,
            "Replay evidence must bind both arms to the same scene and limits",
        )
        require(
            case["A"] != case["B"] or row["A"] == row["B"], "Identical advice has conflicting replay outcomes"
        )
        for arm in ("A", "B"):
            score = row[arm]
            require(
                type(score["open_checks"]) is int
                and score["open_checks"] >= 0
                and type(score["accepted"]) is bool
                and type(score["calls"]) is int
                and 1 <= score["calls"] <= 8,
                "Invalid replay measurement",
            )
        c = row[key[case["id"]]]
        b = row["A" if key[case["id"]] == "B" else "B"]
        require(ok(c) >= ok(b) and c["open_checks"] <= b["open_checks"], "Measured modeling regression")
        families[case["family"]].append((ok(c) - ok(b), b["calls"] - c["calls"] if ok(c) and ok(b) else 0))
    deltas = [(mean(s for s, _ in rows), mean(k for _, k in rows)) for rows in families.values()]
    require(
        len(deltas) >= 16
        and (mean(s for s, _ in deltas) >= 0.05 or mean(k for _, k in deltas) >= 0.25)
        and all(k >= 0 for _, k in deltas)
        and sum(s > 0 or k > 0 for s, k in deltas) >= 5,
        "Independent Blender replay has insufficient practical improvement",
    )
    return {
        "families": len(deltas),
        "completion_gain": mean(s for s, _ in deltas),
        "calls_saved": mean(k for _, k in deltas),
    }

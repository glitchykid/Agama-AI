"""Build de-identified, grouped repair-policy snapshots from explicitly released exports."""

from collections import Counter, defaultdict
import hashlib
import json
import math
from pathlib import Path
import re

from contracts.v2 import agent_contract as ac, quality
from contracts.v2.revision import TOOL_VERSION

VERSION = 1
TOOLS = (
    "mesh.clean",
    "mesh.fit_mirror",
    "object.transform",
    "modifier.decimate",
    "primitive.create",
    "modifier.bevel",
    "object.measure",
)
METRICS = set(quality.HEALTH) | {
    "missing",
    "proportions",
    "symmetry",
    "base_shape",
    "contacts",
    "unchecked_contacts",
    "triangle_budget",
    *(f"{kind}_{axis}" for kind in ("size", "center") for axis in "xyz"),
}
CATEGORIES = ("furniture", "display", "lighting", "vessel", "mechanical", "other")
SPLITS = ("train", "validation", "test")


def require(value, message):
    if not value:
        raise ValueError(message)


def packed(value):
    return json.dumps(value, sort_keys=True, allow_nan=False, separators=(",", ":")).encode()


def digest(value):
    return hashlib.sha256(packed(value)).hexdigest()


def hash_id(value):
    require(type(value) is str and re.fullmatch("[a-f0-9]{64}", value), "Expected a SHA-256 identifier")
    return value


def read(path, limit):
    require(path.is_file() and path.stat().st_size <= limit, "Missing or oversized input")
    with path.open("rb") as stream:
        data = stream.read(limit + 1)
    require(len(data) <= limit, "Oversized input")
    return data


def content(vault, folder, key, limit):
    path = vault / folder / hash_id(key)
    require(path.resolve().is_relative_to((vault / folder).resolve()), "Invalid source location")
    data = read(path, limit)
    require(hashlib.sha256(data).hexdigest() == key, "Source or approval digest mismatch")
    return data


def split_for(family):
    bucket = int(digest(["agama-repair-split-v1", hash_id(family)])[:8], 16) % 100
    return "train" if bucket < 65 else "validation" if bucket < 80 else "test"


def features(category, before, previous):
    require(
        category in CATEGORIES and type(before) is dict and 0 < len(before) <= 256, "Unsupported repair state"
    )
    counts = Counter()
    for field, residual in before.items():
        _, sep, metric = field.rpartition("/")
        require(
            sep
            and metric in METRICS
            and type(residual) in (float, int)
            and math.isfinite(residual)
            and residual > 0,
            "Unknown evidence metric",
        )
        counts[(metric, "small" if residual <= 1 else "medium" if residual <= 8 else "large")] += 1
    require(
        type(previous) is list and len(previous) <= 4 and all(t in TOOLS for t in previous),
        "Invalid tool history",
    )
    return {
        "category": category,
        "defects": [[m, b, min(n, 3)] for (m, b), n in sorted(counts.items())],
        "previous": previous,
    }


def sequence(commands):
    require(type(commands) is list and 1 <= len(commands) <= ac.MAX_BATCH, "Invalid commands")
    result = []
    for cmd in commands:
        ac.wire.fields(cmd, ("tool", "args"))
        tool, args = cmd["tool"], cmd["args"]
        require(tool in TOOLS, "Unsupported repair tool")
        schema = ac.TOOLS[tool]
        ac.wire.fields(args, schema)
        for key, check in schema.items():
            check(args[key])
        result.append(tool)
    require(len(result) <= 8, "Sequence outside experiment scope")
    return result


def examples(item):
    require(
        item["eligible"] is True
        and type(item["rating"]) is int
        and 4 <= item["rating"] <= 5
        and item["versions"]["tools"] == TOOL_VERSION
        and item["versions"]["contract"] == 2,
        "Ineligible experience or incompatible tools",
    )
    e = item["evidence"]
    require(
        e["status"] == "completed"
        and not e["error"]
        and e["residuals"] == {}
        and e["request_check"] in ("supported", "brief_verified"),
        "Unconfirmed outcome",
    )
    require(
        not (e["visual"] or {}).get("advisory")
        and not (e["visual"] or {}).get("measured")
        and (e["front_iou"] is None or quality.MIN_FRONT_IOU <= e["front_iou"] <= 1),
        "Unresolved visual evidence",
    )
    targets, final = e["targets"], e["final_measurements"]
    ac.validate_targets(targets)
    ac.observations(final)
    require(all("health" in row for row in final), "Missing technical inspection")
    require(
        targets and not quality.assess(targets, final, item["budget"]) and not ac.deviations(targets, final),
        "Final geometry failed independent checks",
    )
    trace = e["trace"]
    require(
        type(trace) is list
        and 0 < len(trace) <= ac.MAX_ROUNDS
        and any(s["stage"] == "detail" for s in trace),
        "Incomplete trace",
    )
    rows, previous = [], []
    allowed_ids = {t["id"] for t in targets}
    retained = None
    for step in trace:
        require(
            step["stage"] in ("repair", "detail", "blockout")
            and (retained is None or retained == step["before"]),
            "Discontinuous trace",
        )
        retained = step["after"]
        require(not step["error"], "Episode contains a failed operation")
        tools = sequence(step["commands"])
        for cmd in step["commands"]:
            require(
                all(v in allowed_ids for k, v in cmd["args"].items() if k in ("object", "source", "id")),
                "Command outside reviewed targets",
            )
        if step["stage"] == "repair":
            before, after = step["before"], step["after"]
            x = features(item["category"], before, previous)
            require(
                type(after) is dict
                and all(
                    k in before and type(v) in (float, int) and math.isfinite(v) and 0 < v <= before[k]
                    for k, v in after.items()
                )
                and any(after.get(k, 0) < v for k, v in before.items()),
                "Repair did not improve",
            )
            rows.append({"input": x, "answer": tools})
        previous = tools[-4:]
    require(rows and retained == {}, "No verified repair or outstanding final residuals")
    return rows


def regression_cases():
    return json.loads(read(Path(__file__).with_name("repair-regressions.json"), 32768))["rows"]


def build(vault: Path):
    ledger = json.loads(read(vault / "grants.json", 2_000_000))
    ac.wire.fields(ledger, ("version", "grants"))
    require(
        ledger["version"] == 1 and type(ledger["grants"]) is list and len(ledger["grants"]) <= 4096,
        "Invalid training release ledger",
    )
    reserved_defects = {digest(r["input"]["defects"]) for r in regression_cases()}
    by_input, sources, seen = defaultdict(list), [], set()
    counts = Counter()
    lineages = {}
    for grant in ledger["grants"]:
        ac.wire.fields(
            grant, ("source", "family", "origin", "license", "training", "reviewed", "withdrawn", "approval")
        )
        source = hash_id(grant["source"])
        require(source not in seen, "Duplicate or conflicting grant for a source")
        seen.add(source)
        if grant["withdrawn"] is not False or grant["training"] is not True or grant["reviewed"] is not True:
            counts["not_authorized"] += 1
            continue
        if (grant["origin"], grant["license"]) not in (
            ("project", "project-owned"),
            ("contributor", "explicit-training-grant"),
        ):
            counts["rights_unconfirmed"] += 1
            continue
        family = hash_id(grant["family"])
        # The curator's rights and independent replay records stay in the private vault.
        proof = json.loads(content(vault, "approvals", grant["approval"], 65536))
        require(
            proof["source"] == source
            and proof["family"] == family
            and proof["purpose"] == "repair-policy-training-v1"
            and proof["license"] == grant["license"]
            and proof["origin"] == grant["origin"]
            and proof["independent_blender_replay"] is True
            and proof["human_reviewed"] is True
            and proof["training_rights_verified"] is True
            and proof["separate_opt_in"] is True
            and bool(hash_id(proof["rights_receipt"]))
            and bool(hash_id(proof["replay_receipt"])),
            "Unbound or incomplete independent review",
        )
        for receipt in ("rights_receipt", "replay_receipt"):
            require(
                bool(content(vault, "receipts", proof[receipt], 2_000_000)), "Missing supporting evidence"
            )
        raw = content(vault, "exports", source, 2_000_000)
        try:
            item = json.loads(raw)
            rows = examples(item)
            require(re.fullmatch("[0-9a-f]{32}", item["task"]), "Invalid episode identity")
        except (KeyError, TypeError, ValueError, AttributeError, OverflowError):
            counts["failed_quality_or_out_of_scope"] += 1
            continue
        require(
            lineages.setdefault(item["task"], family) == family, "Related revisions require a common family"
        )
        sources.append([source, family, grant["approval"]])
        for row in rows:
            if digest(row["input"]["defects"]) in reserved_defects:
                counts["reserved_regression"] += 1
                continue
            by_input[digest(row["input"])].append((family, row))
    splits = {key: [] for key in SPLITS}
    for key, entries in sorted(by_input.items()):
        families = {f for f, _ in entries}
        labels = {tuple(r["answer"]) for _, r in entries}
        if len(labels) > 1 or len({split_for(f) for f in families}) > 1:
            counts["ambiguous_or_cross_split"] += len(entries)
            continue
        family, row = min(entries, key=lambda entry: entry[0])
        splits[split_for(family)].append(dict(row, id=key, family=family))
        counts["duplicates"] += len(entries) - 1
    data = dict(schema=VERSION, tools=TOOL_VERSION, provenance=sorted(sources), splits=splits)
    return dict(data, id=digest(data), filter_counts=dict(counts))


def inventory(data):
    return {
        k: {"rows": len(rows), "families": len({r["family"] for r in rows})}
        for k, rows in data["splits"].items()
    }


def ready(data):
    return all(inventory(data)[s]["families"] >= n for s, n in zip(SPLITS, (24, 8, 16)))


def load_snapshot(work, key):
    data = json.loads(read(work / "datasets" / (hash_id(key) + ".json"), 64_000_000))
    require(
        digest({k: data[k] for k in ("schema", "tools", "provenance", "splits")}) == key
        and data["id"] == key
        and data["tools"] == TOOL_VERSION,
        "Incompatible or corrupt dataset",
    )
    return data

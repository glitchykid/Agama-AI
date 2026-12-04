"""Private command-line research lab. The serving API does not import this package."""

import argparse
import json
from pathlib import Path
import sqlite3

from . import dataset as ds, evaluation, experiment, model, registry


def state_input(path):
    x = json.loads(ds.read(path, 4096))
    ds.ac.wire.fields(x, ("category", "defects", "previous"))
    ds.require(
        x["category"] in ds.CATEGORIES and type(x["defects"]) is list and 1 <= len(x["defects"]) <= 64,
        "Invalid shadow measurements",
    )
    for row in x["defects"]:
        ds.require(
            type(row) is list
            and len(row) == 3
            and row[0] in ds.METRICS
            and row[1] in ("small", "medium", "large")
            and type(row[2]) is int
            and 1 <= row[2] <= 3,
            "Unsupported defect",
        )
    ds.require(
        type(x["previous"]) is list and len(x["previous"]) <= 4 and all(t in ds.TOOLS for t in x["previous"]),
        "Unsupported history",
    )
    return x


def audit(file):
    doc = json.loads(ds.read(file, 65536))
    ds.require(
        doc["provider"] == "deterministic-brief" and doc["probes"], "Expected real fixture replay report"
    )
    results = []
    observed = []
    for p in doc["probes"]:
        x = ds.features("other", p["before"], [])
        observed.append(dict(fixture=p["fixture"], input=x, answer=p["sequence"]))
        results.append(
            dict(
                fixture=p["fixture"],
                tools=p["sequence"],
                rule_matches=evaluation.rule(x) == p["sequence"],
                remaining=p["remaining"],
                repairs=p["repairs"],
            )
        )
    ds.require(
        observed == ds.regression_cases() and all(p["remaining"] == 0 for p in results),
        "Independent Blender replay differs from the frozen regression suite",
    )
    return dict(
        blender=doc["blender"],
        provider=doc["provider"],
        probes=results,
        inference="technical controls only; these replays do not establish a need for weight changes",
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--work", type=Path, default=Path(".cache/tuning"))
    parser.add_argument("--vault", type=Path, default=Path("research/tuning/empty"))
    sub = parser.add_subparsers(dest="cmd", required=True)
    for name in ("build", "list"):
        sub.add_parser(name)
    sub.add_parser("rollback").add_argument(
        "--to-base",
        action="store_true",
        help="Disconnect all shadow adapters even when the vault is unavailable",
    )
    run = sub.add_parser("experiment")
    run.add_argument("--base", type=Path)
    run.add_argument("--order", type=Path)
    check = sub.add_parser("audit")
    check.add_argument("probes", type=Path)
    hashes = sub.add_parser("fingerprint")
    hashes.add_argument("base", type=Path)
    activate = sub.add_parser("activate")
    activate.add_argument("version")
    activate.add_argument("approval", type=Path)
    query = sub.add_parser("shadow")
    query.add_argument("base", type=Path)
    query.add_argument("base_digest")
    query.add_argument("input", type=Path)
    args = parser.parse_args()
    if args.cmd == "audit":
        result = audit(args.probes)
    elif args.cmd == "fingerprint":
        result = model.fingerprint(args.base)
    elif args.cmd == "experiment":
        result = experiment.start(args.work, args.vault, args.base, args.order)
    elif args.cmd == "rollback" and args.to_base:
        result = {"shadow": registry.rollback(args.work)}
    elif args.cmd == "list":
        with registry.transaction(args.work) as db:
            result = dict(
                active=registry.active(db),
                versions=[
                    {"id": key, **json.loads(m)}
                    for key, m in db.execute("SELECT id,manifest FROM models ORDER BY rowid")
                ],
                history=db.execute("SELECT seq,action,model,prior FROM events ORDER BY seq").fetchall(),
            )
    else:
        data = ds.build(args.vault)
        if args.cmd == "build":
            path = experiment.snapshot(args.work, data)
            result = dict(
                dataset=data["id"],
                inventory=ds.inventory(data),
                ready=ds.ready(data),
                filter_counts=data["filter_counts"],
                snapshot=str(path),
            )
        elif args.cmd == "activate":
            registry.promote(args.work, args.version, data, args.approval)
            result = {"shadow": args.version}
        elif args.cmd == "rollback":
            result = {"shadow": registry.rollback(args.work, data)}
        else:
            # A stale deployment fails closed even when its adapter files remain on disk.
            x = state_input(args.input)
            m, path = registry.resolve(args.work, data)
            ds.require(
                model.fingerprint(args.base) == ds.hash_id(args.base_digest)
                and (not m or m["base"] == args.base_digest),
                "Shadow base model mismatch",
            )
            net, tok = model.load_base(args.base, "cpu")
            if m:
                net = model.load_adapter(net, path)
                data = ds.load_snapshot(args.work, m["dataset"])
            result = {"scope": "shadow-only", "sequence": model.predict(net, tok, x, data["splits"]["train"])}
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, KeyError, sqlite3.Error) as error:
        raise SystemExit(str(error)) from None

"""Offline side-by-side evidence and independent artist assessments."""

from html import escape
import json
import math
import re
from uuid import uuid4

from .catalog import ART, CASES, SUITE, VIEWS
from .runner import FILES, digest


def read(path):
    return json.loads(path.read_bytes())


def verified(folder, record):
    return (
        record.get("suite") == SUITE
        and folder.name == record.get("run")
        and all(
            (folder / name).is_file()
            and digest(folder / name) == record.get("artifacts", {}).get(name)
            for name in FILES
        )
    )


def form(folder):
    record = read(folder / "run.json")
    if not verified(folder, record) or not read(folder / "technical.json")["triangles"]:
        raise ValueError("An intact run with actual geometry is required")
    case = CASES[record["case"]]
    return dict(
        run=record["run"],
        suite=SUITE,
        asset_sha256=record["artifacts"]["asset.blend"],
        reviewer="",
        independent=False,
        observations={
            s: {"verdict": "", "evidence": ""}
            for s in [
                *case["objective"],
                *case["artistic"],
                "Overall request fit",
                f"Fitness for {case['workflow']} workflow",
                "Topology and editability",
            ]
        },
        scores={s: None for s in ART},
        summary="",
    )


def validate_review(value, template):
    def note(s):
        return isinstance(s, str) and 0 < len(s.strip()) <= 1500

    if (
        set(value) != set(template)
        or any(value[key] != template[key] for key in ("run", "suite", "asset_sha256"))
        or value["independent"] is not True
        or not note(value["reviewer"])
        or not note(value["summary"])
        or not isinstance(value["scores"], dict)
        or set(value["scores"]) != set(ART)
        or any(type(n) is not int or not 1 <= n <= 5 for n in value["scores"].values())
        or not isinstance(value["observations"], dict)
        or set(value["observations"]) != set(template["observations"])
    ):
        raise ValueError("Incomplete independent review or incorrect evidence identity")
    for item in value["observations"].values():
        if (
            not isinstance(item, dict)
            or set(item) != {"verdict", "evidence"}
            or item["verdict"] not in ("pass", "fail", "uncertain")
            or not note(item["evidence"])
        ):
            raise ValueError(
                "Every criterion needs a verdict and specific supporting evidence"
            )


def review(folder, response):
    template = form(folder)
    if response is None:
        return json.dumps(template, indent=2)
    assessment = read(response)
    validate_review(assessment, template)
    dest = folder / ("review-" + uuid4().hex + ".json")
    with dest.open("x", encoding="utf-8") as out:
        json.dump(assessment, out, indent=2)
    return str(dest)


def reconcile(folder, actual_usd, receipt):
    record = read(folder / "run.json")
    if (
        folder.name != record["run"]
        or record.get("suite") != SUITE
        or record["status"] == "started"
        or not math.isfinite(actual_usd)
        or actual_usd < 0
        or not receipt.is_file()
        or receipt.stat().st_size == 0
    ):
        raise ValueError(
            "A concluded run, finite amount and provider receipt are required"
        )
    evidence = dict(
        run=record["run"], actual_usd=actual_usd, receipt_sha256=digest(receipt)
    )
    with (folder / "billing.json").open("x", encoding="utf-8") as out:
        json.dump(evidence, out, indent=2)
    return folder / "billing.json"


def comparison(a, b):
    controls = (
        "case",
        "suite",
        "package_sha256",
        "source",
        "blender",
        "cap_usd",
        "category",
    )
    if any(a.get(k) != b.get(k) for k in controls) or a["suite"] != SUITE:
        return None

    def model(r):
        return (
            r["provider"],
            r["configured_model"],
            r["endpoint_sha256"],
            r["meter"]["reported_models"],
            r["input_rate"],
            r["output_rate"],
        )

    diffs = [k for k in ("vision", "repair", "memory") if a[k] != b[k]]
    if model(a) != model(b):
        diffs.append("model / tariff")
    return diffs[0] if len(diffs) == 1 else None


def html(output):
    output.mkdir(parents=True, exist_ok=True)
    entries = {key: [] for key in CASES}
    for folder in sorted((output / "runs").glob("*")):
        if (
            re.fullmatch(r"[a-f0-9]{32}", folder.name)
            and (folder / "run.json").is_file()
        ):
            record = read(folder / "run.json")
            if record.get("case") in entries:
                entries[record["case"]].append((folder, record))

    def esc(x):
        return escape(str(x), quote=True)

    def pretty(x):
        return "<pre>" + esc(json.dumps(x, indent=2, ensure_ascii=False)) + "</pre>"

    sections = []
    for case in CASES.values():
        runs = entries[case["id"]]
        blocks = []
        eligible = []
        for folder, r in runs:
            path = "runs/" + folder.name + "/"
            title = esc(r.get("configured_model", "unknown")) + " · " + esc(r["status"])
            block = f"<article><h4>{title}</h4><small>{folder.name}</small>"
            block += pretty(
                {
                    k: r.get(k)
                    for k in (
                        "vision",
                        "repair",
                        "memory",
                        "cap_usd",
                        "meter",
                        "failure",
                    )
                    if k in r
                }
            )
            if (folder / "billing.json").is_file():
                receipt = read(folder / "billing.json")
                if receipt.get("run") == folder.name:
                    block += "<p>Operator-reconciled provider charge</p>" + pretty(
                        receipt
                    )
            if verified(folder, r):
                tech = read(folder / "technical.json")
                if tech["triangles"]:
                    block += "".join(
                        f'<a href="{path}{name}"><img loading="lazy" src="{path}{name}" alt="{esc(name[:-4])} view"></a>'
                        for name in VIEWS
                    )
                    if (
                        r.get("blender")
                        and r["meter"]["reported_models"]
                        and (
                            not r["vision"]
                            or (r["meter"]["vision_replies"] and tech["visual_review"])
                        )
                        and (
                            not r["memory"]
                            or (tech.get("memory") or {}).get("sources", 0) > 0
                        )
                    ):
                        eligible.append(r)
                else:
                    block += "<p>No generated surface in the retained scene.</p>"
                block += pretty(
                    {
                        k: tech.get(k)
                        for k in (
                            "seconds",
                            "triangles",
                            "extent_check",
                            "applied_repairs",
                            "execution_errors",
                            "error",
                            "assessment",
                        )
                    }
                )
                for name in (
                    "asset.blend",
                    "technical.json",
                    "operations.json",
                    "provider.jsonl",
                    "run.json",
                ):
                    block += f' <a href="{path}{name}">{name}</a>'
                reviews = []
                for file in sorted(folder.glob("review-*.json")):
                    try:
                        value = read(file)
                        validate_review(value, form(folder))
                    except (ValueError, KeyError, TypeError):
                        continue
                    reviews.append(value)
                block += (
                    "<details><summary>Independent artist reviews</summary>"
                    + pretty(reviews)
                    + "</details>"
                    if reviews
                    else "<p>Independent artist review pending.</p>"
                )
            else:
                block += (
                    "<p>Evidence incomplete or changed. Excluded from comparisons.</p>"
                )
            blocks.append(block + "</article>")

        def criteria(rows):
            return "<ul>" + "".join("<li>" + esc(s) + "</li>" for s in rows) + "</ul>"

        pairs = [
            f"{a['run'][:8]} / {b['run'][:8]} — {axis}"
            for i, a in enumerate(eligible)
            for b in eligible[i + 1 :]
            if (axis := comparison(a, b))
        ]
        sections.append(
            f'<section id="{case["id"]}"><h2>Level {case["level"]} · {esc(case["title"])}</h2>'
            + f"<p>{esc(case['prompt'])}</p><details><summary>Independent rubric · {case['workflow']}</summary>"
            + f"<h3>Technical</h3><p>World {case['axis'].upper()} extent {case['extent']} m ±10%.</p>"
            + criteria(case["objective"])
            + "<h3>Art direction</h3>"
            + criteria(case["artistic"])
            + "</details>"
            + (
                '<div class="compare">' + "".join(blocks) + "</div>"
                if runs
                else "<p>Not run.</p>"
            )
            + (
                "<p>Single-factor comparisons with retained geometry</p>"
                + criteria(pairs)
                if pairs
                else ""
            )
            + "</section>"
        )
    count = sum(map(len, entries.values()))
    nav = " · ".join(
        f'<a href="#{c["id"]}">{esc(c["title"])}</a>' for c in CASES.values()
    )
    document = """<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width">
<title>Agama AI modeling benchmark</title><style>
body{font:16px/1.5 system-ui;background:#10171b;color:#edf1ed;margin:2rem auto;max-width:85rem;padding:0 1rem}
a{color:#90dfcf}section{border-top:1px solid #526168;padding:1rem 0}.compare{display:flex;overflow-x:auto;gap:1rem}
article{min-width:min(27rem,84vw);flex:1;background:#20292f;padding:.8rem}img{width:32%;height:auto}
pre{white-space:pre-wrap;overflow-wrap:anywhere}summary{cursor:pointer}small{overflow-wrap:anywhere}</style>
<main><h1>Professional Modeling Benchmark</h1>"""
    dest = output / "index.html"
    dest.write_text(
        document
        + f"<p>{count} registered attempts across {len(CASES)} briefs. Completion records the agent's stopping condition. Artistic quality requires an independent review.</p><nav>{nav}</nav>"
        + "".join(sections)
        + "</main></html>",
        encoding="utf-8",
    )
    return dest

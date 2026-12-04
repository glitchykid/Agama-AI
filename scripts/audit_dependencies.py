"""Query OSV for the exact Python and web lockfile versions. Sends only package coordinates."""

import json
from pathlib import Path
import re
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parents[1]


def packages():
    for line in (ROOT / "backend/requirements.txt").read_text().splitlines():
        if not line.strip() or line.startswith("#"):
            continue
        name, version = line.split(";")[0].strip().split("==")
        yield "PyPI", name.split("[")[0], version
        if name == "psycopg[binary]":
            yield "PyPI", "psycopg-binary", version
    lock = (
        (ROOT / "web/pnpm-lock.yaml")
        .read_text()
        .split("\npackages:\n")[1]
        .split("\nsnapshots:\n")[0]
    )
    for key in re.findall(r"^  (\S.*):$", lock, re.M):
        name, version = key.strip("'").rsplit("@", 1)
        yield "npm", name, version


def main():
    coords = list(packages())
    queries = [
        {"package": {"name": name, "ecosystem": eco}, "version": version}
        for eco, name, version in coords
    ]
    request = Request(
        "https://api.osv.dev/v1/querybatch",
        data=json.dumps({"queries": queries}).encode(),
        headers={"Content-Type": "application/json"},
    )
    with urlopen(request, timeout=45) as response:
        results = json.load(response)["results"]
    findings = []
    for coord, row in zip(coords, results, strict=True):
        if row.get("next_page_token"):
            raise RuntimeError(
                "Incomplete advisory results; inspect this package separately"
            )
        if row.get("vulns"):
            findings.append([*coord, sorted(v["id"] for v in row["vulns"])])
    print(json.dumps({"coordinates": len(coords), "findings": findings}, indent=2))
    return bool(findings)


if __name__ == "__main__":
    raise SystemExit(main())

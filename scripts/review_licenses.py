"""Check the RC dependency inventory, or refresh declarations from the exact releases."""

import argparse
from concurrent.futures import ThreadPoolExecutor
import csv
import json
from pathlib import Path
import sys
from urllib.parse import quote
from urllib.request import urlopen

from audit_dependencies import packages

INVENTORY = Path(__file__).resolve().parents[1] / "release/dependency-licenses.csv"
FIELDS = ["ecosystem", "package", "version", "declared_license", "metadata"]


def registry_url(ecosystem, name, version):
    if ecosystem == "PyPI":
        return f"https://pypi.org/pypi/{quote(name)}/{quote(version)}/json"
    return f"https://registry.npmjs.org/{quote(name, safe='')}/{quote(version)}"


def lookup(coord):
    eco, name, version = coord
    url = registry_url(*coord)
    with urlopen(url, timeout=25) as response:
        record = json.load(response)
    if eco == "PyPI":
        info = record["info"]
        classifiers = [
            c.split(" :: ")[-1]
            for c in info["classifiers"]
            if c.startswith("License ::")
        ]
        declared = info.get("license_expression")
        if not declared:
            license_text = (info.get("license") or "").strip()
            declared = (
                license_text
                if license_text and len(license_text) < 100
                else " / ".join(classifiers)
            )
    else:
        info = record
        declared = info.get("license")
        if isinstance(declared, dict):
            declared = declared.get("type")
    if info["version"] != version:
        raise ValueError(f"Unexpected release for {name}")
    return [*coord, declared or "Review package notices", url]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--refresh",
        action="store_true",
        help="Fetch publisher declarations and write the review CSV",
    )
    args = parser.parse_args()
    coords = sorted(packages())
    if args.refresh:
        with ThreadPoolExecutor(max_workers=6) as workers:
            rows = list(workers.map(lookup, coords))
        with INVENTORY.open("w", newline="", encoding="utf-8") as output:
            writer = csv.writer(output, lineterminator="\n")
            writer.writerow(FIELDS)
            writer.writerows(rows)
    with INVENTORY.open(encoding="utf-8", newline="") as stream:
        reader = csv.DictReader(stream)
        if reader.fieldnames != FIELDS:
            sys.exit("Unexpected license inventory format")
        rows = list(reader)
    if [(r["ecosystem"], r["package"], r["version"]) for r in rows] != coords:
        sys.exit("Review the inventory against the current lockfiles")
    for row, coord in zip(rows, coords, strict=True):
        if not row["declared_license"] or row["metadata"] != registry_url(*coord):
            sys.exit("Incomplete license inventory")
    print(f"License metadata inventory covers {len(rows)} pinned packages")


if __name__ == "__main__":
    main()

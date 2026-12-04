"""Stage exact, independently reviewed bytes and print a proposed grant for the private ledger."""

import argparse
import hashlib
import json
from pathlib import Path

from .dataset import hash_id, packed, read, require


def stage(vault, export, proof_file, rights, replay):
    reviewed = read(proof_file, 65536)
    proof = json.loads(reviewed)
    files = (
        ("receipts", rights, "rights_receipt"),
        ("receipts", replay, "replay_receipt"),
        ("exports", export, "source"),
    )
    blobs = []
    for folder, path, field in files:
        raw = read(path, 2_000_000)
        key = hashlib.sha256(raw).hexdigest()
        require(key == proof[field], "Review does not identify the supplied " + field)
        blobs.append((folder, key, raw))
    require(
        proof["purpose"] == "repair-policy-training-v1"
        and proof["human_reviewed"] is True
        and proof["independent_blender_replay"] is True
        and proof["training_rights_verified"] is True
        and proof["separate_opt_in"] is True,
        "Review is incomplete",
    )
    require(
        (proof["origin"], proof["license"])
        in (("project", "project-owned"), ("contributor", "explicit-training-grant")),
        "Unsupported source rights",
    )
    family = hash_id(proof["family"])
    approval = hashlib.sha256(reviewed).hexdigest()
    blobs.append(("approvals", approval, reviewed))
    for folder, key, raw in blobs:
        location = vault / folder / key
        location.parent.mkdir(exist_ok=True, parents=True)
        try:
            with location.open("xb") as file:
                file.write(raw)
        except FileExistsError:
            require(read(location, 2_000_000) == raw, "Conflicting private intake file")
    return dict(
        source=proof["source"],
        family=family,
        origin=proof["origin"],
        license=proof["license"],
        training=True,
        reviewed=True,
        withdrawn=False,
        approval=approval,
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for arg in ("vault", "export", "review", "rights", "replay"):
        parser.add_argument(arg, type=Path)
    args = parser.parse_args()
    print(packed(stage(args.vault, args.export, args.review, args.rights, args.replay)).decode())

"""Private experiment registry. Only shadow inference consults its release pointer."""

from contextlib import closing, contextmanager
import json
from pathlib import Path
import sqlite3

from .dataset import digest, hash_id, load_snapshot, packed, read, require
from .model import fingerprint
from . import replay


@contextmanager
def transaction(work):
    work.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(work / "registry.sqlite", timeout=15)) as db:
        db.executescript("""
            CREATE TABLE IF NOT EXISTS models (id TEXT PRIMARY KEY, manifest BLOB NOT NULL);
            CREATE TABLE IF NOT EXISTS events (seq INTEGER PRIMARY KEY, action TEXT NOT NULL,
                model TEXT, prior TEXT, approval TEXT);
            CREATE TABLE IF NOT EXISTS heldout (id TEXT PRIMARY KEY, run TEXT NOT NULL);
        """)
        db.execute("BEGIN IMMEDIATE")
        with db:
            yield db


def fresh_test(work, rows):
    with transaction(work) as db:
        spent = {r[0] for r in db.execute("SELECT id FROM heldout")}
    return [r for r in rows if r["family"] not in spent]


def claim_test(work, data, run):
    with transaction(work) as db:
        # Rebuilding a dataset or changing one family cannot license peeking at the others again.
        for family in sorted({r["family"] for r in data["splits"]["test"]}):
            db.execute("INSERT INTO heldout VALUES (?,?)", (family, run))


def register(work, manifest):
    key = digest(manifest)
    with transaction(work) as db:
        db.execute("INSERT OR IGNORE INTO models VALUES (?,?)", (key, packed(manifest)))
    return key


def active(db):
    row = db.execute("SELECT model FROM events ORDER BY seq DESC LIMIT 1").fetchone()
    return row[0] if row else None


def checked(db, work, key, data):
    row = db.execute("SELECT manifest FROM models WHERE id=?", (hash_id(key),)).fetchone()
    require(row, "Unknown model version")
    m = json.loads(row[0])
    require(
        digest(m) == key and m["qualified"] is True,
        "Version is unqualified or training permissions/data have changed",
    )
    if m["dataset"] != data["id"]:
        old = load_snapshot(work, m["dataset"])
        require(
            set(map(tuple, old["provenance"])) <= set(map(tuple, data["provenance"])),
            "Training grants were withdrawn or revised",
        )
        for split in old["splits"]:
            current = {digest(r) for r in data["splits"][split]}
            require(
                all(digest(r) in current for r in old["splits"][split]),
                "Prior evidence is no longer eligible",
            )
    path = work / "runs" / m["run"] / "adapter"
    require(fingerprint(path, True) == m["adapter"], "Adapter fingerprint changed")
    return m, path


def promote(work, key, data, approval):
    packet = json.loads(read(approval, 65536))
    require(
        packet["model"] == key
        and packet["target"] == "private-shadow"
        and packet["operator_approved"] is True
        and packet["independent_regression_review"] is True,
        "A version-bound operator approval is required",
    )
    with transaction(work) as db:
        m, path = checked(db, work, key, data)
        require(packet["dataset"] == m["dataset"], "Approval dataset mismatch")
        sheet = json.loads(read(path.parent / "replay-pairs.json", 16_000_000))
        blind = json.loads(read(path.parent / "replay-key.json", 4_000_000))
        require(digest([sheet, blind]) == m["worksheet"], "Blinded replay worksheet changed")
        record = read(approval.parent / hash_id(packet["results_digest"]), 8_000_000)
        results = json.loads(record)
        require(digest(results) == packet["results_digest"], "Changed replay results")
        replay.verify(sheet, blind, results, approval.parent / "receipts")
        prior = active(db)
        require(prior != key, "Already active")
        db.execute(
            "INSERT INTO events(action,model,prior,approval) VALUES ('activate',?,?,?)",
            (key, prior, digest(packet)),
        )


def rollback(work, data=None):
    with transaction(work) as db:
        cur = active(db)
        require(cur is not None, "Already using the base model")
        stack = []
        for action, model in db.execute("SELECT action,model FROM events ORDER BY seq"):
            if action == "activate":
                stack.append(model)
            elif model is None:
                stack.clear()
            else:
                stack.pop()
        prior = stack[-2] if len(stack) > 1 and data is not None else None
        if prior:
            try:
                checked(db, work, prior, data)
            except (ValueError, OSError):
                prior = None
        db.execute("INSERT INTO events(action,model,prior) VALUES ('rollback',?,?)", (prior, cur))
        return prior


def resolve(work, data):
    with transaction(work) as db:
        key = active(db)
        if key is not None:
            return checked(db, work, key, data)
    return None, Path()

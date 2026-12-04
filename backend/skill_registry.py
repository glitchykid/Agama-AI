"""Private skill revisions. Management calls are available only to the local database operator."""

import argparse
from collections import defaultdict
from datetime import datetime, timezone
import json
import os
import subprocess
from uuid import uuid4

from psycopg.types.json import Jsonb

from .experience import MemoryLimit, Store, TOOL_VERSION, signature, versions
from .skill_lab import experiment, runtime
from .skills import TRANSFORM, discover, validate


def lock(conn, owner):
    conn.execute("SELECT pg_advisory_xact_lock(hashtextextended(%s, 8))", (owner,))


def revision(conn, owner, ref):
    row = conn.execute(
        """SELECT family,version,recipe,sources,evaluation,active,approved_by,runtime
                          FROM agama_skill WHERE owner=%s AND id=%s""",
        (owner, ref),
    ).fetchone()
    if not row:
        raise KeyError("Unknown private skill")
    return dict(
        zip(
            (
                "family",
                "version",
                "recipe",
                "sources",
                "evaluation",
                "active",
                "approved_by",
                "runtime",
            ),
            row,
        )
    )


def current(conn, owner, family):
    row = conn.execute(
        "SELECT id FROM agama_skill WHERE owner=%s AND family=%s AND active",
        (owner, family),
    ).fetchone()
    return row[0] if row else None


def event(conn, owner, ref, action, reviewer, **details):
    if not isinstance(reviewer, str) or not 1 <= len(reviewer.strip()) <= 80:
        raise ValueError("Specify a reviewer")
    entry = {
        "action": action,
        "reviewer": reviewer,
        "at": datetime.now(timezone.utc).isoformat(),
    }
    entry.update(details)
    conn.execute(
        """UPDATE agama_skill SET history=(CASE WHEN jsonb_array_length(history)>=64
                    THEN history - 0 ELSE history END) || %s WHERE owner=%s AND id=%s""",
        (Jsonb([entry]), owner, ref),
    )


class Registry:
    def __init__(self, store):
        self.store = store

    def discover(self, owner):
        found = defaultdict(list)
        refs = []
        with self.store.transaction(owner) as conn:
            lock(conn, owner)
            # Stream bounded private episodes. Repetition within one task counts once.
            with conn.cursor(name="approved_skill_traces") as cursor:
                cursor.itersize = 2
                cursor.execute(
                    """SELECT task,category,compatibility,evidence->'evidence'->'trace'
                    FROM agama_episode WHERE owner=%s AND eligible AND rating>=4 AND skill_consent
                    AND evidence->'versions'->>'tools'=%s ORDER BY task""",
                    (owner, TOOL_VERSION),
                )
                for task, category, compat, trace in cursor:
                    for shape, ops in discover(trace or []):
                        ids = found[category, compat, shape, ops]
                        if len(ids) < 2:
                            ids.append(task)
            count = conn.execute("SELECT count(*) FROM agama_skill WHERE owner=%s", (owner,)).fetchone()[0]
            for (category, compat, shape, ops), sources in sorted(found.items()):
                if count + len(refs) >= 96:
                    break
                if len(sources) < 2:
                    continue
                family = signature([category, compat, shape, ops, runtime()])
                recipe = dict(schema=1, shape=shape, operations=list(ops), optimize=False)
                validate(recipe)
                row = conn.execute(
                    """INSERT INTO agama_skill
                    (owner,family,version,category,compatibility,recipe,sources,runtime)
                    VALUES (%s,%s,1,%s,%s,%s,%s,%s) ON CONFLICT DO NOTHING RETURNING id""",
                    (
                        owner,
                        family,
                        category,
                        compat,
                        Jsonb(recipe),
                        sources,
                        runtime(),
                    ),
                ).fetchone()
                if row:
                    refs.append(row[0])
        return refs

    def optimize(self, owner, ref):
        with self.store.transaction(owner) as conn:
            lock(conn, owner)
            item = revision(conn, owner, ref)
            ops = item["recipe"]["operations"]
            if (
                not item["active"]
                or item["recipe"]["optimize"]
                or item["runtime"] != runtime()
                or not (ops[1] == TRANSFORM or any(a == b == TRANSFORM for a, b in zip(ops, ops[1:])))
            ):
                raise ValueError("No supported optimization for this revision")
            candidate = Jsonb(dict(item["recipe"], optimize=True))
            existing = conn.execute(
                """SELECT id FROM agama_skill WHERE owner=%s AND family=%s
                                    AND recipe=%s AND approved_by IS NULL""",
                (owner, item["family"], candidate),
            ).fetchone()
            if existing:
                return existing[0]
            if (
                conn.execute("SELECT count(*) FROM agama_skill WHERE owner=%s", (owner,)).fetchone()[0]
                >= 192
            ):
                raise MemoryLimit("Private skill registry is full")
            new_version = conn.execute(
                "SELECT max(version)+1 FROM agama_skill WHERE owner=%s AND family=%s",
                (owner, item["family"]),
            ).fetchone()[0]
            return conn.execute(
                """INSERT INTO agama_skill
                (owner,family,version,category,compatibility,recipe,sources,runtime)
                SELECT owner,family,%s,category,compatibility,%s,sources,runtime FROM agama_skill
                WHERE owner=%s AND id=%s RETURNING id""",
                (new_version, candidate, owner, ref),
            ).fetchone()[0]

    def evaluate(self, owner, ref, blender):
        attempt = uuid4().hex
        with self.store.transaction(owner) as conn:
            lock(conn, owner)
            item = revision(conn, owner, ref)
            base = current(conn, owner, item["family"])
            if item["approved_by"] or item["runtime"] != runtime():
                raise ValueError("Evaluate a current, unpublished revision")
            previous = (
                revision(conn, owner, base)["recipe"] if base else dict(item["recipe"], optimize=False)
            )
            conn.execute(
                "UPDATE agama_skill SET evaluation=%s WHERE owner=%s AND id=%s",
                (Jsonb({"attempt": attempt, "passed": False}), owner, ref),
            )
        try:
            report = experiment(item["recipe"], previous, blender)
        except (OSError, ValueError, TimeoutError, subprocess.SubprocessError) as exc:
            with self.store.transaction(owner) as conn:
                lock(conn, owner)
                event(conn, owner, ref, "evaluation_error", "skill lab", attempt=attempt, against=base)
            raise ValueError(str(exc)) from exc
        report.update(against=base, at=datetime.now(timezone.utc).isoformat())
        with self.store.transaction(owner) as conn:
            lock(conn, owner)
            saved = revision(conn, owner, ref)
            if (
                saved["evaluation"].get("attempt") != attempt
                or saved["approved_by"]
                or current(conn, owner, item["family"]) != base
            ):
                raise ValueError("Active revision changed during evaluation")
            conn.execute(
                "UPDATE agama_skill SET evaluation=%s WHERE owner=%s AND id=%s",
                (Jsonb(report), owner, ref),
            )
            event(
                conn,
                owner,
                ref,
                "evaluation",
                "skill lab",
                passed=report["passed"],
                against=base,
                runtime=report["runtime"],
                result_digest=signature(report),
                comparison=[
                    (case["geometry"], case["baseline_commands"], case["candidate_commands"])
                    for case in report.get("cases", [])
                ],
            )
        return report

    def publish(self, owner, ref, reviewer):
        with self.store.transaction(owner) as conn:
            lock(conn, owner)
            item = revision(conn, owner, ref)
            report = item["evaluation"] or {}
            if (
                item["approved_by"]
                or not report.get("passed")
                or report["runtime"] != runtime()
                or report["candidate"] != signature(item["recipe"])
                or current(conn, owner, item["family"]) != report["against"]
            ):
                raise ValueError("A passing evaluation against the current baseline is required")
            base = report["against"]
            if base:
                conn.execute(
                    "UPDATE agama_skill SET active=false WHERE owner=%s AND id=%s",
                    (owner, base),
                )
            event(conn, owner, ref, "publish", reviewer)
            conn.execute(
                "UPDATE agama_skill SET approved_by=%s, active=true WHERE owner=%s AND id=%s",
                (reviewer, owner, ref),
            )

    def rollback(self, owner, ref, reviewer):
        with self.store.transaction(owner) as conn:
            lock(conn, owner)
            item = revision(conn, owner, ref)
            if not item["active"]:
                raise ValueError("Expected the currently active revision")
            base = item["evaluation"]["against"]
            event(conn, owner, ref, "rollback", reviewer)
            conn.execute(
                "UPDATE agama_skill SET active=false WHERE owner=%s AND id=%s",
                (owner, ref),
            )
            if base:
                prior = revision(conn, owner, base)
                if not prior["approved_by"] or prior["runtime"] != runtime():
                    raise ValueError("Could not restore a compatible approved revision")
                conn.execute(
                    "UPDATE agama_skill SET active=true WHERE owner=%s AND id=%s",
                    (owner, base),
                )
                event(conn, owner, base, "restored", reviewer)
        return base

    def catalog(self, owner, category, cfg, editing, budget):
        with self.store.transaction(owner) as conn:
            rows = conn.execute(
                """SELECT id,recipe,sources FROM agama_skill WHERE owner=%s AND category=%s
                AND compatibility=%s AND runtime=%s AND active ORDER BY id LIMIT 12""",
                (
                    owner,
                    category,
                    signature([versions(cfg), editing, budget]),
                    runtime(),
                ),
            ).fetchall()
            return {f"s{ref}": (recipe, sources) for ref, recipe, sources in rows}

    def inspect(self, owner):
        with self.store.transaction(owner) as conn:
            rows = conn.execute(
                """SELECT id,version,category,recipe,sources,evaluation,active,approved_by,history
                                  FROM agama_skill WHERE owner=%s ORDER BY id""",
                (owner,),
            ).fetchall()
            return [
                dict(
                    zip(
                        (
                            "id",
                            "version",
                            "category",
                            "recipe",
                            "sources",
                            "evaluation",
                            "active",
                            "approved_by",
                            "history",
                        ),
                        row,
                    )
                )
                for row in rows
            ]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--owner", required=True)
    commands = parser.add_subparsers(dest="action", required=True)
    for action in ("discover", "list", "optimize", "evaluate", "publish", "rollback"):
        cmd = commands.add_parser(action)
        if action not in ("list", "discover"):
            cmd.add_argument("ref", type=int)
        if action == "evaluate":
            cmd.add_argument("--blender", required=True)
        if action in ("publish", "rollback"):
            cmd.add_argument("--reviewer", required=True)
    args = parser.parse_args()
    registry = Registry(Store(os.environ["AGAMA_DATABASE_URL"]))
    method = registry.inspect if args.action == "list" else getattr(registry, args.action)
    extra = [getattr(args, k) for k in ("ref", "blender", "reviewer") if hasattr(args, k)]
    print(json.dumps(method(args.owner, *extra), indent=2))


if __name__ == "__main__":
    main()

"""Private, versioned strategy evidence. Only structured summaries enter a new planner context."""

from contextlib import contextmanager
import hashlib
import json
import math
import os
from pathlib import Path
import statistics

import psycopg
from psycopg.types.json import Jsonb

from contracts.v2 import quality
from contracts.v2.agent_contract import deviations

CATEGORIES = ("furniture", "display", "lighting", "vessel", "mechanical", "other")
VERSION = 1
ROOT = Path(__file__).resolve().parents[1]
TOOL_VERSION = hashlib.sha256(
    b"".join(
        (ROOT / name).read_bytes().replace(b"\r\n", b"\n")
        for name in (
            "contracts/v1/contract.py",
            "contracts/v2/agent_contract.py",
            "contracts/v2/quality.py",
        )
    )
).hexdigest()


def signature(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def versions(cfg):
    return {
        "experience": VERSION,
        "tools": TOOL_VERSION,
        "contract": 2,
        "blender_tools": "0.8/v2",
        "adapter": 1,
        "provider": cfg.provider,
        "model": cfg.model,
        "endpoint_id": signature(cfg.base_url),
        "planner": 1,
    }


def checkpoint(job, action, rows, error):
    """Record issued arguments alongside the measured effects of this particular execution."""
    before = quality.assess(job.targets, job.observation, job.triangle_budget)
    after = quality.assess(job.targets, rows, job.triangle_budget)
    units = {}
    if not error and action["stage"] == "blockout":
        created = {
            c["args"]["id"]: c["args"]["shape"] for c in action["commands"] if c["tool"] == "primitive.create"
        }
        edited = {c["args"].get("object") for c in action["commands"] if c["tool"].startswith("mesh.")}
        for row in rows:
            shape = row.get("primitive_profile")
            if (
                shape in ("cube", "cylinder")
                and created.get(row["id"]) == shape
                and row["id"] not in edited
                and not row["modified"]
                and not any(row["rotation"])
                and all(n > 0 for n in row["scale"])
                and not any(row.get("health", {}).values())
            ):
                factor = [round(n / s, 5) for n, s in zip(row["size"], row["scale"])]
                if all(math.isfinite(f) and 0.001 <= f <= 1000 for f in factor):
                    units.setdefault(shape, []).append(factor)
    return {
        "stage": action["stage"],
        "plan": action["steps"],
        "commands": action["commands"],
        "error": error,
        "before": before,
        "after": after,
        "unit_measurements": units,
    }


def episode(job, cfg, key):
    stages, samples = [], {}
    for step in job.trace:
        if step["error"]:
            continue
        for shape, vectors in step["unit_measurements"].items():
            samples.setdefault(shape, []).extend(vectors)
        fixed = sorted({k.split("/")[-1] for k in step["before"].keys() - step["after"].keys()})
        tools = list(dict.fromkeys(c["tool"] for c in step["commands"]))
        stages.append({"stage": step["stage"], "tools": tools, "resolved": fixed})
    units = {}
    for shape, vectors in samples.items():
        axes = list(zip(*vectors))
        if all(max(v) - min(v) <= 0.001 * min(v) for v in axes):
            units[shape] = [statistics.median(v) for v in axes]
    strategy = {"stages": stages, "measured_unit_extents": units}
    residuals = quality.assess(job.targets, job.observation, job.triangle_budget)
    eligible = bool(
        job.state == "completed"
        and job.quality_requested
        and job.detailed
        and job.targets
        and any(s["stage"] == "detail" and not s["error"] for s in job.trace)
        and not residuals
        and not deviations(job.targets, job.observation)
        and job.request_check in ("supported", "brief_verified")
        and job.usage_known
        and (job.fit is None or job.fit >= quality.MIN_FRONT_IOU)
        and not (job.review or {}).get("advisory")
        and not (job.review or {}).get("measured")
    )
    return {
        "task": key,
        "category": job.category,
        "editing": job.editing,
        "budget": job.triangle_budget,
        "versions": versions(cfg),
        "strategy": strategy,
        "eligible": eligible,
        "evidence": {
            "status": job.state,
            "error": job.error,
            "targets": job.targets,
            "trace": job.trace,
            "planner_history": job.history,
            "residuals": residuals,
            "request_check": job.request_check,
            "request_evidence": job.request_evidence,
            "visual": job.review,
            "front_iou": job.fit,
            "final_measurements": job.observation,
            "usage": job.snapshot(key, cfg)["usage"],
            "retrieved": job.sources,
            "skill_applications": job.skill_applications,
            "reported_models": sorted(job.reported_models),
        },
    }


class MemoryLimit(ValueError):
    pass


class Store:
    def __init__(self, dsn):
        self.dsn = dsn

    @contextmanager
    def transaction(self, owner=None):
        with psycopg.connect(self.dsn, connect_timeout=4, options="-c statement_timeout=4000") as conn:
            if conn.execute(
                "SELECT rolsuper OR rolbypassrls FROM pg_roles WHERE rolname=current_user"
            ).fetchone()[0]:
                raise ValueError("Experience storage requires an ordinary PostgreSQL role")
            if owner is not None:
                if owner.startswith("acct:") and not conn.execute(
                    "SELECT id FROM auth_user WHERE id=%s FOR KEY SHARE", (int(owner[5:]),)
                ).fetchone():
                    raise ValueError("Account no longer exists")
                conn.execute("SELECT set_config('agama.owner', %s, true)", (owner,))
            yield conn

    def migrate(self):
        with self.transaction() as conn:
            for name in ("experience_v1.sql", "skills_v1.sql"):
                conn.execute(Path(__file__).with_name(name).read_text(encoding="utf-8"))

    def has_task(self, owner, key):
        with self.transaction(owner) as conn:
            return (
                conn.execute(
                    "SELECT 1 FROM agama_episode WHERE owner=%s AND task=%s", (owner, key)
                ).fetchone()
                is not None
            )

    def put(self, owner, item):
        with self.transaction(owner) as conn:
            conn.execute("SELECT pg_advisory_xact_lock(hashtextextended(%s, 8))", (owner,))
            if conn.execute(
                "SELECT 1 FROM agama_episode WHERE owner=%s AND task=%s",
                (owner, item["task"]),
            ).fetchone():
                return
            if (
                conn.execute("SELECT count(*) FROM agama_episode WHERE owner=%s", (owner,)).fetchone()[0]
                >= 512
            ):
                raise MemoryLimit("Private library is full")
            strategy_key = signature(item["strategy"])
            conn.execute(
                """INSERT INTO agama_strategy(owner,strategy_key,strategy) VALUES (%s,%s,%s)
                             ON CONFLICT (owner,strategy_key) DO NOTHING""",
                (owner, strategy_key, Jsonb(item["strategy"])),
            )
            conn.execute(
                """INSERT INTO agama_episode
                (owner, task, category, compatibility, strategy_key, evidence, eligible)
                VALUES (%s,%s,%s,%s,%s,%s,%s)""",
                (
                    owner,
                    item["task"],
                    item["category"],
                    signature([item["versions"], item["editing"], item["budget"]]),
                    strategy_key,
                    Jsonb({k: v for k, v in item.items() if k != "strategy"}),
                    item["eligible"],
                ),
            )

    def recall(self, owner, category, cfg, editing, budget, shapes=()):
        with self.transaction(owner) as conn:
            # A poor owner rating vetoes the same strategy in this context until revised or erased.
            rows = conn.execute(
                """WITH candidates AS (
                 SELECT task, strategy, strategy_key, rating, updated,
                        min(rating) OVER (PARTITION BY strategy_key) AS lowest
                 FROM agama_episode JOIN agama_strategy USING (owner,strategy_key)
                 WHERE owner=%s AND category=%s AND compatibility=%s AND eligible
                 AND rating IS NOT NULL
               ), unique_strategies AS (
                 SELECT DISTINCT ON (strategy_key) task, strategy, rating, updated FROM candidates
                 WHERE lowest >= 4 ORDER BY strategy_key,rating DESC,updated DESC,task
               ), ranked AS (
                 SELECT *, (SELECT count(*) FROM jsonb_object_keys(strategy->'measured_unit_extents') AS t(shape)
                            WHERE shape = ANY(%s::text[])) AS matches FROM unique_strategies
               ) SELECT task,strategy FROM ranked WHERE matches > 0 OR %s
                 ORDER BY matches DESC,rating DESC,updated DESC,task LIMIT 3""",
                (owner, category, signature([versions(cfg), editing, budget]), list(shapes), not shapes),
            ).fetchall()
            return [{"source": key, "strategy": strategy} for key, strategy in rows]

    def grant_skills(self, owner, key, allowed):
        with self.transaction(owner) as conn:
            conn.execute("SELECT pg_advisory_xact_lock(hashtextextended(%s, 8))", (owner,))
            if not conn.execute("UPDATE agama_episode SET skill_consent=%s WHERE owner=%s AND task=%s",
                                (allowed, owner, key)).rowcount:
                raise KeyError(key)
        return allowed

    def discover_skills(self, owner, key):
        with self.transaction(owner) as conn:
            ready = conn.execute("""SELECT 1 FROM agama_episode WHERE owner=%s AND task=%s AND
                                  skill_consent AND eligible AND rating>=4""", (owner, key)).fetchone()
        if ready:
            from .skill_registry import Registry
            return Registry(self).discover(owner)
        return []

    def skill_catalog(self, owner, category, cfg, editing, budget):
        from .skill_registry import Registry
        return Registry(self).catalog(owner, category, cfg, editing, budget)

    def rate(self, owner, key, rating, revision):
        with self.transaction(owner) as conn:
            conn.execute("SELECT pg_advisory_xact_lock(hashtextextended(%s, 8))", (owner,))
            row = conn.execute(
                "SELECT rating, revision FROM agama_episode WHERE owner=%s AND task=%s FOR UPDATE",
                (owner, key),
            ).fetchone()
            if row is None:
                raise KeyError(key)
            if row[0] == rating:
                return row[1]
            if row[1] != revision:
                raise ValueError("stale_revision")
            return conn.execute(
                """UPDATE agama_episode SET rating=%s,revision=revision+1,updated=now(),
                          rating_history=(CASE WHEN jsonb_array_length(rating_history)>=32
                              THEN rating_history - 0 ELSE rating_history END)
                            || jsonb_build_array(jsonb_build_object('revision',revision+1,'rating',%s::int,'at',now()))
                      WHERE owner=%s AND task=%s RETURNING revision""",
                (rating, rating, owner, key),
            ).fetchone()[0]

    def records(self, owner, key=None):
        with self.transaction(owner) as conn:
            if key is not None:
                row = conn.execute(
                    """SELECT evidence,strategy,rating,revision,rating_history,skill_consent FROM agama_episode
                      JOIN agama_strategy USING (owner,strategy_key) WHERE owner=%s AND task=%s""",
                    (owner, key),
                ).fetchone()
                if not row:
                    raise KeyError(key)
                return dict(row[0], strategy=row[1], rating=row[2], revision=row[3], rating_history=row[4], skill_consent=row[5])
            rows = conn.execute(
                """SELECT task,category,eligible,rating,revision FROM agama_episode
                WHERE owner=%s ORDER BY created DESC,task""",
                (owner,),
            ).fetchall()
            return [dict(zip(("task", "category", "eligible", "rating", "revision"), row)) for row in rows]

    def erase(self, owner, key=None):
        with self.transaction(owner) as conn:
            conn.execute("SELECT pg_advisory_xact_lock(hashtextextended(%s, 8))", (owner,))
            if key is None:
                count = conn.execute("DELETE FROM agama_episode WHERE owner=%s", (owner,)).rowcount
            else:
                count = conn.execute(
                    "DELETE FROM agama_episode WHERE owner=%s AND task=%s", (owner, key)
                ).rowcount
            conn.execute(
                """DELETE FROM agama_strategy s WHERE s.owner=%s AND NOT EXISTS
                         (SELECT 1 FROM agama_episode e WHERE e.owner=s.owner AND e.strategy_key=s.strategy_key)""",
                (owner,),
            )
            return count


if __name__ == "__main__":
    Store(os.environ["AGAMA_DATABASE_URL"]).migrate()

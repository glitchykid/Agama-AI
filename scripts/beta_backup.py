"""Logical pilot database backup and restore. Uses libpq connection settings, never a DSN argument."""

import argparse
import os
from pathlib import Path
import re
import subprocess


def backup(pg_bin, archive, env):
    if not env.get("PGDATABASE"):
        raise ValueError("Set PGDATABASE explicitly.")
    fd = os.open(archive, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    try:
        with os.fdopen(fd, "wb") as dest:
            subprocess.run(
                [pg_bin / "pg_dump", "--no-password", "--format=custom"],
                env=env,
                stdout=dest,
                check=True,
            )
            dest.flush()
            os.fsync(dest.fileno())
    except BaseException:
        archive.unlink()
        raise


def restore(pg_bin, archive, target, owner, env):
    # CREATE DATABASE enforces exclusivity even when two operators choose the same name.
    if not all(re.fullmatch(r"[a-z][a-z0-9_]{0,62}", name) for name in (target, owner)):
        raise ValueError("Expected a simple PostgreSQL database and role name.")
    if not archive.is_file():
        raise ValueError("Archive missing.")
    subprocess.run(
        [
            pg_bin / "createdb",
            "--no-password",
            "--template=template0",
            "--owner",
            owner,
            target,
        ],
        check=True,
        env=env,
    )
    subprocess.run(
        [
            pg_bin / "pg_restore",
            "--no-password",
            "--single-transaction",
            "--exit-on-error",
            "--dbname",
            target,
            archive,
        ],
        check=True,
        env=env,
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pg-bin", type=Path, required=True)
    actions = parser.add_subparsers(dest="action", required=True)
    actions.add_parser("backup").add_argument("archive", type=Path)
    drill = actions.add_parser("restore")
    drill.add_argument("archive", type=Path)
    drill.add_argument("--new-database", required=True)
    drill.add_argument("--owner", required=True)
    args = parser.parse_args()
    if args.action == "backup":
        backup(args.pg_bin, args.archive, os.environ)
    else:
        restore(args.pg_bin, args.archive, args.new_database, args.owner, os.environ)

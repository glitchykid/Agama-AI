"""Exercise PostgreSQL and the installed Blender agent in a disposable authenticated cluster."""

import argparse
import os
from pathlib import Path
import secrets
import socket
import subprocess
import sys
import tempfile

import psycopg
from psycopg import sql

ROOT = Path(__file__).resolve().parents[1]


def check(pg_bin, blender, skills=False, accounts=False, billing=False, beta=False):
    def pg(tool, *args):
        subprocess.run([str(pg_bin / tool), *map(str, args)], check=True, timeout=60)

    with tempfile.TemporaryDirectory(prefix="agama-memory-") as tmp:
        folder = Path(tmp)
        password = secrets.token_hex(24)
        authfile = folder / "password"
        authfile.write_text(password, encoding="ascii")
        data = folder / "cluster"
        pg(
            "initdb",
            "-D",
            data,
            "-U",
            "postgres",
            "-A",
            "scram-sha-256",
            "--pwfile",
            authfile,
            "--no-locale",
            "-E",
            "UTF8",
        )
        authfile.unlink()
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            port = sock.getsockname()[1]
        with (data / "postgresql.conf").open("a", encoding="utf-8") as f:
            f.write(f"\nlisten_addresses = '127.0.0.1'\nport = {port}\nunix_socket_directories = ''\n")
        try:
            pg("pg_ctl", "-D", data, "-l", folder / "server.log", "-w", "start")
        except subprocess.CalledProcessError:
            print((folder / "server.log").read_text(errors="replace"), file=sys.stderr)
            raise
        try:
            secret = secrets.token_hex(24)
            with psycopg.connect(
                host="127.0.0.1",
                port=port,
                user="postgres",
                password=password,
                dbname="postgres",
                autocommit=True,
            ) as conn:
                conn.execute(sql.SQL("CREATE ROLE agama LOGIN PASSWORD {}").format(sql.Literal(secret)))
                conn.execute("CREATE DATABASE agama OWNER agama")
            env = dict(
                os.environ,
                AGAMA_DATABASE_URL=f"postgresql://agama:{secret}@127.0.0.1:{port}/agama",
                AGAMA_MEMORY_OWNER="benchmark",
                AGAMA_TEST_PRIVATE_DB="1",
                AGAMA_PRIVATE_BETA="1" if beta else "0",
                AGAMA_EXTRA_PAIRINGS="{}",
            )

            def run(*args):
                subprocess.run([sys.executable, *args], cwd=ROOT, env=env, check=True, timeout=360)

            run("-m", "backend.experience")
            if accounts or billing or beta:
                env["AGAMA_PROVIDER"] = "demo"
                env["AGAMA_ACCOUNT_SECRET"] = secrets.token_urlsafe(50)
                if beta:
                    run("-m", "backend.accounts", "migrate", "auth", "--noinput")
                    run("-m", "backend.accounts", "migrate", "agama_accounts", "0001", "--noinput")
                    run("-m", "tests.beta_acceptance", "--before-migration")
                run("-m", "backend.accounts", "migrate", "--noinput")
                run("-m", "backend.accounts", "setup_devices")
                if beta:
                    run("-m", "backend.accounts", "migrate", "--check")
                    run("-m", "backend.accounts", "makemigrations", "--check", "--dry-run")
                    run("-m", "tests.beta_acceptance")
                    from beta_backup import backup, restore
                    from time import monotonic

                    admin = dict(env, PGDATABASE="agama", PGHOST="127.0.0.1", PGPORT=str(port),
                                 PGUSER="postgres", PGPASSWORD=password)
                    archive = folder / "private.dump"
                    start = monotonic()
                    backup(pg_bin, archive, admin)
                    restore(pg_bin, archive, "agama_drill", "agama", admin)
                    env["AGAMA_DATABASE_URL"] = env["AGAMA_DATABASE_URL"].rsplit("/", 1)[0] + "/agama_drill"
                    run("-m", "backend.accounts", "migrate", "--noinput")
                    run("-m", "tests.beta_acceptance", "--restored")
                    print(f"BACKUP AND RESTORE PASSED in {monotonic() - start:.2f} seconds", flush=True)
                    from rollout_drill import rehearse

                    rehearse(ROOT, folder, env)
                    return
                if billing:
                    run("-m", "tests.billing_acceptance", *([str(blender)] if accounts else []))
                if accounts:
                    run("-m", "tests.account_acceptance", str(blender))
                return
            run(
                "-m",
                "unittest",
                "discover",
                "-s",
                "tests",
                "-p",
                "test_memory.py",
                "-v",
            )
            run("-m", "unittest", "discover", "-s", "tests", "-p", "test_skills.py", "-v")
            run("scripts/check_blender.py", "--blender", str(blender), "--memory")
            pg("pg_ctl", "-D", data, "-l", folder / "server.log", "-m", "fast", "-w", "restart")
            with psycopg.connect(env["AGAMA_DATABASE_URL"]) as conn:
                conn.execute("SELECT set_config('agama.owner', 'benchmark', true)")
                count, rated = conn.execute("SELECT count(*),count(rating) FROM agama_episode").fetchone()
                if (count, rated) != (6, 1):
                    raise RuntimeError("Benchmark evidence did not survive the PostgreSQL restart")
                print("POSTGRES RESTART PASSED: six private episodes, one reviewed")
            if skills:
                run("-m", "tests.skill_lifecycle", str(Path(blender).resolve()))
                run("scripts/check_blender.py", "--blender", str(blender), "--skills")
        finally:
            pg("pg_ctl", "-D", data, "-m", "fast", "-w", "stop")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--pg-bin",
        type=Path,
        required=True,
        help="Directory containing initdb and pg_ctl",
    )
    parser.add_argument("--blender", default="blender")
    parser.add_argument("--skills", action="store_true", help="Also evaluate skill revisions in an isolated Linux Blender")
    parser.add_argument("--accounts", action="store_true", help="Run the private account acceptance suite")
    parser.add_argument("--billing", action="store_true", help="Run the sandbox subscription and ledger suite")
    parser.add_argument("--beta", action="store_true", help="Exercise invitation races, recovery and a full restore")
    args = parser.parse_args()
    check(args.pg_bin.resolve(), args.blender, args.skills, args.accounts, args.billing, args.beta)

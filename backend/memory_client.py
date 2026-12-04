"""Manage private records over the paired loopback service. No database credentials required."""

import argparse
from getpass import getpass
import http.client
import json
import os
import re


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=8765)
    commands = parser.add_subparsers(dest="action", required=True)
    commands.add_parser("list")
    for action in ("export", "rate", "delete", "allow-skills", "revoke-skills"):
        p = commands.add_parser(action)
        p.add_argument("task")
        if action == "rate":
            p.add_argument("rating", type=int, choices=range(1, 6))
            p.add_argument("--revision", type=int, required=True)
    commands.add_parser("delete-all").add_argument("--confirm", required=True, choices=["private-library"])
    args = parser.parse_args()
    path = "/v1/experience"
    if hasattr(args, "task"):
        if not re.fullmatch(r"[a-f0-9]{32}", args.task):
            parser.error("Expected an experience task ID")
        path += "/" + args.task
    method, payload = "GET", None
    if args.action == "rate":
        path += "/rating"
        method, payload = (
            "PUT",
            json.dumps({"rating": args.rating, "revision": args.revision}),
        )
    if args.action in ("allow-skills", "revoke-skills"):
        path += "/skill-consent"
        method, payload = "PUT", json.dumps({"allowed": args.action == "allow-skills"})
    if args.action.startswith("delete"):
        method = "DELETE"
    token = os.getenv("AGAMA_PAIRING_TOKEN") or getpass("Private pairing token: ")
    conn = http.client.HTTPConnection("127.0.0.1", args.port, timeout=10)
    try:
        conn.request(
            method,
            path,
            payload,
            {"Authorization": "Bearer " + token, "Content-Type": "application/json"},
        )
        response = conn.getresponse()
        result = json.loads(response.read())
        if response.status != 200:
            raise SystemExit(f"HTTP {response.status}: {result.get('detail')}")
        print(json.dumps(result, indent=2, ensure_ascii=True))
    finally:
        conn.close()


if __name__ == "__main__":
    main()

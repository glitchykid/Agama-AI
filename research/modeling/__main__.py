"""Run one live task, browse the audit or collect an independent artist review."""

import argparse
from pathlib import Path

from .catalog import CASES
from .report import html, reconcile, review
from .runner import run


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=Path("dist/modeling-benchmark"))
    commands = parser.add_subparsers(dest="action", required=True)
    commands.add_parser("report")
    trial = commands.add_parser("run")
    trial.add_argument("case", choices=CASES)
    trial.add_argument("--blender", default="blender")
    trial.add_argument("--cap-usd", type=float, required=True)
    trial.add_argument("--vision", action="store_true")
    trial.add_argument("--no-repair", action="store_true")
    trial.add_argument("--memory", action="store_true")
    trial.add_argument(
        "--category",
        choices=("furniture", "display", "lighting", "vessel", "mechanical", "other"),
        default="other",
    )
    artist = commands.add_parser("review")
    artist.add_argument("folder", type=Path)
    artist.add_argument("--submit", type=Path)
    bill = commands.add_parser("reconcile")
    bill.add_argument("folder", type=Path)
    bill.add_argument("--actual-usd", required=True, type=float)
    bill.add_argument("--receipt", required=True, type=Path)
    args = parser.parse_args()
    try:
        if args.action == "review":
            print(review(args.folder, args.submit))
        elif args.action == "reconcile":
            print(reconcile(args.folder, args.actual_usd, args.receipt))
        elif args.action == "run":
            try:
                folder = run(args)
                print(folder)
            finally:
                print(html(args.output))
        else:
            print(html(args.output))
    except (OSError, ValueError) as exc:
        parser.exit(1, str(exc) + "\n")


if __name__ == "__main__":
    main()

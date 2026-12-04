from django.core.exceptions import ValidationError
from django.core.management.base import BaseCommand, CommandError
from django.core.validators import validate_email

from backend.accounts import beta
from backend.accounts.models import BetaInvite


class Command(BaseCommand):
    help = "Configure capacity, issue a private invitation, or revoke a seat by its numeric ID."

    def add_arguments(self, parser):
        actions = parser.add_subparsers(dest="action", required=True)
        actions.add_parser("capacity").add_argument("limit", type=int)
        actions.add_parser("issue").add_argument("email")
        actions.add_parser("revoke").add_argument("seat", type=int)

    def handle(self, *args, **opts):
        try:
            if opts["action"] == "capacity":
                beta.capacity(opts["limit"])
            elif opts["action"] == "issue":
                validate_email(opts["email"])
                seat, code = beta.issue(opts["email"])
                self.stdout.write(
                    f"Seat {seat}. Single-use invitation (48 hours): {code}"
                )
            else:
                beta.revoke(opts["seat"])
        except (ValueError, ValidationError, BetaInvite.DoesNotExist) as exc:
            raise CommandError(
                "Invalid recipient, seat or capacity."
                if not isinstance(exc, ValueError)
                else str(exc)
            ) from None

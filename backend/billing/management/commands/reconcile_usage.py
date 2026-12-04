from django.core.management.base import BaseCommand, CommandError
from backend.billing.ledger import measured
from backend.billing.models import Inference
from backend.billing.provider import BillingError


class Command(BaseCommand):
    help = "Resolve an unknown sandbox call using independently verified provider usage"

    def add_arguments(self, parser):
        parser.add_argument("call_id", type=int)
        parser.add_argument("--inputs", required=True, type=int)
        parser.add_argument("--outputs", required=True, type=int)
        parser.add_argument(
            "--evidence",
            required=True,
            help="Non-secret provider receipt or audit reference",
        )

    def handle(self, call_id, inputs, outputs, evidence, **options):
        evidence = evidence.strip()
        if not 1 <= len(evidence) <= 180:
            raise CommandError("Provide a short measurement reference")
        call = Inference.objects.filter(pk=call_id).first()
        if not call:
            raise CommandError("Unknown call")
        try:
            measured(call.reservation_id, call.pk, inputs, outputs, evidence)
        except BillingError as exc:
            raise CommandError(str(exc)) from None

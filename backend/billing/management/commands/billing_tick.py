from django.core.management.base import BaseCommand
from backend.billing.subscriptions import tick


class Command(BaseCommand):
    help = "Redeliver pending sandbox events and process monthly subscriptions due now"

    def add_arguments(self, parser):
        parser.add_argument(
            "--decline",
            action="store_true",
            help="Simulate failed payments for renewals due now",
        )

    def handle(self, decline, **options):
        tick(decline=decline)

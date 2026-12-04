import json
from datetime import timedelta

from django.core.management.base import BaseCommand
from django.db.models import Avg, Count, Max
from django.utils import timezone

from backend.accounts import beta
from backend.accounts.models import (
    BetaCohort,
    BetaFeedback,
    BetaInvite,
    BetaSample,
    Run,
)
from backend.billing.reports import cost_report


class Command(BaseCommand):
    help = "Private operator report. Optionally review volunteered feedback or expire diagnostics."

    def add_arguments(self, parser):
        parser.add_argument("--feedback", action="store_true")
        parser.add_argument("--prune", action="store_true")

    def handle(self, *args, **opts):
        cutoff = timezone.now() - timedelta(days=30)
        if opts["prune"]:
            BetaSample.objects.filter(created__lt=cutoff).delete()
            BetaInvite.objects.filter(user=None, expires__lte=timezone.now()).delete()
            BetaFeedback.objects.filter(created__lt=cutoff).delete()
        runs = Run.objects.filter(started__gte=cutoff)
        samples = BetaSample.objects.filter(created__gte=cutoff)
        costs = cost_report()
        terminal = runs.exclude(status__in=["planning", "awaiting_blender"])
        report = {
            "window_days": 30,
            "capacity": BetaCohort.objects.get(pk=1).capacity,
            "occupied_or_reserved": beta.occupied().count(),
            "job_counts": list(
                runs.values("status").annotate(n=Count("pk")).order_by("status")
            ),
            "terminal_elapsed_ms": terminal.aggregate(
                mean=Avg("elapsed_ms"), maximum=Max("elapsed_ms")
            ),
            "provider_cost_usd_lifetime": str(costs["cost"]),
            "unreconciled_calls_lifetime": costs["pending"],
            "diagnostics": list(
                samples.values("incident", "verdict").annotate(
                    n=Count("pk"), mean_repairs=Avg("repairs")
                )
            ),
            "feedback": list(
                BetaFeedback.objects.filter(created__gte=cutoff)
                .values("category", "rating")
                .annotate(n=Count("pk"))
            ),
        }
        if opts["feedback"]:
            report["messages"] = list(
                BetaFeedback.objects.filter(created__gte=cutoff)
                .exclude(message="")
                .values_list("message", flat=True)
            )
        self.stdout.write(json.dumps(report, indent=2, ensure_ascii=True))

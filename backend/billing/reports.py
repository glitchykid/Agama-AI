from decimal import Decimal
from django.db.models import DecimalField, ExpressionWrapper, F, Sum

from .models import Cycle, Inference, Reservation


def cost_report():
    measured = Inference.objects.filter(inputs__isnull=False)
    expense = ExpressionWrapper(
        (
            F("inputs") * F("reservation__input_rate")
            + F("outputs") * F("reservation__output_rate")
        )
        / Decimal(1000000),
        output_field=DecimalField(max_digits=32, decimal_places=15),
    )
    known = measured.aggregate(value=Sum(expense))["value"] or Decimal(0)
    receipts = Cycle.objects.aggregate(value=Sum("revenue"))["value"] or Decimal(0)
    pending = Inference.objects.filter(inputs__isnull=True).count()
    return {
        "receipts": receipts,
        "cost": known,
        "pending": pending,
        "contribution": None if pending else receipts - known,
        "percent": (receipts - known) * 100 / receipts
        if receipts and not pending
        else None,
    }


def job_rows(page):
    for r in page:
        calls = list(r.inference_set.all())
        known = (
            sum(
                (
                    c.inputs * r.input_rate + c.outputs * r.output_rate
                    for c in calls
                    if c.inputs is not None
                ),
                Decimal(0),
            )
            / 1000000
        )
        allocation = r.cycle.revenue * r.charged / r.cycle.credits
        yield {
            "job": r.run.key,
            "state": r.state,
            "model": r.model,
            "cost": known,
            "credits": r.charged,
            "allocated": allocation if r.state == "settled" else None,
            "margin": allocation - known if r.state == "settled" else None,
            "percent": (allocation - known) * 100 / allocation
            if allocation and r.state == "settled"
            else None,
            "pending_ids": [c.pk for c in calls if c.inputs is None],
        }


def jobs():
    return (
        Reservation.objects.select_related("run", "cycle")
        .prefetch_related("inference_set")
        .order_by("-pk")
    )

"""All spending and settlement lock the funding cycle before modifying its ledger."""

from decimal import Decimal
from django.db import transaction
from django.db.models import Sum
from django.utils import timezone

from .models import Cycle, Entry, Inference, Reservation, Subscription
from .provider import BillingError, HOLD


def balances(cycle):
    totals = Entry.objects.filter(cycle=cycle).aggregate(
        available=Sum("available"), held=Sum("held")
    )
    return totals["available"] or 0, totals["held"] or 0


def units(tokens):
    return (tokens + 999) // 1000


@transaction.atomic
def reserve(run, cfg):
    sub = Subscription.objects.select_for_update().filter(user_id=run.user_id).first()
    now = timezone.now()
    if not sub or sub.state != "active" or now >= sub.due:
        raise BillingError("subscription_required")
    cycle = Cycle.objects.select_for_update().get(subscription=sub, end=sub.due)
    if now < cycle.start:
        raise BillingError("subscription_required")
    maximum = HOLD[run.mode]
    if cycle.reservation_set.count() >= cycle.generations:
        raise BillingError("generation_limit")
    if balances(cycle)[0] < maximum:
        raise BillingError("insufficient_credits")
    reservation = Reservation.objects.create(
        run=run,
        cycle=cycle,
        maximum=maximum,
        model=cfg.model,
        input_rate=Decimal(str(cfg.input_rate)),
        output_rate=Decimal(str(cfg.output_rate)),
    )
    Entry.objects.create(
        cycle=cycle,
        reservation=reservation,
        kind="reserve",
        available=-maximum,
        held=maximum,
    )
    return reservation


def locked(reservation_id):
    # Order locks consistently across settlement, reconciliation and admission.
    cycle_id = Reservation.objects.values_list("cycle_id", flat=True).get(
        pk=reservation_id
    )
    Cycle.objects.select_for_update().get(pk=cycle_id)
    return Reservation.objects.select_for_update().get(pk=reservation_id)


@transaction.atomic
def before_call(reservation_id, upper_tokens):
    r = locked(reservation_id)
    if r.state != "open" or r.inference_set.filter(inputs__isnull=True).exists():
        raise BillingError("billing_review")
    sub = r.cycle.subscription
    if sub.state != "active" or sub.due != r.cycle.end or timezone.now() >= sub.due:
        raise BillingError("subscription_required")
    totals = r.inference_set.aggregate(i=Sum("inputs"), o=Sum("outputs"))
    if units((totals["i"] or 0) + (totals["o"] or 0) + upper_tokens) > r.maximum:
        raise BillingError("credit_budget")
    return Inference.objects.create(reservation=r).pk


@transaction.atomic
def measured(reservation_id, call, inputs, outputs, evidence=""):
    if any(type(n) is not int or not 0 <= n <= 10_000_000 for n in (inputs, outputs)):
        raise BillingError("invalid_usage")
    r = locked(reservation_id)
    row = Inference.objects.get(pk=call, reservation=r)
    if row.inputs is not None:
        if (row.inputs, row.outputs) != (inputs, outputs):
            raise BillingError("usage_conflict")
        return
    if evidence and r.state != "review":
        raise BillingError("reservation_not_in_review")
    row.inputs, row.outputs, row.evidence = inputs, outputs, evidence
    row.save(update_fields=["inputs", "outputs", "evidence"])
    if r.state == "review":
        settle(r.pk)


@transaction.atomic
def settle(reservation_id):
    r = locked(reservation_id)
    if r.state == "settled":
        return
    if r.inference_set.filter(inputs__isnull=True).exists():
        r.state = "review"
        r.save(update_fields=["state"])
        return
    totals = r.inference_set.aggregate(i=Sum("inputs"), o=Sum("outputs"))
    # A provider can exceed its estimate. Never charge more than the original reservation.
    r.charged = min(r.maximum, units((totals["i"] or 0) + (totals["o"] or 0)))
    Entry.objects.create(
        cycle_id=r.cycle_id, reservation=r, kind="capture", held=-r.charged
    )
    unused = r.maximum - r.charged
    Entry.objects.create(
        cycle_id=r.cycle_id,
        reservation=r,
        kind="release",
        available=unused,
        held=-unused,
    )
    r.state = "settled"
    r.save(update_fields=["charged", "state"])

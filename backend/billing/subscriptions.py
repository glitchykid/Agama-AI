"""Apply signed provider events in sequence and simulate a monthly payment cycle."""

from calendar import monthrange
from uuid import uuid4

from django.db import transaction
from django.utils import timezone

from .models import Cycle, Entry, Receipt, SandboxDelivery, Subscription
from .provider import (
    ACTIONS,
    BillingError,
    Event,
    PLANS,
    encoded,
    fingerprint,
    provider,
    sandbox,
)


def following_month(start, day):
    year, month = start.year + (start.month == 12), start.month % 12 + 1
    return start.replace(
        year=year, month=month, day=min(day, monthrange(year, month)[1])
    )


def validate(sub, event):
    if event.action not in ACTIONS or event.plan not in PLANS:
        raise BillingError("invalid_event")
    if event.revision != sub.revision + 1:
        raise BillingError("event_out_of_sequence")
    active = sub.state == "active"
    due = bool(sub.due and event.at >= sub.due)
    if event.action in {"paid", "failed"}:
        if (sub.due and not due) or (active and sub.cancel_at_end):
            raise BillingError("period_already_funded")
        if sub.state in {"active", "past_due"} and event.plan != (
            sub.next_plan or sub.plan
        ):
            raise BillingError("unexpected_invoice_plan")
    elif event.action == "ended":
        if not (active and due and sub.cancel_at_end or sub.state == "past_due"):
            raise BillingError("unexpected_cancellation")
    elif not active or due:
        raise BillingError("inactive_period")


@transaction.atomic
def apply(event):
    sub = Subscription.objects.select_for_update().filter(pk=event.subscription).first()
    if not sub:
        raise BillingError("unknown_subscription")
    digest = fingerprint(event)
    receipt = Receipt.objects.filter(event_id=event.id).first()
    if receipt:
        if receipt.digest != digest:
            raise BillingError("event_conflict")
        return
    validate(sub, event)
    if event.action == "paid":
        if sub.state != "active":
            sub.anchor_day = event.at.day
        sub.due = following_month(event.at, sub.anchor_day)
        plan = PLANS[event.plan]
        cycle = Cycle.objects.create(
            subscription=sub,
            start=event.at,
            end=sub.due,
            plan=plan.code,
            credits=plan.credits,
            generations=plan.generations,
            revenue=plan.usd,
        )
        Entry.objects.create(cycle=cycle, kind="grant", available=plan.credits)
        sub.state, sub.plan, sub.next_plan, sub.cancel_at_end = (
            "active",
            plan.code,
            "",
            False,
        )
    elif event.action == "failed":
        sub.state, sub.plan = "past_due", event.plan
    elif event.action == "ended":
        sub.state, sub.next_plan, sub.cancel_at_end = "ended", "", False
    elif event.action == "change":
        sub.next_plan = event.plan
    else:
        sub.cancel_at_end = event.action == "cancel"
    sub.revision = event.revision
    sub.save()
    Receipt.objects.create(
        event_id=event.id,
        subscription=sub,
        revision=event.revision,
        action=event.action,
        digest=digest,
    )


def receive(body, signature):
    apply(provider.verify(body, signature))


def deliver(item):
    body = encoded(item.payload)
    receive(body, sandbox.sign(body))
    SandboxDelivery.objects.filter(pk=item.pk).update(delivered=True)


def issue(sub_id, revision, action, plan, event_id, at=None):
    """The local provider commits its event before delivery, so a restart can retry it."""
    with transaction.atomic():
        sub = Subscription.objects.select_for_update().get(pk=sub_id)
        item = SandboxDelivery.objects.filter(pk=event_id).first()
        if item:
            if (
                item.subscription_id != sub.id
                or item.revision != revision + 1
                or (item.payload["action"], item.payload["plan"]) != (action, plan)
            ):
                raise BillingError("session_already_used")
        else:
            if (
                plan not in PLANS
                or SandboxDelivery.objects.filter(
                    subscription=sub, delivered=False
                ).exists()
            ):
                raise BillingError("invalid_plan_or_pending_delivery")
            event = Event(
                event_id, sub.id, revision + 1, action, plan, at or timezone.now()
            )
            validate(sub, event)
            item = SandboxDelivery.objects.create(
                id=event_id,
                subscription=sub,
                revision=event.revision,
                payload=event.payload(),
            )
    deliver(item)


def tick(now=None, decline=False):
    now = now or timezone.now()
    for item in SandboxDelivery.objects.filter(delivered=False).order_by(
        "subscription_id", "revision"
    )[:100]:
        deliver(item)
    due = Subscription.objects.filter(state="active", due__lte=now).order_by("due")[
        :100
    ]
    for sub in due:
        action = "ended" if sub.cancel_at_end else ("failed" if decline else "paid")
        # After downtime, simulate payment for the current month only. Never back-bill missed months.
        at = sub.due if following_month(sub.due, sub.anchor_day) > now else now
        try:
            issue(sub.id, sub.revision, action, sub.next_plan or sub.plan, uuid4(), at)
        except Subscription.DoesNotExist:
            continue  # The account was deleted after selecting due subscriptions.
        except BillingError as exc:
            if str(exc) not in {
                "event_out_of_sequence",
                "invalid_plan_or_pending_delivery",
            }:
                raise

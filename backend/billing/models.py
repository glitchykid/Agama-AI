import uuid

from django.conf import settings
from django.db import models


class Subscription(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    state = models.CharField(max_length=12, default="new")
    plan = models.CharField(max_length=16, blank=True)
    next_plan = models.CharField(max_length=16, blank=True)
    cancel_at_end = models.BooleanField(default=False)
    due = models.DateTimeField(null=True)
    anchor_day = models.PositiveSmallIntegerField(default=1)
    revision = models.PositiveIntegerField(default=0)

    class Meta:
        permissions = [("monitor_costs", "View sandbox cost and margin reports")]


class Cycle(models.Model):
    subscription = models.ForeignKey(Subscription, on_delete=models.CASCADE)
    start = models.DateTimeField()
    end = models.DateTimeField()
    plan = models.CharField(max_length=16)
    credits = models.PositiveIntegerField()
    generations = models.PositiveIntegerField()
    revenue = models.DecimalField(max_digits=12, decimal_places=2)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["subscription", "start"], name="billing_cycle_once"
            )
        ]


class Reservation(models.Model):
    run = models.OneToOneField("agama_accounts.Run", on_delete=models.CASCADE)
    cycle = models.ForeignKey(Cycle, on_delete=models.CASCADE)
    maximum = models.PositiveIntegerField()
    state = models.CharField(max_length=12, default="open")
    charged = models.PositiveIntegerField(default=0)
    input_rate = models.DecimalField(max_digits=20, decimal_places=9)
    output_rate = models.DecimalField(max_digits=20, decimal_places=9)
    model = models.CharField(max_length=200)


class Inference(models.Model):
    reservation = models.ForeignKey(Reservation, on_delete=models.CASCADE)
    inputs = models.PositiveBigIntegerField(null=True)
    outputs = models.PositiveBigIntegerField(null=True)
    created = models.DateTimeField(auto_now_add=True)
    evidence = models.CharField(max_length=180, blank=True)


class Entry(models.Model):
    cycle = models.ForeignKey(Cycle, on_delete=models.CASCADE)
    reservation = models.ForeignKey(Reservation, null=True, on_delete=models.CASCADE)
    kind = models.CharField(max_length=12)
    available = models.IntegerField(default=0)
    held = models.IntegerField(default=0)
    created = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["reservation", "kind"], name="billing_single_job_entry"
            ),
            models.UniqueConstraint(
                fields=["cycle"],
                condition=models.Q(kind="grant"),
                name="billing_single_grant",
            ),
        ]


class Receipt(models.Model):
    event_id = models.UUIDField(primary_key=True)
    subscription = models.ForeignKey(Subscription, on_delete=models.CASCADE)
    revision = models.PositiveIntegerField()
    action = models.CharField(max_length=16)
    digest = models.CharField(max_length=64)
    created = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["subscription", "revision"], name="billing_receipt_order"
            )
        ]


class SandboxDelivery(models.Model):
    """Simulated provider's durable outbox. Re-delivery uses the original event."""

    id = models.UUIDField(primary_key=True)
    subscription = models.ForeignKey(Subscription, on_delete=models.CASCADE)
    revision = models.PositiveIntegerField()
    payload = models.JSONField()
    delivered = models.BooleanField(default=False)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["subscription", "revision"], name="billing_delivery_order"
            )
        ]

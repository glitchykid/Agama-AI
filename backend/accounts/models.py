from django.conf import settings
from django.db import models


class Run(models.Model):
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    key = models.CharField(max_length=32)
    mode = models.CharField(max_length=10)
    started = models.DateTimeField(auto_now_add=True)
    status = models.CharField(max_length=24, default="planning")
    input_tokens = models.BigIntegerField(null=True)
    output_tokens = models.BigIntegerField(null=True)
    estimated_usd = models.FloatField(null=True)
    elapsed_ms = models.BigIntegerField(default=0)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["user", "mode", "key"], name="agama_run_identity"
            )
        ]
        permissions = [("view_totals", "View aggregate service usage")]


class BetaCohort(models.Model):
    capacity = models.PositiveSmallIntegerField(default=0)


class BetaInvite(models.Model):
    recipient = models.CharField(max_length=64)
    digest = models.CharField(max_length=64, unique=True)
    expires = models.DateTimeField()
    user = models.OneToOneField(settings.AUTH_USER_MODEL, null=True, on_delete=models.CASCADE)
    telemetry = models.BooleanField(default=False)


class BetaSample(models.Model):
    invite = models.ForeignKey(BetaInvite, on_delete=models.CASCADE)
    created = models.DateTimeField(auto_now_add=True)
    run = models.OneToOneField(Run, null=True, on_delete=models.CASCADE)
    incident = models.CharField(max_length=32, blank=True)
    verdict = models.CharField(max_length=16, blank=True)
    repairs = models.PositiveSmallIntegerField()


class BetaFeedback(models.Model):
    invite = models.ForeignKey(BetaInvite, on_delete=models.CASCADE)
    created = models.DateTimeField(auto_now_add=True)
    category = models.CharField(max_length=16, choices=[(k, k.title()) for k in ("quality", "installation", "crash", "workflow")])
    rating = models.PositiveSmallIntegerField(choices=[(i, str(i)) for i in range(1, 6)])
    message = models.CharField(max_length=500, blank=True)

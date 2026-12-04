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

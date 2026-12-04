"""Private cohort seats and content-free measurements for the single-worker pilot."""

import hashlib
import secrets
from datetime import timedelta

from django.db import transaction
from django.db.models import Q
from django.utils import timezone
from django.utils.crypto import salted_hmac

from .models import BetaCohort, BetaInvite, BetaSample


def email_key(email):
    return salted_hmac(
        "agama.beta.recipient", email.strip().lower(), algorithm="sha256"
    ).hexdigest()


def token_key(token):
    return hashlib.sha256(token.encode()).hexdigest()


def occupied():
    return BetaInvite.objects.filter(
        Q(user__isnull=False) | Q(expires__gt=timezone.now())
    )


def locked_cohort():
    return BetaCohort.objects.select_for_update().get(pk=1)


@transaction.atomic
def capacity(limit):
    cohort = locked_cohort()
    if not 0 <= limit <= 1000 or limit < occupied().count():
        raise ValueError(
            "Capacity must cover all reserved or occupied seats (maximum 1000)."
        )
    cohort.capacity = limit
    cohort.save(update_fields=["capacity"])


@transaction.atomic
def issue(email):
    cohort = locked_cohort()
    if occupied().count() >= cohort.capacity:
        raise ValueError("No beta seats available.")
    recipient = email_key(email)
    if occupied().filter(recipient=recipient).exists():
        raise ValueError("This recipient already has a seat.")
    token = secrets.token_urlsafe(32)
    invite = BetaInvite.objects.create(
        recipient=recipient,
        digest=token_key(token),
        expires=timezone.now() + timedelta(days=2),
    )
    return invite.pk, token


def available(email, token):
    return BetaInvite.objects.filter(
        recipient=email_key(email),
        digest=token_key(token),
        user=None,
        expires__gt=timezone.now(),
    )


@transaction.atomic
def revoke(key):
    from oauth2_provider.models import AccessToken, DeviceGrant

    locked_cohort()
    invite = BetaInvite.objects.select_for_update().get(pk=key)
    if invite.user_id:
        AccessToken.objects.filter(user_id=invite.user_id).delete()
        DeviceGrant.objects.filter(user_id=invite.user_id).delete()
    invite.delete()


def record_sample(user_id, run, snapshot):
    """Called inside the run transaction. Opt-out serializes with this write."""
    invite = (
        BetaInvite.objects.select_for_update()
        .filter(user_id=user_id, telemetry=True)
        .first()
    )
    if not invite:
        return
    assessment = snapshot.get("assessment", {})
    verdict = assessment.get("request_check")
    error = snapshot.get("error")
    incident = "worker_interrupted" if snapshot["status"] == "interrupted" else ""
    if snapshot["status"] == "failed":
        incident = (
            error
            if error
            in {
                "planning_failed",
                "provider_timeout",
                "task_timeout",
                "invalid_model_plan",
            }
            else "job_failure"
        )
    BetaSample.objects.get_or_create(
        invite=invite,
        run=run,
        defaults={
            "incident": incident,
            "verdict": verdict
            if verdict in {"brief_verified", "supported", "repairable", "uncertain"}
            else "",
            "repairs": min(20, max(0, assessment.get("repairs", 0))),
        },
    )

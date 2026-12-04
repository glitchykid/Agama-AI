"""Tenant identity and durable usage at the FastAPI boundary."""

import asyncio
import hashlib
import logging
import re

from asgiref.sync import sync_to_async
from django.db import DatabaseError, IntegrityError, close_old_connections, transaction

from backend.billing import ledger
from backend.billing.models import Reservation
from backend.billing.meter import MeteredProvider
from backend.billing.provider import BillingError, provider
from django.utils import timezone
from fastapi import HTTPException
from oauth2_provider.models import AccessToken

from django.conf import settings
from . import beta
from .models import Run


def database_call(fn):
    def call(*args):
        close_old_connections()
        try:
            return fn(*args)
        finally:
            close_old_connections()

    return sync_to_async(call, thread_sensitive=False)


@database_call
def principal(header):
    match = re.fullmatch(r"Bearer ([A-Za-z0-9]{24,128})", header)
    if not match:
        return None
    digest = hashlib.sha256(match[1].encode("ascii")).hexdigest()
    pk = (
        AccessToken.objects.filter(
            **({"user__betainvite__isnull": False} if settings.PRIVATE_BETA else {}),
            token_checksum=digest,
            expires__gt=timezone.now(),
            application__client_id="agama-blender",
            scope="model",
            user__is_active=True,
            user__emailaddress__verified=True,
        )
        .values_list("user_id", flat=True)
        .first()
    )
    return f"acct:{pk}" if pk else None


@database_call
@transaction.atomic
def _begin(owner, mode, key, cfg, delegate):
    try:
        if settings.PRIVATE_BETA and not beta.BetaInvite.objects.select_for_update().filter(user_id=int(owner[5:])).exists():
            raise HTTPException(403, "beta_membership_required")
        run = Run.objects.create(user_id=int(owner[5:]), mode=mode, key=key)
        if cfg.provider == "demo":
            return delegate
        if cfg.input_rate is None or cfg.output_rate is None:
            raise HTTPException(503, "rates_required")
        reservation = ledger.reserve(run, cfg)
        return MeteredProvider(delegate, reservation.pk, database_call)
    except BillingError as exc:
        raise HTTPException(402, str(exc)) from None
    except IntegrityError:
        raise HTTPException(409, "job_identity_unavailable") from None


async def begin(owner, mode, key, cfg, delegate):
    admission = asyncio.create_task(_begin(owner, mode, key, cfg, delegate))
    try:
        return await asyncio.shield(admission)
    except asyncio.CancelledError:
        # The database thread may already have committed while the request was cancelled.
        await admission
        await record(
            owner,
            mode,
            {
                "job_id": key,
                "status": "cancelled",
                "usage": {
                    "input_tokens": 0,
                    "output_tokens": 0,
                    "estimated_usd": 0,
                    "elapsed_ms": 0,
                },
            },
        )
        raise


@database_call
@transaction.atomic
def record(owner, mode, snapshot):
    usage = snapshot["usage"]
    runs = Run.objects.filter(user_id=int(owner[5:]), mode=mode, key=snapshot["job_id"])
    updated = runs.exclude(status__in=["completed", "failed", "cancelled", "interrupted"]).update(
        status=snapshot["status"],
        **{
            k: usage[k]
            for k in ("input_tokens", "output_tokens", "estimated_usd", "elapsed_ms")
        },
    )

    if snapshot["status"] in {"completed", "failed", "cancelled", "interrupted"}:
        if updated and settings.PRIVATE_BETA:
            beta.record_sample(int(owner[5:]), runs.get(), snapshot)
        reservation = (
            Reservation.objects.filter(
                run__user_id=int(owner[5:]), run__mode=mode, run__key=snapshot["job_id"]
            )
            .values_list("pk", flat=True)
            .first()
        )
        if reservation is not None:
            ledger.settle(reservation)


@database_call
def billing_tick():
    try:
        provider.reconcile_events()
    except (DatabaseError, BillingError):
        logging.getLogger(__name__).warning(
            "Billing event reconciliation will retry on the next tick"
        )


@database_call
def recover():
    active = Run.objects.filter(status__in=["planning", "awaiting_blender"])
    with transaction.atomic():
        if settings.PRIVATE_BETA:
            for run in active.select_for_update().filter(user__betainvite__telemetry=True).iterator():
                beta.record_sample(run.user_id, run, {"status": "interrupted"})
        active.update(status="interrupted")
    for pk in (
        Reservation.objects.filter(state="open").values_list("pk", flat=True).iterator()
    ):
        ledger.settle(pk)

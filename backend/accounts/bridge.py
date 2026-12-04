"""Tenant identity and durable usage at the FastAPI boundary."""

import hashlib
import re

from asgiref.sync import sync_to_async
from django.db import IntegrityError, close_old_connections
from django.utils import timezone
from fastapi import HTTPException
from oauth2_provider.models import AccessToken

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
def begin(owner, mode, key):
    try:
        Run.objects.create(user_id=int(owner[5:]), mode=mode, key=key)
    except IntegrityError:
        raise HTTPException(409, "job_identity_unavailable") from None


@database_call
def record(owner, mode, snapshot):
    usage = snapshot["usage"]
    Run.objects.filter(
        user_id=int(owner[5:]), mode=mode, key=snapshot["job_id"]
    ).exclude(status__in=["completed", "failed", "cancelled", "interrupted"]).update(
        status=snapshot["status"],
        **{
            k: usage[k]
            for k in ("input_tokens", "output_tokens", "estimated_usd", "elapsed_ms")
        },
    )


@database_call
def recover():
    Run.objects.filter(status__in=["planning", "awaiting_blender"]).update(
        status="interrupted"
    )

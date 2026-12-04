"""Provider boundary and local test checkout. All amounts and quotas below are private fixtures."""

from dataclasses import asdict, dataclass
from datetime import datetime
import hashlib
import hmac
import json
import time
from typing import Protocol
from uuid import UUID, uuid4

from django.conf import settings
from django.core import signing
from django.urls import reverse
from django.utils import timezone


class BillingError(ValueError):
    pass


@dataclass(frozen=True)
class Plan:
    code: str
    credits: int
    generations: int
    usd: int


PLANS = {
    p.code: p for p in (Plan("sample-a", 640, 10, 8), Plan("sample-b", 2048, 40, 24))
}
HOLD = {"planner": 32, "agent": 512}
ACTIONS = {"paid", "failed", "change", "cancel", "resume", "ended"}


@dataclass(frozen=True)
class Event:
    id: UUID
    subscription: UUID
    revision: int
    action: str
    plan: str
    at: datetime

    def payload(self):
        return {
            **asdict(self),
            "id": str(self.id),
            "subscription": str(self.subscription),
            "at": self.at.isoformat(),
        }


class BillingProvider(Protocol):
    def checkout(self, subscription, plan: str) -> str: ...
    def portal(self, subscription) -> str: ...
    def verify(self, body: bytes, signature: str) -> Event: ...
    def reconcile_events(self) -> None: ...


class SandboxProvider:
    salt = "agama.billing.sandbox.session.v1"

    def reconcile_events(self):
        from .subscriptions import tick

        tick()

    def _session(self, sub, mode, plan=""):
        ticket = signing.dumps(
            [str(sub.id), sub.revision, mode, plan, str(uuid4())], salt=self.salt
        )
        return reverse("sandbox-session", args=[ticket])

    def checkout(self, subscription, plan):
        if plan not in PLANS:
            raise BillingError("unknown_plan")
        return self._session(subscription, "checkout", plan)

    def portal(self, subscription):
        return self._session(subscription, "portal")

    def session(self, ticket):
        try:
            return signing.loads(ticket, salt=self.salt, max_age=900)
        except signing.BadSignature:
            raise BillingError("expired_session") from None

    def sign(self, body, stamp=None):
        stamp = str(int(time.time()) if stamp is None else stamp)
        mac = hmac.digest(
            settings.BILLING_WEBHOOK_KEY.encode(),
            stamp.encode() + b"." + body,
            "sha256",
        )
        return stamp + "." + mac.hex()

    def verify(self, body, signature):
        stamp = signature.partition(".")[0]
        if (
            len(body) > 4096
            or not stamp.isascii()
            or not stamp.isdigit()
            or len(stamp) > 12
            or abs(int(time.time()) - int(stamp)) > 300
            or not signature.isascii()
            or not hmac.compare_digest(self.sign(body, stamp), signature)
        ):
            raise BillingError("invalid_signature")
        try:
            data = json.loads(body)
            if set(data) != {"id", "subscription", "revision", "action", "plan", "at"}:
                raise ValueError
            event = Event(
                UUID(data["id"]),
                UUID(data["subscription"]),
                data["revision"],
                data["action"],
                data["plan"],
                datetime.fromisoformat(data["at"]),
            )
            if (
                event.action not in ACTIONS
                or event.plan not in PLANS
                or type(event.revision) is not int
                or not 1 <= event.revision < 2**31
                or timezone.is_naive(event.at)
            ):
                raise ValueError
            return event
        except (TypeError, ValueError, KeyError, AttributeError, RecursionError):
            raise BillingError("invalid_event") from None


def encoded(payload):
    return json.dumps(payload, sort_keys=True, separators=(",", ":")).encode()


def fingerprint(event):
    return hashlib.sha256(encoded(event.payload())).hexdigest()


sandbox = SandboxProvider()
provider: BillingProvider = sandbox

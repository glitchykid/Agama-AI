"""Only provider replies supply billable token measurements."""

import json

from backend.providers import ProviderError
from . import ledger
from .provider import BillingError, HOLD


class MeteredProvider:
    def __init__(self, delegate, reservation, database_call):
        self.delegate = delegate
        self.reservation = reservation
        self.start = database_call(ledger.before_call)
        self.finish = database_call(ledger.measured)

    async def complete(self, instructions, content):
        upper = (
            len(instructions.encode())
            + len(json.dumps(content, ensure_ascii=False).encode())
            + 4608
        )
        return await self.invoke(upper, self.delegate.complete, instructions, content)

    async def plan(self, prompt, inspection):
        # The one-shot provider contract returns usage for the entire plan operation.
        return await self.invoke(
            HOLD["planner"] * 1000, self.delegate.plan, prompt, inspection
        )

    async def invoke(self, upper, method, *args):
        try:
            call = await self.start(self.reservation, upper)
        except BillingError as exc:
            raise ProviderError(str(exc)) from None
        try:
            reply = await method(*args)
        except ProviderError as exc:
            if str(exc) in {
                "provider_unreachable",
                "provider_rate_limit",
                "provider_credentials",
                "provider_access",
            }:
                await self.finish(self.reservation, call, 0, 0)
            raise
        if reply.input_tokens is None or reply.output_tokens is None:
            raise ProviderError("usage_missing")
        await self.finish(
            self.reservation, call, reply.input_tokens, reply.output_tokens
        )
        return reply

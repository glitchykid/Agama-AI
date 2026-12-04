from uuid import UUID

from allauth.account.decorators import verified_email_required
from django.contrib.auth.decorators import permission_required
from django.core.paginator import Paginator
from django.http import HttpResponse, JsonResponse
from django.utils import timezone
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_POST

from .ledger import balances
from .models import Entry, Receipt, Subscription
from .provider import BillingError, HOLD, PLANS, provider, sandbox
from .reports import cost_report, job_rows, jobs
from .subscriptions import issue, receive


@verified_email_required
def billing(request):
    sub = Subscription.objects.filter(user=request.user).first()
    cycle = sub.cycle_set.order_by("-end").first() if sub else None
    entries = (
        Entry.objects.filter(cycle__subscription=sub)
        .select_related("reservation__run")
        .order_by("-pk")
    )
    page = Paginator(entries, 25).get_page(request.GET.get("page"))
    return render(
        request,
        "billing/overview.html",
        {
            "sub": sub,
            "cycle": cycle,
            "plans": PLANS.values(),
            "balance": balances(cycle) if cycle else (0, 0),
            "active_period": bool(
                cycle
                and sub.state == "active"
                and cycle.start <= timezone.now() < cycle.end
            ),
            "entries": page,
            "hold": HOLD,
            "events": Receipt.objects.filter(subscription=sub).order_by("-revision")[
                :25
            ],
        },
    )


@verified_email_required
@require_POST
def start(request):
    sub, _ = Subscription.objects.get_or_create(user=request.user)
    if request.POST.get("mode") == "portal":
        return redirect(provider.portal(sub))
    if sub.state not in {"new", "ended"}:
        return HttpResponse(
            "Use the billing portal for an existing subscription.", status=409
        )
    try:
        return redirect(provider.checkout(sub, request.POST.get("plan")))
    except BillingError:
        return HttpResponse("Unknown test plan.", status=400)


@verified_email_required
def session(request, ticket):
    try:
        sid, revision, mode, plan, key = sandbox.session(ticket)
        sub = get_object_or_404(Subscription, id=sid, user=request.user)
        if request.method == "GET":
            return render(
                request,
                "billing/session.html",
                {
                    "sub": sub,
                    "mode": mode,
                    "plan": PLANS.get(plan),
                    "plans": PLANS.values(),
                },
            )
        if request.method != "POST":
            return HttpResponse(status=405)
        action = request.POST.get("action")
        if mode == "checkout" and action in {"paid", "failed"}:
            pass
        elif mode == "portal" and action == "change":
            plan = request.POST.get("plan")
        elif mode == "portal" and action in {"cancel", "resume", "ended", "paid"}:
            if action in {"paid", "ended"} and sub.state != "past_due":
                raise BillingError("payment_not_due")
            plan = sub.next_plan or sub.plan
        else:
            raise BillingError("invalid_session_action")
        issue(sub.pk, revision, action, plan, UUID(key))
        return redirect("billing")
    except BillingError as exc:
        return render(request, "billing/error.html", {"reason": str(exc)}, status=409)


@csrf_exempt
@require_POST
def webhook(request):
    try:
        receive(request.body, request.headers.get("Agama-Signature", ""))
    except BillingError as exc:
        code = str(exc)
        return JsonResponse(
            {"error": code},
            status=403
            if code == "invalid_signature"
            else 409
            if code in {"event_out_of_sequence", "event_conflict"}
            else 400,
        )
    return HttpResponse(status=204)


@permission_required("billing.monitor_costs", raise_exception=True)
def report(request):
    page = Paginator(jobs(), 50).get_page(request.GET.get("page"))
    return render(
        request,
        "billing/report.html",
        {"report": cost_report(), "rows": job_rows(page), "page": page},
    )

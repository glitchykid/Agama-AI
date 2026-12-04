from allauth.account.decorators import verified_email_required
from allauth.usersessions.models import UserSession
from django.conf import settings
from django.contrib.auth import get_user_model, logout
from django.contrib.auth.decorators import login_required, permission_required
from django.core.paginator import Paginator
from django.db import connection, transaction
from django.db.models import Avg, Count, Max, Sum
from django.http import HttpResponseBadRequest
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST
from oauth2_provider.models import AccessToken

from .models import Run


@verified_email_required
def dashboard(request):
    runs = Run.objects.filter(user=request.user)
    totals = runs.aggregate(
        jobs=Count("id"),
        inputs=Sum("input_tokens"),
        outputs=Sum("output_tokens"),
        cost=Sum("estimated_usd"),
        elapsed=Sum("elapsed_ms"),
    )
    page = Paginator(runs.order_by("-started", "-pk"), 25).get_page(
        request.GET.get("page")
    )
    devices = AccessToken.objects.filter(
        user=request.user, expires__gt=timezone.now()
    ).order_by("-created")
    return render(
        request, "dashboard.html", {"beta": settings.PRIVATE_BETA, "page": page, "totals": totals, "devices": devices}
    )


@login_required
def device_decision(request, **kwargs):
    return render(request, "decision.html")


@login_required
@require_POST
def revoke_device(request, pk):
    get_object_or_404(AccessToken, user=request.user, pk=pk).delete()
    return redirect("dashboard")


@login_required
@require_POST
@transaction.atomic
def delete_account(request):
    user = get_user_model().objects.select_for_update().get(pk=request.user.pk)
    if request.POST.get("confirm") != "delete" or not user.check_password(
        request.POST.get("password", "")
    ):
        return HttpResponseBadRequest(
            "Enter your current password and confirm account deletion."
        )
    owner = f"acct:{user.pk}"
    with connection.cursor() as cursor:
        cursor.execute("SELECT set_config('agama.owner', %s, true)", [owner])
        cursor.execute("DELETE FROM agama_skill WHERE owner=%s", [owner])
        cursor.execute("DELETE FROM agama_episode WHERE owner=%s", [owner])
        cursor.execute("DELETE FROM agama_strategy WHERE owner=%s", [owner])
    for session in UserSession.objects.filter(user=user):
        session.end()
    logout(request)
    user.delete()
    from .host import forget

    transaction.on_commit(lambda: forget(owner))
    return redirect("account_login")


@permission_required("agama_accounts.view_totals", raise_exception=True)
def service_totals(request):
    return render(
        request,
        "service.html",
        {
            "timing": Run.objects.filter(status__in=["completed", "failed", "cancelled"])
            .aggregate(mean=Avg("elapsed_ms"), maximum=Max("elapsed_ms")),
            "totals": Run.objects.values("status")
            .annotate(count=Count("id"))
            .order_by("status")
        },
    )

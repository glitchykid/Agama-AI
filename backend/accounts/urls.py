from allauth.account.decorators import verified_email_required
from django.db import transaction
from django.http import JsonResponse
from django.urls import include, path
from django.utils import timezone
from django.views.decorators.csrf import csrf_exempt
from oauth2_provider.models import Application, DeviceGrant
from oauth2_provider import views as oauth

from . import beta_views, views


@csrf_exempt
def challenge(request):
    if request.method != "POST" or request.POST.get("client_id") != "agama-blender":
        return JsonResponse({"error": "invalid_client"}, status=400)
    DeviceGrant.objects.filter(expires__lte=timezone.now()).delete()
    return oauth.DeviceAuthorizationView.as_view()(request)


@csrf_exempt
@transaction.atomic
def token(request):
    if (
        request.method != "POST"
        or request.POST.get("grant_type") != Application.GRANT_DEVICE_CODE
    ):
        return JsonResponse({"error": "unsupported_grant_type"}, status=400)
    code = request.POST.get("device_code", "")
    if not code or len(code) > 100:
        return JsonResponse({"error": "invalid_request"}, status=400)
    # Serialize redemption, including simultaneous polls from the same installation.
    grant = (
        DeviceGrant.objects.select_for_update()
        .filter(client_id="agama-blender", device_code=code)
        .first()
    )
    if not grant:
        return JsonResponse({"error": "invalid_grant"}, status=400)
    response = oauth.TokenView.as_view()(request)
    if response.status_code == 200:
        grant.delete()
    return response


device_urls = [
    path(
        "device-authorization/",
        challenge,
        name="device-authorization",
    ),
    path(
        "device/",
        verified_email_required(oauth.DeviceUserCodeView.as_view()),
        name="device",
    ),
    path(
        "device-confirm/<slug:client_id>/<slug:user_code>",
        verified_email_required(oauth.DeviceConfirmView.as_view()),
        name="device-confirm",
    ),
    path(
        "device-grant-status/<slug:client_id>/<slug:user_code>",
        views.device_decision,
        name="device-grant-status",
    ),
    path("token/", token, name="token"),
    path("revoke_token/", oauth.RevokeTokenView.as_view(), name="revoke-token"),
]
urlpatterns = [
    path("account/beta/join/", beta_views.join),
    path("account/beta/", beta_views.participant, name="beta"),
    path("account/billing/", include("backend.billing.urls")),
    path("account/", views.dashboard, name="dashboard"),
    path("account/devices/<int:pk>/revoke/", views.revoke_device),
    path("account/delete/", views.delete_account),
    path("account/service/", views.service_totals),
    path("account/oauth/", include((device_urls, "oauth2_provider"))),
    path("account/", include("allauth.urls")),
]

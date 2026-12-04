from allauth.account.decorators import verified_email_required
from allauth.account.forms import SignupForm
from allauth.account.models import EmailAddress
from allauth.core.exceptions import ImmediateHttpResponse
from django import forms
from django.conf import settings
from django.db import transaction
from django.http import HttpResponse, HttpResponseForbidden
from django.shortcuts import redirect, render
from django.utils import timezone
from django.views.decorators.http import require_http_methods

from . import beta
from .models import BetaFeedback, BetaInvite


class InvitedSignup(SignupForm):
    invitation = forms.CharField(
        max_length=64,
        widget=forms.PasswordInput(render_value=False),
        help_text="Enter the code sent privately by the beta operator.",
    )

    def clean(self):
        data = super().clean()
        if not beta.available(
            data.get("email", ""), data.get("invitation", "")
        ).exists():
            self.add_error(
                "invitation", "This invitation is unavailable for that address."
            )
        return data

    @transaction.atomic
    def try_save(self, request):
        beta.locked_cohort()
        invite = (
            beta.available(self.cleaned_data["email"], self.cleaned_data["invitation"])
            .select_for_update()
            .first()
        )
        if not invite:
            raise ImmediateHttpResponse(
                HttpResponse("Invitation unavailable.", status=409)
            )
        user, response = super().try_save(request)
        if user:
            invite.user = user
            invite.save(update_fields=["user"])
        return user, response


def membership(get_response):
    def check(request):
        if (
            settings.PRIVATE_BETA
            and request.user.is_authenticated
            and request.path
            not in {"/account/logout/", "/account/delete/", "/account/beta/join/"}
            and not BetaInvite.objects.filter(user=request.user).exists()
        ):
            return render(
                request,
                "beta_join.html",
                {"error": "Private beta membership required."},
                status=403,
            )
        return get_response(request)

    return check


@verified_email_required
@require_http_methods(["GET", "POST"])
def join(request):
    if not settings.PRIVATE_BETA:
        return HttpResponseForbidden("Private beta mode required.")
    if request.method == "GET":
        return render(request, "beta_join.html")
    with transaction.atomic():
        beta.locked_cohort()
        if BetaInvite.objects.filter(user=request.user).exists():
            return redirect("beta")
        addresses = EmailAddress.objects.filter(
            user=request.user, verified=True
        ).values_list("email", flat=True)
        code = request.POST.get("invitation", "")
        seat = (
            BetaInvite.objects.filter(
                user=None,
                recipient__in=[beta.email_key(address) for address in addresses],
                digest=beta.token_key(code),
                expires__gt=timezone.now(),
            )
            .select_for_update()
            .first()
            if 1 <= len(code) <= 64
            else None
        )
        if not seat:
            return render(
                request,
                "beta_join.html",
                {"error": "Invitation unavailable."},
                status=400,
            )
        seat.user = request.user
        seat.save(update_fields=["user"])
    return redirect("beta")


class FeedbackForm(forms.ModelForm):
    class Meta:
        model = BetaFeedback
        fields = ["category", "rating", "message"]
        widgets = {"message": forms.Textarea(attrs={"rows": 3})}


@verified_email_required
@require_http_methods(["GET", "POST"])
@transaction.atomic
def participant(request):
    seat = BetaInvite.objects.select_for_update().filter(user=request.user).first()
    if not settings.PRIVATE_BETA or not seat:
        return HttpResponseForbidden("Private beta membership required.")
    form = FeedbackForm()
    if request.method == "POST":
        action = request.POST.get("action")
        if action == "consent":
            seat.telemetry = request.POST.get("allow") == "on"
            seat.save(update_fields=["telemetry"])
            if not seat.telemetry:
                seat.betasample_set.all().delete()
        elif action == "incident":
            kind = request.POST.get("kind")
            if not seat.telemetry:
                return HttpResponseForbidden(
                    "Enable diagnostics before sending a crash report."
                )
            if kind not in {
                "blender_exited",
                "render_worker_exited",
                "extension_worker_exited",
            }:
                return HttpResponse("Unknown incident.", status=400)
            if seat.betasample_set.filter(run=None).count() >= 30:
                return HttpResponse("Incident limit reached.", status=429)
            seat.betasample_set.create(incident=kind, repairs=0)
        elif action == "feedback":
            form = FeedbackForm(request.POST)
            if not form.is_valid():
                return render(
                    request, "beta.html", {"seat": seat, "form": form}, status=400
                )
            if seat.betafeedback_set.count() >= 30:
                return HttpResponse("Feedback limit reached.", status=429)
            feedback = form.save(commit=False)
            feedback.invite = seat
            feedback.save()
        else:
            return HttpResponse("Unknown action.", status=400)
        return redirect("beta")
    return render(request, "beta.html", {"seat": seat, "form": form})

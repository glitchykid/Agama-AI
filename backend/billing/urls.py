from django.urls import path
from . import views

urlpatterns = [
    path("", views.billing, name="billing"),
    path("start/", views.start, name="billing-start"),
    path("sandbox/<str:ticket>/", views.session, name="sandbox-session"),
    path("webhook/", views.webhook, name="billing-webhook"),
    path("report/", views.report, name="billing-report"),
]

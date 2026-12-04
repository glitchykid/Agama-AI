from django.core.management.base import BaseCommand
from oauth2_provider.models import Application


class Command(BaseCommand):
    help = "Register the Blender public device client"

    def handle(self, *args, **kwargs):
        Application.objects.update_or_create(
            client_id="agama-blender",
            defaults={
                "name": "Agama AI for Blender",
                "client_type": Application.CLIENT_PUBLIC,
                "authorization_grant_type": Application.GRANT_DEVICE_CODE,
            },
        )

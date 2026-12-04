from allauth.account.models import EmailAddress
from django.contrib.auth.models import Group, Permission
from django.core.management.base import BaseCommand, CommandError


class Command(BaseCommand):
    help = (
        "Grant or remove read-only aggregate service statistics for a verified account"
    )

    def add_arguments(self, parser):
        parser.add_argument("action", choices=["grant", "remove"])
        parser.add_argument("email")

    def handle(self, action, email, **options):
        address = (
            EmailAddress.objects.select_related("user")
            .filter(email__iexact=email, verified=True)
            .first()
        )
        if not address:
            raise CommandError("Verified account not found")
        group, _ = Group.objects.get_or_create(name="Agama usage support")
        group.permissions.set(
            [
                Permission.objects.get(
                    content_type__app_label="agama_accounts", codename="view_totals"
                )
            ]
        )
        if action == "grant":
            address.user.groups.add(group)
        else:
            address.user.groups.remove(group)

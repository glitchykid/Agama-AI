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
        parser.add_argument("--billing", action="store_true", help="Manage the separate billing report permission")

    def handle(self, action, email, billing=False, **options):
        address = (
            EmailAddress.objects.select_related("user")
            .filter(email__iexact=email, verified=True)
            .first()
        )
        if not address:
            raise CommandError("Verified account not found")
        group, _ = Group.objects.get_or_create(name="Agama billing monitor" if billing else "Agama usage support")
        group.permissions.set(
            [
                Permission.objects.get(
                    content_type__app_label="billing" if billing else "agama_accounts",
                    codename="monitor_costs" if billing else "view_totals"
                )
            ]
        )
        if action == "grant":
            address.user.groups.add(group)
        else:
            address.user.groups.remove(group)

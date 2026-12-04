from django.apps import AppConfig


class AccountsConfig(AppConfig):
    name = "backend.accounts"
    label = "agama_accounts"

    def ready(self):
        from allauth.account.signals import password_changed, password_reset
        from oauth2_provider.models import AccessToken, DeviceGrant

        def revoke(sender, user, **kwargs):
            AccessToken.objects.filter(user=user).delete()
            DeviceGrant.objects.filter(user=user).delete()

        for signal in (password_changed, password_reset):
            signal.connect(
                revoke, weak=False, dispatch_uid="agama.revoke_password_change"
            )

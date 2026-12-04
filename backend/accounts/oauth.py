from oauth2_provider.oauth2_validators import OAuth2Validator


class DeviceValidator(OAuth2Validator):
    def _save_bearer_token(self, token, request, *args, **kwargs):
        # Blender holds one expiring credential in memory. Reconnect via browser on expiry.
        token.pop("refresh_token", None)
        return super()._save_bearer_token(token, request, *args, **kwargs)

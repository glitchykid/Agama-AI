"""Account-enabled single-worker development host. Credentials come from the operator."""

import os
from pathlib import Path

from django.utils.crypto import salted_hmac
from psycopg.conninfo import conninfo_to_dict

SECRET_KEY = os.environ["AGAMA_ACCOUNT_SECRET"]
if len(SECRET_KEY) < 50:
    raise ValueError("Use a random AGAMA_ACCOUNT_SECRET of at least 50 characters")
PRIVATE_BETA = os.environ.get("AGAMA_PRIVATE_BETA") == "1"
if PRIVATE_BETA:
    ACCOUNT_FORMS = {"signup": "backend.accounts.beta_views.InvitedSignup"}
PORT = int(os.environ.get("AGAMA_ACCOUNT_PORT", "8765"))
ORIGIN = f"http://127.0.0.1:{PORT}"
ALLOWED_HOSTS = ["127.0.0.1"]
DEBUG = False
ROOT_URLCONF = "backend.accounts.urls"
USE_TZ = True
TIME_ZONE = "UTC"
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"
INSTALLED_APPS = [
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.humanize",
    "allauth",
    "allauth.account",
    "allauth.usersessions",
    "oauth2_provider",
    "backend.accounts.apps.AccountsConfig",
    "backend.billing",
]
MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "allauth.account.middleware.AccountMiddleware",
    "allauth.usersessions.middleware.UserSessionsMiddleware",
    "backend.accounts.beta_views.membership",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]
db = conninfo_to_dict(os.environ["AGAMA_DATABASE_URL"])
DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.postgresql",
        "NAME": db.pop("dbname"),
        "USER": db.pop("user"),
        "HOST": db.pop("host"),
        "PORT": db.pop("port", ""),
        "PASSWORD": db.pop("password", ""),
        "OPTIONS": db,
    }
}
TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [Path(__file__).parent / "templates"],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
            ]
        },
    }
]
AUTHENTICATION_BACKENDS = [
    "allauth.account.auth_backends.AuthenticationBackend",
    "django.contrib.auth.backends.ModelBackend",
]
LOGIN_URL = "/account/login/"
LOGIN_REDIRECT_URL = "/account/"
ACCOUNT_LOGOUT_REDIRECT_URL = "/account/login/"
ACCOUNT_SIGNUP_FIELDS = ["email*", "password1*", "password2*"]
ACCOUNT_LOGIN_METHODS = {"email"}
ACCOUNT_EMAIL_VERIFICATION = "mandatory"
ACCOUNT_SESSION_REMEMBER = False
ACCOUNT_EMAIL_CONFIRMATION_EXPIRE_DAYS = 1
ACCOUNT_DEFAULT_HTTP_PROTOCOL = "http"
PASSWORD_RESET_TIMEOUT = 1800
AUTH_PASSWORD_VALIDATORS = [
    {
        "NAME": "django.contrib.auth.password_validation.MinimumLengthValidator",
        "OPTIONS": {"min_length": 12},
    },
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {
        "NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"
    },
]
SESSION_COOKIE_PATH = CSRF_COOKIE_PATH = "/account/"
SESSION_COOKIE_AGE = 43200
SESSION_COOKIE_NAME = "agama_session"
CSRF_COOKIE_NAME = "agama_csrf"
SESSION_COOKIE_HTTPONLY = CSRF_COOKIE_HTTPONLY = True
SESSION_COOKIE_SAMESITE = CSRF_COOKIE_SAMESITE = "Strict"
# Chromium includes the same-origin Origin on native form POSTs with this policy.
SECURE_REFERRER_POLICY = "same-origin"
DATA_UPLOAD_MAX_MEMORY_SIZE = 16384
DATA_UPLOAD_MAX_NUMBER_FIELDS = 24
EMAIL_HOST = os.environ.get("AGAMA_SMTP_HOST", "127.0.0.1")
EMAIL_PORT = int(os.environ.get("AGAMA_SMTP_PORT", "587"))
EMAIL_USE_TLS = True
EMAIL_TIMEOUT = 8
EMAIL_HOST_USER = os.environ.get("AGAMA_SMTP_USER", "")
EMAIL_HOST_PASSWORD = os.environ.get("AGAMA_SMTP_PASSWORD", "")
DEFAULT_FROM_EMAIL = os.environ.get("AGAMA_MAIL_FROM", "accounts@localhost")
OAUTH2_PROVIDER = {
    "SCOPES": {"model": "Create and manage your modeling jobs and experience"},
    "DEFAULT_SCOPES": ["model"],
    "ACCESS_TOKEN_EXPIRE_SECONDS": 3600,
    "OAUTH_DEVICE_VERIFICATION_URI": ORIGIN + "/account/oauth/device/",
    "COMPLIANT_BCP_RFC9700_TOKEN_STORAGE": True,
    "COMPLIANT_BCP_RFC9700_ACCESS_TOKEN_TRANSPORT": True,
    "COMPLIANT_BCP_RFC9700_IMPLICIT_GRANT": True,
    "COMPLIANT_BCP_RFC9700_PASSWORD_GRANT": True,
    "COMPLIANT_BCP_RFC9700_PKCE_METHOD": True,
    "COMPLIANT_BCP_RFC9700_AUTHZ_RESPONSE_ISS": True,
    "REFRESH_TOKEN_REUSE_PROTECTION": True,
    "ALLOWED_REDIRECT_URI_SCHEMES": ["https"],
    "OAUTH2_VALIDATOR_CLASS": "backend.accounts.oauth.DeviceValidator",
}
# Error reporting must not log account URLs containing confirmation or reset keys.
LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "handlers": {"null": {"class": "logging.NullHandler"}},
    "loggers": {
        "django.request": {"handlers": ["null"], "propagate": False},
        "django.security": {"handlers": ["null"], "propagate": False},
    },
}

# Domain-separated sandbox webhook key. Operators can rotate it independently.
BILLING_WEBHOOK_KEY = os.environ.get("AGAMA_BILLING_WEBHOOK_SECRET") or salted_hmac(
    "agama.billing.webhook.v1", "sandbox", secret=SECRET_KEY, algorithm="sha256"
).hexdigest()
if len(BILLING_WEBHOOK_KEY) < 32:
    raise ValueError("Use at least 32 characters for the sandbox webhook secret")

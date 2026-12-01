"""Development-only configuration, loaded by the server process."""

from dataclasses import dataclass, field
import math
import os
from urllib.parse import urlsplit


@dataclass(frozen=True)
class Settings:
    token: str = field(repr=False)
    provider: str
    model: str
    base_url: str = ""
    key: str = field(default="", repr=False)
    input_rate: float | None = None
    output_rate: float | None = None

    @classmethod
    def from_env(cls):
        token = os.getenv("AGAMA_DEV_TOKEN", "")
        if not (32 <= len(token) <= 128 and token.isascii() and token.isalnum()):
            raise ValueError("Set AGAMA_DEV_TOKEN to 32–128 random ASCII letters or digits")
        provider = os.getenv("AGAMA_PROVIDER", "demo")
        if provider == "demo":
            return cls(token, provider, "contract-fixture")
        if provider not in ("openai", "compatible"):
            raise ValueError("AGAMA_PROVIDER must be demo, openai or compatible")
        model = os.getenv("AGAMA_MODEL", "").strip()
        key_var = "OPENAI_API_KEY" if provider == "openai" else "AGAMA_PROVIDER_KEY"
        key = os.getenv(key_var, "")
        base = ("https://api.openai.com/v1" if provider == "openai"
                else os.getenv("AGAMA_BASE_URL", "").rstrip("/"))
        url = urlsplit(base)
        local = url.scheme == "http" and url.hostname in ("127.0.0.1", "::1")
        if not url.hostname or url.username or url.password or url.query or url.fragment or not (
            url.scheme == "https" or local
        ):
            raise ValueError("Use an HTTPS provider base URL or explicit loopback HTTP for local inference")
        if not model or (not local and not key):
            raise ValueError(f"Configure AGAMA_MODEL and server environment variable {key_var}")

        def price(name):
            value = os.getenv(name)
            if value is None:
                return None
            rate = float(value)
            if not math.isfinite(rate) or not 0 <= rate <= 1_000_000:
                raise ValueError(f"Invalid rate in {name}")
            return rate

        return cls(token, provider, model, base, key, price("AGAMA_INPUT_USD_PER_M"),
                   price("AGAMA_OUTPUT_USD_PER_M"))

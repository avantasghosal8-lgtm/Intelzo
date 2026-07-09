"""Central config, same blank-by-default/501-gated pattern as Backend/api's
app/settings.py — nothing here fabricates behavior when unconfigured.
"""

from __future__ import annotations

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env.local", extra="ignore")

    # This service's own public base URL — used to build the wss:// stream
    # URL embedded in the answer XML. E.g. "https://gateway.intelzo.in";
    # blank in local dev (no public HTTPS endpoint), fine for protocol-level
    # tests, not for a real Plivo call.
    public_base_url: str = ""

    livekit_url: str = ""
    livekit_api_key: str = ""
    livekit_api_secret: str = ""


settings = Settings()

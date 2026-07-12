"""Central config. All defaults point at the local docker-compose dev stack
(document/Phases/phase-2-multitenant-backend.md §8) — production values come
from env vars / AWS Secrets Manager once that infra exists (deferred, see
TODO.md).
"""

from __future__ import annotations

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env.local", extra="ignore")

    # Two Postgres URLs: app runtime uses asyncpg, Alembic migrations use the
    # sync psycopg2 driver (standard split — Alembic's migration runner isn't
    # async-native). Same DB, same credentials, different driver in the URL.
    database_url: str = (
        "postgresql+asyncpg://app_user:app_user_dev_only@localhost:5433/intelzo"
    )
    database_url_sync: str = (
        "postgresql+psycopg2://intelzo_owner:intelzo_dev_only@localhost:5433/intelzo"
    )
    database_url_owner: str = (
        "postgresql+asyncpg://intelzo_owner:intelzo_dev_only@localhost:5433/intelzo"
    )
    database_url_service: str = (
        "postgresql+asyncpg://service_user:service_user_dev_only@localhost:5433/intelzo"
    )

    redis_url: str = "redis://localhost:6380/0"

    jwt_secret: str = "dev-only-jwt-secret-change-in-production"
    jwt_algorithm: str = "HS256"
    jwt_expires_minutes: int = 60 * 24  # 24h, generous for dev
    # Phase 6 (document/Phases/phase-6-observability-security-and-scale.md
    # §4): "JWT rotation... service tokens scoped and rotated." Rotation
    # procedure (see document/Runbooks/secret-rotation.md): set
    # jwt_secret_previous to the *old* jwt_secret value, set jwt_secret to a
    # new one, deploy — tokens signed under the old secret keep validating
    # (auth.decode_jwt tries current, falls back to previous) until they
    # naturally expire (jwt_expires_minutes), then remove
    # jwt_secret_previous. Blank = no fallback, today's exact behavior.
    jwt_secret_previous: str = ""

    # Shared secret the agent/internal callers present via X-Service-Token.
    # Analogous to SARVAM_API_KEY-style env-var secrets elsewhere in the repo.
    service_token: str = "dev-only-service-token-change-in-production"
    # Same current/previous rotation pattern as jwt_secret_previous above —
    # rotate without a flag-day where every internal caller must update in
    # lockstep.
    service_token_previous: str = ""

    # Phase 3 (document/Phases/phase-3-portal-and-embed.md §4): self-hosted
    # only, no managed-cloud SDK/naming — user has confirmed they'll stand up
    # LiveKit and object storage themselves. Blank = "not configured yet";
    # routes that need these gate on that and return 501 rather than fake
    # data (see routers/embed_tokens.py, routers/calls.py).
    livekit_url: str = ""
    livekit_api_key: str = ""
    livekit_api_secret: str = ""
    embed_token_ttl_seconds: int = 300
    embed_rate_limit_per_minute: int = 20

    # Phase 6 (document/Phases/phase-6-observability-security-and-scale.md
    # §4): brute-force mitigation on the two login routes, keyed by caller IP
    # (app/rate_limit.py) — neither route has any other pre-auth identity to
    # key on.
    login_rate_limit_per_minute: int = 10

    # boto3 talks to any S3-compatible server via endpoint_url (e.g.
    # self-hosted MinIO) — not AWS-specific despite using the AWS SDK.
    object_storage_endpoint_url: str = ""
    object_storage_bucket: str = ""
    object_storage_region: str = "ap-south-1"
    object_storage_access_key: str = ""
    object_storage_secret_key: str = ""

    # Phase 3.2 (document/Phases/phase-3.2-flow-studio.md §3): the text
    # simulator (POST /call-flows/{id}/simulate) calls Sarvam's LLM directly
    # from the backend, standalone from AI/agent's own pipeline. Blank =
    # "not configured yet" — same 501-gating pattern as livekit_*/object_storage_*
    # above. Set your own key in Backend/api/.env.local; never copy
    # AI/agent's — treat each service's credential as independently rotatable.
    sarvam_api_key: str = ""

    # Needed when a tenant's voice config selects llm_provider="anthropic" —
    # the simulator resolves the tenant's own LLM choice so a portal preview
    # matches what a live call would use. Same blank/501 pattern as
    # sarvam_api_key above.
    anthropic_api_key: str = ""

    # Phase 3.4 (document/Phases/phase-3.4-connectors-and-actions.md): Fernet
    # key encrypting connector credentials at rest. Blank = connector
    # creation returns 501 (same gating pattern as everything else in this
    # settings module) rather than ever storing a credential unencrypted.
    # Generate one with: python -c "from cryptography.fernet import Fernet;
    # print(Fernet.generate_key().decode())"
    credentials_encryption_key: str = ""

    # Phase 4 (document/Phases/phase-4-telephony-and-sip.md §2/§7): Plivo is
    # the selected voice+SMS+WhatsApp provider — auth_id/auth_token from the
    # Plivo console, needed for the outbound Call API and the SMS/WhatsApp
    # connector adapters. Blank = 501, same gating pattern as everything else
    # here; never fabricate a call/send when these are unset.
    plivo_auth_id: str = ""
    plivo_auth_token: str = ""
    # Public base URL of AI/services/telephony-gateway (this backend calls
    # it to build the `answer_url` Plivo posts to when placing outbound
    # calls; the gateway is otherwise Plivo's direct counterparty, not
    # something Backend/api talks to for inbound calls). Blank = 501.
    telephony_gateway_base_url: str = ""
    # Simple per-tenant concurrent-outbound-call cap until Phase 5's real
    # plan-limit enforcement exists.
    max_concurrent_outbound_calls_per_tenant: int = 5
    # A released DID sits in `cooling_off` this long before being offered to
    # a different tenant, so a churned tenant's old customers don't reach an
    # unrelated business (document/Phases/phase-4-telephony-and-sip.md §3).
    did_cooling_off_days: int = 30

    # Phase 8 (document/Phases/phase-8-integration-studio-and-forms.md §3f):
    # app/egress_guard.py's SSRF guard blocks tenant connectors (webhook/
    # api_lookup/database) from reaching loopback/link-local/metadata
    # ranges unconditionally, and RFC1918 private ranges by default. Flip
    # this to true only for a self-hosted deployment that has deliberately
    # network-connected this instance to private tenant infra (an on-prem
    # PMS, a VPC-peered database) — false is the safe default for anyone
    # else running this codebase.
    egress_guard_allow_private_network: bool = False


settings = Settings()

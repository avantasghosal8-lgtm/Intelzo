"""Shared boto3 S3 client builder (Phase 6 — consolidates what
routers/calls.py's recording-url presigning used to construct inline;
AI/providers/tts_cache.py stays independent — it's a separate deployable
package with its own env-var-based config, not worth coupling to
Backend/api's settings module).

boto3 talks to any S3-compatible server via `endpoint_url` (e.g. self-hosted
MinIO) — not AWS-specific despite using the AWS SDK, same as every other
`object_storage_*`-gated feature in this codebase.
"""

from __future__ import annotations

import boto3
from botocore.client import Config as BotoConfig

from .settings import settings


def get_s3_client():
    return boto3.client(
        "s3",
        endpoint_url=settings.object_storage_endpoint_url or None,
        region_name=settings.object_storage_region,
        aws_access_key_id=settings.object_storage_access_key,
        aws_secret_access_key=settings.object_storage_secret_key,
        config=BotoConfig(signature_version="s3v4"),
    )


def is_configured() -> bool:
    return bool(settings.object_storage_bucket)

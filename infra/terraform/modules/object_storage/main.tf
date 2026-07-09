# S3 bucket for call recordings + TTS cache (Phase 5's boto3-based
# object-storage code — Backend/api/app/object_storage.py,
# AI/providers/src/intelzo_providers/tts_cache.py — already talks to any
# S3-compatible endpoint via `object_storage_endpoint_url`; pointing those
# env vars at this real bucket + an IAM instance role (see the iam module)
# makes both features work with zero code changes).
#
# No object versioning: app/retention.py's daily purge job and this
# bucket's own lifecycle rule below both *intend* to delete objects —
# versioning would fight that rather than add safety here.

data "aws_caller_identity" "current" {}

locals {
  bucket_name = "intelzo-${var.environment}-${data.aws_caller_identity.current.account_id}"
}

resource "aws_s3_bucket" "this" {
  bucket = local.bucket_name
  tags   = { Name = local.bucket_name, environment = var.environment }
}

resource "aws_s3_bucket_public_access_block" "this" {
  bucket                  = aws_s3_bucket.this.id
  block_public_acls       = true
  block_public_policy     = true
  ignore_public_acls      = true
  restrict_public_buckets = true
}

resource "aws_s3_bucket_server_side_encryption_configuration" "this" {
  bucket = aws_s3_bucket.this.id
  rule {
    apply_server_side_encryption_by_default {
      sse_algorithm = "aws:kms"
    }
    bucket_key_enabled = true
  }
}

resource "aws_s3_bucket_policy" "deny_insecure_transport" {
  bucket = aws_s3_bucket.this.id
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Sid       = "DenyInsecureTransport"
      Effect    = "Deny"
      Principal = "*"
      Action    = "s3:*"
      Resource  = ["${aws_s3_bucket.this.arn}", "${aws_s3_bucket.this.arn}/*"]
      Condition = { Bool = { "aws:SecureTransport" = "false" } }
    }]
  })
}

resource "aws_s3_bucket_lifecycle_configuration" "this" {
  bucket = aws_s3_bucket.this.id

  rule {
    id     = "recordings-retention"
    status = "Enabled"
    filter { prefix = "recordings/" }

    transition {
      days          = var.recording_transition_to_ia_days
      storage_class = "STANDARD_IA"
    }
    expiration {
      # Second, independent enforcement layer alongside app/retention.py's
      # daily purge job (which deletes per-tenant on Tenant.recording_retention_days)
      # — see this module's variables.tf. Set generously above the app-level
      # default so the app's own job is normally what deletes first; this is
      # a backstop, not the primary mechanism.
      days = var.recording_retention_days + 30
    }
  }

  rule {
    id     = "tts-cache-cost-bound"
    status = "Enabled"
    filter { prefix = "tts-cache/" }
    expiration {
      # Not a compliance requirement (this is synthesized audio, not
      # customer data) — just a cost-control bound on an otherwise
      # unbounded cache (Phase 5's AI/providers/tts_cache.py).
      days = 365
    }
  }
}

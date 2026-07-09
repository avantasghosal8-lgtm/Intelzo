variable "environment" {
  type = string
}

variable "s3_bucket_arn" {
  type = string
}

variable "db_master_user_secret_arn" {
  description = "So the app EC2 instance can fetch the RDS master password at boot without it ever being a Terraform variable/tfvars value."
  type        = string
}

variable "app_secrets_arn" {
  description = "ARN of a Secrets Manager secret (a single JSON blob: jwt_secret, service_token, sarvam_api_key, plivo_auth_id, plivo_auth_token, credentials_encryption_key) — created out-of-band (aws secretsmanager create-secret), never a Terraform variable/tfvars value. Both roles can read it — the agent worker only actually needs sarvam_api_key/service_token, but one shared secret is simpler than three near-identical ones."
  type        = string
}

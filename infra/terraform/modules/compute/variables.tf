variable "environment" {
  type = string
}

variable "vpc_id" {
  type = string
}

variable "public_subnet_ids" {
  type = list(string)
}

variable "private_subnet_ids" {
  type = list(string)
}

variable "app_security_group_id" {
  type = string
}

variable "agent_security_group_id" {
  type = string
}

variable "app_instance_profile_name" {
  type = string
}

variable "agent_instance_profile_name" {
  type = string
}

variable "app_instance_type" {
  type    = string
  default = "t3.medium"
}

variable "agent_instance_type" {
  type    = string
  default = "t3.medium"
}

variable "agent_asg_min" {
  type    = number
  default = 2
}

variable "agent_asg_max" {
  type    = number
  default = 6
}

variable "agent_asg_desired" {
  type    = number
  default = 2
}

variable "key_pair_name" {
  description = "Optional EC2 key pair for SSH fallback — leave null to rely on SSM Session Manager only (the iam module's roles already include it)."
  type        = string
  default     = null
}

variable "db_endpoint" {
  type = string
}

variable "db_name" {
  type = string
}

variable "db_master_user_secret_arn" {
  type = string
}

variable "s3_bucket_name" {
  type = string
}

variable "app_secrets_arn" {
  type = string
}

variable "aws_region" {
  type = string
}

variable "livekit_url" {
  description = "Self-hosted LiveKit server URL (wss://...) — blank means the LiveKit-dependent routes stay 501-gated, same as this deployment's dev-environment default (see Backend/api/app/settings.py)."
  type        = string
  default     = ""
}

variable "telephony_gateway_base_url" {
  description = "Public https://... URL for the telephony-gateway service (needs a real domain + TLS — not provisioned by this module, see README's 'not built this pass' section). Blank means outbound-call/Plivo-answer routes stay 501-gated."
  type        = string
  default     = ""
}

variable "otel_exporter_otlp_endpoint" {
  description = "Self-hosted OTel Collector endpoint (infra/observability's collector, or a prod equivalent) — blank means tracing stays a no-op, same gating as everywhere else."
  type        = string
  default     = ""
}

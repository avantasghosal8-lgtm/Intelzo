variable "aws_region" {
  type    = string
  default = "ap-south-1"
}

variable "azs" {
  type    = list(string)
  default = ["ap-south-1a", "ap-south-1b"]
}

variable "allowed_ssh_cidr" {
  description = "Leave null (default) to disable SSH and use SSM Session Manager instead"
  type        = string
  default     = null
}

variable "key_pair_name" {
  type    = string
  default = null
}

variable "app_secrets_arn" {
  description = "ARN of a pre-created Secrets Manager secret — see infra/terraform/README.md for the exact JSON shape expected."
  type        = string
}

variable "livekit_url" {
  type    = string
  default = ""
}

variable "telephony_gateway_base_url" {
  type    = string
  default = ""
}

variable "otel_exporter_otlp_endpoint" {
  type    = string
  default = ""
}

variable "aws_region" {
  type    = string
  default = "ap-south-1"
}

variable "azs" {
  type    = list(string)
  default = ["ap-south-1a", "ap-south-1b"]
}

variable "allowed_ssh_cidr" {
  type    = string
  default = null
}

variable "key_pair_name" {
  type    = string
  default = null
}

variable "app_secrets_arn" {
  type = string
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

variable "environment" {
  description = "dev | stage | prod — used for resource naming/tags"
  type        = string
}

variable "vpc_cidr" {
  description = "CIDR block for the VPC"
  type        = string
  default     = "10.20.0.0/16"
}

variable "azs" {
  description = "Availability zones to spread subnets across (2 minimum for RDS's subnet group)"
  type        = list(string)
}

variable "single_nat_gateway" {
  description = "One shared NAT gateway (cheaper, a single point of failure) vs. one per AZ. Fine for dev/stage; prod should set this false."
  type        = bool
  default     = true
}

variable "allowed_ssh_cidr" {
  description = "CIDR allowed to SSH into the app EC2 instance. Leave null to disable SSH entirely (use AWS Systems Manager Session Manager instead — the iam module's instance role already includes SSM access)."
  type        = string
  default     = null
}

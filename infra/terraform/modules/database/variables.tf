variable "environment" {
  type = string
}

variable "private_subnet_ids" {
  type = list(string)
}

variable "security_group_id" {
  type = string
}

variable "instance_class" {
  description = "e.g. db.t4g.medium — phase-6 doc §5's dev/stage starting point"
  type        = string
  default     = "db.t4g.medium"
}

variable "allocated_storage_gb" {
  type    = number
  default = 20
}

variable "multi_az" {
  description = "true for prod (see runbook: document/Runbooks/rds-failover.md). Single-AZ is fine for dev/stage."
  type        = bool
  default     = false
}

variable "backup_retention_days" {
  type    = number
  default = 7
}

variable "db_name" {
  type    = string
  default = "intelzo"
}

variable "db_master_username" {
  description = "Matches the *owner* role Backend/api's settings.database_url_owner expects — app_user/service_user are created by Alembic's initial migration (b95a305d3ca1_initial_schema_with_rls.py) against this DB, not by Terraform."
  type        = string
  default     = "intelzo_owner"
}

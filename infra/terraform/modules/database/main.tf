# RDS Postgres (document/Phases/phase-6-observability-security-and-scale.md
# §5: "start db.t4g.medium Multi-AZ" — Multi-AZ is a per-environment toggle
# here, on for prod, off for dev/stage per that doc's own sizing guidance).
#
# Uses manage_master_user_password=true (RDS-native, since ~2022) rather
# than requiring a pre-created Secrets Manager secret as a Terraform input —
# AWS creates and rotates the master password's secret itself; the app's
# own DB roles (app_user/service_user) are separate, created by Alembic's
# initial migration against this instance, not by Terraform at all (see
# Backend/api/alembic/versions/b95a305d3ca1_initial_schema_with_rls.py).

locals {
  name = "intelzo-${var.environment}"
}

resource "aws_db_subnet_group" "this" {
  name       = "${local.name}-db-subnets"
  subnet_ids = var.private_subnet_ids
  tags       = { Name = "${local.name}-db-subnets" }
}

resource "aws_db_instance" "this" {
  identifier     = "${local.name}-postgres"
  engine         = "postgres"
  engine_version = "15"
  instance_class = var.instance_class

  allocated_storage     = var.allocated_storage_gb
  max_allocated_storage = var.allocated_storage_gb * 4 # storage autoscaling ceiling
  storage_encrypted     = true

  db_name                     = var.db_name
  username                    = var.db_master_username
  manage_master_user_password = true

  db_subnet_group_name   = aws_db_subnet_group.this.name
  vpc_security_group_ids = [var.security_group_id]
  multi_az               = var.multi_az
  publicly_accessible    = false

  backup_retention_period   = var.backup_retention_days
  skip_final_snapshot       = var.environment != "prod"
  final_snapshot_identifier = var.environment == "prod" ? "${local.name}-postgres-final" : null
  deletion_protection       = var.environment == "prod"

  tags = { Name = "${local.name}-postgres", environment = var.environment }
}

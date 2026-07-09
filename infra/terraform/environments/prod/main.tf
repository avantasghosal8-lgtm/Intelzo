terraform {
  required_version = ">= 1.5"
  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "~> 5.0"
    }
  }
  # Phase 6 §2: "prod: separate EKS cluster + separate AWS account
  # (Organizations)" — reworked to plain EC2, but the *separate AWS
  # account* part of that guidance still stands. Point this at a prod-only
  # AWS account/credentials profile, not the same account as dev/stage.
}

provider "aws" {
  region = var.aws_region
  default_tags {
    tags = { project = "intelzo", environment = "prod", managed_by = "terraform" }
  }
}

module "network" {
  source             = "../../modules/network"
  environment        = "prod"
  azs                = var.azs
  allowed_ssh_cidr   = var.allowed_ssh_cidr
  single_nat_gateway = false # one NAT per AZ — no shared single point of failure in prod
}

module "database" {
  source                = "../../modules/database"
  environment           = "prod"
  private_subnet_ids    = module.network.private_subnet_ids
  security_group_id     = module.network.db_security_group_id
  instance_class        = "db.t4g.medium" # phase-6 doc §5 starting point — resize from real cost-per-tenant data
  multi_az              = true
  backup_retention_days = 14
}

module "object_storage" {
  source      = "../../modules/object_storage"
  environment = "prod"
}

module "iam" {
  source                    = "../../modules/iam"
  environment               = "prod"
  s3_bucket_arn             = module.object_storage.bucket_arn
  db_master_user_secret_arn = module.database.master_user_secret_arn
  app_secrets_arn           = var.app_secrets_arn
}

module "compute" {
  source                      = "../../modules/compute"
  environment                 = "prod"
  aws_region                  = var.aws_region
  vpc_id                      = module.network.vpc_id
  public_subnet_ids           = module.network.public_subnet_ids
  private_subnet_ids          = module.network.private_subnet_ids
  app_security_group_id       = module.network.app_security_group_id
  agent_security_group_id     = module.network.agent_security_group_id
  app_instance_profile_name   = module.iam.app_instance_profile_name
  agent_instance_profile_name = module.iam.agent_instance_profile_name
  app_instance_type           = "t3.large"
  agent_instance_type         = "t3.large"
  agent_asg_min               = 2 # phase-6 doc §5: "min 2 replicas"
  agent_asg_max               = 10
  agent_asg_desired           = 2
  key_pair_name               = var.key_pair_name
  db_endpoint                 = module.database.address
  db_name                     = module.database.db_name
  db_master_user_secret_arn   = module.database.master_user_secret_arn
  s3_bucket_name              = module.object_storage.bucket_name
  app_secrets_arn             = var.app_secrets_arn
  livekit_url                 = var.livekit_url
  telephony_gateway_base_url  = var.telephony_gateway_base_url
  otel_exporter_otlp_endpoint = var.otel_exporter_otlp_endpoint
}

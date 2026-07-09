terraform {
  required_version = ">= 1.5"
  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "~> 5.0"
    }
  }
}

provider "aws" {
  region = var.aws_region
  default_tags {
    tags = { project = "intelzo", environment = "stage", managed_by = "terraform" }
  }
}

module "network" {
  source           = "../../modules/network"
  environment      = "stage"
  azs              = var.azs
  allowed_ssh_cidr = var.allowed_ssh_cidr
}

module "database" {
  source             = "../../modules/database"
  environment        = "stage"
  private_subnet_ids = module.network.private_subnet_ids
  security_group_id  = module.network.db_security_group_id
  instance_class     = "db.t4g.medium"
  multi_az           = false # phase-6 doc §2: "stage: prod-shaped config" — but Multi-AZ is the one prod-only cost this env skips
}

module "object_storage" {
  source      = "../../modules/object_storage"
  environment = "stage"
}

module "iam" {
  source                    = "../../modules/iam"
  environment               = "stage"
  s3_bucket_arn             = module.object_storage.bucket_arn
  db_master_user_secret_arn = module.database.master_user_secret_arn
  app_secrets_arn           = var.app_secrets_arn
}

module "compute" {
  source                      = "../../modules/compute"
  environment                 = "stage"
  aws_region                  = var.aws_region
  vpc_id                      = module.network.vpc_id
  public_subnet_ids           = module.network.public_subnet_ids
  private_subnet_ids          = module.network.private_subnet_ids
  app_security_group_id       = module.network.app_security_group_id
  agent_security_group_id     = module.network.agent_security_group_id
  app_instance_profile_name   = module.iam.app_instance_profile_name
  agent_instance_profile_name = module.iam.agent_instance_profile_name
  app_instance_type           = "t3.medium"
  agent_instance_type         = "t3.medium"
  agent_asg_min               = 1
  agent_asg_max               = 4
  agent_asg_desired           = 1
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

# EC2 instance roles (Phase 6 §4: "IRSA (no static AWS keys in pods)" — the
# EC2 equivalent of that principle is an instance profile instead of
# baking `object_storage_access_key`/`object_storage_secret_key` into
# user_data. boto3 (Backend/api, AI/providers) picks up instance-role
# credentials automatically via its default credential chain — those two
# settings can stay blank in this deployment mode.
#
# Two roles, not one: the app instance additionally needs to read the RDS
# master password secret at boot (to run Alembic migrations); the agent
# worker ASG only ever talks to Backend/api's HTTP API and S3 (TTS cache),
# never Postgres directly — least-privilege, not just convenience.

locals {
  name = "intelzo-${var.environment}"
}

data "aws_iam_policy_document" "ec2_assume" {
  statement {
    actions = ["sts:AssumeRole"]
    principals {
      type        = "Service"
      identifiers = ["ec2.amazonaws.com"]
    }
  }
}

data "aws_iam_policy_document" "s3_access" {
  statement {
    sid       = "ObjectReadWrite"
    actions   = ["s3:GetObject", "s3:PutObject", "s3:DeleteObject"]
    resources = ["${var.s3_bucket_arn}/*"]
  }
  statement {
    sid       = "ListOwnBucket"
    actions   = ["s3:ListBucket"]
    resources = [var.s3_bucket_arn]
  }
}

data "aws_iam_policy_document" "db_secret_access" {
  statement {
    sid       = "ReadDbMasterSecret"
    actions   = ["secretsmanager:GetSecretValue"]
    resources = [var.db_master_user_secret_arn]
  }
}

data "aws_iam_policy_document" "app_secrets_access" {
  statement {
    sid       = "ReadAppSecrets"
    actions   = ["secretsmanager:GetSecretValue"]
    resources = [var.app_secrets_arn]
  }
}

# ECR pull only (docker-compose.prod.yml on both the app instance and the
# agent ASG pulls pre-built images — see infra/terraform/README.md's deploy
# section) — no push permission; that's CI's job, not the running instance's.
data "aws_iam_policy_document" "ecr_pull" {
  statement {
    sid       = "GetAuthToken"
    actions   = ["ecr:GetAuthorizationToken"]
    resources = ["*"]
  }
  statement {
    sid       = "PullImages"
    actions   = ["ecr:BatchGetImage", "ecr:GetDownloadUrlForLayer", "ecr:BatchCheckLayerAvailability"]
    resources = ["*"]
  }
}

# --- App instance (Backend/api + UI/portal + telephony-gateway) --------

resource "aws_iam_role" "app" {
  name               = "${local.name}-app"
  assume_role_policy = data.aws_iam_policy_document.ec2_assume.json
}

resource "aws_iam_role_policy" "app_s3" {
  name   = "${local.name}-app-s3"
  role   = aws_iam_role.app.id
  policy = data.aws_iam_policy_document.s3_access.json
}

resource "aws_iam_role_policy" "app_db_secret" {
  name   = "${local.name}-app-db-secret"
  role   = aws_iam_role.app.id
  policy = data.aws_iam_policy_document.db_secret_access.json
}

resource "aws_iam_role_policy_attachment" "app_ssm" {
  role       = aws_iam_role.app.name
  policy_arn = "arn:aws:iam::aws:policy/AmazonSSMManagedInstanceCore"
}

resource "aws_iam_role_policy" "app_ecr_pull" {
  name   = "${local.name}-app-ecr-pull"
  role   = aws_iam_role.app.id
  policy = data.aws_iam_policy_document.ecr_pull.json
}

resource "aws_iam_role_policy" "app_secrets" {
  name   = "${local.name}-app-secrets"
  role   = aws_iam_role.app.id
  policy = data.aws_iam_policy_document.app_secrets_access.json
}

resource "aws_iam_instance_profile" "app" {
  name = "${local.name}-app"
  role = aws_iam_role.app.name
}

# --- Agent worker ASG (AI/agent — HTTP-only to Backend/api, S3 for TTS cache) ---

resource "aws_iam_role" "agent" {
  name               = "${local.name}-agent"
  assume_role_policy = data.aws_iam_policy_document.ec2_assume.json
}

resource "aws_iam_role_policy" "agent_s3" {
  name   = "${local.name}-agent-s3"
  role   = aws_iam_role.agent.id
  policy = data.aws_iam_policy_document.s3_access.json
}

resource "aws_iam_role_policy_attachment" "agent_ssm" {
  role       = aws_iam_role.agent.name
  policy_arn = "arn:aws:iam::aws:policy/AmazonSSMManagedInstanceCore"
}

resource "aws_iam_role_policy" "agent_ecr_pull" {
  name   = "${local.name}-agent-ecr-pull"
  role   = aws_iam_role.agent.id
  policy = data.aws_iam_policy_document.ecr_pull.json
}

resource "aws_iam_role_policy" "agent_secrets" {
  name   = "${local.name}-agent-secrets"
  role   = aws_iam_role.agent.id
  policy = data.aws_iam_policy_document.app_secrets_access.json
}

resource "aws_iam_instance_profile" "agent" {
  name = "${local.name}-agent"
  role = aws_iam_role.agent.name
}

# App EC2 instance (Backend/api + UI/portal + telephony-gateway + Redis via
# docker-compose.prod.yml, rendered into user_data — see templates/) and an
# Auto Scaling Group of AI/agent worker instances (Phase 6 §5's HPA-on-EKS
# ask, reworked to plain EC2 per the user's decision — see README.md).

locals {
  name = "intelzo-${var.environment}"
}

data "aws_ami" "ubuntu" {
  most_recent = true
  owners      = ["099720109477"] # Canonical
  filter {
    name   = "name"
    values = ["ubuntu/images/hvm-ssd/ubuntu-jammy-22.04-amd64-server-*"]
  }
}

# --- App instance --------------------------------------------------------

resource "aws_instance" "app" {
  ami                    = data.aws_ami.ubuntu.id
  instance_type          = var.app_instance_type
  subnet_id              = var.public_subnet_ids[0]
  vpc_security_group_ids = [var.app_security_group_id]
  iam_instance_profile   = var.app_instance_profile_name
  key_name               = var.key_pair_name

  root_block_device {
    volume_size = 30
    encrypted   = true
  }

  user_data = templatefile("${path.module}/templates/app_user_data.sh.tftpl", {
    aws_region                  = var.aws_region
    db_endpoint                 = var.db_endpoint
    db_name                     = var.db_name
    db_secret_arn               = var.db_master_user_secret_arn
    app_secrets_arn             = var.app_secrets_arn
    s3_bucket                   = var.s3_bucket_name
    ecr_backend_image           = "${data.aws_caller_identity.current.account_id}.dkr.ecr.${var.aws_region}.amazonaws.com/${local.ecr_repo_names.backend}"
    ecr_portal_image            = "${data.aws_caller_identity.current.account_id}.dkr.ecr.${var.aws_region}.amazonaws.com/${local.ecr_repo_names.portal}"
    ecr_telephony_image         = "${data.aws_caller_identity.current.account_id}.dkr.ecr.${var.aws_region}.amazonaws.com/${local.ecr_repo_names.telephony}"
    livekit_url                 = var.livekit_url
    telephony_gateway_base_url  = var.telephony_gateway_base_url
    otel_exporter_otlp_endpoint = var.otel_exporter_otlp_endpoint
  })
  user_data_replace_on_change = true

  tags = { Name = "${local.name}-app", environment = var.environment }
}

resource "aws_eip" "app" {
  instance = aws_instance.app.id
  domain   = "vpc"
  tags     = { Name = "${local.name}-app-eip" }
}

data "aws_caller_identity" "current" {}

# --- Agent worker ASG ------------------------------------------------------

resource "aws_launch_template" "agent" {
  name_prefix   = "${local.name}-agent-"
  image_id      = data.aws_ami.ubuntu.id
  instance_type = var.agent_instance_type
  key_name      = var.key_pair_name

  iam_instance_profile {
    name = var.agent_instance_profile_name
  }

  vpc_security_group_ids = [var.agent_security_group_id]

  block_device_mappings {
    device_name = "/dev/sda1"
    ebs {
      volume_size = 20
      encrypted   = true
    }
  }

  user_data = base64encode(templatefile("${path.module}/templates/agent_user_data.sh.tftpl", {
    aws_region                  = var.aws_region
    app_secrets_arn             = var.app_secrets_arn
    s3_bucket                   = var.s3_bucket_name
    ecr_agent_image             = "${data.aws_caller_identity.current.account_id}.dkr.ecr.${var.aws_region}.amazonaws.com/${local.ecr_repo_names.agent}"
    backend_url                 = "http://${aws_eip.app.public_ip}:8000"
    livekit_url                 = var.livekit_url
    otel_exporter_otlp_endpoint = var.otel_exporter_otlp_endpoint
  }))

  tag_specifications {
    resource_type = "instance"
    tags          = { Name = "${local.name}-agent", environment = var.environment }
  }
}

resource "aws_autoscaling_group" "agent" {
  name                = "${local.name}-agent-asg"
  vpc_zone_identifier = var.private_subnet_ids
  min_size            = var.agent_asg_min
  max_size            = var.agent_asg_max
  desired_capacity    = var.agent_asg_desired
  health_check_type   = "EC2"

  launch_template {
    id      = aws_launch_template.agent.id
    version = "$Latest"
  }

  tag {
    key                 = "Name"
    value               = "${local.name}-agent"
    propagate_at_launch = true
  }
}

# CPU-based target tracking to start (phase-6 doc §5's real ask — "HPA on
# active-jobs-per-worker, a custom metric" — needs the agent to publish
# that metric itself, e.g. via CloudWatch PutMetricData from a LiveKit job
# hook; not built this phase, see README's "not built this pass" section).
resource "aws_autoscaling_policy" "agent_cpu" {
  name                   = "${local.name}-agent-cpu-target-tracking"
  autoscaling_group_name = aws_autoscaling_group.agent.name
  policy_type            = "TargetTrackingScaling"
  target_tracking_configuration {
    predefined_metric_specification {
      predefined_metric_type = "ASGAverageCPUUtilization"
    }
    target_value = 60.0 # phase-6 doc §5: "add nodes at ~60% sustained"
  }
}

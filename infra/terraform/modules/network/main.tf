# VPC + subnets + security groups for one Intelzo environment (dev/stage/prod).
# EC2 + RDS + S3 target (document/Phases/phase-6-observability-security-and-scale.md,
# reworked from the doc's original EKS text per the user's explicit decision
# to run plain EC2 instead — see HANDOVER.md/TODO.md for why).

locals {
  name = "intelzo-${var.environment}"
}

resource "aws_vpc" "this" {
  cidr_block           = var.vpc_cidr
  enable_dns_support   = true
  enable_dns_hostnames = true

  tags = { Name = local.name, environment = var.environment }
}

resource "aws_internet_gateway" "this" {
  vpc_id = aws_vpc.this.id
  tags   = { Name = "${local.name}-igw" }
}

# One public + one private subnet per AZ. Public: the app EC2 instance
# (Backend/api + UI/portal + telephony-gateway, all need to be internet
# reachable — see phase-4 doc's status note on telephony-gateway's
# public_base_url requirement). Private: RDS + the agent-worker ASG (no
# inbound need, outbound-only to Sarvam/LiveKit/Plivo via NAT).
resource "aws_subnet" "public" {
  count                   = length(var.azs)
  vpc_id                  = aws_vpc.this.id
  cidr_block              = cidrsubnet(var.vpc_cidr, 4, count.index)
  availability_zone       = var.azs[count.index]
  map_public_ip_on_launch = true
  tags                    = { Name = "${local.name}-public-${var.azs[count.index]}" }
}

resource "aws_subnet" "private" {
  count             = length(var.azs)
  vpc_id            = aws_vpc.this.id
  cidr_block        = cidrsubnet(var.vpc_cidr, 4, count.index + length(var.azs))
  availability_zone = var.azs[count.index]
  tags              = { Name = "${local.name}-private-${var.azs[count.index]}" }
}

resource "aws_route_table" "public" {
  vpc_id = aws_vpc.this.id
  route {
    cidr_block = "0.0.0.0/0"
    gateway_id = aws_internet_gateway.this.id
  }
  tags = { Name = "${local.name}-public-rt" }
}

resource "aws_route_table_association" "public" {
  count          = length(aws_subnet.public)
  subnet_id      = aws_subnet.public[count.index].id
  route_table_id = aws_route_table.public.id
}

# single_nat_gateway=true (dev/stage default): one NAT in the first public
# subnet, shared by every private subnet — cheaper, single point of
# failure. prod should set this false and get one NAT per AZ.
resource "aws_eip" "nat" {
  count  = var.single_nat_gateway ? 1 : length(var.azs)
  domain = "vpc"
  tags   = { Name = "${local.name}-nat-eip-${count.index}" }
}

resource "aws_nat_gateway" "this" {
  count         = var.single_nat_gateway ? 1 : length(var.azs)
  allocation_id = aws_eip.nat[count.index].id
  subnet_id     = aws_subnet.public[count.index].id
  tags          = { Name = "${local.name}-nat-${count.index}" }
  depends_on    = [aws_internet_gateway.this]
}

resource "aws_route_table" "private" {
  count  = length(var.azs)
  vpc_id = aws_vpc.this.id
  route {
    cidr_block     = "0.0.0.0/0"
    nat_gateway_id = var.single_nat_gateway ? aws_nat_gateway.this[0].id : aws_nat_gateway.this[count.index].id
  }
  tags = { Name = "${local.name}-private-rt-${count.index}" }
}

resource "aws_route_table_association" "private" {
  count          = length(aws_subnet.private)
  subnet_id      = aws_subnet.private[count.index].id
  route_table_id = aws_route_table.private[count.index].id
}

# --- Security groups ---------------------------------------------------

# The app instance: Backend/api (8000), UI/portal (3000, fronted by
# whatever reverse proxy the user puts in front — see infra README, no
# ALB/WAF built this phase, deliberately deferred), telephony-gateway
# (8100 HTTP + its own WS route) — all three need to be reachable from the
# internet (portal for tenant admins, telephony-gateway for Plivo's
# webhooks/media stream per phase-4 doc's status note).
resource "aws_security_group" "app" {
  name_prefix = "${local.name}-app-"
  vpc_id      = aws_vpc.this.id

  ingress {
    description = "Backend/api"
    from_port   = 8000
    to_port     = 8000
    protocol    = "tcp"
    cidr_blocks = ["0.0.0.0/0"]
  }
  ingress {
    description = "UI/portal"
    from_port   = 3000
    to_port     = 3000
    protocol    = "tcp"
    cidr_blocks = ["0.0.0.0/0"]
  }
  ingress {
    description = "telephony-gateway (Plivo webhooks + wss:// media stream)"
    from_port   = 8100
    to_port     = 8100
    protocol    = "tcp"
    cidr_blocks = ["0.0.0.0/0"]
  }
  dynamic "ingress" {
    for_each = var.allowed_ssh_cidr == null ? [] : [var.allowed_ssh_cidr]
    content {
      description = "SSH (optional — omit allowed_ssh_cidr to disable and use SSM Session Manager instead)"
      from_port   = 22
      to_port     = 22
      protocol    = "tcp"
      cidr_blocks = [ingress.value]
    }
  }
  egress {
    from_port   = 0
    to_port     = 0
    protocol    = "-1"
    cidr_blocks = ["0.0.0.0/0"]
  }

  tags = { Name = "${local.name}-app-sg" }
}

# AI/agent worker ASG: no inbound at all (LiveKit job workers connect
# outbound to LIVEKIT_URL, they don't accept connections — see
# AI/agent/src/agent.py's module docstring), outbound-only via NAT.
resource "aws_security_group" "agent" {
  name_prefix = "${local.name}-agent-"
  vpc_id      = aws_vpc.this.id

  egress {
    from_port   = 0
    to_port     = 0
    protocol    = "-1"
    cidr_blocks = ["0.0.0.0/0"]
  }

  tags = { Name = "${local.name}-agent-sg" }
}

# RDS: only the app instance and the agent workers ever need to reach
# Postgres directly (agent workers don't today, but keeping this open to
# both avoids a surprise if that changes — Backend/api is the only current
# caller).
resource "aws_security_group" "db" {
  name_prefix = "${local.name}-db-"
  vpc_id      = aws_vpc.this.id

  ingress {
    description     = "Postgres from the app instance"
    from_port       = 5432
    to_port         = 5432
    protocol        = "tcp"
    security_groups = [aws_security_group.app.id, aws_security_group.agent.id]
  }

  tags = { Name = "${local.name}-db-sg" }
}

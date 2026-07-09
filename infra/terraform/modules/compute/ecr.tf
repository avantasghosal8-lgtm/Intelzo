# One ECR repo per deployable service — pushed to by CI (not built this
# phase; see infra/terraform/README.md's deploy section), pulled by the app
# EC2 instance / agent ASG's docker-compose (both instance roles get
# ecr:BatchGetImage/GetDownloadUrlForLayer via the iam module).

locals {
  ecr_repo_names = {
    backend   = "intelzo-${var.environment}-backend-api"
    portal    = "intelzo-${var.environment}-portal"
    telephony = "intelzo-${var.environment}-telephony-gateway"
    agent     = "intelzo-${var.environment}-agent"
  }
}

resource "aws_ecr_repository" "this" {
  for_each             = local.ecr_repo_names
  name                 = each.value
  image_tag_mutability = "MUTABLE"

  image_scanning_configuration {
    scan_on_push = true # Trivy is CI-side (phase-6 doc §4); this is the registry-side equivalent
  }

  tags = { environment = var.environment }
}

resource "aws_ecr_lifecycle_policy" "this" {
  for_each   = aws_ecr_repository.this
  repository = each.value.name
  policy = jsonencode({
    rules = [{
      rulePriority = 1
      description  = "keep the last 10 images"
      selection = {
        tagStatus   = "any"
        countType   = "imageCountMoreThan"
        countNumber = 10
      }
      action = { type = "expire" }
    }]
  })
}

output "app_public_ip" {
  value = aws_eip.app.public_ip
}

output "app_instance_id" {
  value = aws_instance.app.id
}

output "ecr_repository_urls" {
  value = { for k, repo in aws_ecr_repository.this : k => repo.repository_url }
}

output "agent_autoscaling_group_name" {
  value = aws_autoscaling_group.agent.name
}

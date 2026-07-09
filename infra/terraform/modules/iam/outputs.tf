output "app_instance_profile_name" {
  value = aws_iam_instance_profile.app.name
}

output "agent_instance_profile_name" {
  value = aws_iam_instance_profile.agent.name
}

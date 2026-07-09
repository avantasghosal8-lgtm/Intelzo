output "endpoint" {
  value = aws_db_instance.this.endpoint
}

output "address" {
  value = aws_db_instance.this.address
}

output "master_user_secret_arn" {
  description = "AWS-managed Secrets Manager secret holding the master password (manage_master_user_password=true) — fetch it at instance boot (compute module's user_data) rather than passing the password through any Terraform state/variable."
  value       = aws_db_instance.this.master_user_secret[0].secret_arn
}

output "db_name" {
  value = aws_db_instance.this.db_name
}

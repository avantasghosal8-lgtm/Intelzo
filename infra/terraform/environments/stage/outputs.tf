output "app_public_ip" {
  value = module.compute.app_public_ip
}

output "ecr_repository_urls" {
  value = module.compute.ecr_repository_urls
}

output "db_endpoint" {
  value = module.database.endpoint
}

output "s3_bucket_name" {
  value = module.object_storage.bucket_name
}

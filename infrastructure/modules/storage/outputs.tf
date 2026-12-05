output "bucket_name" {
  description = "Имя бакета артефактов (удалённое хранилище DVC и модели)."
  value       = google_storage_bucket.artifacts.name
}

output "bucket_url" {
  description = "Адрес бакета для dvc remote add."
  value       = google_storage_bucket.artifacts.url
}

output "workload_service_account" {
  description = "Сервисный аккаунт Google для подов с доступом к бакету."
  value       = google_service_account.workload.email
}

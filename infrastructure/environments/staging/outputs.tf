output "cluster_name" {
  description = "Значение переменной GitHub GKE_CLUSTER."
  value       = module.kubernetes.cluster_name
}

output "cluster_location" {
  description = "Значение переменной GitHub GKE_LOCATION."
  value       = module.kubernetes.location
}

output "get_credentials" {
  description = "Команда для подключения kubectl к кластеру."
  value       = "gcloud container clusters get-credentials ${module.kubernetes.cluster_name} --location ${module.kubernetes.location} --project ${var.project_id}"
}

output "artifacts_bucket" {
  description = "Бакет артефактов: удалённое хранилище DVC и модели."
  value       = module.storage.bucket_url
}

output "workload_service_account" {
  description = "Сервисный аккаунт Google для подов с доступом к бакету (аннотация iam.gke.io/gcp-service-account)."
  value       = module.storage.workload_service_account
}

output "alert_policies" {
  description = "Политики оповещений Cloud Monitoring."
  value       = module.monitoring.alert_policies
}

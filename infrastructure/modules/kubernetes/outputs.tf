output "cluster_name" {
  description = "Имя кластера GKE."
  value       = google_container_cluster.cluster.name
}

output "location" {
  description = "Зона или регион кластера."
  value       = google_container_cluster.cluster.location
}

output "endpoint" {
  description = "Публичный адрес API-сервера."
  value       = google_container_cluster.cluster.endpoint
  sensitive   = true
}

output "workload_pool" {
  description = "Пул Workload Identity кластера."
  value       = google_container_cluster.cluster.workload_identity_config[0].workload_pool
}

output "node_service_account" {
  description = "Сервисный аккаунт узлов."
  value       = google_service_account.nodes.email
}

output "network_id" {
  description = "Идентификатор сети VPC."
  value       = google_compute_network.vpc.id
}

output "network_name" {
  description = "Имя сети VPC."
  value       = google_compute_network.vpc.name
}

output "subnetwork_id" {
  description = "Идентификатор подсети узлов."
  value       = google_compute_subnetwork.nodes.id
}

output "pods_range_name" {
  description = "Имя вторичного диапазона для подов."
  value       = "pods"
}

output "services_range_name" {
  description = "Имя вторичного диапазона для сервисов."
  value       = "services"
}

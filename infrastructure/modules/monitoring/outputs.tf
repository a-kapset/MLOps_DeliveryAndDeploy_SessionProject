output "dashboard_id" {
  description = "Идентификатор дашборда Cloud Monitoring."
  value       = google_monitoring_dashboard.cluster.id
}

output "alert_policies" {
  description = "Имена политик оповещений."
  value = concat(
    [
      google_monitoring_alert_policy.node_cpu.name,
      google_monitoring_alert_policy.container_restarts.name,
      google_monitoring_alert_policy.backend_errors.name,
    ],
    google_monitoring_alert_policy.uptime[*].name,
  )
}

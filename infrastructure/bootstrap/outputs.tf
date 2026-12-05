output "state_bucket" {
  description = "Бакет для remote state окружений: передаётся в terraform init -backend-config."
  value       = google_storage_bucket.terraform_state.name
}

output "workload_identity_provider" {
  description = "Значение переменной GitHub GCP_WIF_PROVIDER."
  value       = google_iam_workload_identity_pool_provider.github.name
}

output "deployer_service_account" {
  description = "Значение переменной GitHub GCP_SERVICE_ACCOUNT."
  value       = google_service_account.deployer.email
}

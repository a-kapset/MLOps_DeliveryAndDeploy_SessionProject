variable "project_id" {
  description = "Идентификатор проекта Google Cloud."
  type        = string
}

variable "region" {
  description = "Регион бакета с состоянием Terraform."
  type        = string
  default     = "europe-west1"
}

variable "github_repository" {
  description = "Репозиторий owner/name, workflow которого получают доступ через Workload Identity Federation."
  type        = string
  default     = "a-kapset/MLOps_DeliveryAndDeploy_SessionProject"
}

variable "github_environment" {
  description = "Окружение GitHub, из которого разрешено действовать от имени сервисного аккаунта выкладки."
  type        = string
  default     = "production"
}

variable "force_destroy_state" {
  description = "Удалять бакет состояния вместе с объектами при terraform destroy."
  type        = bool
  default     = false
}

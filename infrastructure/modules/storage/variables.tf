variable "project_id" {
  description = "Идентификатор проекта Google Cloud."
  type        = string
}

variable "environment" {
  description = "Имя окружения: staging или production."
  type        = string
}

variable "location" {
  description = "Регион бакета."
  type        = string
}

variable "force_destroy" {
  description = "Удалять бакет вместе с объектами при terraform destroy."
  type        = bool
}

variable "noncurrent_retention_days" {
  description = "Через сколько дней удаляются старые версии объектов."
  type        = number
  default     = 30
}

variable "workload_pool" {
  description = "Пул Workload Identity кластера."
  type        = string
}

variable "kubernetes_service_accounts" {
  description = "ServiceAccount Kubernetes в виде namespace/name, которым разрешено читать бакет через Workload Identity."
  type        = list(string)
  default     = []
}

variable "writer_members" {
  description = "Участники IAM с правом записи в бакет (например, сервисный аккаунт CI)."
  type        = list(string)
  default     = []
}

variable "project_id" {
  description = "Идентификатор проекта Google Cloud."
  type        = string
}

variable "environment" {
  description = "Имя окружения."
  type        = string
  default     = "staging"
}

variable "region" {
  description = "Регион сети и бакета."
  type        = string
  default     = "europe-west1"
}

variable "cluster_location" {
  description = "Зона кластера: зональный кластер дешевле и подходит для проверочного окружения."
  type        = string
  default     = "europe-west1-b"
}

variable "cidr" {
  description = "Диапазоны адресов: узлы, поды, сервисы, управляющий слой."
  type = object({
    nodes         = string
    pods          = string
    services      = string
    control_plane = string
  })
  default = {
    nodes         = "10.10.0.0/20"
    pods          = "10.20.0.0/16"
    services      = "10.30.0.0/20"
    control_plane = "172.16.0.0/28"
  }
}

variable "authorized_networks" {
  description = "Адреса, из которых открыт API-сервер: рабочая машина и раннеры CI."
  type = list(object({
    cidr_block   = string
    display_name = string
  }))
}

variable "deletion_protection" {
  description = "Запрет удаления кластера: в staging выключен, окружение создаётся и удаляется целиком."
  type        = bool
  default     = false
}

variable "cpu_pool" {
  description = "Пул CPU-узлов."
  type = object({
    machine_type = string
    min_nodes    = number
    max_nodes    = number
    disk_size_gb = number
    spot         = bool
  })
  default = {
    machine_type = "e2-standard-2"
    min_nodes    = 2
    max_nodes    = 4
    disk_size_gb = 50
    spot         = true
  }
}

variable "gpu_pool" {
  description = "Пул GPU-узлов; в staging выключен."
  type = object({
    enabled          = bool
    machine_type     = string
    accelerator_type = string
    max_nodes        = number
    disk_size_gb     = number
    spot             = bool
  })
  default = {
    enabled          = false
    machine_type     = "n1-standard-4"
    accelerator_type = "nvidia-tesla-t4"
    max_nodes        = 1
    disk_size_gb     = 50
    spot             = true
  }
}

variable "storage_force_destroy" {
  description = "Удалять бакет артефактов вместе с объектами."
  type        = bool
  default     = true
}

variable "storage_readers" {
  description = "ServiceAccount Kubernetes (namespace/name) с доступом на чтение к бакету."
  type        = list(string)
  default     = ["credit-scoring-staging/trainer"]
}

variable "storage_writers" {
  description = "Участники IAM с правом записи в бакет."
  type        = list(string)
  default     = []
}

variable "alert_email" {
  description = "Почта для оповещений Cloud Monitoring."
  type        = string
  default     = ""
}

variable "uptime_host" {
  description = "Внешнее имя API для проверки доступности."
  type        = string
  default     = ""
}

variable "project_id" {
  description = "Идентификатор проекта Google Cloud."
  type        = string
}

variable "environment" {
  description = "Имя окружения."
  type        = string
  default     = "production"
}

variable "region" {
  description = "Регион сети и бакета."
  type        = string
  default     = "europe-west1"
}

variable "cluster_location" {
  description = "Регион кластера: региональный кластер держит управляющий слой и узлы в трёх зонах."
  type        = string
  default     = "europe-west1"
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
    nodes         = "10.40.0.0/20"
    pods          = "10.50.0.0/16"
    services      = "10.60.0.0/20"
    control_plane = "172.16.0.16/28"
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
  description = "Запрет удаления кластера."
  type        = bool
  default     = true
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
    machine_type = "e2-standard-4"
    min_nodes    = 1
    max_nodes    = 4
    disk_size_gb = 100
    spot         = false
  }
}

variable "gpu_pool" {
  description = "Пул GPU-узлов для пакетного инференса и переобучения."
  type = object({
    enabled          = bool
    machine_type     = string
    accelerator_type = string
    max_nodes        = number
    disk_size_gb     = number
    spot             = bool
  })
  default = {
    enabled          = true
    machine_type     = "n1-standard-4"
    accelerator_type = "nvidia-tesla-t4"
    max_nodes        = 2
    disk_size_gb     = 100
    spot             = false
  }
}

variable "storage_force_destroy" {
  description = "Удалять бакет артефактов вместе с объектами."
  type        = bool
  default     = false
}

variable "storage_readers" {
  description = "ServiceAccount Kubernetes (namespace/name) с доступом на чтение к бакету."
  type        = list(string)
  default     = ["credit-scoring-production/trainer"]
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

variable "project_id" {
  description = "Идентификатор проекта Google Cloud."
  type        = string
}

variable "environment" {
  description = "Имя окружения: staging или production."
  type        = string
}

variable "location" {
  description = "Зона (зональный кластер) или регион (региональный кластер)."
  type        = string
}

variable "network_id" {
  description = "Идентификатор сети VPC из модуля network."
  type        = string
}

variable "subnetwork_id" {
  description = "Идентификатор подсети узлов из модуля network."
  type        = string
}

variable "pods_range_name" {
  description = "Имя вторичного диапазона для подов."
  type        = string
}

variable "services_range_name" {
  description = "Имя вторичного диапазона для сервисов."
  type        = string
}

variable "control_plane_cidr" {
  description = "Диапазон /28 для приватного управляющего слоя."
  type        = string
}

variable "authorized_networks" {
  description = "Сети, из которых разрешён доступ к API-серверу (master authorized networks)."
  type = list(object({
    cidr_block   = string
    display_name = string
  }))
}

variable "node_tag" {
  description = "Сетевой тег узлов для правил firewall."
  type        = string
}

variable "release_channel" {
  description = "Канал обновлений GKE: RAPID, REGULAR или STABLE."
  type        = string
  default     = "REGULAR"
}

variable "deletion_protection" {
  description = "Запрет удаления кластера через Terraform."
  type        = bool
}

variable "cpu_pool" {
  description = "Пул CPU-узлов: тип машины, границы автомасштабирования (в региональном кластере на каждую зону), spot-узлы."
  type = object({
    machine_type = string
    min_nodes    = number
    max_nodes    = number
    disk_size_gb = number
    spot         = bool
  })
}

variable "gpu_pool" {
  description = "Пул GPU-узлов: масштабируется от нуля, узлы помечены taint nvidia.com/gpu."
  type = object({
    enabled          = bool
    machine_type     = string
    accelerator_type = string
    max_nodes        = number
    disk_size_gb     = number
    spot             = bool
  })
}

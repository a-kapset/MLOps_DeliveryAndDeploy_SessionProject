variable "project_id" {
  description = "Идентификатор проекта Google Cloud."
  type        = string
}

variable "environment" {
  description = "Имя окружения: staging или production."
  type        = string
}

variable "region" {
  description = "Регион подсети, Cloud Router и Cloud NAT."
  type        = string
}

variable "nodes_cidr" {
  description = "Основной диапазон подсети для узлов кластера."
  type        = string
}

variable "pods_cidr" {
  description = "Вторичный диапазон для подов (VPC-native кластер)."
  type        = string
}

variable "services_cidr" {
  description = "Вторичный диапазон для сервисов Kubernetes."
  type        = string
}

variable "control_plane_cidr" {
  description = "Диапазон /28 управляющего слоя приватного кластера: ему открыты порты admission webhook на узлах."
  type        = string
}

variable "node_tag" {
  description = "Сетевой тег узлов, к которому привязаны правила firewall."
  type        = string
}

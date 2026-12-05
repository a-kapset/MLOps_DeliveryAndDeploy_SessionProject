variable "project_id" {
  description = "Идентификатор проекта Google Cloud."
  type        = string
}

variable "environment" {
  description = "Имя окружения: staging или production."
  type        = string
}

variable "cluster_name" {
  description = "Имя кластера GKE, метрики которого отслеживаются."
  type        = string
}

variable "namespace_prefix" {
  description = "Префикс namespace приложения: credit-scoring охватывает staging и production."
  type        = string
}

variable "alert_email" {
  description = "Почта для уведомлений; пустая строка отключает канал."
  type        = string
  default     = ""
}

variable "uptime_host" {
  description = "Внешнее имя API для проверки доступности /health по HTTPS; пустая строка отключает проверку."
  type        = string
  default     = ""
}

variable "node_cpu_threshold" {
  description = "Порог загрузки CPU узла (доля от выделяемого)."
  type        = number
  default     = 0.8
}

variable "restart_threshold" {
  description = "Допустимое число перезапусков контейнера за 15 минут."
  type        = number
  default     = 3
}

variable "error_log_threshold" {
  description = "Допустимое число записей ERROR в логах backend за 5 минут."
  type        = number
  default     = 10
}

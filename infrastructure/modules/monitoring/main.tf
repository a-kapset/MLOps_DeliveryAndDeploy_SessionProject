locals {
  cluster_filter   = "resource.label.\"cluster_name\"=\"${var.cluster_name}\""
  namespace_filter = "${local.cluster_filter} AND resource.label.\"namespace_name\"=starts_with(\"${var.namespace_prefix}\")"
  channels         = google_monitoring_notification_channel.email[*].id
}

resource "google_monitoring_notification_channel" "email" {
  count = var.alert_email == "" ? 0 : 1

  project      = var.project_id
  display_name = "credit-scoring ${var.environment}: почта дежурного"
  type         = "email"

  labels = {
    email_address = var.alert_email
  }
}

resource "google_logging_metric" "backend_errors" {
  project = var.project_id
  name    = "credit_scoring_${var.environment}_backend_errors"
  filter = join(" AND ", [
    "resource.type=\"k8s_container\"",
    "resource.labels.cluster_name=\"${var.cluster_name}\"",
    "resource.labels.namespace_name=~\"^${var.namespace_prefix}\"",
    "resource.labels.container_name=\"backend\"",
    "jsonPayload.level=\"ERROR\"",
  ])

  metric_descriptor {
    metric_kind = "DELTA"
    value_type  = "INT64"
    unit        = "1"
  }
}

resource "google_monitoring_alert_policy" "node_cpu" {
  project               = var.project_id
  display_name          = "credit-scoring ${var.environment}: загрузка CPU узлов"
  combiner              = "OR"
  notification_channels = local.channels

  conditions {
    display_name = "CPU узла выше ${var.node_cpu_threshold * 100} % из выделяемого"

    condition_threshold {
      filter          = "resource.type=\"k8s_node\" AND ${local.cluster_filter} AND metric.type=\"kubernetes.io/node/cpu/allocatable_utilization\""
      comparison      = "COMPARISON_GT"
      threshold_value = var.node_cpu_threshold
      duration        = "600s"

      aggregations {
        alignment_period   = "60s"
        per_series_aligner = "ALIGN_MEAN"
      }
    }
  }

  documentation {
    content   = "Узлы кластера ${var.cluster_name} загружены дольше 10 минут. Проверить HPA и автомасштабирование пула cpu."
    mime_type = "text/markdown"
  }
}

resource "google_monitoring_alert_policy" "container_restarts" {
  project               = var.project_id
  display_name          = "credit-scoring ${var.environment}: перезапуски контейнеров"
  combiner              = "OR"
  notification_channels = local.channels

  conditions {
    display_name = "Больше ${var.restart_threshold} перезапусков за 15 минут"

    condition_threshold {
      filter          = "resource.type=\"k8s_container\" AND ${local.namespace_filter} AND metric.type=\"kubernetes.io/container/restart_count\""
      comparison      = "COMPARISON_GT"
      threshold_value = var.restart_threshold
      duration        = "0s"

      aggregations {
        alignment_period     = "900s"
        per_series_aligner   = "ALIGN_DELTA"
        cross_series_reducer = "REDUCE_SUM"
        group_by_fields      = ["resource.label.\"container_name\""]
      }
    }
  }

  documentation {
    content   = "Контейнеры в ${var.namespace_prefix}* перезапускаются. Проверить события пода и логи предыдущего запуска."
    mime_type = "text/markdown"
  }
}

resource "google_monitoring_alert_policy" "backend_errors" {
  project               = var.project_id
  display_name          = "credit-scoring ${var.environment}: ошибки в логах backend"
  combiner              = "OR"
  notification_channels = local.channels

  conditions {
    display_name = "Больше ${var.error_log_threshold} записей уровня ERROR за 5 минут"

    condition_threshold {
      filter          = "resource.type=\"k8s_container\" AND metric.type=\"logging.googleapis.com/user/${google_logging_metric.backend_errors.name}\""
      comparison      = "COMPARISON_GT"
      threshold_value = var.error_log_threshold
      duration        = "0s"

      aggregations {
        alignment_period     = "300s"
        per_series_aligner   = "ALIGN_DELTA"
        cross_series_reducer = "REDUCE_SUM"
      }
    }
  }

  documentation {
    content   = "Backend пишет ошибки. Открыть логи контейнера backend в Logs Explorer с фильтром jsonPayload.level=\"ERROR\"."
    mime_type = "text/markdown"
  }
}

resource "google_monitoring_uptime_check_config" "api" {
  count = var.uptime_host == "" ? 0 : 1

  project      = var.project_id
  display_name = "credit-scoring ${var.environment}: /health"
  timeout      = "10s"
  period       = "60s"

  http_check {
    path         = "/health"
    port         = 443
    use_ssl      = true
    validate_ssl = true
  }

  monitored_resource {
    type = "uptime_url"
    labels = {
      project_id = var.project_id
      host       = var.uptime_host
    }
  }
}

resource "google_monitoring_alert_policy" "uptime" {
  count = var.uptime_host == "" ? 0 : 1

  project               = var.project_id
  display_name          = "credit-scoring ${var.environment}: API недоступен"
  combiner              = "OR"
  notification_channels = local.channels

  conditions {
    display_name = "Проверка /health не проходит"

    condition_threshold {
      filter          = "resource.type=\"uptime_url\" AND metric.type=\"monitoring.googleapis.com/uptime_check/check_passed\" AND metric.label.\"check_id\"=\"${google_monitoring_uptime_check_config.api[0].uptime_check_id}\""
      comparison      = "COMPARISON_GT"
      threshold_value = 1
      duration        = "120s"

      aggregations {
        alignment_period     = "60s"
        per_series_aligner   = "ALIGN_NEXT_OLDER"
        cross_series_reducer = "REDUCE_COUNT_FALSE"
        group_by_fields      = ["resource.label.\"host\""]
      }
    }
  }
}

resource "google_monitoring_dashboard" "cluster" {
  project = var.project_id
  dashboard_json = jsonencode({
    displayName = "credit-scoring ${var.environment}"
    gridLayout = {
      columns = "2"
      widgets = [
        {
          title = "CPU узлов, доля выделяемого"
          xyChart = {
            dataSets = [{
              plotType   = "LINE"
              targetAxis = "Y1"
              timeSeriesQuery = {
                timeSeriesFilter = {
                  filter      = "resource.type=\"k8s_node\" AND ${local.cluster_filter} AND metric.type=\"kubernetes.io/node/cpu/allocatable_utilization\""
                  aggregation = { alignmentPeriod = "60s", perSeriesAligner = "ALIGN_MEAN" }
                }
              }
            }]
          }
        },
        {
          title = "Память контейнеров ${var.namespace_prefix}*"
          xyChart = {
            dataSets = [{
              plotType   = "LINE"
              targetAxis = "Y1"
              timeSeriesQuery = {
                timeSeriesFilter = {
                  filter = "resource.type=\"k8s_container\" AND ${local.namespace_filter} AND metric.type=\"kubernetes.io/container/memory/used_bytes\""
                  aggregation = {
                    alignmentPeriod    = "60s"
                    perSeriesAligner   = "ALIGN_MEAN"
                    crossSeriesReducer = "REDUCE_SUM"
                    groupByFields      = ["resource.label.\"container_name\""]
                  }
                }
              }
            }]
          }
        },
        {
          title = "Перезапуски контейнеров"
          xyChart = {
            dataSets = [{
              plotType   = "STACKED_BAR"
              targetAxis = "Y1"
              timeSeriesQuery = {
                timeSeriesFilter = {
                  filter = "resource.type=\"k8s_container\" AND ${local.namespace_filter} AND metric.type=\"kubernetes.io/container/restart_count\""
                  aggregation = {
                    alignmentPeriod    = "300s"
                    perSeriesAligner   = "ALIGN_DELTA"
                    crossSeriesReducer = "REDUCE_SUM"
                    groupByFields      = ["resource.label.\"container_name\""]
                  }
                }
              }
            }]
          }
        },
        {
          title = "Ошибки в логах backend"
          xyChart = {
            dataSets = [{
              plotType   = "STACKED_BAR"
              targetAxis = "Y1"
              timeSeriesQuery = {
                timeSeriesFilter = {
                  filter = "resource.type=\"k8s_container\" AND metric.type=\"logging.googleapis.com/user/${google_logging_metric.backend_errors.name}\""
                  aggregation = {
                    alignmentPeriod    = "300s"
                    perSeriesAligner   = "ALIGN_DELTA"
                    crossSeriesReducer = "REDUCE_SUM"
                  }
                }
              }
            }]
          }
        },
      ]
    }
  })
}

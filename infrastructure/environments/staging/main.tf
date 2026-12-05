module "network" {
  source = "../../modules/network"

  project_id         = var.project_id
  environment        = var.environment
  region             = var.region
  nodes_cidr         = var.cidr.nodes
  pods_cidr          = var.cidr.pods
  services_cidr      = var.cidr.services
  control_plane_cidr = var.cidr.control_plane
  node_tag           = local.node_tag
}

module "kubernetes" {
  source = "../../modules/kubernetes"

  project_id          = var.project_id
  environment         = var.environment
  location            = var.cluster_location
  network_id          = module.network.network_id
  subnetwork_id       = module.network.subnetwork_id
  pods_range_name     = module.network.pods_range_name
  services_range_name = module.network.services_range_name
  control_plane_cidr  = var.cidr.control_plane
  authorized_networks = var.authorized_networks
  node_tag            = local.node_tag
  deletion_protection = var.deletion_protection
  cpu_pool            = var.cpu_pool
  gpu_pool            = var.gpu_pool
}

module "storage" {
  source = "../../modules/storage"

  project_id                  = var.project_id
  environment                 = var.environment
  location                    = var.region
  force_destroy               = var.storage_force_destroy
  workload_pool               = module.kubernetes.workload_pool
  kubernetes_service_accounts = var.storage_readers
  writer_members              = var.storage_writers
}

module "monitoring" {
  source = "../../modules/monitoring"

  project_id       = var.project_id
  environment      = var.environment
  cluster_name     = module.kubernetes.cluster_name
  namespace_prefix = "credit-scoring"
  alert_email      = var.alert_email
  uptime_host      = var.uptime_host
}

locals {
  node_tag = "credit-scoring-${var.environment}-node"
}

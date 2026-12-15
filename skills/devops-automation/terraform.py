"""Terraform Configuration Generation

Tools for generating Terraform configurations for various cloud providers and modules.
"""

import json
from typing import Dict


def generate_terraform(module: str, config: Dict[str, List[str]]) -> str:
    """Generate Terraform configuration.

    Args:
        module: Module type (aws-eks, aws-rds, gcp-gke, azure-aks, vpc, iam, etc.)
        config: Module configuration

    Returns:
        Terraform configuration as HCL string
    """
    templates = {
        "aws-vpc": _terraform_aws_vpc,
        "aws-eks": _terraform_aws_eks,
        "aws-rds": _terraform_aws_rds,
        "gcp-gke": _terraform_gcp_gke,
        "azure-aks": _terraform_azure_aks,
        "k8s-namespace": _terraform_k8s_namespace,
        "k8s-deployment": _terraform_k8s_deployment,
    }

    if module not in templates:
        raise ValueError(f"Unsupported Terraform module: {module}")

    return templates[module](config)


def _terraform_aws_vpc(config: Dict[str, List[str]]) -> str:
    """Generate AWS VPC Terraform."""
    return f"""terraform {{
  required_version = ">= 1.0"
  required_providers {{
    aws = {{
      source  = "hashicorp/aws"
      version = "~> 5.0"
    }}
  }}
}}

provider "aws" {{
  region = "{config.get('region', 'us-east-1')}"
}}

module "vpc" {{
  source  = "terraform-aws-modules/vpc/aws"
  version = "~> 5.0"

  name = "{config.get('name', 'main')}"
  cidr = "{config.get('cidr', '10.0.0.0/16')}"

  azs             = {json.dumps(config.get('azs', ['us-east-1a', 'us-east-1b']))}
  private_subnets = {json.dumps(config.get('private_subnets', ['10.0.1.0/24', '10.0.2.0/24']))}
  public_subnets  = {json.dumps(config.get('public_subnets', ['10.0.101.0/24', '10.0.102.0/24']))}

  enable_nat_gateway     = {str(config.get('enable_nat_gateway', True)).lower()}
  single_nat_gateway     = {str(config.get('single_nat_gateway', False)).lower()}
  enable_dns_hostnames   = true
  enable_dns_support     = true

  tags = {json.dumps(config.get('tags', {{}}))}
}}
"""


def _terraform_aws_eks(config: Dict[str, List[str]]) -> str:
    """Generate AWS EKS Terraform."""
    return f"""terraform {{
  required_version = ">= 1.0"
  required_providers {{
    aws = {{
      source  = "hashicorp/aws"
      version = "~> 5.0"
    }}
    kubernetes = {{
      source  = "hashicorp/kubernetes"
      version = "~> 2.0"
    }}
    helm = {{
      source  = "hashicorp/helm"
      version = "~> 2.0"
    }}
  }}
}}

provider "aws" {{
  region = "{config.get('region', 'us-east-1')}"
}}

module "eks" {{
  source  = "terraform-aws-modules/eks/aws"
  version = "~> 19.0"

  cluster_name    = "{config.get('cluster_name', 'main')}"
  cluster_version = "{config.get('cluster_version', '1.28')}"

  vpc_id     = "{config.get('vpc_id', '')}"
  subnet_ids = {json.dumps(config.get('subnet_ids', []))}

  eks_managed_node_group_defaults = {{
    ami_type       = "AL2_x86_64"
    instance_types = {json.dumps(config.get('instance_types', ['t3.medium']))}
  }}

  eks_managed_node_groups = {json.dumps(config.get('node_groups', {{}}))}

  tags = {json.dumps(config.get('tags', {{}}))}
}}
"""


def _terraform_aws_rds(config: Dict[str, List[str]]) -> str:
    """Generate AWS RDS Terraform."""
    return f"""terraform {{
  required_version = ">= 1.0"
  required_providers {{
    aws = {{
      source  = "hashicorp/aws"
      version = "~> 5.0"
    }}
  }}
}}

provider "aws" {{
  region = "{config.get('region', 'us-east-1')}"
}}

resource "aws_db_instance" "main" {{
  identifier        = "{config.get('identifier', 'main')}"
  engine            = "{config.get('engine', 'postgres')}"
  engine_version    = "{config.get('engine_version', '15.4')}"
  instance_class    = "{config.get('instance_class', 'db.t3.micro')}"
  allocated_storage = {config.get('allocated_storage', 20)}
  storage_encrypted = {str(config.get('storage_encrypted', True)).lower()}

  db_name  = "{config.get('db_name', 'app')}"
  username = "{config.get('username', 'admin')}"
  password = var.db_password

  vpc_security_group_ids = {json.dumps(config.get('security_group_ids', []))}
  db_subnet_group_name   = "{config.get('db_subnet_group_name', '')}"

  backup_retention_period = {config.get('backup_retention_period', 7)}
  skip_final_snapshot     = {str(config.get('skip_final_snapshot', False)).lower()}

  tags = {json.dumps(config.get('tags', {{}}))}
}}

variable "db_password" {{
  description = "Database password"
  type        = string
  sensitive   = true
}}
"""


def _terraform_gcp_gke(config: Dict[str, List[str]]) -> str:
    """Generate GCP GKE Terraform."""
    return f"""terraform {{
  required_version = ">= 1.0"
  required_providers {{
    google = {{
      source  = "hashicorp/google"
      version = "~> 6.0"
    }}
  }}
}}

provider "google" {{
  project = "{config.get('project', '')}"
  region  = "{config.get('region', 'us-central1')}"
}}

resource "google_container_cluster" "primary" {{
  name     = "{config.get('name', 'main')}"
  location = "{config.get('location', 'us-central1')}"

  remove_default_node_pool = true
  initial_node_count       = 1

  network    = "{config.get('network', 'default')}"
  subnetwork = "{config.get('subnetwork', 'default')}"

  workload_identity_config {{
    workload_pool = "{config.get('project', '')}.svc.id.goog"
  }}
}}

resource "google_container_node_pool" "primary" {{
  name       = "{config.get('node_pool_name', 'primary')}"
  location   = "{config.get('location', 'us-central1')}"
  cluster    = google_container_cluster.primary.name
  node_count = {config.get('node_count', 3)}

  node_config {{
    machine_type = "{config.get('machine_type', 'e2-standard-4')}"
    oauth_scopes = [
      "https://www.googleapis.com/auth/cloud-platform"
    ]
    labels = {json.dumps(config.get('labels', {{}}))}
    tags   = {json.dumps(config.get('tags', []))}
  }}
}}
"""


def _terraform_azure_aks(config: Dict[str, List[str]]) -> str:
    """Generate Azure AKS Terraform."""
    return f"""terraform {{
  required_version = ">= 1.0"
  required_providers {{
    azurerm = {{
      source  = "hashicorp/azurerm"
      version = "~> 3.0"
    }}
  }}
}}

provider "azurerm" {{
  features {{}}
}}

resource "azurerm_kubernetes_cluster" "main" {{
  name                = "{config.get('name', 'main')}"
  location            = "{config.get('location', 'East US')}"
  resource_group_name = "{config.get('resource_group', '')}"
  dns_prefix          = "{config.get('dns_prefix', 'aks')}"

  default_node_pool {{
    name       = "default"
    node_count = {config.get('node_count', 3)}
    vm_size    = "{config.get('vm_size', 'Standard_DS2_v2')}"
  }}

  identity {{
    type = "SystemAssigned"
  }}

  tags = {json.dumps(config.get('tags', {{}}))}
}}
"""


def _terraform_k8s_namespace(config: Dict[str, List[str]]) -> str:
    """Generate Kubernetes namespace Terraform."""
    return f"""terraform {{
  required_version = ">= 1.0"
  required_providers {{
    kubernetes = {{
      source  = "hashicorp/kubernetes"
      version = "~> 2.0"
    }}
  }}
}}

provider "kubernetes" {{
  config_path = "~/.kube/config"
}}

resource "kubernetes_namespace" "main" {{
  metadata {{
    name = "{config.get('name', 'app')}"
    labels = {json.dumps(config.get('labels', {{}}))}
    annotations = {json.dumps(config.get('annotations', {{}}))}
  }}
}}
"""


def _terraform_k8s_deployment(config: Dict[str, List[str]]) -> str:
    """Generate Kubernetes deployment Terraform."""
    return f"""terraform {{
  required_version = ">= 1.0"
  required_providers {{
    kubernetes = {{
      source  = "hashicorp/kubernetes"
      version = "~> 2.0"
    }}
  }}
}}

provider "kubernetes" {{
  config_path = "~/.kube/config"
}}

resource "kubernetes_deployment" "main" {{
  metadata {{
    name      = "{config.get('name', 'app')}"
    namespace = "{config.get('namespace', 'default')}"
    labels    = {json.dumps(config.get('labels', {{}}))}
  }}

  spec {{
    replicas = {config.get('replicas', 3)}
    selector {{
      match_labels = {json.dumps(config.get('labels', {{}}))}
    }}

    template {{
      metadata {{
        labels = {json.dumps(config.get('labels', {{}}))}
      }}

      spec {{
        container {{
          name  = "{config.get('name', 'app')}"
          image = "{config.get('image', 'nginx:latest')}"

          port {{
            container_port = {config.get('port', 80)}
          }}

          resources {{
            limits = {json.dumps(config.get('resources', {{}}).get('limits', {{}}))}
            requests = {json.dumps(config.get('resources', {{}}).get('requests', {{}}))}
          }}
        }}
      }}
    }}
  }}
}}
"""
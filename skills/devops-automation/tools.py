"""
DevOps Automation Tools
Tools for CI/CD pipelines, infrastructure provisioning, and deployment strategies.
"""

import json
import yaml
from typing import Any, Dict, List, Optional
from pathlib import Path


def generate_pipeline(platform: str, config: Dict[str, Any]) -> str:
    """
    Generate CI/CD pipeline configuration.

    Args:
        platform: Target platform (github-actions, gitlab-ci, jenkins, argocd, tekton)
        config: Pipeline configuration including stages, jobs, environment variables, etc.

    Returns:
        Pipeline configuration as string (YAML for most platforms)
    """
    platform = platform.lower()

    if platform == "github-actions":
        return _generate_github_actions(config)
    elif platform == "gitlab-ci":
        return _generate_gitlab_ci(config)
    elif platform == "jenkins":
        return _generate_jenkins(config)
    elif platform == "argocd":
        return _generate_argocd(config)
    elif platform == "tekton":
        return _generate_tekton(config)
    else:
        raise ValueError(f"Unsupported platform: {platform}")


def _generate_github_actions(config: Dict[str, Any]) -> str:
    """Generate GitHub Actions workflow."""
    workflow = {
        "name": config.get("name", "CI/CD Pipeline"),
        "on": config.get("triggers", {"push": {"branches": ["main"]}}),
        "env": config.get("env", {}),
        "jobs": {},
    }

    for job_name, job_config in config.get("jobs", {}).items():
        job = {
            "runs-on": job_config.get("runs-on", "ubuntu-latest"),
            "steps": job_config.get("steps", []),
        }
        if "needs" in job_config:
            job["needs"] = job_config["needs"]
        if "if" in job_config:
            job["if"] = job_config["if"]
        workflow["jobs"][job_name] = job

    return yaml.dump(workflow, sort_keys=False, default_flow_style=False)


def _generate_gitlab_ci(config: Dict[str, Any]) -> str:
    """Generate GitLab CI pipeline."""
    pipeline = {
        "stages": config.get("stages", ["build", "test", "deploy"]),
        "variables": config.get("variables", {}),
        "before_script": config.get("before_script", []),
        "after_script": config.get("after_script", []),
    }

    for job_name, job_config in config.get("jobs", {}).items():
        job = {
            "stage": job_config.get("stage", "build"),
            "script": job_config.get("script", []),
            "tags": job_config.get("tags", []),
        }
        if "only" in job_config:
            job["only"] = job_config["only"]
        if "except" in job_config:
            job["except"] = job_config["except"]
        if "needs" in job_config:
            job["needs"] = job_config["needs"]
        if "rules" in job_config:
            job["rules"] = job_config["rules"]
        pipeline[job_name] = job

    return yaml.dump(pipeline, sort_keys=False, default_flow_style=False)


def _generate_jenkins(config: Dict[str, Any]) -> str:
    """Generate Jenkins pipeline (Declarative)."""
    lines = ["pipeline {"]
    lines.append(f"    agent {config.get('agent', 'any')}")

    if "environment" in config:
        lines.append("    environment {")
        for key, value in config["environment"].items():
            lines.append(f"        {key} = '{value}'")
        lines.append("    }")

    lines.append("    stages {")
    for stage_name, stage_config in config.get("stages", {}).items():
        lines.append(f"        stage('{stage_name}') {{")
        lines.append("            steps {")
        for step in stage_config.get("steps", []):
            if isinstance(step, str):
                lines.append(f"                {step}")
            elif isinstance(step, dict):
                for k, v in step.items():
                    lines.append(f"                {k} '{v}'")
        lines.append("            }")
        lines.append("        }")
    lines.append("    }")

    if "post" in config:
        lines.append("    post {")
        for condition, actions in config["post"].items():
            lines.append(f"        {condition} {{")
            for action in actions:
                lines.append(f"            {action}")
            lines.append("        }")
        lines.append("    }")

    lines.append("}")
    return "\n".join(lines)


def _generate_argocd(config: Dict[str, Any]) -> str:
    """Generate ArgoCD Application manifest."""
    app = {
        "apiVersion": "argoproj.io/v1alpha1",
        "kind": "Application",
        "metadata": {
            "name": config.get("name", "app"),
            "namespace": config.get("namespace", "argocd"),
        },
        "spec": {
            "project": config.get("project", "default"),
            "source": {
                "repoURL": config.get("repo_url", ""),
                "targetRevision": config.get("revision", "HEAD"),
                "path": config.get("path", ""),
            },
            "destination": {
                "server": config.get("server", "https://kubernetes.default.svc"),
                "namespace": config.get("destination_namespace", "default"),
            },
            "syncPolicy": config.get(
                "sync_policy", {"automated": {"prune": True, "selfHeal": True}}
            ),
        },
    }
    return yaml.dump(app, sort_keys=False, default_flow_style=False)


def _generate_tekton(config: Dict[str, Any]) -> str:
    """Generate Tekton Pipeline."""
    pipeline = {
        "apiVersion": "tekton.dev/v1beta1",
        "kind": "Pipeline",
        "metadata": {
            "name": config.get("name", "pipeline"),
        },
        "spec": {
            "params": config.get("params", []),
            "tasks": [],
        },
    }

    for task in config.get("tasks", []):
        pipeline["spec"]["tasks"].append(
            {
                "name": task.get("name", "task"),
                "taskRef": {"name": task.get("task_ref", "")},
                "params": task.get("params", []),
                "runAfter": task.get("run_after", []),
            }
        )

    return yaml.dump(pipeline, sort_keys=False, default_flow_style=False)


def generate_k8s_manifests(app_config: Dict[str, Any]) -> Dict[str, str]:
    """
    Generate Kubernetes manifests for an application.

    Args:
        app_config: Application configuration including name, image, replicas, ports, etc.

    Returns:
        Dictionary of manifest name -> YAML content
    """
    manifests = {}
    name = app_config.get("name", "app")
    namespace = app_config.get("namespace", "default")
    image = app_config.get("image", "nginx:latest")
    replicas = app_config.get("replicas", 3)
    ports = app_config.get("ports", [80])
    env = app_config.get("env", {})
    resources = app_config.get("resources", {})
    labels = app_config.get("labels", {"app": name})

    # Deployment
    deployment = {
        "apiVersion": "apps/v1",
        "kind": "Deployment",
        "metadata": {
            "name": name,
            "namespace": namespace,
            "labels": labels,
        },
        "spec": {
            "replicas": replicas,
            "selector": {"matchLabels": labels},
            "template": {
                "metadata": {"labels": labels},
                "spec": {
                    "containers": [
                        {
                            "name": name,
                            "image": image,
                            "ports": [{"containerPort": p} for p in ports],
                            "env": [{"name": k, "value": v} for k, v in env.items()],
                            "resources": resources,
                        }
                    ]
                },
            },
        },
    }
    manifests[f"{name}-deployment.yaml"] = yaml.dump(
        deployment, sort_keys=False, default_flow_style=False
    )

    # Service
    service = {
        "apiVersion": "v1",
        "kind": "Service",
        "metadata": {
            "name": name,
            "namespace": namespace,
            "labels": labels,
        },
        "spec": {
            "selector": labels,
            "ports": [{"port": p, "targetPort": p} for p in ports],
            "type": app_config.get("service_type", "ClusterIP"),
        },
    }
    manifests[f"{name}-service.yaml"] = yaml.dump(
        service, sort_keys=False, default_flow_style=False
    )

    # Ingress (if configured)
    if app_config.get("ingress"):
        ingress_config = app_config["ingress"]
        ingress = {
            "apiVersion": "networking.k8s.io/v1",
            "kind": "Ingress",
            "metadata": {
                "name": name,
                "namespace": namespace,
                "labels": labels,
                "annotations": ingress_config.get("annotations", {}),
            },
            "spec": {
                "rules": [
                    {
                        "host": ingress_config.get("host", f"{name}.example.com"),
                        "http": {
                            "paths": [
                                {
                                    "path": ingress_config.get("path", "/"),
                                    "pathType": "Prefix",
                                    "backend": {
                                        "service": {
                                            "name": name,
                                            "port": {"number": ports[0]},
                                        }
                                    },
                                }
                            ]
                        },
                    }
                ],
                "tls": ingress_config.get("tls", []),
            },
        }
        manifests[f"{name}-ingress.yaml"] = yaml.dump(
            ingress, sort_keys=False, default_flow_style=False
        )

    # ConfigMap (if config provided)
    if app_config.get("config"):
        configmap = {
            "apiVersion": "v1",
            "kind": "ConfigMap",
            "metadata": {
                "name": f"{name}-config",
                "namespace": namespace,
                "labels": labels,
            },
            "data": app_config["config"],
        }
        manifests[f"{name}-configmap.yaml"] = yaml.dump(
            configmap, sort_keys=False, default_flow_style=False
        )

    # Secret (if secrets provided)
    if app_config.get("secrets"):
        secret = {
            "apiVersion": "v1",
            "kind": "Secret",
            "metadata": {
                "name": f"{name}-secrets",
                "namespace": namespace,
                "labels": labels,
            },
            "type": "Opaque",
            "stringData": app_config["secrets"],
        }
        manifests[f"{name}-secret.yaml"] = yaml.dump(
            secret, sort_keys=False, default_flow_style=False
        )

    return manifests


def generate_terraform(module: str, config: Dict[str, Any]) -> str:
    """
    Generate Terraform configuration.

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


def _terraform_aws_vpc(config: Dict[str, Any]) -> str:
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


def _terraform_aws_eks(config: Dict[str, Any]) -> str:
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


def _terraform_aws_rds(config: Dict[str, Any]) -> str:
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

  tags = {json.dumps(config.get('tags', {}))}
}}

variable "db_password" {{
  description = "Database password"
  type        = string
  sensitive   = true
}}
"""


def _terraform_gcp_gke(config: Dict[str, Any]) -> str:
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


def _terraform_azure_aks(config: Dict[str, Any]) -> str:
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


def _terraform_k8s_namespace(config: Dict[str, Any]) -> str:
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


def _terraform_k8s_deployment(config: Dict[str, Any]) -> str:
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


def generate_dockerfile(config: Dict[str, Any]) -> str:
    """
    Generate optimized Dockerfile.

    Args:
        config: Dockerfile configuration including base_image, build_steps, etc.

    Returns:
        Dockerfile content as string
    """
    lines = []

    # Base image
    base_image = config.get("base_image", "python:3.13-slim")
    lines.append(f"FROM {base_image} AS base")

    # Build stage
    if config.get("build_stage"):
        lines.append("")
        lines.append(f"FROM {config.get('build_base', 'python:3.13-slim')} AS builder")
        lines.append(f"WORKDIR {config.get('workdir', '/app')}")

        if config.get("copy_requirements", True):
            lines.append(
                "COPY requirements*.txt ./"
                if config.get("multiple_reqs")
                else "COPY requirements.txt ."
            )
            lines.append(f"RUN pip install --no-cache-dir --user -r requirements.txt")

        if config.get("copy_source", True):
            lines.append("COPY . .")

        if config.get("build_commands"):
            for cmd in config["build_commands"]:
                lines.append(f"RUN {cmd}")

    # Final stage
    lines.append("")
    lines.append(f"FROM {base_image} AS final")
    lines.append(f"WORKDIR {config.get('workdir', '/app')}")

    # Non-root user
    if config.get("non_root", True):
        uid = config.get("uid", 1000)
        gid = config.get("gid", 1000)
        user = config.get("user", "appuser")
        lines.append(
            f"RUN groupadd -g {gid} {user} && useradd -u {uid} -g {gid} -s /bin/bash -m {user}"
        )
        lines.append(f"USER {user}")

    # Copy from builder
    if config.get("build_stage"):
        lines.append(
            f"COPY --from=builder --chown={config.get('user', 'appuser')}:{config.get('user', 'appuser')} /app ."
        )

    # Environment
    if config.get("env"):
        for key, value in config["env"].items():
            lines.append(f"ENV {key}={value}")

    # Expose ports
    if config.get("ports"):
        for port in config["ports"]:
            lines.append(f"EXPOSE {port}")

    # Health check
    if config.get("healthcheck"):
        hc = config["healthcheck"]
        lines.append(
            f"HEALTHCHECK --interval={hc.get('interval', '30s')} --timeout={hc.get('timeout', '10s')} --start-period={hc.get('start_period', '5s')} --retries={hc.get('retries', 3)} CMD {hc['cmd']}"
        )

    # Entry point
    if config.get("entrypoint"):
        lines.append(f"ENTRYPOINT {json.dumps(config['entrypoint'])}")

    if config.get("cmd"):
        lines.append(f"CMD {json.dumps(config['cmd'])}")

    return "\n".join(lines)


def generate_helm_chart(app_config: Dict[str, Any]) -> Dict[str, str]:
    """
    Generate Helm chart structure.

    Args:
        app_config: Application configuration

    Returns:
        Dictionary of file path -> content
    """
    files = {}
    name = app_config.get("name", "app")
    version = app_config.get("version", "0.1.0")
    app_version = app_config.get("app_version", "1.0.0")
    description = app_config.get("description", "A Helm chart for Kubernetes")

    # Chart.yaml
    chart_yaml = {
        "apiVersion": "v2",
        "name": name,
        "description": description,
        "type": "application",
        "version": version,
        "appVersion": app_version,
        "keywords": app_config.get("keywords", []),
        "maintainers": app_config.get("maintainers", []),
        "sources": app_config.get("sources", []),
    }
    files[f"{name}/Chart.yaml"] = yaml.dump(chart_yaml, sort_keys=False, default_flow_style=False)

    # values.yaml
    values = {
        "replicaCount": app_config.get("replicas", 3),
        "image": {
            "repository": app_config.get("image", "nginx").split(":")[0],
            "pullPolicy": "IfNotPresent",
            "tag": app_config.get("image", "nginx:latest").split(":")[1]
            if ":" in app_config.get("image", "nginx:latest")
            else "latest",
        },
        "imagePullSecrets": app_config.get("image_pull_secrets", []),
        "nameOverride": "",
        "fullnameOverride": "",
        "serviceAccount": {
            "create": True,
            "annotations": {},
            "name": "",
        },
        "podAnnotations": {},
        "podSecurityContext": {},
        "securityContext": {},
        "service": {
            "type": app_config.get("service_type", "ClusterIP"),
            "port": app_config.get("ports", [80])[0],
        },
        "ingress": {
            "enabled": bool(app_config.get("ingress")),
            "className": "",
            "annotations": app_config.get("ingress", {}).get("annotations", {}),
            "hosts": [
                {
                    "host": app_config.get("ingress", {}).get("host", f"{name}.example.com"),
                    "paths": [
                        {
                            "path": app_config.get("ingress", {}).get("path", "/"),
                            "pathType": "Prefix",
                        }
                    ],
                }
            ],
            "tls": app_config.get("ingress", {}).get("tls", []),
        },
        "resources": app_config.get("resources", {}),
        "autoscaling": {
            "enabled": False,
            "minReplicas": 1,
            "maxReplicas": 100,
            "targetCPUUtilizationPercentage": 80,
        },
        "nodeSelector": {},
        "tolerations": [],
        "affinity": {},
    }
    files[f"{name}/values.yaml"] = yaml.dump(values, sort_keys=False, default_flow_style=False)

    # templates/deployment.yaml
    deployment_template = (
        '''apiVersion: apps/v1
kind: Deployment
metadata:
  name: {{ include "'''
        + name
        + '''.fullname" . }}
  labels:
    {{- include "'''
        + name
        + '''.labels" . | nindent 4 }}
spec:
  replicas: {{ .Values.replicaCount }}
  selector:
    matchLabels:
      {{- include "'''
        + name
        + '''.selectorLabels" . | nindent 6 }}
  template:
    metadata:
      {{- with .Values.podAnnotations }}
      annotations:
        {{- toYaml . | nindent 8 }}
      {{- end }}
      labels:
        {{- include "'''
        + name
        + '''.selectorLabels" . | nindent 8 }}
    spec:
      {{- with .Values.imagePullSecrets }}
      imagePullSecrets:
        {{- toYaml . | nindent 8 }}
      {{- end }}
      serviceAccountName: {{ include "'''
        + name
        + """.serviceAccountName" . }}
      securityContext:
        {{- toYaml .Values.podSecurityContext | nindent 8 }}
      containers:
        - name: {{ .Chart.Name }}
          securityContext:
            {{- toYaml .Values.securityContext | nindent 12 }}
          image: "{{ .Values.image.repository }}:{{ .Values.image.tag | default .Chart.AppVersion }}"
          imagePullPolicy: {{ .Values.image.pullPolicy }}
          ports:
            - name: http
              containerPort: {{ .Values.service.port }}
              protocol: TCP
          {{- with .Values.resources }}
          resources:
            {{- toYaml . | nindent 12 }}
          {{- end }}
"""
    )
    files[f"{name}/templates/deployment.yaml"] = deployment_template

    # templates/service.yaml
    service_template = (
        '''apiVersion: v1
kind: Service
metadata:
  name: {{ include "'''
        + name
        + '''.fullname" . }}
  labels:
    {{- include "'''
        + name
        + '''.labels" . | nindent 4 }}
spec:
  type: {{ .Values.service.type }}
  ports:
    - port: {{ .Values.service.port }}
      targetPort: http
      protocol: TCP
      name: http
  selector:
    {{- include "'''
        + name
        + """.selectorLabels" . | nindent 4 }}
"""
    )
    files[f"{name}/templates/service.yaml"] = service_template

    # templates/_helpers.tpl
    helpers = (
        '''{{/*
Expand the name of the chart.
*/}}
{{- define "'''
        + name
        + '''.name" -}}
{{- default .Chart.Name .Values.nameOverride | trunc 63 | trimSuffix "-" }}
{{- end }}

{{/*
Create a default fully qualified app name.
*/}}
{{- define "'''
        + name
        + '''.fullname" -}}
{{- if .Values.fullnameOverride }}
{{- .Values.fullnameOverride | trunc 63 | trimSuffix "-" }}
{{- else }}
{{- $name := default .Chart.Name .Values.nameOverride }}
{{- if contains $name .Release.Name }}
{{- .Release.Name | trunc 63 | trimSuffix "-" }}
{{- else }}
{{- printf "%s-%s" .Release.Name $name | trunc 63 | trimSuffix "-" }}
{{- end }}
{{- end }}
{{- end }}

{{/*
Create chart name and version as used by the chart label.
*/}}
{{- define "'''
        + name
        + '''.chart" -}}
{{- printf "%s-%s" .Chart.Name .Chart.Version | replace "+" "_" | trunc 63 | trimSuffix "-" }}
{{- end }}

{{/*
Common labels
*/}}
{{- define "'''
        + name
        + '''.labels" -}}
helm.sh/chart: {{ include "'''
        + name
        + '''.chart" . }}
{{ include "'''
        + name
        + '''.name" . }}
{{- if .Chart.AppVersion }}
app.kubernetes.io/version: {{ .Chart.AppVersion | quote }}
{{- end }}
app.kubernetes.io/managed-by: {{ .Release.Service }}
{{- end }}

{{/*
Selector labels
*/}}
{{- define "'''
        + name
        + '''.selectorLabels" -}}
app.kubernetes.io/name: {{ include "'''
        + name
        + '''.name" . }}
app.kubernetes.io/instance: {{ .Release.Name }}
{{- end }}

{{/*
Create the name of the service account to use
*/}}
{{- define "'''
        + name
        + '''.serviceAccountName" -}}
{{- if .Values.serviceAccount.create }}
{{- default (include "'''
        + name
        + """.fullname" .) .Values.serviceAccount.name }}
{{- else }}
{{- default "default" .Values.serviceAccount.name }}
{{- end }}
{{- end }}
"""
    )
    files[f"{name}/templates/_helpers.tpl"] = helpers

    return files


def setup_observability(stack: str, config: Dict[str, Any]) -> Dict[str, str]:
    """
    Generate observability stack configuration.

    Args:
        stack: Stack type (prometheus-grafana, loki, tempo, jaeger, elk, full)
        config: Stack configuration

    Returns:
        Dictionary of file path -> content
    """
    files = {}

    if stack in ["prometheus-grafana", "full"]:
        files.update(_generate_prometheus_grafana(config))

    if stack in ["loki", "full"]:
        files.update(_generate_loki(config))

    if stack in ["tempo", "full"]:
        files.update(_generate_tempo(config))

    if stack in ["jaeger", "full"]:
        files.update(_generate_jaeger(config))

    if stack in ["elk", "full"]:
        files.update(_generate_elk(config))

    return files


def _generate_prometheus_grafana(config: Dict[str, Any]) -> Dict[str, str]:
    """Generate Prometheus + Grafana stack."""
    files = {}

    # Prometheus config
    prometheus_config = {
        "global": {
            "scrape_interval": config.get("scrape_interval", "15s"),
            "evaluation_interval": config.get("evaluation_interval", "15s"),
        },
        "scrape_configs": [
            {
                "job_name": "prometheus",
                "static_configs": [{"targets": ["localhost:9090"]}],
            },
            {
                "job_name": "kubernetes-apiservers",
                "kubernetes_sd_configs": [{"role": "endpoints"}],
                "scheme": "https",
                "tls_config": {"ca_file": "/var/run/secrets/kubernetes.io/serviceaccount/ca.crt"},
                "bearer_token_file": "/var/run/secrets/kubernetes.io/serviceaccount/token",
                "relabel_configs": [
                    {
                        "source_labels": [
                            "__meta_kubernetes_namespace",
                            "__meta_kubernetes_service_name",
                            "__meta_kubernetes_endpoint_port_name",
                        ],
                        "action": "keep",
                        "regex": "default;kubernetes;https",
                    },
                ],
            },
            {
                "job_name": "kubernetes-nodes",
                "kubernetes_sd_configs": [{"role": "node"}],
                "scheme": "https",
                "tls_config": {"ca_file": "/var/run/secrets/kubernetes.io/serviceaccount/ca.crt"},
                "bearer_token_file": "/var/run/secrets/kubernetes.io/serviceaccount/token",
                "relabel_configs": [
                    {"action": "labelmap", "regex": "__meta_kubernetes_node_label_(.+)"},
                ],
            },
            {
                "job_name": "kubernetes-pods",
                "kubernetes_sd_configs": [{"role": "pod"}],
                "relabel_configs": [
                    {
                        "source_labels": ["__meta_kubernetes_pod_annotation_prometheus_io_scrape"],
                        "action": "keep",
                        "regex": "true",
                    },
                    {
                        "source_labels": ["__meta_kubernetes_pod_annotation_prometheus_io_path"],
                        "action": "replace",
                        "target_label": "__metrics_path__",
                        "regex": "(.+)",
                    },
                    {
                        "source_labels": [
                            "__address__",
                            "__meta_kubernetes_pod_annotation_prometheus_io_port",
                        ],
                        "action": "replace",
                        "regex": "([^:]+)(?::\\d+)?;(\\d+)",
                        "replacement": "$1:$2",
                        "target_label": "__address__",
                    },
                    {"action": "labelmap", "regex": "__meta_kubernetes_pod_label_(.+)"},
                    {
                        "source_labels": ["__meta_kubernetes_namespace"],
                        "action": "replace",
                        "target_label": "kubernetes_namespace",
                    },
                    {
                        "source_labels": ["__meta_kubernetes_pod_name"],
                        "action": "replace",
                        "target_label": "kubernetes_pod_name",
                    },
                ],
            },
        ],
    }
    files["prometheus/prometheus.yml"] = yaml.dump(
        prometheus_config, sort_keys=False, default_flow_style=False
    )

    # Grafana datasource
    grafana_datasource = {
        "apiVersion": 1,
        "datasources": [
            {
                "name": "Prometheus",
                "type": "prometheus",
                "url": "http://prometheus:9090",
                "access": "proxy",
                "isDefault": True,
            }
        ],
    }
    files["grafana/datasources/prometheus.yml"] = yaml.dump(
        grafana_datasource, sort_keys=False, default_flow_style=False
    )

    return files


def _generate_loki(config: Dict[str, Any]) -> Dict[str, str]:
    """Generate Loki stack."""
    files = {}

    loki_config = {
        "auth_enabled": False,
        "server": {
            "http_listen_port": 3100,
            "grpc_listen_port": 9096,
        },
        "common": {
            "path_prefix": "/loki",
            "storage": {
                "filesystem": {
                    "chunks_directory": "/loki/chunks",
                    "rules_directory": "/loki/rules",
                },
            },
            "replication_factor": 1,
            "ring": {
                "instance_addr": "127.0.0.1",
                "kvstore": {"store": "inmemory"},
            },
        },
        "schema_config": {
            "configs": [
                {
                    "from": "2020-10-24",
                    "store": "boltdb-shipper",
                    "object_store": "filesystem",
                    "schema": "v11",
                    "index": {
                        "prefix": "index_",
                        "period": "24h",
                    },
                }
            ],
        },
        "limits_config": {
            "reject_old_samples": True,
            "reject_old_samples_max_age": "168h",
        },
    }
    files["loki/loki-config.yaml"] = yaml.dump(
        loki_config, sort_keys=False, default_flow_style=False
    )

    # Promtail config
    promtail_config = {
        "server": {
            "http_listen_port": 9080,
            "grpc_listen_port": 0,
        },
        "positions": {
            "filename": "/tmp/positions.yaml",
        },
        "clients": [
            {
                "url": "http://loki:3100/loki/api/v1/push",
            }
        ],
        "scrape_configs": [
            {
                "job_name": "kubernetes-pods",
                "kubernetes_sd_configs": [{"role": "pod"}],
                "relabel_configs": [
                    {
                        "source_labels": ["__meta_kubernetes_pod_annotation_loki_io_scrape"],
                        "action": "keep",
                        "regex": "true",
                    },
                    {"action": "labelmap", "regex": "__meta_kubernetes_pod_label_(.+)"},
                    {
                        "source_labels": ["__meta_kubernetes_namespace"],
                        "action": "replace",
                        "target_label": "namespace",
                    },
                    {
                        "source_labels": ["__meta_kubernetes_pod_name"],
                        "action": "replace",
                        "target_label": "pod",
                    },
                ],
            }
        ],
    }
    files["promtail/promtail-config.yaml"] = yaml.dump(
        promtail_config, sort_keys=False, default_flow_style=False
    )

    return files


def _generate_tempo(config: Dict[str, Any]) -> Dict[str, str]:
    """Generate Tempo stack."""
    files = {}

    tempo_config = {
        "server": {
            "http_listen_port": 3200,
            "grpc_listen_port": 9095,
        },
        "distributor": {
            "receivers": {
                "jaeger": {
                    "protocols": {
                        "thrift_http": {"endpoint": "0.0.0.0:14268"},
                        "grpc": {"endpoint": "0.0.0.0:14250"},
                        "thrift_binary": {"endpoint": "0.0.0.0:6831"},
                        "thrift_compact": {"endpoint": "0.0.0.0:6832"},
                    },
                },
                "zipkin": {"endpoint": "0.0.0.0:9411"},
                "otlp": {
                    "protocols": {
                        "http": {"endpoint": "0.0.0.0:4318"},
                        "grpc": {"endpoint": "0.0.0.0:4317"},
                    },
                },
            },
        },
        "ingester": {
            "max_block_duration": "5m",
        },
        "compactor": {
            "compaction": {
                "block_retention": "1h",
            },
        },
        "storage": {
            "trace": {
                "backend": "local",
                "local": {"path": "/tempo/traces"},
            },
        },
    }
    files["tempo/tempo-config.yaml"] = yaml.dump(
        tempo_config, sort_keys=False, default_flow_style=False
    )

    return files


def _generate_jaeger(config: Dict[str, Any]) -> Dict[str, str]:
    """Generate Jaeger stack."""
    files = {}

    jaeger_config = {
        "apiVersion": "jaegertracing.io/v1",
        "kind": "Jaeger",
        "metadata": {
            "name": "jaeger",
            "namespace": "observability",
        },
        "spec": {
            "strategy": "production",
            "collector": {
                "replicas": 2,
                "options": {
                    "collector.zipkin.host-port": "9411",
                },
            },
            "query": {
                "replicas": 2,
                "options": {
                    "query.base-path": "/jaeger",
                },
            },
            "storage": {
                "type": "elasticsearch",
                "elasticsearch": {
                    "nodeCount": 3,
                    "redundancyPolicy": "SingleRedundancy",
                },
            },
        },
    }
    files["jaeger/jaeger.yaml"] = yaml.dump(
        jaeger_config, sort_keys=False, default_flow_style=False
    )

    return files


def _generate_elk(config: Dict[str, Any]) -> Dict[str, str]:
    """Generate ELK stack."""
    files = {}

    # Elasticsearch
    es_config = {
        "cluster.name": "elk-cluster",
        "network.host": "0.0.0.0",
        "discovery.seed_hosts": ["elasticsearch"],
        "cluster.initial_master_nodes": ["elasticsearch"],
        "bootstrap.memory_lock": "true",
        "ES_JAVA_OPTS": "-Xms1g -Xmx1g",
    }
    files["elasticsearch/elasticsearch.yml"] = "\n".join(
        [f"{k}: {v}" for k, v in es_config.items()]
    )

    # Logstash
    logstash_config = """
input {
  beats {
    port => 5044
  }
}

filter {
  if [fields][log_type] == "application" {
    json {
      source => "message"
    }
  }
}

output {
  elasticsearch {
    hosts => ["elasticsearch:9200"]
    index => "logs-%{+YYYY.MM.dd}"
  }
}
"""
    files["logstash/pipeline/logstash.conf"] = logstash_config

    # Kibana
    kibana_config = {
        "server.name": "kibana",
        "server.host": "0.0.0.0",
        "elasticsearch.hosts": ["http://elasticsearch:9200"],
    }
    files["kibana/kibana.yml"] = "\n".join([f"{k}: {v}" for k, v in kibana_config.items()])

    return files


def plan_deployment(strategy: str, config: Dict[str, Any]) -> Dict[str, Any]:
    """
    Plan deployment strategy.

    Args:
        strategy: Deployment strategy (blue-green, canary, rolling, recreate)
        config: Deployment configuration

    Returns:
        Deployment plan as dictionary
    """
    strategy = strategy.lower()

    if strategy == "blue-green":
        return _plan_blue_green(config)
    elif strategy == "canary":
        return _plan_canary(config)
    elif strategy == "rolling":
        return _plan_rolling(config)
    elif strategy == "recreate":
        return _plan_recreate(config)
    else:
        raise ValueError(f"Unsupported deployment strategy: {strategy}")


def _plan_blue_green(config: Dict[str, Any]) -> Dict[str, Any]:
    """Plan blue-green deployment."""
    return {
        "strategy": "blue-green",
        "description": "Deploy to inactive environment, then switch traffic",
        "steps": [
            {
                "step": 1,
                "action": "deploy",
                "target": "green",
                "description": "Deploy new version to green environment",
            },
            {
                "step": 2,
                "action": "test",
                "target": "green",
                "description": "Run smoke tests against green environment",
            },
            {
                "step": 3,
                "action": "switch",
                "target": "green",
                "description": "Switch traffic from blue to green",
            },
            {
                "step": 4,
                "action": "verify",
                "target": "green",
                "description": "Verify production traffic on green",
            },
            {
                "step": 5,
                "action": "cleanup",
                "target": "blue",
                "description": "Decommission blue environment (or keep for rollback)",
            },
        ],
        "rollback": {
            "action": "switch",
            "target": "blue",
            "description": "Switch traffic back to blue environment",
        },
        "requirements": [
            "Two identical environments (blue and green)",
            "Load balancer / router with instant switching capability",
            "Database backward compatibility",
        ],
        "estimated_downtime": "0 seconds (instant switch)",
    }


def _plan_canary(config: Dict[str, Any]) -> Dict[str, Any]:
    """Plan canary deployment."""
    steps = config.get("canary_steps", [10, 25, 50, 100])
    plan = {
        "strategy": "canary",
        "description": "Gradually shift traffic to new version",
        "steps": [
            {
                "step": 1,
                "action": "deploy",
                "target": "canary",
                "description": "Deploy new version to canary environment",
            },
            {
                "step": 2,
                "action": "test",
                "target": "canary",
                "description": "Run smoke tests against canary",
            },
        ],
    }

    for i, percentage in enumerate(steps, 3):
        plan["steps"].append(
            {
                "step": i,
                "action": "route",
                "target": "canary",
                "percentage": percentage,
                "description": f"Route {percentage}% traffic to canary",
            }
        )
        plan["steps"].append(
            {
                "step": i + 0.5,
                "action": "monitor",
                "target": "canary",
                "description": f"Monitor metrics at {percentage}% traffic",
            }
        )

    plan["steps"].extend(
        [
            {
                "step": len(plan["steps"]) + 1,
                "action": "promote",
                "target": "canary",
                "description": "Promote canary to stable (100% traffic)",
            },
            {
                "step": len(plan["steps"]) + 2,
                "action": "cleanup",
                "target": "old",
                "description": "Decommission old version",
            },
        ]
    )

    plan["rollback"] = {
        "action": "route",
        "target": "stable",
        "percentage": 100,
        "description": "Route 100% traffic back to stable version",
    }

    plan["requirements"] = [
        "Service mesh or advanced load balancer (Istio, Linkerd, AWS ALB, etc.)",
        "Observability stack for metric comparison",
        "Automated rollback triggers",
    ]

    plan["estimated_downtime"] = "0 seconds (gradual shift)"

    return plan


def _plan_rolling(config: Dict[str, Any]) -> Dict[str, Any]:
    """Plan rolling deployment."""
    max_surge = config.get("max_surge", "25%")
    max_unavailable = config.get("max_unavailable", "25%")

    return {
        "strategy": "rolling",
        "description": "Replace pods incrementally",
        "steps": [
            {
                "step": 1,
                "action": "deploy",
                "description": f"Start rolling update (maxSurge={max_surge}, maxUnavailable={max_unavailable})",
            },
            {"step": 2, "action": "monitor", "description": "Monitor pod readiness and health"},
            {"step": 3, "action": "complete", "description": "All pods updated to new version"},
        ],
        "rollback": {
            "action": "rollback",
            "description": "Rollback to previous ReplicaSet",
        },
        "requirements": [
            "Kubernetes Deployment with rolling update strategy",
            "Readiness and liveness probes configured",
            "Pod disruption budget (optional)",
        ],
        "estimated_downtime": "Depends on maxUnavailable and pod startup time",
        "kubernetes_config": {
            "strategy": "RollingUpdate",
            "rollingUpdate": {
                "maxSurge": max_surge,
                "maxUnavailable": max_unavailable,
            },
        },
    }


def _plan_recreate(config: Dict[str, Any]) -> Dict[str, Any]:
    """Plan recreate deployment."""
    return {
        "strategy": "recreate",
        "description": "Kill all old pods, then create new ones",
        "steps": [
            {"step": 1, "action": "terminate", "description": "Terminate all existing pods"},
            {"step": 2, "action": "deploy", "description": "Create new pods with new version"},
            {"step": 3, "action": "verify", "description": "Verify new pods are ready"},
        ],
        "rollback": {
            "action": "recreate",
            "description": "Recreate previous version",
        },
        "requirements": [
            "Application can tolerate downtime",
            "No persistent connections that can't be re-established",
        ],
        "estimated_downtime": "Full pod startup time (typically 30-60 seconds)",
        "kubernetes_config": {
            "strategy": "Recreate",
        },
    }

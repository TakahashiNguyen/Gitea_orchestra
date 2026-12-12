---
name: devops-automation
version: 1.0.0
description: DevOps automation for CI/CD pipelines, infrastructure provisioning, and deployment strategies
author: AI Orchestra Team
category: devops
tags:
  - devops
  - ci-cd
  - infrastructure
  - deployment
  - kubernetes
  - terraform
  - docker
  - monitoring
compatible_agents:
  - devops
  - architect
  - coder
triggers:
  - "/deploy"
  - "@devops"
  - "ci/cd"
  - "pipeline"
  - "kubernetes"
  - "terraform"
  - "docker"
  - "deployment"
  - "infrastructure"
dependencies: []
---

# DevOps Automation Skill

This skill provides comprehensive DevOps automation capabilities for the DevOps agent.

## Capabilities

### 1. CI/CD Pipeline Generation
- GitHub Actions workflows
- GitLab CI pipelines
- Jenkins pipelines
- ArgoCD applications
- Tekton pipelines

### 2. Infrastructure as Code
- Terraform modules and configurations
- Kubernetes manifests (Deployments, Services, Ingress, ConfigMaps, Secrets)
- Helm charts
- Kustomize overlays
- Crossplane compositions

### 3. Container Management
- Dockerfile optimization
- Multi-stage builds
- Image scanning and signing
- Registry management
- Base image updates

### 4. Deployment Strategies
- Blue-green deployments
- Canary releases
- Rolling updates
- Feature flags
- Rollback automation

### 5. Observability Setup
- Prometheus/Grafana dashboards
- Alerting rules
- Log aggregation (Loki, ELK)
- Distributed tracing (Jaeger, Tempo)
- SLI/SLO definitions

### 6. Cloud Provider Automation
- AWS (EKS, RDS, S3, IAM)
- GCP (GKE, Cloud SQL, Cloud Storage)
- Azure (AKS, Cosmos DB, Blob Storage)
- Multi-cloud abstractions

## Tools

### `generate_pipeline(platform: str, config: dict) -> str`
Generate CI/CD pipeline configuration.

### `generate_k8s_manifests(app_config: dict) -> dict`
Generate Kubernetes manifests for an application.

### `generate_terraform(module: str, config: dict) -> str`
Generate Terraform configuration.

### `generate_dockerfile(config: dict) -> str`
Generate optimized Dockerfile.

### `generate_helm_chart(app_config: dict) -> dict`
Generate Helm chart structure.

### `setup_observability(stack: str, config: dict) -> dict`
Generate observability stack configuration.

### `plan_deployment(strategy: str, config: dict) -> dict`
Create deployment plan with rollback strategy.

## Usage Example

```python
# In devops agent
from src.skills.registry import get_skill_registry

registry = get_skill_registry()
skill = registry.get_skill("devops-automation")

# Generate GitHub Actions workflow
workflow = skill.tools_module.generate_pipeline("github-actions", {
    "language": "python",
    "test_command": "pytest",
    "build_image": True,
    "deploy_target": "kubernetes",
})

# Generate Kubernetes manifests
manifests = skill.tools_module.generate_k8s_manifests({
    "name": "my-app",
    "image": "my-registry/my-app:latest",
    "replicas": 3,
    "port": 8080,
    "env": {"ENV": "production"},
})

# Generate Terraform for EKS
terraform = skill.tools_module.generate_terraform("eks-cluster", {
    "cluster_name": "production",
    "region": "us-east-1",
    "node_groups": [...],
})
```
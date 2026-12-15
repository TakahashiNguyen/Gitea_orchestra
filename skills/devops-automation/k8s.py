"""Kubernetes Manifest Generation

Tools for generating Kubernetes manifests for applications.
"""

import yaml
from typing import Dict


def generate_k8s_manifests(app_config: Dict[str, List[str]]) -> Dict[str, str]:
    """Generate Kubernetes manifests for an application.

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
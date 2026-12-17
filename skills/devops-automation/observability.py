"""Observability Stack Generation

Tools for generating observability stack configurations (Prometheus, Grafana, Loki, Tempo, Jaeger, ELK).
"""

import yaml
from typing import Dict


def setup_observability(stack: str, config: Dict[str, List[str]]) -> Dict[str, str]:
    """Generate observability stack configuration.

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


def _generate_prometheus_grafana(config: Dict[str, List[str]]) -> Dict[str, str]:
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


def _generate_loki(config: Dict[str, List[str]]) -> Dict[str, str]:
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


def _generate_tempo(config: Dict[str, List[str]]) -> Dict[str, str]:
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


def _generate_jaeger(config: Dict[str, List[str]]) -> Dict[str, str]:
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


def _generate_elk(config: Dict[str, List[str]]) -> Dict[str, str]:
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
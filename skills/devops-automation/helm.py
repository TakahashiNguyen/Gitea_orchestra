"""Helm Chart Generation

Tools for generating Helm chart structures.
"""

import yaml
from typing import Dict


def generate_helm_chart(app_config: Dict[str, List[str]]) -> Dict[str, str]:
    """Generate Helm chart structure.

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
        + '''.serviceAccountName" . }}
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
'''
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
        + '''.selectorLabels" . | nindent 4 }}
'''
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
        + '''.fullname" .) .Values.serviceAccount.name }}
{{- else }}
{{- default "default" .Values.serviceAccount.name }}
{{- end }}
{{- end }}
'''
    )
    files[f"{name}/templates/_helpers.tpl"] = helpers

    return files
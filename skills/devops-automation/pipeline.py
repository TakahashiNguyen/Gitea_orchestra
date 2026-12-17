"""CI/CD Pipeline Generation

Tools for generating CI/CD pipeline configurations for various platforms.
"""

import yaml
from typing import Dict, List


def generate_pipeline(platform: str, config: Dict[str, List[str]]) -> str:
    """Generate CI/CD pipeline configuration.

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


def _generate_github_actions(config: Dict[str, List[str]]) -> str:
    """Generate GitHub Actions workflow.

    Args:
        config: Pipeline configuration including stages, jobs, environment variables, etc.

    Returns:
        Pipeline configuration as YAML string
    """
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


def _generate_gitlab_ci(config: Dict[str, List[str]]) -> str:
    """Generate GitLab CI pipeline.

    Args:
        config: Pipeline configuration including stages, jobs, environment variables, etc.

    Returns:
        Pipeline configuration as YAML string
    """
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


def _generate_jenkins(config: Dict[str, List[str]]) -> str:
    """Generate Jenkins pipeline (Declarative).

    Args:
        config: Pipeline configuration including agent, environment, stages, steps, post-deployment actions.

    Returns:
        Pipeline configuration as string
    """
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


def _generate_argocd(config: Dict[str, List[str]]) -> str:
    """Generate ArgoCD Application manifest.

    Args:
        config: Application configuration including name, namespace, repo URL, revision, path, destination, sync policy.

    Returns:
        YAML manifest string for ArgoCD Application
    """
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


def _generate_tekton(config: Dict[str, List[str]]) -> str:
    """Generate Tekton Pipeline.

    Args:
        config: Pipeline configuration including name, params, and tasks.

    Returns:
        Pipeline configuration as YAML string
    """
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
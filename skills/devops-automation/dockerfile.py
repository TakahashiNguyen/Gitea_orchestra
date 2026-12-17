"""Dockerfile Generation

Tools for generating optimized Dockerfiles.
"""

import json
from typing import Dict


def generate_dockerfile(config: Dict[str, List[str]]) -> str:
    """Generate optimized Dockerfile.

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
            if config.get("copy_requirements", True):
                lines.append(
                    "COPY pyproject.toml ./"
                )
                lines.append(f"RUN pip install --no-cache-dir --user .")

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
# AI Orchestra Runner - Multi-Agent AI Orchestration Service
# Build stage
FROM python:3.13-slim AS builder

# Install system dependencies for building
RUN apt-get update && apt-get install -y --no-install-recommends \
    build-essential \
    git \
    curl \
    && rm -rf /var/lib/apt/lists/*

# Install Python dependencies from pyproject.toml (single source of truth).
# src/ and README.md are copied so the PEP 621 build succeeds (setuptools needs the package dir).
WORKDIR /app
COPY pyproject.toml README.md ./
COPY src/ ./src/
RUN pip install --no-cache-dir --user .

# Runtime stage
FROM python:3.13-slim

# Install runtime dependencies including gVisor (runsc), socat (for MCP network connection), and Node.js (for Claude Code CLI)
RUN apt-get update && apt-get install -y --no-install-recommends \
    git \
    curl \
    ca-certificates \
    gnupg \
    lsb-release \
    socat \
    python3-pytest \
    && curl -fsSL https://gvisor.dev/archive.key | gpg --dearmor -o /usr/share/keyrings/gvisor-archive-keyring.gpg \
    && echo "deb [arch=$(dpkg --print-architecture) signed-by=/usr/share/keyrings/gvisor-archive-keyring.gpg] https://storage.googleapis.com/gvisor/releases release main" \
    | tee /etc/apt/sources.list.d/gvisor.list > /dev/null \
    && apt-get update && apt-get install -y --no-install-recommends runsc \
    && rm -rf /var/lib/apt/lists/*

# Install Node.js (needed for Claude Code CLI)
RUN curl -fsSL https://deb.nodesource.com/setup_20.x | bash - \
    && apt-get install -y --no-install-recommends nodejs \
    && rm -rf /var/lib/apt/lists/*

# Install Claude Code CLI globally
RUN npm install -g @anthropic-ai/claude-code

# Configure runsc
RUN runsc install

# Create non-root user and add to docker group (GID 999 from host)
RUN groupadd -r -g 1000 appuser && useradd -r -u 1000 -g appuser -m -d /home/appuser -s /bin/bash appuser \
    && groupadd -r -g 999 docker || true \
    && usermod -aG docker appuser

# Set up workspace directory
RUN mkdir -p /workspace && chown -R appuser:appuser /workspace

# Copy Python packages from builder
COPY --from=builder /root/.local /home/appuser/.local

# Set PATH for user packages
ENV PATH=/home/appuser/.local/bin:$PATH

# Copy application code
WORKDIR /app
COPY --chown=appuser:appuser src/ ./src/
COPY --chown=appuser:appuser skills/ ./skills/

# Switch to non-root user
USER appuser

# Health check (curl is installed in the runtime stage; wget is not)
HEALTHCHECK --interval=30s --timeout=10s --start-period=30s --retries=3 \
    CMD curl -sf http://localhost:5678/healthz || exit 1

# Expose port
EXPOSE 5678

# Run the application
CMD ["python", "-m", "src.main"]
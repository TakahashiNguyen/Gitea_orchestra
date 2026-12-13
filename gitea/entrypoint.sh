#!/bin/bash
# Gitea Entrypoint Script
# Initializes admin user, creates initial repository, and registers webhook

set -euo pipefail

# Colors for output
RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
NC='\033[0m' # No Color

log_info() { echo -e "${GREEN}[INFO]${NC} $*"; }
log_warn() { echo -e "${YELLOW}[WARN]${NC} $*"; }
log_error() { echo -e "${RED}[ERROR]${NC} $*"; }

# Wait for Gitea to be ready
wait_for_gitea() {
    log_info "Waiting for Gitea to be ready..."
    local max_attempts=60
    local attempt=1
    while [ $attempt -le $max_attempts ]; do
        if wget -q --spider http://localhost:3000/healthz 2>/dev/null; then
            log_info "Gitea is ready!"
            return 0
        fi
        sleep 2
        attempt=$((attempt + 1))
    done
    log_error "Gitea did not become ready in time"
    return 1
}

# Create admin user if not exists
create_admin_user() {
    local admin_user="${GITEA_ADMIN_USER:-admin}"
    local admin_password="${GITEA_ADMIN_PASSWORD:-admin123}"
    local admin_email="${GITEA_ADMIN_EMAIL:-admin@localhost}"

    log_info "Checking if admin user '$admin_user' exists..."
    if gitea admin user list --admin | grep -q "^$admin_user "; then
        log_info "Admin user '$admin_user' already exists"
        return 0
    fi

    log_info "Creating admin user '$admin_user'..."
    gitea admin user create \
        --username "$admin_user" \
        --password "$admin_password" \
        --email "$admin_email" \
        --admin \
        --must-change-password=false \
        --access-token

    log_info "Admin user created successfully"
}

# Create initial repository
create_initial_repo() {
    local admin_user="${GITEA_ADMIN_USER:-admin}"
    local repo_name="${GITEA_INITIAL_REPO:-ai-orchestra-demo}"
    local repo_description="Demo repository for AI Orchestra integration"

    log_info "Checking if repository '$repo_name' exists..."
    if gitea admin repo list --username "$admin_user" | grep -q "$repo_name"; then
        log_info "Repository '$repo_name' already exists"
        return 0
    fi

    log_info "Creating initial repository '$repo_name'..."
    gitea admin repo create \
        --owner "$admin_user" \
        --name "$repo_name" \
        --description "$repo_description" \
        --private=false \
        --default-branch=main \
        --gitignores=Go \
        --license=MIT \
        --readme=Default

    log_info "Initial repository created successfully"
}

# Register webhook for the repository
register_webhook() {
    local admin_user="${GITEA_ADMIN_USER:-admin}"
    local repo_name="${GITEA_INITIAL_REPO:-ai-orchestra-demo}"
    local webhook_url="${RUNNER_WEBHOOK_URL:-http://ai-orchestra-runner:8080/webhook}"
    local webhook_secret="${GITEA_WEBHOOK_SECRET}"

    if [ -z "$webhook_secret" ]; then
        log_warn "GITEA_WEBHOOK_SECRET not set, skipping webhook registration"
        return 0
    fi

    log_info "Registering webhook for repository '$repo_name'..."
    log_info "Webhook URL: $webhook_url"

    # Use Gitea API to create webhook
    local response
    response=$(curl -s -X POST "http://localhost:3000/api/v1/repos/$admin_user/$repo_name/hooks" \
        -H "Content-Type: application/json" \
        -H "Authorization: token $GITEA_RUNNER_TOKEN" \
        -d "{
            \"type\": \"gitea\",
            \"config\": {
                \"url\": \"$webhook_url\",
                \"content_type\": \"json\",
                \"secret\": \"$webhook_secret\"
            },
            \"events\": [
                \"issue_comment\",
                \"pull_request_comment\",
                \"issues\",
                \"pull_request\",
                \"push\"
            ],
            \"active\": true
        }")

    if echo "$response" | grep -q '"id"'; then
        log_info "Webhook registered successfully"
    else
        log_warn "Webhook registration response: $response"
    fi
}

# Main execution
main() {
    log_info "Starting Gitea initialization..."

    wait_for_gitea || exit 1
    create_admin_user
    create_initial_repo
    register_webhook

    log_info "Gitea initialization completed successfully!"
}

# Run main if script is executed directly
if [[ "${BASH_SOURCE[0]}" == "${0}" ]]; then
    main "$@"
fi
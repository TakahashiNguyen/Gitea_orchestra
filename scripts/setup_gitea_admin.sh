#!/usr/bin/env bash
# Gitea Admin Setup Script
# Creates admin user, generates access token, updates .env, and restarts ai-orchestra-runner.
# Usage: bash scripts/setup_gitea_admin.sh

set -euo pipefail

# Colors for output
RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
BLUE='\033[0;34m'
NC='\033[0m' # No Color

log_info() { echo -e "${GREEN}[INFO]${NC} $*"; }
log_warn() { echo -e "${YELLOW}[WARN]${NC} $*"; }
log_error() { echo -e "${RED}[ERROR]${NC} $*"; }
log_step() { echo -e "${BLUE}[STEP]${NC} $*"; }

# Configuration with defaults
GITEA_CONTAINER="${GITEA_CONTAINER:-gitea}"
GITEA_URL="${GITEA_URL:-http://gitea:3000}"
ADMIN_USER="${GITEA_ADMIN_USER:-gitea_admin}"
ADMIN_PASSWORD="${GITEA_ADMIN_PASSWORD:-admin123}"
ADMIN_EMAIL="${GITEA_ADMIN_EMAIL:-admin@localhost}"
TOKEN_NAME="${GITEA_TOKEN_NAME:-ai-orchestra-runner}"
# Use unique token name with timestamp to avoid Gitea CLI delete-access-token bug
UNIQUE_TOKEN_NAME="${TOKEN_NAME}-$(date +%s)"
ENV_FILE="${ENV_FILE:-.env}"
ENV_EXAMPLE_FILE="${ENV_EXAMPLE_FILE:-.env.example}"
COMPOSE_FILE="${COMPOSE_FILE:-docker-compose.yml}"
RUNNER_SERVICE="${RUNNER_SERVICE:-ai-orchestra-runner}"
MAX_HEALTH_ATTEMPTS=60
HEALTH_CHECK_INTERVAL=2

# Wait for Gitea to be ready
wait_for_gitea() {
    log_step "Waiting for Gitea to be ready at ${GITEA_URL}/api/healthz..."
    local attempt=1
    while [ $attempt -le $MAX_HEALTH_ATTEMPTS ]; do
        if curl -sf "${GITEA_URL}/api/healthz" >/dev/null 2>&1; then
            log_info "Gitea is ready!"
            return 0
        fi
        log_info "Attempt ${attempt}/${MAX_HEALTH_ATTEMPTS}: Gitea not ready yet, waiting ${HEALTH_CHECK_INTERVAL}s..."
        sleep $HEALTH_CHECK_INTERVAL
        attempt=$((attempt + 1))
    done
    log_error "Gitea did not become ready after ${MAX_HEALTH_ATTEMPTS} attempts"
    return 1
}

# Create admin user if not exists
create_admin_user() {
    log_step "Checking if admin user '${ADMIN_USER}' exists..."
    if docker exec -u 1000:1000 "${GITEA_CONTAINER}" gitea admin user list --admin 2>/dev/null | awk 'NR>1 {print $2}' | grep -q "^${ADMIN_USER}$"; then
        log_info "Admin user '${ADMIN_USER}' already exists"
        return 0
    fi

    log_info "Creating admin user '${ADMIN_USER}'..."
    if ! docker exec -u 1000:1000 "${GITEA_CONTAINER}" gitea admin user create \
        --username "${ADMIN_USER}" \
        --password "${ADMIN_PASSWORD}" \
        --email "${ADMIN_EMAIL}" \
        --admin \
        --must-change-password=false \
        --access-token 2>&1 | tee /tmp/gitea_create_user.log; then
        if grep -q "already exists" /tmp/gitea_create_user.log; then
            log_info "Admin user '${ADMIN_USER}' already exists (race)"
            return 0
        fi
        log_error "Failed to create admin user"
        return 1
    fi

    log_info "Admin user created successfully"
}

# Generate or regenerate access token for the admin user
generate_access_token() {
    log_step "Generating access token for user '${ADMIN_USER}' with name '${UNIQUE_TOKEN_NAME}'..." >&2

    # Generate new token with all scopes (using unique name to avoid CLI delete bug)
    local token
    token=$(docker exec -u 1000:1000 "${GITEA_CONTAINER}" gitea admin user generate-access-token \
        --username "${ADMIN_USER}" \
        --token-name "${UNIQUE_TOKEN_NAME}" \
        --scopes "all" \
        --raw 2>/dev/null | tr -d '\r' | tail -n 1 | tr -d '[:space:]')

    if [ -z "${token}" ]; then
        log_error "Failed to generate access token" >&2
        return 1
    fi

    log_info "Access token generated successfully" >&2
    echo "${token}"
}

# Update .env file with the new token
update_env_file() {
    local token="$1"
    log_step "Updating ${ENV_FILE} with new token..."

    # Create .env from .env.example if it doesn't exist
    if [ ! -f "${ENV_FILE}" ]; then
        if [ -f "${ENV_EXAMPLE_FILE}" ]; then
            cp "${ENV_EXAMPLE_FILE}" "${ENV_FILE}"
            log_info "Created ${ENV_FILE} from ${ENV_EXAMPLE_FILE}"
        else
            log_error "${ENV_EXAMPLE_FILE} not found, cannot create ${ENV_FILE}"
            return 1
        fi
    fi

    # Write tokens without quotes (hex token needs no quoting; avoids compose parse issues)
    if grep -q "^GITEA_RUNNER_TOKEN=" "${ENV_FILE}"; then
        sed -i "s|^GITEA_RUNNER_TOKEN=.*|GITEA_RUNNER_TOKEN=${token}|" "${ENV_FILE}"
    else
        printf '\nGITEA_RUNNER_TOKEN=%s\n' "${token}" >> "${ENV_FILE}"
    fi

    if grep -q "^GITEA_TOKEN=" "${ENV_FILE}"; then
        sed -i "s|^GITEA_TOKEN=.*|GITEA_TOKEN=${token}|" "${ENV_FILE}"
    else
        printf 'GITEA_TOKEN=%s\n' "${token}" >> "${ENV_FILE}"
    fi

    log_info "Updated ${ENV_FILE} with new token"
}

# Restart ai-orchestra-runner service (recreate so new env token is picked up)
restart_runner() {
    log_step "Recreating ${RUNNER_SERVICE} service to pick up new token..."
    docker compose -f "${COMPOSE_FILE}" up -d --force-recreate "${RUNNER_SERVICE}"
    log_info "Service ${RUNNER_SERVICE} recreated"
}

# Verify token works with Gitea API
verify_token() {
    local token="$1"
    log_step "Verifying token with Gitea API..."

    local response
    response=$(curl -sf -H "Authorization: token ${token}" "${GITEA_URL}/api/v1/user" 2>/dev/null)

    if [ -z "${response}" ]; then
        log_error "Token verification failed - API returned empty response"
        return 1
    fi

    local username
    username=$(echo "${response}" | grep -o '"login":"[^"]*"' | cut -d'"' -f4)

    if [ "${username}" = "${ADMIN_USER}" ]; then
        log_info "Token verified successfully for user: ${username}"
        return 0
    else
        log_error "Token verification failed - unexpected user: ${username}"
        return 1
    fi
}

# Main execution
main() {
    log_info "Starting Gitea admin setup..."

    wait_for_gitea || exit 1
    create_admin_user

    local token
    token=$(generate_access_token) || exit 1

    update_env_file "${token}" || exit 1
    restart_runner

    # Wait a bit for runner to fully start
    sleep 3

    verify_token "${token}" || exit 1

    log_info "Gitea admin setup completed successfully!"
    log_info "Admin user: ${ADMIN_USER}"
    log_info "Token saved to ${ENV_FILE}"
}

# Run main if script is executed directly
if [[ "${BASH_SOURCE[0]}" == "${0}" ]]; then
    main "$@"
fi
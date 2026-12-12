# Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.0.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

### Added
- Semantic release automation for version management

### Changed
- Migrated to semantic-release for automated versioning

## [1.0.0] - 2024-01-15

### Added
- Initial release of Gitea Orchestra AI Runner
- Multi-agent orchestration system (Architect, Coder, Reviewer, DevOps, Security)
- Gitea webhook integration with HMAC verification
- OpenAI webhook handler with signature validation
- Secure sandbox execution with gVisor
- Playwright E2E tests with Edge browser
- Comprehensive CI/CD pipeline

### Security
- HMAC-SHA256 signature verification for all webhooks
- Timestamp validation to prevent replay attacks
- Bot user filtering to prevent infinite loops

### Fixed
- Forward reference resolution for Pydantic models
- MyPy strict mode compliance
- Ruff linting rules compliance
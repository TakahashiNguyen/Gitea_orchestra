# Coding Standards for Gitea Orchestra

This document defines the mandatory coding standards for the Gitea Orchestra project and all code generated/reviewed by the Orchestra multi-agent system.

---

## 1. Strict Typing (Mandatory for All Languages)

### Python (PEP 484/526/585/604)
- **All functions/methods** must have complete type annotations: parameters, return types, and type variables.
- **All class attributes** must be annotated with types.
- **All module-level constants/variables** must have type annotations.
- **Prohibited**: `Any` without explicit justification (use `object` or proper generics instead).
- **Prohibited**: Untyped `dict`, `list`, `tuple`, `set` — use `dict[str, int]`, `list[str]`, `tuple[int, str]`, `set[MyType]`.
- **Prohibited**: Implicit `Optional` — use `X | None` (Python 3.10+) or `Optional[X]` with `from __future__ import annotations`.
- **Required**: `from __future__ import annotations` at top of every Python file.
- **MyPy Configuration**: `strict = true` with all strict flags enabled.

### TypeScript / JavaScript
- **`tsconfig.json`**: `"strict": true` (enables `noImplicitAny`, `strictNullChecks`, `strictFunctionTypes`, etc.).
- **Prohibited**: `any` type — use `unknown` with type guards, or proper generics/interfaces.
- **Prohibited**: Implicit `any` in function parameters or returns.
- **Required**: Explicit return types for all exported functions.
- **Required**: JSDoc/TSDoc comments with `@param`, `@returns`, `@throws` for all public APIs.

### Go
- **Explicit types** for all variables, parameters, returns — no `interface{}` without justification.
- **Use generics** (Go 1.18+) instead of empty interfaces.
- **Required**: Go doc comments for all exported identifiers.

### Rust
- **Explicit types** for all public APIs — type inference allowed only in local scopes.
- **Required**: Rustdoc comments (`///`) for all public items.

---

## 2. Mandatory Comment Documentation

### Python — Google Style Docstrings
**Required for**: Every module, class, function/method, and significant variable/constant.

```python
"""Module-level docstring: one-line summary.

Extended description if needed.
"""

class MyClass:
    """Class docstring: purpose, attributes, and usage.

    Attributes:
        attr_name: Description of attribute, type, and constraints.
        another_attr: Another attribute description.
    """

    attr_name: str
    another_attr: int

    def __init__(self, param: str) -> None:
        """Initialize the class.

        Args:
            param: Description of parameter, expected format, constraints.

        Raises:
            ValueError: If param is empty.
        """
        self.attr_name = param
        self.another_attr = 0

    def my_method(self, arg: int) -> str:
        """Method docstring: what it does.

        Args:
            arg: Description of argument.

        Returns:
            Description of return value.

        Raises:
            KeyError: If arg is not found.
        """
        return str(arg)
```

**Variable/Constant Comments** (module-level and class attributes):
```python
# Module-level constant with inline comment explaining purpose and constraints
MAX_RETRIES: int = 3  # Maximum retry attempts for transient failures

class Config:
    """Configuration class."""
    # Class attribute with comment
    timeout: int = 30  # Timeout in seconds for network operations
```

### TypeScript / JavaScript — TSDoc / JSDoc
**Required for**: Every module, class, interface, function, and exported variable.

```typescript
/**
 * Module description.
 * @packageDocumentation
 */

/**
 * Interface description.
 */
interface MyInterface {
  /** Property description with constraints. */
  readonly prop: string;
}

/**
 * Class description.
 */
class MyClass {
  /** Instance property description. */
  private readonly value: number;

  /**
   * Creates an instance.
   * @param value - Initial value, must be positive.
   * @throws {Error} If value is not positive.
   */
  constructor(value: number) {
    if (value <= 0) throw new Error("Value must be positive");
    this.value = value;
  }

  /**
   * Computes something.
   * @param factor - Multiplication factor.
   * @returns The computed result.
   */
  compute(factor: number): number {
    return this.value * factor;
  }
}

/** Module-level constant with description. */
export const DEFAULT_TIMEOUT = 5000; // milliseconds
```

---

## 3. Strict Environment Configuration

### Core Principle
**All environment variable access MUST go through a validated schema framework.** Direct access to `os.environ`, `os.getenv`, `process.env`, or similar is **strictly prohibited** in application logic.

### Python — Pydantic Settings (Required)
- Define a single `Settings` class inheriting from `BaseSettings` in `src/config.py`.
- Every environment variable must be a typed field with `Field(..., description=...)`.
- Use `@field_validator` for complex validation (URLs, port ranges, secret strength, etc.).
- Use `SettingsConfigDict` with `extra="forbid"` (or `"ignore"` with explicit allowlist), `case_sensitive=True`.
- Access settings **only** via `settings = get_settings()` (cached singleton) or dependency injection.
- **Prohibited**: `os.getenv(...)`, `os.environ[...]`, `dotenv_values()` outside `config.py`.

```python
# src/config.py — Canonical example
from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

class Settings(BaseSettings):
    """Application settings loaded from environment variables with validation."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=True,
        extra="forbid",  # Reject unknown env vars
    )

    # Required secret with validation
    GITEA_WEBHOOK_SECRET: str = Field(
        ...,
        description="Webhook secret for HMAC verification (min 16 chars)",
        min_length=16,
    )

    # Optional with default and validation
    RUNNER_PORT: int = Field(
        default=8080,
        description="Runner HTTP port",
        ge=1,
        le=65535,
    )

    @field_validator("GITEA_URL", "REDIS_URL")
    @classmethod
    def validate_url(cls, v: str) -> str:
        if not v.startswith(("http://", "https://", "redis://")):
            raise ValueError("URL must start with http://, https://, or redis://")
        return v

@lru_cache()
def get_settings() -> Settings:
    """Get cached settings instance."""
    return Settings()

settings = get_settings()
```

### TypeScript / JavaScript — Zod / envalid (Required)
- Define a schema using `zod` or `envalid` at application entry point.
- Validate all `process.env` at startup; fail fast on invalid config.
- Export typed config object; never access `process.env` directly in business logic.

### Go — envconfig / viper (Required)
- Define struct with `envconfig` tags; parse at startup.
- Validate required fields and formats.

### Rust — config / figment (Required)
- Define strongly-typed config struct; load from environment at startup.

---

## 4. Package Structure — No `__init__.py` Files

**Mandatory**: The project uses **PEP 420 implicit namespace packages**. No `__init__.py` files are allowed anywhere in the codebase.

- **Prohibited**: Creating `__init__.py` files in any package directory.
- **Required**: All imports must use explicit submodule paths (e.g., `from src.orchestra.state.orchestra_state import OrchestraState`).
- **Rationale**: Eliminates facade imports, makes dependency graph explicit, avoids shadowing issues, and simplifies tooling.

### Migration Notes
- Legacy `src/orchestra/state.py` was removed as it would shadow the `state/` namespace package.
- All facade imports (e.g., `from src.orchestra import X`) have been rewritten to concrete submodule imports.

---

## 5. Enforcement & Tooling

### Python Linting (Ruff + MyPy)
- **Ruff rules enabled**: `E`, `F`, `W`, `I` (isort), `UP` (pyupgrade), `ANN` (flake8-annotations), `D` (pydocstyle with `convention = "google"`), `TID251` (ban `os.environ`/`os.getenv` imports outside `config.py`).
- **MyPy**: `strict = true`, `disallow_untyped_defs = true`, `disallow_incomplete_defs = true`, `warn_return_any = true`, `no_implicit_optional = true`.

### CI Pipeline
- All PRs must pass: `ruff check src/`, `ruff format --check src/`, `mypy src/`, `pytest`.
- Zero tolerance for type errors, missing docstrings, or raw env access.

### Orchestra Agent Compliance
- **CoderAgent**: Must generate code complying with all three standards above.
- **ReviewerAgent**: Must flag violations as `[CRITICAL]` (raw env access, missing types on public APIs) or `[MAJOR]` (missing docstrings, incomplete types).
- **All Agents**: Must use framework-based config patterns in generated code.

---

## 5. Exceptions & Waivers

Exceptions are **rare** and require:
1. Documented justification in code comment (`# type: ignore[reason]` with explanation).
2. Approval in code review by at least two maintainers.
3. Tracking in technical debt register.

**Never** waive:
- Raw environment variable access in business logic.
- Missing type annotations on public APIs.
- Missing docstrings on public classes/functions.

---

## 6. References

- PEP 484 — Type Hints
- PEP 257 — Docstring Conventions
- Google Python Style Guide — Docstrings
- Pydantic Settings Documentation
- TypeScript Strict Mode
- 12-Factor App — Config
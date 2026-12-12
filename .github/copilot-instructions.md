# Copilot Instructions for Gitea Orchestra

These instructions apply to **all AI coding assistants** working on this repository. They are mandatory and non-negotiable.

---

## 1. Strict Typing (All Languages)

### Python
- **Every function/method** must have complete type annotations: all parameters, return type, type variables.
- **Every class attribute** must be annotated.
- **Every module-level variable/constant** must have a type annotation.
- **Never use `Any`** without explicit justification comment. Use `object`, proper generics, or `Protocol` instead.
- **Never use bare containers**: use `dict[str, int]`, `list[str]`, `tuple[int, str]`, `set[MyType]`.
- **Use `X | None`** (Python 3.10+) or `Optional[X]` with `from __future__ import annotations`.
- **Add `from __future__ import annotations`** at the top of every Python file.
- **MyPy strict mode** is enforced in CI — all code must pass `mypy src/` with zero errors.

### TypeScript / JavaScript
- **`strict: true`** in tsconfig.json is mandatory.
- **Never use `any`** — use `unknown` with type guards, or proper generics/interfaces.
- **Explicit return types** required for all exported functions.
- **JSDoc/TSDoc** with `@param`, `@returns`, `@throws` for all public APIs.

### Go / Rust
- Explicit types for all public APIs.
- Generics over empty interfaces / `dyn Any`.
- Doc comments for all exported items.

---

## 2. Mandatory Comment Documentation

### Python — Google Style Docstrings
**Required on**: Every module, class, function/method, and significant variable/constant.

```python
"""Module summary.

Extended description if needed.
"""

class MyClass:
    """Class purpose, attributes, and usage.

    Attributes:
        attr_name: Description, type, constraints.
    """

    attr_name: str

    def __init__(self, param: str) -> None:
        """Initialize.

        Args:
            param: Description, format, constraints.

        Raises:
            ValueError: If param is empty.
        """
        ...

    def my_method(self, arg: int) -> str:
        """What it does.

        Args:
            arg: Description.

        Returns:
            Description of return value.

        Raises:
            KeyError: If arg not found.
        """
        ...
```

**Variable/Constant Comments**:
```python
MAX_RETRIES: int = 3  # Maximum retry attempts for transient failures

class Config:
    timeout: int = 30  # Timeout in seconds for network operations
```

### TypeScript / JavaScript — TSDoc
**Required on**: Every module, class, interface, function, exported variable.

```typescript
/**
 * Module description.
 * @packageDocumentation
 */

/**
 * Class description.
 */
class MyClass {
  /** Property description. */
  private readonly value: number;

  /**
   * Creates an instance.
   * @param value - Initial value, must be positive.
   * @throws {Error} If value is not positive.
   */
  constructor(value: number) { ... }

  /**
   * Computes something.
   * @param factor - Multiplication factor.
   * @returns The computed result.
   */
  compute(factor: number): number { ... }
}

/** Module-level constant description. */
export const DEFAULT_TIMEOUT = 5000; // milliseconds
```

---

## 3. Strict Environment Configuration

### Core Rule
**ALL environment variable access MUST go through a validated schema framework.** Direct access to `os.environ`, `os.getenv`, `process.env` is **STRICTLY PROHIBITED** in application logic.

### Python — Pydantic Settings (Required)
- Single `Settings` class in `src/config.py` inheriting from `BaseSettings`.
- Every env var = typed field with `Field(..., description=...)`.
- Use `@field_validator` for URL validation, port ranges, secret strength.
- `SettingsConfigDict` with `extra="forbid"`, `case_sensitive=True`.
- Access **only** via `settings = get_settings()` (cached singleton).
- **NEVER** use `os.getenv(...)`, `os.environ[...]` outside `config.py`.

### TypeScript / JavaScript — Zod / envalid
- Define schema at entry point; validate all `process.env` at startup.
- Export typed config; never access `process.env` directly in business logic.

---

## 4. Package Structure — No `__init__.py` Files

**Mandatory**: The project uses **PEP 420 implicit namespace packages**. No `__init__.py` files are allowed anywhere in the codebase.

- **Prohibited**: Creating `__init__.py` files in any package directory.
- **Required**: All imports must use explicit submodule paths (e.g., `from src.orchestra.state.orchestra_state import OrchestraState`).
- **Rationale**: Eliminates facade imports, makes dependency graph explicit, avoids shadowing issues, and simplifies tooling.

---

## 5. Code Generation Requirements

When generating code for this project, you **MUST**:

1. **Include complete type annotations** for every function, method, class attribute, and module-level variable.
2. **Include Google-style docstrings** (Python) or TSDoc (TS/JS) for every class, function, and significant variable.
3. **Use Pydantic Settings pattern** for any environment variable access — define fields in a Settings class, never call `os.getenv` directly.
4. **Follow existing patterns** in `src/config.py`, `src/orchestra/state/`, `src/observability/`.
5. **Pass MyPy strict** and **Ruff** with zero violations.

---

## 5. Code Review Requirements

When reviewing code, flag these as **[CRITICAL]**:
- Direct `os.getenv` / `os.environ` / `process.env` usage in business logic.
- Missing type annotations on public functions/methods.
- Use of `Any` without justification.
- Missing docstrings on public classes/functions.

Flag these as **[MAJOR]**:
- Missing `Args:`/`Returns:`/`Raises:` in docstrings.
- Incomplete type annotations (bare `list`, `dict`, etc.).
- Missing variable/constant comments.

---

## 6. File Patterns to Follow

- `src/config.py` — Canonical Pydantic Settings pattern.
- `src/orchestra/state/*.py` — Pydantic models with Field descriptions.
- `src/observability/*.py` — Typed functions with Google docstrings.
- `src/gitea_client/models.py` — API response models with validation.

---

## 7. References

- Full standards: `/memories/repo/coding-standards.md`
- Project context: `AGENTS.md`
- Pydantic Settings: https://docs.pydantic.dev/latest/concepts/pydantic_settings/
- Google Python Style Guide: https://google.github.io/styleguide/pyguide.html
- TypeScript Strict Mode: https://www.typescriptlang.org/tsconfig#strict
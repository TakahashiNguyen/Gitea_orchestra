"""Interactive prompt helpers for the setup TUI."""

from __future__ import annotations

import getpass


def _ask(prompt: str, default: str, assume_default: bool = False) -> str:
    """Ask the user for a value, falling back to the default.

    Args:
        prompt: Label shown to the user.
        default: Value used when the user accepts the default.
        assume_default: When True (all-prompt bypass), return default.

    Returns:
        The chosen value.
    """
    if assume_default:
        return default
    print(f"\n[{prompt}]")
    value = input(f"> {default!r} (press Enter to accept): ").strip()
    return value or default


def _ask_yes(prompt: str, default: bool, assume_default: bool = False) -> bool:
    """Ask a yes/no question with a default.

    Args:
        prompt: Question shown to the user.
        default: Answer used when the user presses Enter.
        assume_default: When True (all-prompt bypass), return default.

    Returns:
        The boolean answer.
    """
    if assume_default:
        return default
    suffix = "Y/n" if default else "y/N"
    value = input(f"[{prompt}] ({suffix}): ").strip().lower()
    if not value:
        return default
    return value.startswith("y")


def _ask_secret(prompt: str, default: str, assume_default: bool = False) -> str:
    """Ask for a secret without echoing it.

    Args:
        prompt: Label shown to the user.
        default: Value used when the user accepts the default.
        assume_default: When True (all-prompt bypass), return default.

    Returns:
        The chosen secret.
    """
    if assume_default:
        return default
    print(f"\n[{prompt}]")
    try:
        value = getpass.getpass(f"> (default: {len(default)} chars, Enter to accept): ").strip()
    except (EOFError, OSError):
        return default
    return value or default


def _ask_int(prompt: str, default: int, assume_default: bool = False) -> int:
    """Ask for an integer, re-prompting on invalid input.

    Args:
        prompt: Label shown to the user.
        default: Value used when the user accepts the default.
        assume_default: When True (all-prompt bypass), return default.

    Returns:
        The chosen integer.
    """
    while True:
        raw = _ask(prompt, str(default), assume_default)
        try:
            return int(raw)
        except ValueError:
            print(f"  Not a number: {raw!r}")

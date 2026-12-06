"""Shared PASS/FAIL output for the Pi hardware checks."""

from __future__ import annotations


def format_result(ok: bool, message: str) -> str:
    return f"{'PASS' if ok else 'FAIL'}: {message}"


def finish(ok: bool, message: str) -> int:
    """Print the single final line and return the process exit code."""
    print(format_result(ok, message))
    return 0 if ok else 1

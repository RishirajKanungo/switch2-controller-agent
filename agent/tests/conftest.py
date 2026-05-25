"""
tests/conftest.py

Shared pytest fixtures for the agent test suite.

Design note: We avoid importing `src.config.settings` (the module-level singleton)
in test bodies. Instead each test that needs a Settings object constructs one
directly via `Settings(_env_file=None)` or by passing field values explicitly.
This prevents a real `.env` file on the developer's machine from silently
changing expected values in tests.
"""

from __future__ import annotations

import pytest


@pytest.fixture
def clean_settings(monkeypatch):
    """
    Yield a Settings factory whose instances are isolated from the real .env file
    and from any PI_HOST / PI_PORT / etc. env vars the developer may have set.

    Usage in tests::

        def test_foo(clean_settings):
            s = clean_settings()        # all defaults
            s2 = clean_settings(pi_host="1.2.3.4")  # one override

    Why monkeypatch + _env_file=None:
        pydantic-settings loads env vars and .env in that order. Unsetting the
        relevant env vars + disabling file loading gives us fully reproducible
        Settings instances regardless of the local environment.
    """
    env_keys = [
        "PI_HOST", "PI_PORT", "PI_TIMEOUT_SECONDS",
        "CAPTURE_DEVICE_INDEX", "CAPTURE_WIDTH", "CAPTURE_HEIGHT", "CAPTURE_FPS",
        "PLANNER_MODEL", "GOOGLE_API_KEY", "ANTHROPIC_API_KEY", "OPENAI_API_KEY",
        "SUMMARIZE_EVERY_N_TURNS", "CRITIQUE_EVERY_N_TURNS", "DATA_DIR",
    ]
    for key in env_keys:
        monkeypatch.delenv(key, raising=False)

    from src.config import Settings

    def _factory(**kwargs):
        return Settings(_env_file=None, **kwargs)  # type: ignore[call-arg]

    return _factory

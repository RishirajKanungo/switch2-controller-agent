"""
tests/test_config.py

Unit tests for agent configuration (src/config.py).

These tests are pure Python — no network, no Pi, no Elgato needed.
They verify that Settings loads correctly, that the pi_url property
is derived properly, and that env vars are picked up.
"""

from __future__ import annotations


def test_defaults(clean_settings):
    """All fields should have sensible defaults when no env is set."""
    s = clean_settings()
    assert s.pi_host == "raspberrypi.local"
    assert s.pi_port == 8000
    assert s.pi_timeout_seconds == 5.0
    assert s.capture_width == 1920
    assert s.capture_height == 1080
    assert s.capture_fps == 30
    assert s.planner_model == "gemini-3-pro"
    assert s.summarize_every_n_turns == 100
    assert s.critique_every_n_turns == 20


def test_pi_url_default(clean_settings):
    """pi_url property constructs the expected URL from defaults."""
    s = clean_settings()
    assert s.pi_url == "http://raspberrypi.local:8000"


def test_pi_url_custom_host(clean_settings):
    """pi_url uses a static IP when pi_host is overridden."""
    s = clean_settings(pi_host="192.168.1.42")
    assert s.pi_url == "http://192.168.1.42:8000"


def test_pi_url_custom_port(clean_settings):
    """pi_url reflects a non-default port."""
    s = clean_settings(pi_host="192.168.1.42", pi_port=9000)
    assert s.pi_url == "http://192.168.1.42:9000"


def test_env_var_pi_host(clean_settings, monkeypatch):
    """PI_HOST env var overrides the default hostname."""
    monkeypatch.setenv("PI_HOST", "mypi.local")
    from src.config import Settings
    s = Settings(_env_file=None)  # type: ignore[call-arg]
    assert s.pi_host == "mypi.local"
    assert "mypi.local" in s.pi_url


def test_env_var_pi_port(clean_settings, monkeypatch):
    """PI_PORT env var overrides the default port (and is parsed as int)."""
    monkeypatch.setenv("PI_PORT", "9001")
    from src.config import Settings
    s = Settings(_env_file=None)  # type: ignore[call-arg]
    assert s.pi_port == 9001
    assert ":9001" in s.pi_url


def test_summarize_every_n_turns(clean_settings):
    """The 100-turn summarization cadence is the default — see RESEARCH.md § 5."""
    s = clean_settings()
    assert s.summarize_every_n_turns == 100


def test_data_dir_is_path(clean_settings):
    """data_dir should be a Path object pointing inside the repo."""
    from pathlib import Path
    s = clean_settings()
    assert isinstance(s.data_dir, Path)
    # Should resolve to something like .../switch2-controller-agent/data
    assert s.data_dir.name == "data"

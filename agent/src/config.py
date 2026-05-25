"""
src/config.py

Centralized configuration. Loads from environment variables (and a .env file
at the repo root) via pydantic-settings.

Why pydantic-settings:
    - validates types at startup (catches typos before they hit the agent loop)
    - one source of truth shared by every module
    - auto-documents the env vars we depend on (just read the field defs)

The `.env.example` file at the repo root documents all variables.
"""

from __future__ import annotations

from pathlib import Path
from typing import Literal

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

PROJECT_ROOT = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    """Application configuration loaded from env."""

    model_config = SettingsConfigDict(
        env_file=PROJECT_ROOT / ".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    # --- Pi controller bridge ---
    pi_host: str = Field("raspberrypi.local", description="Hostname or IP of the Pi 5 bridge")
    pi_port: int = Field(8000)
    pi_timeout_seconds: float = Field(5.0, description="HTTP timeout for Pi calls")

    # --- Capture (Phase 2+) ---
    capture_device_index: int = Field(
        0,
        description="OpenCV VideoCapture index for the Elgato. On Windows, usually 0.",
    )
    capture_width: int = Field(1920)
    capture_height: int = Field(1080)
    capture_fps: int = Field(30)

    # --- Planner (Phase 3+) ---
    planner_model: Literal["gemini-3-pro", "claude-opus-4-7", "gpt-5"] = Field(
        "gemini-3-pro",
        description="Which frontier model the primary planner uses. See docs/RESEARCH.md.",
    )
    google_api_key: str = Field("", description="Google AI Studio key for Gemini models")
    anthropic_api_key: str = Field("", description="Anthropic API key for Claude models")
    openai_api_key: str = Field("", description="OpenAI API key for GPT models")

    # --- Memory subsystem (Phase 4+) ---
    summarize_every_n_turns: int = Field(
        100,
        description="See docs/RESEARCH.md § 100k-token paradox.",
    )
    critique_every_n_turns: int = Field(20)

    # --- Storage ---
    data_dir: Path = Field(PROJECT_ROOT / "data")

    @property
    def pi_url(self) -> str:
        return f"http://{self.pi_host}:{self.pi_port}"


# Module-level singleton. Import this from anywhere as:
#     from src.config import settings
settings = Settings()

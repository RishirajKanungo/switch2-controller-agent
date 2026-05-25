"""
src/perception/state.py

GameState: the structured output of the perception pipeline. This shape is
shared between perception (writer) and planner (consumer), so it lives in its
own module to avoid circular imports.

The shape is provisional in Phase 1 — refine as we learn what the planner
actually needs once Phase 3 starts.
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

ScreenType = Literal["battle", "overworld", "dialog", "menu", "transition", "unknown"]


class GameState(BaseModel):
    """Structured representation of one game frame, as seen by the agent."""

    screen: ScreenType = "unknown"
    text: list[str] = Field(default_factory=list)
    cursor: tuple[int, int] | None = None
    party_hp: list[int] | None = None
    dialog_text: str | None = None
    raw_frame_hash: str = ""
    confidence: float = Field(0.0, ge=0.0, le=1.0)

    # Free-form key-value bag for game-specific extracted fields.
    # Lets us evolve without changing the schema constantly during Phase 2 dev.
    extras: dict[str, str | int | float | bool | None] = Field(default_factory=dict)

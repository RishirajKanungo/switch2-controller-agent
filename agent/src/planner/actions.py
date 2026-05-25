"""
src/planner/actions.py

Action: what the planner decides to do each turn. Shared between planner
(writer) and orchestrator (consumer), so it lives in its own module.
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

ActionKind = Literal["press_button", "press_sequence", "wait", "noop", "request_critique"]


class Action(BaseModel):
    """One decision from the planner."""

    kind: ActionKind
    button: str | None = None
    sequence: list[str] | None = None
    duration_ms: int = 100
    wait_ms: int = 0
    reasoning: str = Field(
        ...,
        description="Always required. Logged for debug. Goes into critique input later.",
    )

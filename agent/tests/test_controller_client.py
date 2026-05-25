"""
tests/test_controller_client.py

Unit tests for ControllerClient (src/controller/client.py).

Uses `respx` to mock the httpx transport layer so we can test the client's
request-building and response-parsing logic without a real Pi on the LAN.

All tests are async (pytest-asyncio with asyncio_mode = "auto" in pyproject.toml).

Why respx over a custom ASGI test app:
    respx intercepts at the transport level, so ControllerClient's URL
    construction, JSON serialisation, timeout handling, and error propagation
    are all exercised exactly as they run in production.
"""

from __future__ import annotations

import pytest
import respx
import httpx

from src.controller.client import ControllerClient


# ---------------------------------------------------------------------------
# Helper: a ControllerClient pointed at a fixed test URL so tests don't
# depend on whatever PI_HOST happens to be in the local environment.
# ---------------------------------------------------------------------------

TEST_BASE = "http://test-pi:8000"


def _client() -> ControllerClient:
    return ControllerClient(base_url=TEST_BASE, timeout=2.0)


# ---------------------------------------------------------------------------
# /health
# ---------------------------------------------------------------------------

async def test_health_connected():
    """health() returns the parsed JSON when the Pi reports connected=True."""
    with respx.mock(base_url=TEST_BASE) as mock:
        mock.get("/health").mock(
            return_value=httpx.Response(200, json={"connected": True, "controller_index": 0})
        )
        async with _client() as ctrl:
            result = await ctrl.health()
    assert result["connected"] is True
    assert result["controller_index"] == 0


async def test_health_not_connected():
    """health() works even when the Pi bridge isn't yet paired."""
    with respx.mock(base_url=TEST_BASE) as mock:
        mock.get("/health").mock(
            return_value=httpx.Response(200, json={"connected": False, "controller_index": None})
        )
        async with _client() as ctrl:
            result = await ctrl.health()
    assert result["connected"] is False


# ---------------------------------------------------------------------------
# /press
# ---------------------------------------------------------------------------

async def test_press_sends_correct_payload():
    """press() POSTs the button name and duration_ms to /press."""
    with respx.mock(base_url=TEST_BASE) as mock:
        route = mock.post("/press").mock(
            return_value=httpx.Response(200, json={"status": "ok", "button": "A"})
        )
        async with _client() as ctrl:
            result = await ctrl.press("A", duration_ms=150)

    assert result == {"status": "ok", "button": "A"}
    sent = route.calls.last.request
    import json
    body = json.loads(sent.content)
    assert body["button"] == "A"
    assert body["duration_ms"] == 150


async def test_press_default_duration():
    """press() uses 100ms duration by default."""
    with respx.mock(base_url=TEST_BASE) as mock:
        route = mock.post("/press").mock(
            return_value=httpx.Response(200, json={"status": "ok", "button": "B"})
        )
        async with _client() as ctrl:
            await ctrl.press("B")

    import json
    body = json.loads(route.calls.last.request.content)
    assert body["duration_ms"] == 100


async def test_press_raises_on_server_error():
    """press() propagates an HTTP 500 from the Pi as an HTTPStatusError."""
    with respx.mock(base_url=TEST_BASE) as mock:
        mock.post("/press").mock(
            return_value=httpx.Response(500, json={"detail": "BT disconnected"})
        )
        async with _client() as ctrl:
            with pytest.raises(httpx.HTTPStatusError) as exc_info:
                await ctrl.press("A")
    assert exc_info.value.response.status_code == 500


# ---------------------------------------------------------------------------
# /sequence
# ---------------------------------------------------------------------------

async def test_sequence_sends_button_list():
    """sequence() POSTs the button list with default timing parameters."""
    with respx.mock(base_url=TEST_BASE) as mock:
        route = mock.post("/sequence").mock(
            return_value=httpx.Response(200, json={"status": "ok", "count": 3})
        )
        async with _client() as ctrl:
            result = await ctrl.sequence(["A", "B", "A"])

    assert result["count"] == 3
    import json
    body = json.loads(route.calls.last.request.content)
    assert body["buttons"] == ["A", "B", "A"]
    assert body["button_duration_ms"] == 100
    assert body["gap_ms"] == 200


async def test_sequence_custom_timing():
    """sequence() passes through custom duration and gap values."""
    with respx.mock(base_url=TEST_BASE) as mock:
        route = mock.post("/sequence").mock(
            return_value=httpx.Response(200, json={"status": "ok", "count": 2})
        )
        async with _client() as ctrl:
            await ctrl.sequence(["DPAD_UP", "DPAD_DOWN"], button_duration_ms=200, gap_ms=500)

    import json
    body = json.loads(route.calls.last.request.content)
    assert body["button_duration_ms"] == 200
    assert body["gap_ms"] == 500


# ---------------------------------------------------------------------------
# /macro
# ---------------------------------------------------------------------------

async def test_macro_sends_raw_string():
    """macro() POSTs the commands string verbatim to /macro."""
    commands = "A 0.1s\n0.5s\nB 0.1s"
    with respx.mock(base_url=TEST_BASE) as mock:
        route = mock.post("/macro").mock(
            return_value=httpx.Response(200, json={"status": "ok"})
        )
        async with _client() as ctrl:
            result = await ctrl.macro(commands)

    assert result["status"] == "ok"
    import json
    body = json.loads(route.calls.last.request.content)
    assert body["commands"] == commands


# ---------------------------------------------------------------------------
# /reconnect
# ---------------------------------------------------------------------------

async def test_reconnect():
    """reconnect() POSTs to /reconnect and returns the server's JSON."""
    with respx.mock(base_url=TEST_BASE) as mock:
        mock.post("/reconnect").mock(
            return_value=httpx.Response(200, json={"status": "reconnected"})
        )
        async with _client() as ctrl:
            result = await ctrl.reconnect()
    assert result["status"] == "reconnected"


# ---------------------------------------------------------------------------
# Context manager protocol
# ---------------------------------------------------------------------------

async def test_requires_context_manager():
    """Calling a method outside `async with` raises a clear RuntimeError."""
    ctrl = _client()
    with pytest.raises(RuntimeError, match="async context manager"):
        await ctrl.health()

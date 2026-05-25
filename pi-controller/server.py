"""
pi-controller/server.py

FastAPI server that runs on the Raspberry Pi 5 and exposes Switch 2 button
presses to the LAN over HTTP.

Design rationale:
    The agent (on the PC) makes all the decisions. The Pi is a dumb relay.
    Keeping the Pi stateless and simple means:
      - we can iterate on the agent without redeploying to the Pi
      - the Pi can recover from BT hiccups without losing agent context
      - we get free observability (every input is one HTTP request we can log)

The HTTP surface is intentionally minimal:
    POST /press   - single button press
    POST /macro   - NXBT macro string (multi-step sequences)
    POST /sequence - convenience: list of button names, fixed timing
    GET  /health  - is the controller connected?
    POST /reconnect - try to re-pair after disconnect

Run:
    sudo /opt/nxbt-venv/bin/python pi-controller/server.py

Why sudo: NXBT needs raw Bluetooth socket access.
"""

from __future__ import annotations

import logging
import os
import subprocess
import threading
from contextlib import asynccontextmanager
from typing import Optional

import nxbt
import uvicorn
from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, Field

# Note on import of asyncio: not needed at module level here because all pairing
# work is done in a daemon thread, not in the async event loop.

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(message)s",
)
log = logging.getLogger("pi-controller")

# --- NXBT state ---------------------------------------------------------------
# We hold the NXBT handle and the active controller index at module scope.
# Why: NXBT spawns its own Bluetooth process; we want exactly one of these
# alive per server. A class wrapper is overkill for a singleton.

_nx: Optional[nxbt.Nxbt] = None
_controller_index: Optional[int] = None
_switch_connected: bool = False   # True ONLY after wait_for_connection() returns
_lock = threading.Lock()


def _ensure_piscan() -> None:
    """Force the BT adapter into page-scan + inquiry-scan (discoverable) mode.

    Why this is needed:
        NXBT sets the adapter name and class correctly, but on Pi 5 / BlueZ 5.66
        it does not reliably enable PSCAN+ISCAN (discoverable + connectable).
        Without this, the Switch 2 cannot see the controller on the
        Change Grip/Order screen, even though the NXBT process is running.

    This is safe to call redundantly — hciconfig is idempotent.
    We call it after create_controller so NXBT has already registered its
    profile before we make the adapter visible.
    """
    try:
        result = subprocess.run(
            ["hciconfig", "hci0", "piscan"],
            capture_output=True,
            text=True,
            timeout=5,
        )
        if result.returncode == 0:
            log.info("hci0 scan mode set to PSCAN+ISCAN (discoverable)")
        else:
            log.warning("hciconfig piscan returned non-zero: %s", result.stderr.strip())
    except Exception as exc:
        log.warning("Could not set piscan mode: %s — pairing may fail", exc)


def _ensure_controller() -> tuple[nxbt.Nxbt, int]:
    """Lazily create the NXBT controller and wait for Switch 2 connection.

    _switch_connected is set to True only AFTER wait_for_connection() succeeds.
    _controller_index is set earlier (by create_controller), so do NOT use it
    as a proxy for "Switch is paired" — use _switch_connected for that.
    """
    global _nx, _controller_index, _switch_connected
    with _lock:
        if _nx is None:
            log.info("Starting NXBT...")
            _nx = nxbt.Nxbt()
        if _controller_index is None:
            log.info("Creating Pro Controller...")
            _controller_index = _nx.create_controller(nxbt.PRO_CONTROLLER)
            # Force discoverable mode AFTER NXBT has registered its profile.
            # Without this on Pi 5 + BlueZ 5.66, the Switch can't see the controller.
            _ensure_piscan()
            log.info("Waiting for Switch 2 to connect...")
            log.info("Switch 2 must be on Change Grip/Order screen for first connection.")
            _nx.wait_for_connection(_controller_index)
            _switch_connected = True
            log.info("✓ Connected to Switch 2")
    return _nx, _controller_index


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Start NXBT pairing in a background thread so the server accepts requests immediately.

    Why not block in lifespan:
        FastAPI's lifespan runs inside the async event loop. Calling
        `wait_for_connection` (which blocks for minutes) in an async context
        would freeze the event loop and prevent the server from accepting *any*
        HTTP requests — including the health checks the PC uses to monitor
        pairing progress.

    Why a daemon thread:
        The thread is tied to the process lifetime. If the main process exits
        (Ctrl-C), Python tears down daemon threads automatically; no cleanup
        code needed for BT shutdown on a crash.

    Race note:
        If a command arrives before pairing completes, the route handler calls
        `_ensure_controller` which tries to acquire `_lock`. The lock is held by
        the pairing thread, so the route blocks until pairing finishes — correct
        behaviour, no special-casing needed.
    """
    port = int(os.environ.get("PORT", 8000))
    log.info("Server starting on http://0.0.0.0:%d", port)
    log.info("BT pairing will proceed in background — watch for '✓ Connected' below.")

    pairing_thread = threading.Thread(
        target=_ensure_controller,
        daemon=True,
        name="nxbt-pairing",
    )
    pairing_thread.start()

    yield
    log.info("Shutting down...")


app = FastAPI(title="Switch 2 Controller Bridge", lifespan=lifespan)


# --- Request models -----------------------------------------------------------

# Why Pydantic models on every endpoint: free input validation + auto OpenAPI
# docs at /docs. The PC client mirrors these exact shapes, so any drift between
# client and server fails at parse time, not silently in flight.

class PressRequest(BaseModel):
    button: str = Field(..., description="NXBT button name, e.g. 'A', 'B', 'DPAD_UP'")
    duration_ms: int = Field(100, ge=10, le=5000)


class MacroRequest(BaseModel):
    """A raw NXBT macro string. See nxbt docs for grammar."""
    commands: str = Field(..., description="NXBT macro DSL, e.g. 'A 0.1s\\n0.5s'")


class SequenceRequest(BaseModel):
    """Convenience for the common case of 'press these buttons in order'."""
    buttons: list[str] = Field(..., min_length=1)
    button_duration_ms: int = Field(100, ge=10, le=5000)
    gap_ms: int = Field(200, ge=0, le=5000)


# --- Endpoints ----------------------------------------------------------------

@app.get("/health")
def health() -> dict:
    """Is the bridge alive and the Switch actually paired?

    connected=True means wait_for_connection() has returned successfully.
    connected=False means either NXBT hasn't started yet, or we're still
    waiting for the Switch to appear on Change Grip/Order.
    """
    return {
        "connected": _switch_connected,
        "controller_index": _controller_index,
        "pairing": _controller_index is not None and not _switch_connected,
    }


@app.post("/press")
def press(req: PressRequest) -> dict:
    """Single-button press."""
    nx, idx = _ensure_controller()
    # NXBT macro grammar: "BUTTON_NAME DURATIONs"
    macro = f"{req.button} {req.duration_ms / 1000.0}s"
    try:
        nx.macro(idx, macro, block=True)
    except Exception as exc:
        log.exception("press failed")
        raise HTTPException(500, str(exc)) from exc
    return {"status": "ok", "button": req.button}


@app.post("/macro")
def macro(req: MacroRequest) -> dict:
    """Execute a raw NXBT macro string. The planner uses this for compound moves."""
    nx, idx = _ensure_controller()
    try:
        nx.macro(idx, req.commands, block=True)
    except Exception as exc:
        log.exception("macro failed")
        raise HTTPException(500, str(exc)) from exc
    return {"status": "ok"}


@app.post("/sequence")
def sequence(req: SequenceRequest) -> dict:
    """Press a list of buttons in order with fixed gaps. Common case shortcut."""
    nx, idx = _ensure_controller()
    macro_lines = []
    for i, btn in enumerate(req.buttons):
        macro_lines.append(f"{btn} {req.button_duration_ms / 1000.0}s")
        if i < len(req.buttons) - 1:
            macro_lines.append(f"{req.gap_ms / 1000.0}s")
    macro_str = "\n".join(macro_lines)
    try:
        nx.macro(idx, macro_str, block=True)
    except Exception as exc:
        log.exception("sequence failed")
        raise HTTPException(500, str(exc)) from exc
    return {"status": "ok", "count": len(req.buttons)}


@app.post("/reconnect")
def reconnect() -> dict:
    """
    Tear down and recreate the controller. Use when BT disconnects.

    Note: the Switch 2 will need to be on Change Grip/Order again for first
    reconnect after a hard disconnect.
    """
    global _nx, _controller_index
    with _lock:
        if _nx is not None and _controller_index is not None:
            try:
                _nx.remove_controller(_controller_index)
            except Exception:
                log.warning("Failed to cleanly remove controller, continuing")
        _controller_index = None
    _ensure_controller()
    return {"status": "reconnected"}


if __name__ == "__main__":
    port = int(os.environ.get("PORT", 8000))
    uvicorn.run(app, host="0.0.0.0", port=port, log_level="info")

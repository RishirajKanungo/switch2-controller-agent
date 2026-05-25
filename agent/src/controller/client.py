"""
src/controller/client.py

PC-side HTTP client that talks to the Pi bridge.

This is the *only* module that owns the network boundary to the Pi. Everything
else in the agent should go through `ControllerClient`. Keeps the failure-mode
surface small.

Phase 1 acceptance: this module can be invoked from the command line to verify
end-to-end connectivity to the Pi.

Usage as a library:
    from src.controller import ControllerClient
    async with ControllerClient() as ctrl:
        await ctrl.health()
        await ctrl.press("A")
        await ctrl.sequence(["A", "B", "A"])

Usage as a CLI:
    python -m src.controller.client --health
    python -m src.controller.client --press A
    python -m src.controller.client --sequence A B A
"""

from __future__ import annotations

import argparse
import asyncio
import logging
from typing import Any

import httpx

from ..config import settings

log = logging.getLogger(__name__)


class ControllerClient:
    """Async HTTP client for the Pi controller bridge."""

    def __init__(self, base_url: str | None = None, timeout: float | None = None) -> None:
        # Why pull from settings by default: keep call sites short, but allow override for tests.
        self.base_url = base_url or settings.pi_url
        self.timeout = timeout or settings.pi_timeout_seconds
        self._client: httpx.AsyncClient | None = None

    async def __aenter__(self) -> ControllerClient:
        self._client = httpx.AsyncClient(base_url=self.base_url, timeout=self.timeout)
        return self

    async def __aexit__(self, *exc: Any) -> None:
        if self._client is not None:
            await self._client.aclose()
            self._client = None

    def _require_client(self) -> httpx.AsyncClient:
        if self._client is None:
            raise RuntimeError(
                "ControllerClient must be used as an async context manager. "
                "Wrap calls in `async with ControllerClient() as ctrl:`."
            )
        return self._client

    async def health(self) -> dict:
        """Return the Pi's `/health` response. Confirms BT bridge is alive."""
        client = self._require_client()
        r = await client.get("/health")
        r.raise_for_status()
        return r.json()

    async def press(self, button: str, duration_ms: int = 100) -> dict:
        """Press a single button. `button` must be an NXBT name (A, B, DPAD_UP, ...)."""
        client = self._require_client()
        r = await client.post(
            "/press",
            json={"button": button, "duration_ms": duration_ms},
        )
        r.raise_for_status()
        return r.json()

    async def sequence(
        self,
        buttons: list[str],
        button_duration_ms: int = 100,
        gap_ms: int = 200,
    ) -> dict:
        """Press a sequence of buttons in order with fixed gaps."""
        client = self._require_client()
        r = await client.post(
            "/sequence",
            json={
                "buttons": buttons,
                "button_duration_ms": button_duration_ms,
                "gap_ms": gap_ms,
            },
        )
        r.raise_for_status()
        return r.json()

    async def macro(self, commands: str) -> dict:
        """Send a raw NXBT macro string. For compound moves the planner builds."""
        client = self._require_client()
        r = await client.post("/macro", json={"commands": commands})
        r.raise_for_status()
        return r.json()

    async def reconnect(self) -> dict:
        """Tell the Pi to tear down and re-pair. Use after a disconnect."""
        client = self._require_client()
        r = await client.post("/reconnect")
        r.raise_for_status()
        return r.json()


# --- Phase 1 CLI --------------------------------------------------------------
# Why a CLI here and not in a separate scripts/ dir: this is the lowest-friction
# way to verify Phase 1. After Phase 1 it stays useful as a debug tool.


async def _cli_main(args: argparse.Namespace) -> None:
    async with ControllerClient() as ctrl:
        if args.health:
            result = await ctrl.health()
            print(result)
        elif args.press:
            result = await ctrl.press(args.press, duration_ms=args.duration)
            print(result)
        elif args.sequence:
            result = await ctrl.sequence(args.sequence, button_duration_ms=args.duration)
            print(result)
        elif args.macro:
            result = await ctrl.macro(args.macro)
            print(result)
        elif args.reconnect:
            result = await ctrl.reconnect()
            print(result)
        else:
            print("No action specified. Try --help.")


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Phase 1 CLI for the Switch 2 controller bridge.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""\
Examples:
  python -m src.controller.client --health
  python -m src.controller.client --press A
  python -m src.controller.client --press DPAD_UP --duration 200
  python -m src.controller.client --sequence A B A
  python -m src.controller.client --reconnect
""",
    )
    g = parser.add_mutually_exclusive_group(required=True)
    g.add_argument("--health", action="store_true", help="Check Pi bridge health")
    g.add_argument("--press", metavar="BUTTON", help="Press a single button")
    g.add_argument("--sequence", nargs="+", metavar="BUTTON", help="Press a list of buttons")
    g.add_argument("--macro", metavar="MACRO_STR", help="Send a raw NXBT macro")
    g.add_argument("--reconnect", action="store_true", help="Tell Pi to re-pair")
    parser.add_argument("--duration", type=int, default=100, help="Button hold duration in ms")

    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    asyncio.run(_cli_main(args))


if __name__ == "__main__":
    main()

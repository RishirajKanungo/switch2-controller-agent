"""
pi-controller/test_macro.py

Phase 1 acceptance test for the Bluetooth bridge.

What this proves:
    1. The Pi can present as a Switch 1 Pro Controller via NXBT.
    2. The Switch 2 accepts the controller in backward-compat mode.
    3. A scripted button sequence translates into visible Switch behavior.

How to use:
    1. On the Switch 2: System Settings -> Controllers & Sensors
       -> Change Grip/Order. Leave that screen open.
    2. On the Pi, run:
           sudo /opt/nxbt-venv/bin/python pi-controller/test_macro.py
    3. Watch the Switch 2. After a "Connected" message in the terminal,
       the script will press A (which exits the Change Grip/Order screen),
       wait, and then cycle the D-pad right four times.

Acceptance: the Switch 2 visibly responds to the inputs.

If pairing fails after 30+ seconds, see docs/ROADMAP.md Phase 1 troubleshooting.
"""

from __future__ import annotations

import logging
import sys
import time

import nxbt

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(message)s",
)
log = logging.getLogger("test_macro")

# Why these macros: simple, observable, and isolated.
# - First we press A to exit Change Grip/Order.
# - Then we cycle the D-pad right four times to move through the Switch home
#   menu so we can visually confirm the controller is registering.
EXIT_GRIP_MACRO = """
A 0.1s
0.5s
"""

VERIFY_MACRO = """
LOOP 4
    DPAD_RIGHT 0.1s
    0.5s
"""


def main() -> int:
    log.info("Initializing NXBT...")
    nx = nxbt.Nxbt()

    log.info("Creating Pro Controller emulation...")
    controller_index = nx.create_controller(nxbt.PRO_CONTROLLER)

    log.info("Waiting for Switch 2 to connect...")
    log.info("(Switch 2 must be on the Change Grip/Order screen RIGHT NOW.)")
    try:
        nx.wait_for_connection(controller_index)
    except Exception as exc:  # nxbt raises a generic exception on timeout
        log.error("Pairing failed: %s", exc)
        log.error("Troubleshooting:")
        log.error("  - Confirm you're on Change Grip/Order, not Controllers menu")
        log.error("  - Try `sudo hciconfig hci0 reset` then re-run")
        log.error("  - On Switch 2, toggle Airplane Mode to clear BT cache")
        return 1
    log.info("✓ Connected to Switch 2")

    log.info("Pressing A to exit Change Grip/Order screen...")
    nx.macro(controller_index, EXIT_GRIP_MACRO, block=True)
    time.sleep(2.0)

    log.info("Running verification macro (D-pad right x4)...")
    log.info("Watch the Switch 2 — the cursor should move 4 times to the right.")
    nx.macro(controller_index, VERIFY_MACRO, block=True)

    log.info("✓ Macro complete.")
    log.info("If you saw the Switch 2 cursor move 4 times: Phase 1 acceptance ✓")
    log.info("If nothing visible happened: investigate — check Switch 2 BT settings,")
    log.info("then see docs/ROADMAP.md Phase 1 troubleshooting.")
    return 0


if __name__ == "__main__":
    sys.exit(main())

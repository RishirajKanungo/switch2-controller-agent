"""
src/orchestrator.py

The main agent loop. Capture → perceive → plan → act.

State as of Phase 1: this is a skeleton with TODO markers. Each phase fills in
one section. Don't expand it before its phase — easier to design components in
isolation than to refactor them out of premature integration.

Run:
    python -m src.orchestrator
"""

from __future__ import annotations

import asyncio
import logging

from .config import settings
from .controller import ControllerClient

log = logging.getLogger(__name__)


async def main_loop() -> None:
    log.info("Starting orchestrator with planner=%s", settings.planner_model)

    async with ControllerClient() as ctrl:
        # Phase 1: confirm Pi is reachable. This is the only thing we can do
        # until Phase 2 lands capture.
        health = await ctrl.health()
        log.info("Pi bridge: %s", health)

        if not health.get("connected"):
            log.error("Pi is not connected to Switch 2. Run pi-controller/test_macro.py first.")
            return

        # TODO Phase 2: instantiate capture + perception
        # from .capture.elgato import ElgatoCapture
        # from .perception import PerceptionPipeline
        # capture = ElgatoCapture(settings.capture_device_index)
        # perception = PerceptionPipeline()

        # TODO Phase 3: instantiate planner
        # from .planner import Planner
        # planner = Planner(model=settings.planner_model)

        # TODO Phase 4: instantiate memory
        # from .memory import MemoryStore
        # memory = MemoryStore(settings.data_dir)

        # TODO Phase 3+: the actual loop
        # turn = 0
        # while True:
        #     frame = capture.grab()
        #     state = perception.process(frame)
        #     memory.update(state)
        #     action = await planner.decide(state, memory.snapshot())
        #     await execute_action(ctrl, action)
        #     turn += 1
        #     if turn % settings.summarize_every_n_turns == 0:
        #         memory.summarize_and_reset()
        #     if turn % settings.critique_every_n_turns == 0:
        #         await planner.run_critique(memory.recent())

        log.info("Phase 1 orchestrator complete. Implement Phase 2 to enable the loop.")


def main() -> None:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(name)s %(levelname)s %(message)s",
    )
    asyncio.run(main_loop())


if __name__ == "__main__":
    main()

# Switch 2 Controller Agent — Build Plan

> **Read this first, Claude Code.** This document is the entry point. It tells you what we're building, where context lives, and what to do right now.

## What this project is

An AI agent that plays Nintendo Switch 2 games autonomously by:
1. Capturing the game video feed via an Elgato 4K S capture card
2. Running a perception pipeline (template matching, OCR, optional VLM) on the PC
3. Reasoning over the game state with a frontier LLM (Gemini 3 Pro by default)
4. Sending button-press commands to a Raspberry Pi 5 that emulates a Pro Controller over Bluetooth
5. The Pi 5 sends those inputs to the Switch 2 as if it were a real controller

The first target use case is JRPG grinding loops (turn-based, no real-time constraints). The Pokémon-genning trade automation is a derivative.

## Where the context lives

Before writing any code, read these in order:

1. **`CLAUDE.md`** — project conventions, tech stack, hard constraints. This is what you should keep in mind across every session.
2. **`docs/RESEARCH.md`** — every architectural decision with citations. When you ask "why are we using X instead of Y?" the answer is here.
3. **`docs/ARCHITECTURE.md`** — system diagram, component responsibilities, data flow.
4. **`docs/ROADMAP.md`** — phase-by-phase build plan with acceptance criteria. We are currently at Phase 1.

Do not deviate from these without asking. If a decision in those docs seems wrong, raise it as a question — don't silently change direction.

## Hard constraints you must respect

- **No Switch RAM access.** Unlike the Gemini Plays Pokémon / Claude Plays Pokémon projects which read emulator memory, we have only pixels from a capture card. Every game-state extractor must work from images alone.
- **Pi 5 is the Bluetooth controller** — not the Pi Zero 2W. BlueZ 5.82+ on Pi 5 is the verified path (see `docs/RESEARCH.md`).
- **typenoob's NXBT fork**, not the upstream Brikwerk/nxbt package. Upstream is incompatible with Python 3.12.
- **Frontier model selection is configurable** but defaults to Gemini 3 Pro for the primary planner. Don't hardcode the SDK.
- **Context management is non-negotiable.** Long-context models still degrade past ~100k tokens for agentic tasks. Summarize aggressively every ~100 turns.

## What to do right now: Phase 1

Phase 1 has exactly one goal: **prove that the Pi 5 can act as a Switch 2 Pro Controller** and execute a button sequence from a Python script.

### Acceptance criteria for Phase 1
- [ ] Running `pi-controller/setup.sh` on a fresh Pi 5 leaves a working NXBT install.
- [ ] Running `pi-controller/test_macro.py` on the Pi (after the Switch 2 is on the Change Grip/Order screen) successfully pairs and executes a 4-step macro that visibly moves the Switch 2's menu cursor.
- [ ] Running `pi-controller/server.py` exposes a FastAPI server on the Pi's LAN address.
- [ ] From the main PC, `curl -X POST http://<pi-ip>:8000/press -d '{"button":"A"}'` causes the Switch 2 to register an A press.

Do NOT start on capture, perception, or the LLM agent until Phase 1 is signed off by the user. The scaffold files for those exist as stubs so the shape is clear, but they are not the priority.

### Specific Phase 1 tasks for you

1. Review `pi-controller/setup.sh` and confirm it matches the procedure in `docs/RESEARCH.md` § "Switch 2 BT path". If you spot a problem, ask before changing.
2. Review `pi-controller/server.py` and `pi-controller/test_macro.py`. These are starting implementations — improve them if needed but keep the public interface stable.
3. Help the user step through running `setup.sh` on the Pi 5. Anticipate the BlueZ pairing edge cases listed in `docs/RESEARCH.md`.
4. Once `test_macro.py` works, help debug `server.py` and the PC-side client in `agent/src/controller/client.py`.

When Phase 1 acceptance criteria pass, **stop and check in with the user before proceeding to Phase 2**.

## Communication conventions with the user (Rishi)

- Rishi codes in Python and TypeScript, knows what good code looks like, but prefers to understand *why* over *what*. Explain reasoning for any non-obvious choice.
- Prefer explicit code over magic. Type hints everywhere. Pydantic for any data that crosses a process boundary.
- When you have a choice between two reasonable approaches, surface the tradeoff briefly and pick one with a one-line rationale. Don't paralyze on it.
- Don't generate large blocks of code without showing intent first. Sketch the function signature, get a 👍, then fill it in.

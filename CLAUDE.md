# CLAUDE.md

> This file is Claude Code's persistent context for the `switch2-controller-agent` project. Read on every session before touching code.

## One-line pitch

AI agent that plays Nintendo Switch 2 games by capturing HDMI via Elgato → reasoning with a frontier LLM → sending button presses through a Raspberry Pi 5 acting as a Bluetooth Pro Controller.

## Hardware in play

| Device | Role | Where it lives |
|---|---|---|
| Nintendo Switch 2 | Target console | Rishi's living setup |
| Elgato 4K S | HDMI capture → USB to PC | Between Switch 2 and PC |
| Main PC (RTX 5070 Ti, Windows) | Capture, perception, LLM agent | Rishi's desk |
| Raspberry Pi 5 | Bluetooth Pro Controller emulator | LAN-connected to PC |
| Raspberry Pi Zero 2W | Held in reserve; not used in main loop | Available for later experiments |

## Tech stack

- **Python 3.11** on both PC and Pi. *Why 3.11: NXBT depends on dbus-python which fails to build on Python 3.12 (see `docs/RESEARCH.md`).*
- **uv** for Python package management. *Why uv: fastest installer, lockfile-native, plays well with Windows.*
- **FastAPI + uvicorn** on the Pi side. *Why: smallest possible HTTP surface; async-friendly; trivially testable with curl.*
- **httpx** on the PC for talking to the Pi. *Why: async, modern, same API as requests.*
- **OpenCV (cv2)** for Elgato capture and template matching.
- **PaddleOCR** for in-game text. *Why over Tesseract: better on stylized game fonts at small sizes.*
- **google-genai SDK** for the planner (configurable to swap in `anthropic` or `openai`).
- **pydantic v2 + pydantic-settings** for config and any cross-process payloads.
- **Future:** Next.js + React dashboard for monitoring. Not in Phase 1–4.

## Project layout

```
switch2-controller-agent/
├── PLAN.md                   # Bootstrap doc (start here)
├── CLAUDE.md                 # This file
├── README.md                 # Public-facing summary
├── docs/
│   ├── ARCHITECTURE.md       # System diagram + component responsibilities
│   ├── RESEARCH.md           # Every decision with citations
│   └── ROADMAP.md            # Phased build plan
├── pi-controller/            # Runs on the Raspberry Pi 5
│   ├── setup.sh              # NXBT install (typenoob fork)
│   ├── server.py             # FastAPI command bridge
│   ├── test_macro.py         # Phase 1 acceptance test
│   └── requirements.txt
├── agent/                    # Runs on the main PC
│   ├── pyproject.toml
│   └── src/
│       ├── orchestrator.py   # Main loop
│       ├── config.py         # Settings (pydantic-settings)
│       ├── capture/          # Elgato frame grabbing
│       ├── perception/       # Template match, OCR, VLM fallback
│       ├── planner/          # LLM agent + sub-agents
│       ├── memory/           # Goals, map, summary, notepad
│       └── controller/       # HTTP client to Pi
└── scripts/                  # One-off utilities
```

## Hard constraints (do not violate)

1. **No emulator RAM access.** All game state must come from pixels. This is the single biggest divergence from Gemini Plays Pokémon and Claude Plays Pokémon, both of which read emulator memory. The perception layer has to do real work; it is not a 50-line Lua bridge.
2. **typenoob NXBT fork, not Brikwerk upstream.** Use `pip install nxbt` with Python 3.11. Upstream's PyPI release works on 3.11 — the typenoob binary is mainly for users who can't install BlueZ dev headers. Either path is fine; setup.sh uses the pip route for scriptability.
3. **BT MAC address spoofing is required for Switch 2.** The Switch 2 caches failed pairings by MAC. Setup.sh handles this; don't skip it.
4. **Summarize context every ~100 turns.** Past 100k tokens, frontier LLMs degrade into pattern repetition for agentic tasks (documented in Gemini 2.5 technical report and reproduced in Gemini Plays Pokémon). This is the single most important lesson from the field.
5. **Sub-agents get clean contexts.** When you spawn a Pathfinder or Battle Strategist, it starts with no history — just the specific problem. This is also from Gemini Plays Pokémon and is non-negotiable for reasoning quality.

## Coding conventions

- **Type hints everywhere.** Use `from __future__ import annotations` at the top of every module.
- **Pydantic models** for any data structure that crosses a process boundary (PC ↔ Pi) or is consumed by an LLM tool.
- **Logging over print** in everything except the Phase 1 test scripts. Use `logging.getLogger(__name__)` per module.
- **Configuration via environment variables**, loaded through `pydantic-settings`. Never commit secrets; `.env.example` documents what's needed.
- **Async by default** in the agent (orchestrator, controller client, perception calls that hit a network VLM). Synchronous code is fine for OCR and template matching since they're CPU/GPU-bound, not I/O-bound.
- **Tests live in `agent/tests/`**. Use pytest. Don't write tests for code that isn't built yet — TDD slows experimental work to a crawl.
- **Format with `ruff`**. One-line summary in every module docstring explaining what it does and why it exists.

## Model selection (planner)

Default: **Gemini 3 Pro** via Google AI Studio.
- Strongest documented long-horizon agentic performance as of late 2025 (see Gemini Plays Pokémon Crystal run, Nov–Dec 2025).
- 1M-token context window (though we still summarize at 100k).
- Native vision input — useful when we want to bypass our perception layer for hard frames.

Alternatives, swappable via `PLANNER_MODEL` env var:
- **Claude Opus 4.7** — excellent reasoning, best-in-class tool use.
- **GPT-5** — comparable reasoning, less public track record on Pokémon-style harnesses.

Sub-agents (Pathfinder, Battle Strategist, Critique) can use the same model or a cheaper/faster sibling (Gemini 3 Flash, Claude Haiku 4.5).

## Current phase

**Phase 1: Bluetooth bridge.** See `docs/ROADMAP.md` for the full sequence.

When phase status changes, update this section.

## When in doubt

- Architectural question → `docs/ARCHITECTURE.md`.
- "Why this and not that?" → `docs/RESEARCH.md`.
- "What do I do next?" → `docs/ROADMAP.md`.
- Anything else → ask Rishi before guessing.

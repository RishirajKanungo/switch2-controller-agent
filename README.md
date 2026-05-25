# switch2-controller-agent

An AI agent that plays Nintendo Switch 2 games by capturing HDMI via an Elgato 4K S, reasoning with a frontier LLM, and sending button presses through a Raspberry Pi 5 acting as a Bluetooth Pro Controller.

**Status:** Phase 1 (Bluetooth bridge). See [`docs/ROADMAP.md`](docs/ROADMAP.md).

## Why this exists

Tedious gameplay (JRPG grinding, Pokémon trade automation, repetitive farming loops) is a perfect use case for AI agents. Recent work — most notably [Gemini Plays Pokémon](https://blog.jcz.dev/the-making-of-gemini-plays-pokemon) and [Claude Plays Pokémon](https://www.latent.space/p/how-claude-plays-pokemon-was-made) — has shown frontier LLMs can complete long-horizon game tasks given the right scaffolding. Those projects ran in emulators with RAM access. This one targets real Switch 2 hardware via capture card and Bluetooth.

## High-level architecture

```
Switch 2 → HDMI → Elgato 4K S → USB → PC (vision + LLM) → HTTP → Pi 5 → Bluetooth → Switch 2
                                                                     ↑
                                                              (NXBT Pro Controller)
```

Full diagram and component breakdown in [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md).

## Getting started

If you're a human:
1. Read [`docs/ROADMAP.md`](docs/ROADMAP.md) to see the phased plan.
2. Phase 1 is the Bluetooth bridge. Start at [`pi-controller/README.md`](pi-controller/README.md).

If you're Claude Code:
1. Read [`PLAN.md`](PLAN.md) first.
2. Then [`CLAUDE.md`](CLAUDE.md) for conventions and constraints.
3. Then the docs in the order listed in PLAN.md.

## Repo layout

```
switch2-controller-agent/
├── PLAN.md              # Bootstrap doc — start here
├── CLAUDE.md            # Claude Code project memory
├── docs/                # Architecture, research, roadmap
├── pi-controller/       # Code that runs on the Pi 5
├── agent/               # Code that runs on the PC
└── scripts/             # One-off utilities
```

## Hardware required

- Nintendo Switch 2
- Elgato 4K S (or any HDMI capture card OpenCV recognizes)
- Raspberry Pi 5 (4GB or 8GB) with a 32GB+ SD card
- A PC with a recent GPU (RTX 30-series or newer recommended for the vision pipeline)
- All three on the same LAN

## License

TBD.

# `agent/`

The main PC-side application. Captures Switch 2 video, runs perception, calls the LLM planner, sends button commands to the Pi.

Runs on Windows or Linux. Tested on Windows 11 with an RTX 5070 Ti for Phase 2+ vision work.

## Setup

```bash
# From the agent/ directory
cd agent

# Using uv (recommended)
uv venv --python 3.11
.venv\Scripts\activate    # Windows
# or: source .venv/bin/activate  # Linux

uv pip install -e ".[dev]"

# Copy env template and fill in
cp ../.env.example ../.env
# edit ../.env with your Pi's IP and API keys
```

## Layout

```
agent/
├── pyproject.toml         # deps and tooling config
├── src/
│   ├── __init__.py
│   ├── config.py          # pydantic-settings configuration
│   ├── orchestrator.py    # main loop (skeleton in Phase 1, fills in over time)
│   ├── capture/           # Phase 2: Elgato frame capture
│   ├── perception/        # Phase 2-3: state extraction from frames
│   ├── planner/           # Phase 3-5: LLM agent
│   ├── memory/            # Phase 4: goals, summary, map, notepad
│   └── controller/        # Phase 1: HTTP client to Pi
└── tests/
```

## Phase 1 usage

The only useful thing the agent can do in Phase 1 is talk to the Pi bridge. Verify with:

```bash
# Health check
python -m src.controller.client --health

# Press the A button
python -m src.controller.client --press A

# Press a sequence
python -m src.controller.client --sequence A B A
```

If those work, Phase 1 acceptance is met. Phase 2 (capture + perception) is next; see `docs/ROADMAP.md`.

## Running the full loop (Phase 3+)

```bash
python -m src.orchestrator
```

(Won't do anything useful until Phase 3 is complete.)

## Tests

```bash
pytest
```

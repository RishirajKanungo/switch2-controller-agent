# Architecture

> System design for `switch2-controller-agent`. For the *why* behind any decision here, see `RESEARCH.md`.

## Goals

1. Automate repetitive gameplay tasks on a real Nintendo Switch 2 console.
2. Make the agent loop generic enough that swapping the target game (Pokémon Champions, Pokémon Legends Z-A, any JRPG with grinding) requires minimal code change.
3. Keep components loosely coupled so we can iterate on any single piece (e.g., swap the planner model) without rewriting the others.

## Non-goals

- Real-time reactive play (fighting games, platformers requiring frame-perfect input).
- Bypassing Switch 2 anti-cheat or operating on online ranked modes.
- Generality across console families. We're Switch 2 specific.

## High-level diagram

```
                   Switch 2
                  ┌─────────┐
              ┌──▶│  HDMI   │──┐
              │   └─────────┘  │
              │                ▼
              │           ┌─────────┐
              │           │ Elgato  │
              │           │  4K S   │
              │           └────┬────┘
              │                │ USB 3
              │                ▼
              │      ┌───────────────────┐
              │      │   Main PC         │
              │      │   (RTX 5070 Ti)   │
              │      │                   │
              │      │  ┌─────────────┐  │
              │      │  │  capture/   │  │  frames at 30fps
              │      │  └──────┬──────┘  │
              │      │         ▼         │
              │      │  ┌─────────────┐  │
              │      │  │ perception/ │  │  template + OCR + (VLM)
              │      │  └──────┬──────┘  │
              │      │         ▼         │
              │      │     state JSON    │
              │      │         ▼         │
              │      │  ┌─────────────┐  │
              │      │  │   memory/   │◀─┼─┐
              │      │  └──────┬──────┘  │ │
              │      │         ▼         │ │
              │      │  ┌─────────────┐  │ │
              │      │  │  planner/   │──┼─┘  goals, summary,
              │      │  │             │  │     critique calls
              │      │  └──────┬──────┘  │
              │      │         ▼         │
              │      │     action JSON   │
              │      │         ▼         │
              │      │  ┌─────────────┐  │
              │      │  │ controller/ │  │
              │      │  └──────┬──────┘  │
              │      └─────────┼─────────┘
              │                │ HTTP / LAN
              │                ▼
              │         ┌─────────────┐
              │         │   Pi 5      │
              │         │             │
              │         │  FastAPI    │
              │         │     │       │
              │         │     ▼       │
              │         │   NXBT      │
              │         │     │       │
              │         └─────┼───────┘
              │               │ BT 5.0 (Pro Controller emu)
              └───────────────┘
```

For the rendered version of this diagram, see the project README.

## Process boundaries

The system runs as **two processes on two machines**:

1. **PC process** (`agent/`): captures, perceives, plans, decides what button to press.
2. **Pi process** (`pi-controller/`): receives commands, presses buttons via Bluetooth.

The only shared protocol is a small HTTP API. This isolation matters: the Pi is a fragile thing (BlueZ daemons, kernel BT stack, occasional reboots) and we don't want our agent crashing every time it hiccups. Conversely, the agent burns lots of memory and the Pi can't run it.

## Component responsibilities

### `agent/src/capture/`

**Job:** produce a stream of RGB frames from the Elgato.

- Opens the capture device via OpenCV's `VideoCapture`.
- Reads frames on demand (pull model, not push). The orchestrator decides when it needs one.
- Wraps OS-specific quirks (DirectShow on Windows, v4l2 on Linux).

**Interface:**
```python
class FrameSource(Protocol):
    def grab(self) -> np.ndarray: ...   # returns BGR frame, H×W×3
    def close(self) -> None: ...
```

### `agent/src/perception/`

**Job:** convert a frame into a structured game-state JSON.

Internal pipeline (each step short-circuits if it can answer fully):

1. **`router.py`** — template-matches against a library of known screen markers to classify the current screen (`battle`, `overworld`, `dialog`, `menu`, `transition`, `unknown`).
2. **`templates.py`** — for UI elements within a screen (cursor position, button prompts, item icons).
3. **`ocr.py`** — region-specific PaddleOCR calls for text boxes, Pokémon names, HP/PP values.
4. **`color.py`** — pixel-region sampling for binary states (HP color, transition detection).
5. **`vlm_fallback.py`** — only invoked when the above can't classify confidently. Sends the frame to the configured VLM (default: Gemini 3 Pro vision).

**Output shape (Pydantic model):**
```python
class GameState(BaseModel):
    screen: Literal["battle", "overworld", "dialog", "menu", "transition", "unknown"]
    text: list[str] = []          # OCR'd text regions
    cursor: tuple[int, int] | None = None
    party_hp: list[int] | None = None    # populated only in battle/menu
    dialog_text: str | None = None
    raw_frame_hash: str            # for dedup at the orchestrator level
    confidence: float              # 0..1; below ~0.6 the orchestrator may retry
```

### `agent/src/memory/`

**Job:** maintain persistent state across turns that doesn't fit in the LLM context.

- **`goals.py`** — primary/secondary/tertiary goal strings, re-injected into every planner call.
- **`map_memory.py`** — fog-of-war JSON of visited tiles (for overworld games). Persisted to disk.
- **`summary.py`** — every 100 turns, summarize the last 100 turns into ~500 tokens and reset the planner's working context.
- **`notepad.py`** — model-managed scratchpad. The LLM can call a tool to read/write it. Persists across sessions.
- **`critique_log.py`** — recent self-critique outputs; rotated.

All memory writes are durable (SQLite or JSON files in `data/`) so we can stop and resume.

### `agent/src/planner/`

**Job:** given current `GameState` + memory snapshot, decide the next `Action`.

Sub-modules:

- **`primary.py`** — the main planner loop. Constructs a prompt from the current state + goals + recent summary + relevant memory slices. Calls the configured frontier model. Parses the structured action output.
- **`tools.py`** — defines the tool schema the LLM can call: `press_button`, `press_sequence`, `update_goals`, `write_notepad`, `spawn_pathfinder`, `spawn_strategist`, `request_critique`.
- **`critique.py`** — invoked every ~20 turns. Spawns a fresh-context model instance with the recent turn history and a critique prompt. Output goes to `memory/critique_log.py`.
- **`pathfinder.py`** — invoked on-demand by the primary planner. Fresh context, single problem: route from A to B on a given map.
- **`strategist.py`** — invoked for battle decisions or specific puzzles. Same clean-context pattern.

**Action shape:**
```python
class Action(BaseModel):
    kind: Literal["press_button", "press_sequence", "wait", "noop"]
    button: str | None = None         # for press_button
    sequence: list[str] | None = None # for press_sequence
    duration_ms: int = 100
    reasoning: str                    # always required, logged for debugging
```

### `agent/src/controller/`

**Job:** translate `Action` into HTTP calls to the Pi.

- **`client.py`** — an `httpx.AsyncClient` wrapper that calls `/press`, `/macro`, etc. on the Pi's FastAPI server. Handles retries on transient network errors. Health-checks at startup.

### `pi-controller/server.py`

**Job:** receive HTTP commands, send button presses via NXBT.

- Initializes the NXBT controller once at startup.
- Waits for Switch 2 connection (paired beforehand).
- Exposes `/press`, `/macro`, `/health` endpoints.
- Logs every input for traceability (rotating file in `/var/log/switch2-bridge.log`).

### `agent/src/orchestrator.py`

**Job:** run the main loop. This is intentionally short — it's the glue.

```
while running:
    frame = capture.grab()
    state = perception.process(frame)
    if state.screen == "transition":
        sleep(0.5); continue
    memory.update(state)
    action = planner.decide(state, memory.snapshot())
    await controller.execute(action)
    if turn_count % 100 == 0:
        memory.summarize_and_reset()
    if turn_count % 20 == 0:
        await planner.run_critique(memory.recent())
```

## Data flow per turn

1. **Capture** grabs a frame (~5ms).
2. **Perception** classifies and extracts state. Fast path: template + OCR (~20ms total). Slow path: VLM call (~1–3s). Typically fast path covers 95%+ of frames.
3. **Memory** ingests the state, updates the map if relevant, returns a snapshot.
4. **Planner** prompts the LLM. Network latency dominates here (~1–3s).
5. **Controller** sends HTTP to Pi (~10ms LAN), Pi executes the BT input (~50–100ms).

**Expected per-turn wallclock:** 1.5–4 seconds in the steady state. Acceptable for grinding loops.

## Failure modes and how we handle them

| Failure | Detection | Response |
|---|---|---|
| Elgato disconnects | `grab()` returns None | Wait + retry. After 3 fails, alert user and pause loop. |
| Pi BT disconnects from Switch 2 | HTTP health check fails | Try `/reconnect` endpoint on Pi (re-pairs). If still failing, alert user. |
| Planner model returns malformed JSON | Pydantic validation error | Retry once with "your last response was invalid, please return valid JSON". If still failing, log + skip turn. |
| Perception confidence < 0.6 | Returned in `GameState.confidence` | Escalate to VLM fallback for this frame. |
| Agent stuck (no game state change for N turns) | Frame hash hasn't changed | Inject a "you appear stuck" critique call. Force the planner to consider this. |
| API rate limit | HTTP 429 | Exponential backoff. |

## What lives where for now (Phase 1)

Only the things that need to exist for Phase 1 actually have working code:

```
pi-controller/        ← Phase 1 (working code)
  setup.sh
  server.py
  test_macro.py

agent/src/
  config.py           ← Phase 1 (working code)
  orchestrator.py     ← Phase 1 skeleton, fills in across phases
  controller/
    client.py         ← Phase 1 (working code)
  capture/
    elgato.py         ← Phase 2 (stub for now)
  perception/         ← Phase 2-3 (stubs)
  planner/            ← Phase 3-4 (stubs)
  memory/             ← Phase 4 (stubs)
```

## Things that come later

- **Dashboard.** A small Next.js app that shows the current frame, current goals, last few turns of LLM reasoning, and lets the user pause/resume. Phase 5+.
- **Twitch chat integration.** For the Berichan-style trade bot, parsing requests from Twitch chat. Phase 5+.
- **Multiple Pi support.** If we ever run multiple Switch 2s in parallel, the controller client should round-robin. Not needed yet.
- **Auto-labeling pipeline.** `labeling/` directory with `extract_frames.py`, `auto_label.py`, etc. Created in Phase 2.5 when we actually need to train a local classifier.

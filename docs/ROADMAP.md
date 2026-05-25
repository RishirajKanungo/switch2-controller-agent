# Roadmap

> Phase-by-phase build plan. Each phase has explicit acceptance criteria. **Don't move on until the current phase is signed off.**

## Phase 1 — Bluetooth bridge (Pi 5 ↔ Switch 2)

**Why this first:** the single biggest unknown in the project. If NXBT doesn't work on your specific Switch 2, the whole architecture changes. Validate before investing in the rest.

**Estimated time:** 3–7 days. Most of this is wall-clock waiting on BlueZ pairing, not coding.

### Tasks
1. Flash a fresh Raspberry Pi OS image onto the Pi 5's SD card. Use the 64-bit Bookworm image; older images have BlueZ issues.
2. Boot the Pi, enable SSH, get it on the LAN. Note its IP.
3. SSH in. Clone this repo onto the Pi.
4. Run `pi-controller/setup.sh`. Expect to spend 30–60 minutes here; the script will pause for manual confirmation at the BT pairing step.
5. On the Switch 2: System Settings → Controllers & Sensors → Change Grip/Order. **Leave this screen open.**
6. On the Pi: `sudo python3 pi-controller/test_macro.py`. Watch the Switch 2.
7. Once the test macro works, start the FastAPI server: `sudo python3 pi-controller/server.py`.
8. On the PC: from the `agent/` directory, run `python -m src.controller.client --ping`. Confirm the Pi is reachable.
9. From the PC: `python -m src.controller.client --press A`. Confirm A registers on the Switch.

### Acceptance criteria
- [ ] `setup.sh` completes without errors on a fresh Pi 5.
- [ ] `test_macro.py` makes the Switch 2 menu cursor visibly move.
- [ ] `server.py` stays up for 30+ minutes without disconnecting from the Switch 2.
- [ ] The PC can send an HTTP command and observe the input on the Switch 2 within 500ms.

### Common failure modes
- **"Controller not detected on Change Grip/Order screen"** → Re-spoof the Pi's MAC, reboot the Switch's Bluetooth (System Settings → toggle airplane mode on/off), retry.
- **"NXBT timed out waiting for connection"** → Confirm the Switch 2 is *actually* on Change Grip/Order, not the main controller settings page. They look similar.
- **"dbus-python build error"** → You're on Python 3.12. Setup.sh should have installed 3.11. Verify with `python3 --version` and re-run setup.
- **BT keeps disconnecting after a few minutes** → Power saving. Disable BlueZ low-energy power management: `echo 'AutoEnable=true' | sudo tee -a /etc/bluetooth/main.conf` and restart.

---

## Phase 2 — Capture and basic perception

**Why next:** once we can push buttons, we need to see what's happening. Without this, the agent flies blind.

**Estimated time:** 4–7 days.

### Tasks
1. Install OpenCV and PaddleOCR on the PC. Confirm Elgato is detected by `cv2.VideoCapture`.
2. Build `agent/src/capture/elgato.py` to expose a clean `FrameSource` interface.
3. Build `agent/src/perception/router.py` with template matching for ~5 base screen types. Templates live in `data/templates/`.
4. Build `agent/src/perception/ocr.py` wrapping PaddleOCR with region-based extraction.
5. Build a simple CLI: `python -m src.perception --once` grabs a frame and prints the inferred `GameState` JSON.
6. Capture a sample 5-minute gameplay video, run perception over it, eyeball the output for sanity.

### Acceptance criteria
- [ ] Live frame capture from Elgato at ≥10 fps.
- [ ] Screen-type router correctly classifies overworld / battle / menu / dialog / transition on a 100-frame test set.
- [ ] OCR reads dialog text accurately enough (>90% character accuracy on a 50-dialog test set).
- [ ] One end-to-end loop: capture → perception → log `GameState` JSON, run for 10 minutes without crashing.

---

## Phase 2.5 — (Optional) Auto-labeling pipeline

**Only do this if perception accuracy is too low for Phase 3.**

If template matching + OCR alone isn't getting us above ~90% accuracy on screen classification for the target game, we train a small local classifier. Otherwise skip.

### Tasks
1. Record 1–2 hours of gameplay video to `data/raw_videos/`.
2. Run `labeling/extract_frames.py` to dedupe via perceptual hash → unique frames in `data/frames/`.
3. Run `labeling/auto_label.py` to call Gemini 3 Pro on each unique frame, get JSON labels → `data/labels/`.
4. Spot-check 50 random labels for quality.
5. Train a small ResNet-18 classifier with `labeling/train_classifier.py` → `data/models/screen_classifier.pt`.
6. Update `perception/router.py` to use the classifier as a primary path, with template matching as the verification step.

### Acceptance criteria
- [ ] >95% screen classification accuracy on a held-out 100-frame test set.

---

## Phase 3 — Minimal planner loop

**Why next:** wire the LLM into the loop. We're not trying to be smart yet; we're trying to close the loop end-to-end.

**Estimated time:** 5–7 days.

### Tasks
1. Build `agent/src/planner/tools.py` with the `press_button` tool schema.
2. Build `agent/src/planner/primary.py` that calls Gemini 3 Pro (via `google-genai`) with the current `GameState` and a small system prompt, gets back a structured `Action`.
3. Wire `orchestrator.py` to run the full loop: capture → perception → planner → controller, repeating once per second.
4. Add basic logging: every turn's `GameState`, `Action`, and the planner's reasoning string go to `data/logs/turns_<timestamp>.jsonl`.
5. Run the agent on a simple goal: "press A repeatedly to advance dialog in a JRPG." Verify it doesn't loop on itself.

### Acceptance criteria
- [ ] The agent can advance through a 5-minute dialog scene in a JRPG end-to-end without manual intervention.
- [ ] Per-turn logs are complete and parseable.
- [ ] Total cost per hour of operation is logged (you'll want this when usage scales).

---

## Phase 4 — Memory subsystem

**Why next:** without memory, the agent can do simple tasks but won't survive long-horizon goals. This is the unlock to actual grinding.

**Estimated time:** 7–10 days. This is the most complex phase.

### Tasks
1. Build `memory/goals.py` — primary / secondary / tertiary goal strings, re-injected into every planner prompt.
2. Build `memory/summary.py` — every 100 turns, summarize the last 100 turns into ~500 tokens, prepend to fresh context.
3. Build `memory/notepad.py` — model-managed scratchpad with `read_notepad` and `write_notepad` tools.
4. Build `memory/critique_log.py` — buffer for critique outputs.
5. Build `planner/critique.py` — fresh-context Gemini call every 20 turns reviewing recent decisions.
6. Update `orchestrator.py` to integrate memory updates and critique cadence.

### Acceptance criteria
- [ ] The agent can sustain a 2-hour grinding session without going off the rails (e.g., wandering off, losing track of its goal).
- [ ] Critique outputs are sensible (spot-check 10 of them).
- [ ] Goal state persists across an agent restart.

---

## Phase 5 — Sub-agents and meta-tools

**Why next:** the harness pieces that let the agent handle harder problems. These mirror the Gemini Plays Pokémon Phase 3 architecture.

**Estimated time:** 1–2 weeks.

### Tasks
1. Build `planner/pathfinder.py` — invoked by the primary planner with a fresh context, given a map + start/end, returns a button sequence.
2. Build `planner/strategist.py` — battle/puzzle reasoning sub-agent.
3. Add `spawn_sub_agent` tool to `planner/tools.py` so the primary can invoke sub-agents on demand.
4. Add `run_code` tool that lets the planner execute small Python snippets (sandboxed) — this is the Gemini Plays Pokémon Yellow-era meta-tool.
5. Build `memory/map_memory.py` for spatial games (won't matter for trade bot, will matter for full game playthrough).

### Acceptance criteria
- [ ] The agent solves a specific test puzzle that the Phase 3 primary planner can't solve alone (e.g., a Pokémon map with a non-obvious path).
- [ ] Sub-agents are stateless and parallel-safe.

---

## Phase 6 — Use-case implementations

By this point the platform is built. Now we add specific use cases on top.

### 6a. Berichan-style trade bot

Mostly state machine + small LLM calls for exception handling.

- Twitch chat parser (Python `twitchio`).
- Trade menu state machine.
- Pokémon Home / link trade flow automation.
- Request queue with persistent storage.

### 6b. JRPG grinder

Just runs the existing agent with a "level my party to X" goal.

### 6c. Dashboard (Next.js)

Live view of the agent's reasoning, current frame, turn log. Pause/resume button. Useful for debugging and for streaming.

---

## Things that don't have a phase yet

- Multiple-Switch automation (running parallel agents).
- Real-time games (Smash, platformers). Needs latency rework.
- Fine-tuned local planner (replacing the API-based frontier model). Only worth doing if API costs become serious.
- Production-grade error handling and observability. Right now everything is "log it and continue." Eventually we want Sentry-style alerting.

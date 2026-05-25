# Research and Decisions

> Every architectural choice in this project, with citations and rationale. If a decision in here looks wrong, raise it before changing it.

## 1. Switch 2 Bluetooth: NXBT works (via typenoob's fork)

### Decision

Use **NXBT** (Nintendo Switch Bluetooth library) running on a Raspberry Pi 5 to present as a Switch 1 Pro Controller. The Switch 2 accepts this in backward-compatibility mode.

### Why this works on Switch 2 specifically

Multiple users have confirmed working setups on Switch 2 between October 2025 and March 2026 on the GBAtemp thread *"How to install and use NXBT (Switch 1 and Switch 2 supported)"*. The procedure requires three specific tweaks beyond the standard Switch 1 install:

1. **Spoof a fresh Bluetooth MAC address** on the Pi before pairing. The Switch 2 caches failed pairings by MAC; reusing a MAC that already failed prevents reconnection. This is done with `hciconfig hci0 reset` followed by `systemctl restart bluetooth`.
2. **BlueZ 5.82 or newer** is required. The Pi 5's default Raspberry Pi OS (Bookworm) ships with a compatible version; Pi Zero 2W on older images may need an upgrade.
3. **Manual pairing acceptance via `bluetoothctl`** in some cases. When `nxbt test` doesn't auto-pair, running `bluetoothctl` and accepting the pairing prompt manually completes the handshake.

### Why typenoob's fork over upstream Brikwerk/nxbt

The upstream `Brikwerk/nxbt` package on PyPI has been functionally abandoned. Its dbus-python dependency fails to build on Python 3.12 (upstream issue #181). Two viable paths:

1. **Use Python 3.11 + `pip install nxbt`** — works on Pi 5 with the standard pip release. This is what `pi-controller/setup.sh` does because it gives us a real Python library to import, not just a binary.
2. **Use typenoob's prebuilt binary** (`nxbt-gnu-aarch64`, released Oct 2023) — works without dealing with Python version pinning, but is a CLI/webapp binary, not a library. Useful for manual testing or if Python 3.11 install fails.

We pick path 1 by default. The setup script falls back to path 2 if needed.

### Why Pi 5 over Pi Zero 2W

| Capability | Pi 5 | Pi Zero 2W |
|---|---|---|
| Bluetooth version | 5.0 | 4.2 |
| Default BlueZ | 5.82+ | Older on some images |
| Reported Switch 2 success rate | High in forum threads | Mixed |
| Power draw | Higher | Lower |
| Cost | More | Less |

The Switch 2 pairs more reliably with the Pi 5 based on forum reports. The Pi Zero 2W stays in reserve.

### Sources

- GBAtemp thread: *How to install and use NXBT (Switch 1 and Switch 2 supported)* — verified working procedure with community feedback. Notable contributor: **typenoob** on GitHub. Last updated November 2025.
- GBAtemp thread: *Switch 2 Controller Emulation* (April 2026) — confirms ongoing community work and the Switch 1 procon backward-compat path.
- Brikwerk/nxbt GitHub issues #181, #182, #186 — documents the Python 3.12 incompatibility and the typenoob fix path.
- `spacemeowx2/switch-pro-xy` — alternative approach using a real Pro Controller as MITM; not used here but worth knowing about.

### Known limitations

- NXBT presents as a **Switch 1 Pro Controller**. Switch 2-exclusive controller features (gyro mouse mode, the C button, NFC-based Amiibo) won't work. For JRPG grinding and trade automation, this is irrelevant.
- Pairing can take 1–3 days of fiddling on first setup. Budget accordingly. The forum thread documents specific error patterns and fixes.

---

## 2. Capture pipeline: OpenCV from the Elgato 4K S

### Decision

Pull frames from the Elgato over USB using OpenCV's `VideoCapture`. On Windows, this goes through DirectShow / Media Foundation. On Linux it would be v4l2.

### Why not the Elgato 4K Capture Utility SDK

Elgato's own SDK gives lower latency and direct GPU paths, but it's a heavier dependency and Windows-only. Our latency budget (~1 second per turn for JRPGs) makes OpenCV's overhead irrelevant. If we ever need real-time, we revisit this.

### Frame rate target

Capture at 30 fps but the agent loop ticks at 1–5 Hz. Most frames are discarded by the deduplication stage. This is deliberate: the agent shouldn't react to every frame, just to *state changes*.

### Perceptual hashing for dedup

The auto-labeling pipeline and the runtime perception stage both use `imagehash` to skip frames that are perceptually identical to the previous one. A 2-hour grinding session at 30 fps is 216,000 frames; deduplication typically cuts that to a few hundred unique screens.

---

## 3. Perception: deterministic methods first, ML only where needed

### Decision

The perception layer is a four-tier pipeline that tries cheap methods first and only escalates to expensive ones for hard frames:

1. **Frame router (template matching)** — classifies which "screen" we're on (overworld / battle / menu / dialog / transition). Sub-millisecond, deterministic, 100% accurate when templates are good.
2. **Region OCR (PaddleOCR)** — reads text boxes, Pokémon names, HP values, menu items. Runs locally on the RTX 5070 Ti at hundreds of FPS.
3. **Pixel-region color checks** — single-pixel sampling for things like "is the HP bar red?" or "are we on a black transition screen?".
4. **VLM fallback** — for frames the above three can't classify confidently. This is the expensive path; the goal is to use it on <5% of frames.

### Why this order

The Pokemon Automation community has been doing exactly this on real Switch hardware since 2020. Their Sword/Shield Arduino bots use template matching + OCR with no ML training and achieve high reliability. There is no reason to reinvent this with deep learning for the 80% of cases that have stable UI elements.

### Why not just a single fine-tuned vision model

We could fine-tune a single classifier that maps frame → game state. We choose not to because:
- **Training data cost.** Even with auto-labeling, we need to design label schemas, run training runs, monitor for distribution shift, and retrain when the UI changes between games.
- **Brittleness.** A template match for "this exact pixel pattern is the A button prompt" generalizes across game updates if the pattern doesn't change. A model has to be retrained.
- **Debuggability.** When a template match fails, we know exactly which template. When a model fails, we get back to weeks of probing.

ML enters the picture in two places: (a) PaddleOCR for text, (b) the VLM fallback for hard frames, (c) optional local fine-tuned classifiers we *might* train via auto-labeling if a specific game has a tricky element that recurs.

### Sources

- Pokémon Automation GitHub organization (`PokemonAutomation/SwSh-Arduino`, `PokemonAutomation/AutoMaxLair`) — five years of accumulated practical knowledge on exactly this problem.
- PaddleOCR (Baidu): widely used for stylized text including game UI; outperforms Tesseract on small/colored fonts in independent benchmarks.

---

## 4. Auto-labeling: VLM-as-labeler is the 2026 SOTA

### Decision

When we *do* need to train a local model (e.g., a fast screen-state classifier to avoid hitting the VLM on every frame), we generate labels by:

1. Record gameplay videos with Elgato → `ffmpeg` to extract frames.
2. Run perceptual-hash deduplication → keep only unique frames.
3. Feed each unique frame to a frontier VLM (Gemini 3 Pro or Claude Opus 4.7) with a structured prompt that returns JSON.
4. Spot-check ~50–100 frames manually for quality.
5. Train the local model on the auto-labeled data.

### Why this works in 2026 but didn't in 2023

Frontier VLMs in 2025–2026 reached the point where they out-perform single-purpose annotators on hard concept categorization tasks. Two papers worth knowing:

- *"Weak to Strong: VLM-Based Pseudo-Labeling as a Weakly Supervised Training Strategy"* (Wang et al., arXiv 2602.08057, Feb 2026) — shows Gemini 2.5 Pro with chain-of-thought + reflection prompting generates pseudo-labels strong enough to train state-of-the-art downstream models on video classification tasks.
- *"Combining Vision-Language Models and Weak Supervision for Nuanced Vision Classification"* (Tousi et al., CVPRW 2025) — demonstrates a multi-VLM labeling collaborator pipeline that outperforms SOTA machine annotators on hard concept datasets.

Game UI screens are *easier* than the cases in those papers. If the technique works for "is this person showing concealed emotion in a 0.5-second clip," it works for "is this a battle screen."

### Cost estimate

At Gemini 3 Pro list prices (May 2026, ~$0.005 per image for vision), labeling 5,000 unique deduplicated frames costs ~$25. For comparison, manually labeling 5,000 frames at one frame every 10 seconds is ~14 hours of human work.

### Sources

- arXiv 2602.08057 (Wang et al., 2026)
- CVPRW 2025 Tousi et al. *Combining Vision-Language Models and Weak Supervision for Nuanced Vision Classification*

---

## 5. LLM agent architecture: the Gemini Plays Pokémon blueprint

### Decision

Adopt the architecture from Joel Zhang's Gemini Plays Pokémon harness (Mar–Jun 2025, with Pokémon Crystal extensions through Dec 2025), adapted for our hardware setup. Seven components:

| # | Component | Purpose | Why it exists |
|---|---|---|---|
| 1 | **Information Extraction** | Convert pixels → structured JSON game state | Without this, the model "struggled to utilize the raw pixels of the Game Boy screen directly" (Gemini 2.5 technical report) |
| 2 | **Critique System** | Periodic separate-instance review of the primary's recent decisions | Self-correction prevents lock-in on bad strategies |
| 3 | **Summary System** | Every 100 turns, condense history → reset context with summary prepended | Past 100k tokens, models fall into "pattern-repeating mode, sacrificing novel decision-making for repetitive loops" |
| 4 | **Goals System** | Primary / secondary / tertiary goals re-injected after every context reset | Without this, the agent forgets its objective after summarization |
| 5 | **Map Memory** | Fog-of-war JSON of explored tiles | Language models cannot build spatial memory on their own |
| 6 | **Pathfinder Sub-agent** | Fresh-context Gemini instance with map + start/end → BFS-style path | "One-shot the Rocket Hideout's B3F maze, a task that had stumped the primary agent for days" |
| 7 | **Battle/Puzzle Strategist Sub-agent** | Same pattern as Pathfinder, for combat decisions | Compresses what would be hundreds of trial-and-error turns into one reasoning call |

### The single most important lesson

> "The scaffolding around an AI is as important as the model itself for complex tasks." — Joel Zhang, *The Making of Gemini Plays Pokémon*

Time spent on the harness pays back more than time spent prompt-engineering the planner.

### The 100k-token paradox

Long-context benchmarks (needle-in-haystack retrieval) **do not predict long-horizon agent performance**. Even with a 1M-token context window, Gemini 2.5 Pro degraded past ~100k tokens for agentic tasks. The fix is aggressive context compression, not a bigger context window.

### Sub-agents must get clean contexts

When the primary planner can't solve a maze, it doesn't help to give it more time. It helps to spawn a *new* Gemini instance with empty history and one focused problem. The reasoning improvement is dramatic and documented.

### How our setup differs from Gemini Plays Pokémon

| Aspect | Gemini Plays Pokémon | Us |
|---|---|---|
| Game state extraction | Emulator RAM via Lua script | Vision pipeline (template match + OCR) |
| Hardware | Software emulator (mGBA) | Real Switch 2 + capture card + Pi |
| Action execution | Lua sends keypresses to emulator | HTTP → Pi → BT → Switch 2 |
| Action latency | ~10ms | ~100–300ms |
| Failure modes | Emulator state corruption (rare) | BT disconnect, capture device hiccup, OCR misread |

The information-extraction layer is the biggest difference. They had ground truth from RAM; we have pixels. Everything else stays.

### Sources

- Joel Zhang. *The Making of Gemini Plays Pokémon*. blog.jcz.dev, Aug 2025.
- Joel Zhang. *Gemini 3 Pro vs 2.5 Pro in Pokémon Crystal*. blog.jcz.dev, Dec 2025.
- Joel Zhang. *Gemini Plays Pokemon: First Impressions of Gemini 3 Pro "Riftrunner"*. blog.jcz.dev, Nov 2025.
- David Hershey (Anthropic). *Claude Plays Pokémon* — interview on MLOps Community podcast and ZenML LLMOps database case study (Mar 2025).
- Google DeepMind. *Gemini 2.5 Technical Report*, Appendix on Gemini Plays Pokémon (May 2025).
- D. Breunig. *An Agentic Case Study: Playing Pokémon with Gemini* (June 2025).
- *lmgame-Bench: LLM Evaluation in Games* (Hu et al., May 2025) — standardized benchmark for LLM agents in games; useful for sanity-checking our setup's results against published numbers.

---

## 6. Model selection: Gemini 3 Pro as default planner

### Decision

Default the primary planner to **Gemini 3 Pro** via Google AI Studio. Make the choice configurable through a `PLANNER_MODEL` environment variable so we can A/B against Claude Opus 4.7 and GPT-5.

### Why Gemini 3 Pro

- **Strongest documented long-horizon agentic performance as of late 2025.** In Joel Zhang's head-to-head, Gemini 3 Pro completed Pokémon Crystal's Johto championship without losing a battle; Gemini 2.5 Pro on the same harness got stuck around the 4th badge.
- **1M token context window.** We still summarize at 100k, but the headroom helps for sub-agent calls that get long contexts.
- **Native vision input.** Lets us bypass our perception layer entirely for spot checks on hard frames.
- **Free generous tier via AI Studio** for prototyping. We can hit serious volume before paying.

### Why not Claude Opus 4.7

Equally capable on reasoning and tool use, possibly better on tool use specifically. No documented Pokémon-style harness track record. If Gemini 3 Pro gives us trouble, swap to Claude as the first fallback.

### Why not GPT-5

Same reasoning quality, less public history on long-horizon game agents. Reserved as the second fallback.

### Sub-agents (Pathfinder, Critique, Strategist)

Can run on a smaller / cheaper sibling: Gemini 3 Flash, Claude Haiku 4.5, GPT-5 nano. The clean-context pattern matters more than the model size for these.

---

## 7. The Berichan use case specifically

### Decision

The Pokémon-genning automation is a *subset* of the full agent architecture, not a separate project. The same Pi + capture + perception + controller infrastructure powers both.

### What's actually being automated

Berichan-style "genning" is a workflow with two distinct halves:

1. **Pokémon generation itself.** Done on PC with PKHex (a save editor). Not a Switch automation problem — PKHex already does this in milliseconds. No AI needed.
2. **Trade execution loop.** Repeatedly: open Pokémon Home (or in-game trade menu) → enter link code → wait for partner → complete trade → return to menu → next request. *This* is what we automate on the Switch 2.

### Why the trade bot is easier than the game-playing agent

The trade menu has:
- Fixed screen layouts (template matching is easy).
- Predictable dialog text (OCR is sufficient).
- No spatial reasoning required (no map memory needed).
- Deterministic state transitions (a small state machine handles flow; the LLM is only invoked for exception handling).

This means the Berichan-style bot can ship in ~2 weeks once Phase 1 is done, while the full game-playing agent is a longer build. We'll structure the codebase so the trade bot is one specific use case running on the same infrastructure.

---

## 8. Things explicitly considered and rejected

| Considered | Rejected because |
|---|---|
| Reading Switch 2 system RAM | Not possible without homebrew, which we're not doing. |
| Using a single fine-tuned VLM end-to-end | Brittleness across game updates; high training data cost; debug nightmare when it fails. |
| Reactive (sub-100ms) input timing | Out of scope for JRPGs/grinding. Adds Pi-side complexity and BT latency variance becomes a problem. Revisit only if user wants real-time games. |
| Using Pi Zero 2W as primary BT bridge | Older BT version (4.2 vs 5.0), spottier Switch 2 pairing reports. Held in reserve. |
| Bypassing the Pi and using a USB-OTG controller emulation from the PC | Most desktop USB controllers don't support gadget/device mode, which is required. The Pi natively does. Adds zero value for added complexity. |
| Reverse-engineering native Switch 2 Pro Controller pairing | Premature optimization; Switch 1 backward compat is sufficient. Worth revisiting if/when Switch 2-exclusive features (gyro mouse) become required. |
| Using LangChain / CrewAI for agent orchestration | Adds abstraction without solving any of our actual problems. The Gemini Plays Pokémon harness is ~63k lines of hand-rolled code and the lesson is "the abstractions are the harness." Build them ourselves. |

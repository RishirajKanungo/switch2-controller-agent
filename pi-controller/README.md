# `pi-controller/`

Code that runs **on the Raspberry Pi 5**, not the PC. The Pi's only job is to pretend to be a Switch 2 Pro Controller over Bluetooth and execute button-press commands it receives from the agent over LAN.

## Files

| File | What it does |
|---|---|
| `setup.sh` | One-shot installer. Installs Python 3.11, NXBT, configures BlueZ, spoofs a fresh BT MAC. |
| `test_macro.py` | Phase 1 acceptance test. Pairs with Switch 2 and runs a 4-step verification macro. |
| `server.py` | FastAPI HTTP server that receives commands from the PC and forwards to NXBT. |
| `requirements.txt` | Python deps for reference. Setup.sh installs into `/opt/nxbt-venv` rather than your user env. |

## Quick start

```bash
# On the Pi (via SSH from your PC):
git clone <this-repo>
cd switch2-controller-agent/pi-controller
chmod +x setup.sh
sudo ./setup.sh

# Put Switch 2 on Change Grip/Order screen, then:
sudo /opt/nxbt-venv/bin/python test_macro.py

# Once verified, start the server:
sudo /opt/nxbt-venv/bin/python server.py
```

The server listens on `0.0.0.0:8000` by default. Set the `PORT` env var to change it.

## Why sudo

NXBT requires raw Bluetooth socket access via BlueZ, which means root or the `bluetooth` capability. The Pi is single-purpose so running as root is fine; in a multi-tenant environment you'd want capabilities instead.

## API

| Method | Path | Body | What it does |
|---|---|---|---|
| GET | `/health` | – | Returns `{connected, controller_index}` |
| POST | `/press` | `{button, duration_ms}` | Single button press |
| POST | `/sequence` | `{buttons[], button_duration_ms, gap_ms}` | Press several buttons in order |
| POST | `/macro` | `{commands}` | Raw NXBT macro string |
| POST | `/reconnect` | – | Tear down and re-pair the controller |

Auto-generated docs available at `http://<pi-ip>:8000/docs` when the server is running.

## Why this design (HTTP rather than something faster)

We considered shared memory, websockets, gRPC. HTTP wins for now because:

- The agent makes maybe 1 decision per second; we have ~1000x more latency budget than HTTP overhead consumes.
- `curl` is sufficient to debug. No proto compiler, no socket reconnect logic in tests.
- The Pi is a separate machine; a network boundary is unavoidable. Embracing it keeps the design honest.

If we ever go realtime (sub-100ms reaction games), websockets or a UDP-based protocol would be the upgrade.

## Troubleshooting

| Symptom | Likely cause | Fix |
|---|---|---|
| Switch 2 doesn't see the controller on Change Grip/Order | MAC cached from prior failed pair | `sudo hciconfig hci0 reset && sudo systemctl restart bluetooth` |
| `wait_for_connection` times out | Wrong Switch menu | Confirm you're on Change Grip/Order specifically |
| `dbus-python` build error during setup | Wrong Python version | `python3 --version` should report 3.11; if 3.12, the venv was created wrong |
| Server starts but `/press` errors | Controller dropped after startup | `curl -X POST http://localhost:8000/reconnect` |
| BT disconnects after a few minutes | Power saving | `echo 'AutoEnable=true' \| sudo tee -a /etc/bluetooth/main.conf` and restart bluetoothd |

See `docs/ROADMAP.md` Phase 1 for the full troubleshooting guide.

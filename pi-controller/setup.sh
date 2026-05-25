#!/usr/bin/env bash
# pi-controller/setup.sh
#
# One-shot setup for the Raspberry Pi 5 to act as a Switch 2 Pro Controller
# emulator via NXBT.
#
# Based on the community-verified procedure from:
#   https://gbatemp.net/threads/how-to-install-and-use-nxbt-switch-1-and-switch-2-supported.676535
#
# Run this on the Pi (not the PC).
# Requires sudo.

set -euo pipefail

echo "==> switch2-controller-agent Pi setup"
echo "==> This script will install Python 3.11, NXBT, and configure BlueZ."
echo "==> You will need to confirm a few steps interactively."
echo ""

# Sanity: confirm we're on a Pi 5 or similar ARM64
if [[ "$(uname -m)" != "aarch64" ]]; then
    echo "ERROR: expected aarch64 architecture (Pi 5). Got $(uname -m)."
    echo "If you're on a Pi Zero 2W, this script *may* still work, but BT 4.2 is less reliable."
    read -p "Continue anyway? (y/N) " -n 1 -r
    echo
    [[ ! $REPLY =~ ^[Yy]$ ]] && exit 1
fi

# 1. System packages
echo "==> Step 1/6: Installing system packages..."
sudo apt-get update
sudo apt-get install -y \
    bluez \
    libbluetooth-dev \
    libdbus-glib-1-dev \
    libdbus-1-dev \
    python3.11 \
    python3.11-venv \
    python3.11-dev \
    build-essential \
    pkg-config

# 2. BlueZ version check
echo ""
echo "==> Step 2/6: Verifying BlueZ version..."
BLUEZ_VERSION=$(bluetoothctl --version | awk '{print $NF}')
echo "    BlueZ version: $BLUEZ_VERSION"
# We want >= 5.82 for Switch 2 reliability
REQUIRED_MAJOR=5
REQUIRED_MINOR=82
CURRENT_MAJOR=$(echo "$BLUEZ_VERSION" | cut -d. -f1)
CURRENT_MINOR=$(echo "$BLUEZ_VERSION" | cut -d. -f2)
if (( CURRENT_MAJOR < REQUIRED_MAJOR )) || \
   (( CURRENT_MAJOR == REQUIRED_MAJOR && CURRENT_MINOR < REQUIRED_MINOR )); then
    echo "    WARNING: BlueZ < 5.82 has known issues with Switch 2 pairing."
    echo "    Consider upgrading Raspberry Pi OS to Bookworm or newer."
    read -p "Continue anyway? (y/N) " -n 1 -r
    echo
    [[ ! $REPLY =~ ^[Yy]$ ]] && exit 1
fi

# 3. BlueZ service config — disable plugins that interfere with NXBT
#
# Why a systemd drop-in instead of patching the main service file:
#   Pi OS ships a drop-in at /etc/systemd/system/bluetooth.service.d/override.conf
#   that overrides ExecStart. systemd drop-ins take precedence over the base
#   unit file, so patching /lib/systemd/system/bluetooth.service has no effect
#   when an override exists. We write OUR OWN drop-in that replaces ExecStart
#   with the correct flags, which then wins over the Pi OS drop-in.
#
# Flags:
#   -C / --compat   expose deprecated BlueZ DBUS interfaces that NXBT uses
#   --noplugin=*    disable ALL plugins (prevents BlueZ's HID plugin competing
#                   with NXBT's HID profile registration)
echo ""
echo "==> Step 3/6: Configuring BlueZ service..."

OVERRIDE_DIR=/etc/systemd/system/bluetooth.service.d
sudo mkdir -p "$OVERRIDE_DIR"

# Write a drop-in that takes priority over any existing override
sudo tee "$OVERRIDE_DIR/nxbt.conf" >/dev/null <<'EOF'
[Service]
# Clear any inherited ExecStart from other drop-ins or the base unit
ExecStart=
# Use --compat (-C) and disable all plugins so NXBT can own the HID profile
ExecStart=/usr/libexec/bluetooth/bluetoothd -C --noplugin=*
EOF

echo "    Wrote $OVERRIDE_DIR/nxbt.conf"

# Also patch the base file for environments without the Pi OS override
BT_SERVICE=/lib/systemd/system/bluetooth.service
if grep -q "ExecStart=/usr/lib/bluetooth/bluetoothd" "$BT_SERVICE" 2>/dev/null; then
    sudo sed -i 's|ExecStart=/usr/lib/bluetooth/bluetoothd|ExecStart=/usr/lib/bluetooth/bluetoothd --compat --noplugin=*|' "$BT_SERVICE"
fi

sudo systemctl daemon-reload
sudo systemctl restart bluetooth
sleep 2

# Verify the running process has the right flags
RUNNING_FLAGS=$(systemctl show bluetooth --property=ExecStart --no-pager | grep -o '\-\-noplugin=[^ "]*')
if [[ "$RUNNING_FLAGS" == "--noplugin=*" ]]; then
    echo "    ✓ bluetoothd running with --noplugin=*"
else
    echo "    ⚠️  bluetoothd flags: $RUNNING_FLAGS (expected --noplugin=*)"
    echo "    Current ExecStart: $(systemctl show bluetooth --property=ExecStart --no-pager)"
fi

# 4. Python 3.11 venv + NXBT install
echo ""
echo "==> Step 4/6: Setting up Python 3.11 environment with NXBT..."
VENV_DIR=/opt/nxbt-venv
if [[ ! -d "$VENV_DIR" ]]; then
    sudo python3.11 -m venv "$VENV_DIR"
fi
sudo "$VENV_DIR/bin/pip" install --upgrade pip
sudo "$VENV_DIR/bin/pip" install nxbt fastapi uvicorn pydantic

# 5. MAC address spoof for Switch 2 fresh-pair
#
# Why this is necessary (from docs/RESEARCH.md):
#   The Switch 2 caches FAILED pairings by the MAC address of the remote
#   Bluetooth device. If you tried to pair and failed, the Switch will
#   silently reject that MAC on all future attempts. A fresh random MAC
#   gives you a clean slate every time.
#
# How we do it:
#   On Pi 5 with BlueZ 5.66, the CYW43455 firmware rejects btmgmt public-addr
#   (status 0x0b). The bdaddr utility from the BlueZ source tree is not
#   packaged in apt (bluez-tools contains different tools). The only reliable
#   method on Bookworm is writing the new address directly to the chip NVRAM
#   via hcitool, or simply clearing the Switch's BT cache via airplane-mode
#   toggle if a failed pairing gets cached.
#
#   For a FIRST pairing, no spoofing is needed — the Switch 2 has nothing
#   cached for this MAC yet. This step matters on RE-pairing after a failure.
#
# Note: `hciconfig hci0 reset` alone does NOT change the MAC — it only
# resets the controller to its power-on state, using whatever MAC the
# firmware stored.
echo ""
echo "==> Step 5/6: Bluetooth MAC check (required for Switch 2 re-pairing)..."

MAC_SPOOFED=0

# Method: btmgmt public-addr. Works only if the BT chip firmware allows it.
# Pi 5 / CYW43455 on BlueZ 5.66 rejects this with 0x0b; it may work on
# later BlueZ or firmware versions.
RAND_MAC=$(printf '02:%02X:%02X:%02X:%02X:%02X' \
    $((RANDOM % 256)) $((RANDOM % 256)) \
    $((RANDOM % 256)) $((RANDOM % 256)) \
    $((RANDOM % 256)))
echo "    Attempting MAC spoof to: $RAND_MAC"

if sudo btmgmt -i hci0 public-addr "$RAND_MAC" 2>/dev/null; then
    echo "    ✓ MAC spoofed via btmgmt"
    MAC_SPOOFED=1
fi

if [[ $MAC_SPOOFED -eq 0 ]]; then
    CURRENT_MAC=$(hciconfig hci0 | grep "BD Address" | awk '{print $3}')
    echo ""
    echo "    ℹ️  MAC spoof not supported by this firmware (normal on Pi 5 + BlueZ 5.66)."
    echo "    Current MAC: $CURRENT_MAC"
    echo "    This is fine for a first-time pairing — the Switch 2 has no cache entry yet."
    echo ""
    echo "    If pairing ever fails and gets locked out, clear the Switch's BT cache:"
    echo "      Switch 2: Settings → Airplane Mode ON → wait 5s → OFF"
    echo "    This flushes the cache without needing a MAC change."
    echo ""
fi

# Reset and restart regardless — needed for new MAC to take effect
sudo hciconfig hci0 reset
sudo systemctl restart bluetooth.service
sleep 2
CURRENT_BT_MAC=$(hciconfig hci0 | grep "BD Address" | awk '{print $3}')
echo "    Active BT MAC: $CURRENT_BT_MAC"

# 6. Helper symlink so 'nxbt' resolves in venv
echo ""
echo "==> Step 6/6: Adding launcher..."
sudo tee /usr/local/bin/nxbt-py >/dev/null <<EOF
#!/usr/bin/env bash
exec $VENV_DIR/bin/python -m nxbt "\$@"
EOF
sudo chmod +x /usr/local/bin/nxbt-py

# Wrap-up
echo ""
echo "================================================================"
echo "Setup complete."
echo ""
echo "Next steps:"
echo "  1. On your Switch 2: System Settings -> Controllers & Sensors"
echo "     -> Change Grip/Order. Leave this screen open."
echo ""
echo "  2. From this Pi, run the connection test:"
echo "       sudo $VENV_DIR/bin/python $(pwd)/test_macro.py"
echo ""
echo "  3. If the test works, start the FastAPI server:"
echo "       sudo $VENV_DIR/bin/python $(pwd)/server.py"
echo ""
echo "  4. From your main PC, send a test command:"
echo "       curl -X POST http://$(hostname -I | awk '{print $1}'):8000/press \\"
echo "         -H 'Content-Type: application/json' \\"
echo "         -d '{\"button\":\"A\"}'"
echo ""
echo "If pairing fails, see docs/RESEARCH.md and docs/ROADMAP.md for"
echo "specific failure-mode fixes."
echo "================================================================"

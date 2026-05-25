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
echo ""
echo "==> Step 3/6: Configuring BlueZ service..."
BT_SERVICE=/lib/systemd/system/bluetooth.service
if ! grep -q -- "--noplugin=\\*" "$BT_SERVICE"; then
    echo "    Patching $BT_SERVICE to disable conflicting plugins..."
    sudo sed -i 's|ExecStart=/usr/lib/bluetooth/bluetoothd|ExecStart=/usr/lib/bluetooth/bluetoothd --compat --noplugin=*|' "$BT_SERVICE"
    sudo systemctl daemon-reload
fi
sudo systemctl restart bluetooth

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
#   We use `btmgmt public-addr` which is the modern BlueZ way to set the
#   controller address on chips that support it (Pi 5 / CYW43455 does).
#   If that fails, we fall back to the `bdaddr` utility.
#   Either way we follow up with hciconfig reset + bluetoothd restart to
#   flush the kernel HCI state.
#
# Note: `hciconfig hci0 reset` alone does NOT change the MAC — it only
# resets the controller to its power-on state, using whatever MAC the
# firmware stored. Always set the MAC explicitly before reset.
echo ""
echo "==> Step 5/6: Spoofing Bluetooth MAC address (required for Switch 2)..."

# Generate a random locally-administered unicast MAC.
# Bit 1 of the first byte = Locally Administered; bit 0 = Unicast.
# We start with 0x02 (binary 00000010) to guarantee both bits are correct.
RAND_MAC=$(printf '02:%02X:%02X:%02X:%02X:%02X' \
    $((RANDOM % 256)) $((RANDOM % 256)) \
    $((RANDOM % 256)) $((RANDOM % 256)) \
    $((RANDOM % 256)))
echo "    Generated random MAC: $RAND_MAC"

MAC_SPOOFED=0

# Method 1: btmgmt (built into BlueZ; preferred on Pi 5 Bookworm)
if sudo btmgmt -i hci0 public-addr "$RAND_MAC" 2>/dev/null; then
    echo "    ✓ MAC spoofed via btmgmt"
    MAC_SPOOFED=1
fi

# Method 2: bdaddr utility (from bluez-tools package)
if [[ $MAC_SPOOFED -eq 0 ]]; then
    if ! command -v bdaddr &>/dev/null; then
        echo "    btmgmt failed; trying to install bdaddr..."
        sudo apt-get install -y bluez-tools 2>/dev/null || true
    fi
    if command -v bdaddr &>/dev/null; then
        if sudo bdaddr -i hci0 "$RAND_MAC" 2>/dev/null; then
            echo "    ✓ MAC spoofed via bdaddr"
            MAC_SPOOFED=1
        fi
    fi
fi

if [[ $MAC_SPOOFED -eq 0 ]]; then
    echo ""
    echo "    ⚠️  WARNING: Could not automatically spoof the Bluetooth MAC."
    echo "    This means if the Switch 2 has a failed-pairing entry for this"
    echo "    Pi's original MAC, it may silently reject future pairing attempts."
    echo ""
    echo "    Manual fix if pairing fails later:"
    echo "      1. On Switch 2: Settings -> Controllers -> Change Grip/Order"
    echo "      2. Toggle airplane mode on/off to flush the Switch's BT cache"
    echo "      3. Re-run this script, or run: sudo btmgmt -i hci0 public-addr <new_mac>"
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

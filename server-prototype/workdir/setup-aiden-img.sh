#!/usr/bin/env bash
# Install Aiden Disk Image into Distrobox
set -euo pipefail

IMG_PATH="/home/natalie/aiden-workdir/aiden-agent.img"
CONTAINER_NAME="aiden-agent"

echo "=== Aiden Disk Image Deployment ==="
echo ""

# Check if image exists
if [[ ! -f "$IMG_PATH" ]]; then
    echo "❌ Disk image not found: $IMG_PATH"
    echo "   Run: bash /home/natalie/build.sh/airootfs/root/liveuser/build-aiden-img.sh"
    exit 1
fi

# Check if distrobox is available
if ! command -v distrobox &>/dev/null; then
    echo "❌ distrobox not found. Installing..."
    sudo pacman -S --noconfirm --needed distrobox 2>/dev/null || \
        echo "   ⚠️  Could not install distrobox (try: sudo apt install distrobox)"
    exit 1
fi

# Check if container already exists
if distrobox list -l | grep -q "$CONTAINER_NAME"; then
    echo "♻️  Container '$CONTAINER_NAME' already exists - updating..."
    distrobox stop "$CONTAINER_NAME" 2>/dev/null || true
fi

# Import the image into distrobox
echo "📥 Importing Aiden disk image into Distrobox..."
distrobox create --import "$IMG_PATH" --name "$CONTAINER_NAME" -- distribution

# Start the container
echo "▶️  Starting Aiden container..."
distrobox start "$CONTAINER_NAME"

# Install dependencies inside the container
echo "📦 Installing Aiden dependencies..."
distrobox enter "$CONTAINER_NAME" -- bash -c "
    source /opt/aiden/venv/bin/activate
    pip install --upgrade pip 2>/dev/null || true
    pip install transformers huggingface_hub 2>/dev/null || \
        echo '   ⚠️  Some packages could not be installed'
"

# Create the aiden launcher in the container path
echo "🔧 Setting up Aiden launcher..."
distrobox enter "$CONTAINER_NAME" -- mkdir -p /usr/local/bin
distrobox enter "$CONTAINER_NAME" -- cp /opt/aiden/bin/aiden /usr/local/bin/aiden
distrobox enter "$CONTAINER_NAME" -- chmod +x /usr/local/bin/aiden

# Final status
echo ""
echo "✅ Aiden Agent is ready!"
echo ""
echo "To use Aiden:"
echo "  1. Enter container: distrobox enter $CONTAINER_NAME"
echo "  2. Chat: aiden chat"
echo "  3. Or just: aiden chat  (if distrobox is in PATH)"
echo ""
echo "The disk image is at: $IMG_PATH"
echo "Container name: $CONTAINER_NAME"

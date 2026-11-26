#!/bin/bash
# ==============================================================================
# Automated Setup Script for NVIDIA Jetson Orin Nano (JetPack 5.x / 6.x)
# Smart City Streetlight Dimming Matrix
# ==============================================================================

set -e

echo "=================================================================="
echo " Setting up Smart Streetlight Dimming Matrix on Jetson Orin Nano"
echo "=================================================================="

# 1. System Packages & Dependencies
echo "[1/6] Updating apt packages and installing system libraries..."
sudo apt-get update
sudo apt-get install -y \
    python3-pip \
    python3-dev \
    python3-opencv \
    libgstreamer1.0-dev \
    libgstreamer-plugins-base1.0-dev \
    gstreamer1.0-plugins-good \
    gstreamer1.0-plugins-bad \
    v4l-utils \
    git

# 2. Permissions for Camera & 40-Pin GPIO Header
echo "[2/6] Configuring hardware permissions (video & gpio)..."
sudo usermod -a -G video $USER
sudo usermod -a -G gpio $USER || true

# Install Jetson.GPIO rules if missing
if [ -d "/opt/nvidia/jetson-gpio" ]; then
    sudo cp /opt/nvidia/jetson-gpio/etc/udev/rules.d/99-gpio.rules /etc/udev/rules.d/ || true
    sudo udevadm control --reload-rules && sudo udevadm trigger || true
fi

# 3. Python Requirements
echo "[3/6] Installing Python packages..."
python3 -m pip install --upgrade pip
python3 -m pip install -r requirements.txt

# Attempt Jetson.GPIO install
python3 -m pip install Jetson.GPIO || true

# 4. Maximize Jetson Orin Nano Performance
echo "[4/6] Setting Jetson Orin Nano to Maximum Performance Mode..."
if command -v nvpmodel &> /dev/null; then
    sudo nvpmodel -m 0 || true
    echo "Configured MAX-N Power Mode (15W / 25W)."
fi
if command -v jetson_clocks &> /dev/null; then
    sudo jetson_clocks || true
    echo "Locked Jetson clocks to maximum frequency for lowest latency."
fi

# 5. Generate Default Synthetic Test Video
echo "[5/6] Generating synthetic test video assets..."
python3 scripts/generate_synthetic_video.py

# 6. Setup Systemd Service (Optional Auto-start on Boot)
echo "[6/6] Creating optional systemd service..."
SERVICE_FILE="/etc/systemd/system/smart-streetlight.service"
CURRENT_DIR=$(pwd)
CURRENT_USER=$(whoami)

sudo bash -c "cat <<EOF > $SERVICE_FILE
[Unit]
Description=Smart City Streetlight Dimming Matrix (Jetson Orin Nano)
After=network.target

[Service]
Type=simple
User=$CURRENT_USER
WorkingDirectory=$CURRENT_DIR
ExecStart=/usr/bin/python3 $CURRENT_DIR/main.py --source csi --backend auto
Restart=on-failure
RestartSec=5

[Install]
WantedBy=multi-user.target
EOF"

sudo systemctl daemon-reload
echo "Systemd service created. To enable on boot: sudo systemctl enable smart-streetlight"

echo "=================================================================="
echo " Setup complete! To launch the system now, run:"
echo "   ./run.sh"
echo "=================================================================="

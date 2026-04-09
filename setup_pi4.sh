#!/bin/bash
# Kinect 3D Scanner - Pi 4 Setup Script
# Run: bash setup_pi4.sh

set -e

echo "=========================================="
echo "Kinect 3D Scanner - Pi 4 Setup"
echo "=========================================="
echo

# Update system
echo "[1/5] Updating system packages..."
sudo apt-get update
sudo apt-get upgrade -y

echo "[2/5] Installing build dependencies..."
sudo apt-get install -y \
    python3-dev \
    python3-pip \
    build-essential \
    cmake \
    git \
    libusb-1.0-0-dev \
    mosquitto \
    mosquitto-clients

echo "[3/5] Installing Python packages..."
pip3 install --upgrade pip
pip3 install \
    numpy \
    customtkinter \
    paho-mqtt \
    open3d \
    pillow \
    requests

echo "[4/5] Building libfreenect from source..."
cd /tmp
if [ ! -d "libfreenect" ]; then
    git clone https://github.com/OpenKinect/libfreenect.git
fi
cd libfreenect
mkdir -p build
cd build
cmake ..
make -j4
sudo make install
sudo ldconfig
echo "libfreenect installed to /usr/local/lib"

echo "[5/5] Optional: Installing GPIO library for servo control..."
pip3 install RPi.GPIO
sudo usermod -a -G gpio $USER
echo "GPIO configured (logout/login to activate)"

echo
echo "=========================================="
echo "✓ Setup complete!"
echo "=========================================="
echo
echo "Next steps:"
echo "1. Run test: python3 test_scanner_system.py"
echo "2. Start UI: python3 scanner_ui.py"
echo "3. Or: python3 workshop_scanner_bridge.py"
echo
echo "To enable auto-launch on boot:"
echo "  sudo systemctl enable mosquitto  # MQTT broker"
echo "  # Add scanner_ui.py to /etc/rc.local"
echo

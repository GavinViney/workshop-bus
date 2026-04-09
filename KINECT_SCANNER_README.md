# Kinect 3D Scanner for Raspberry Pi 4

Portable 3D scanning system with Workshop Bus integration. Capture 360° depth scans, reconstruct high-quality 3D meshes, gesture-triggered scanning, NAS sync.

## Hardware

**Minimal:**
- Raspberry Pi 4 (4GB+ RAM recommended)
- Xbox 360 Kinect v1
- USB 3.0 powered hub
- 128GB USB SSD
- 20000mAh USB-C power bank

**Complete Rig:**
- 7" touchscreen (CSI or USB)
- Servo motor + 3D-printed turntable (360°)
- Pelican case with custom foam
- **Total: ~$200 standalone device**

## Software Stack

### Capture Engine (`kinect_scanner.py`)
- Kinect depth/RGB streaming (real or mock)
- Servo-controlled 360° turntable
- Quality presets (low/medium/high)
- Configurable frame rate and resolution
- Raw depth frame storage

**Key Classes:**
```python
ServoController()          # GPIO PWM servo control
KinectScanner()           # Depth capture + turntable orchestration
- scan_360()             # Full rotation with multiple stops
- capture_frame()        # Single depth/RGB pair
- save_scan()           # Export raw frames to disk
```

### 3D Reconstruction (`kinect_3d_reconstructor.py`)
- Depth to XYZ point cloud conversion
- Poisson surface reconstruction (Open3D)
- Quality-based mesh simplification
- Export PLY (binary) + OBJ (text) formats

**Key Classes:**
```python
KinectDepthToXYZ()       # Convert depth maps to 3D coordinates
Kinect3DReconstructor()  # Mesh generation with quality control
- from_depth_sequence() # Build mesh from frame list
- from_depth_file()     # Load npz and reconstruct
- save_mesh()          # Export mesh formats
```

### Touchscreen UI (`scanner_ui.py`)
- 7" display optimized (800x480)
- Live depth preview
- Quality slider (Low ↔ Medium ↔ High)
- Mode selection (Standalone / Hybrid / Workshop)
- Turntable step configuration
- Real-time scan stats

**Features:**
- Single-tap "START SCAN" button
- Live frame/depth display
- Storage monitoring
- Status indicators (Ready/Scanning/Done)

### Workshop Bus Bridge (`workshop_scanner_bridge.py`)
- MQTT subscriber for gesture events
- Gesture-triggered 360° scans
- Automatic 3D model publishing
- NAS sync with auto-delete on success
- ViewShift scene switching during scan

**Topics:**
```
SUBSCRIBE:
  workshop/kinect/gestures      # "scan" gesture triggers capture
  workshop/scanner/control      # Manual start/stop commands

PUBLISH:
  workshop/3d/scan/status       # Scan progress: started/completed/error
  workshop/3d/models/latest     # Final mesh file info
```

## Installation

### 1. Pi 4 Setup

```bash
# Update system
sudo apt-get update && sudo apt-get upgrade -y

# Install dependencies
sudo apt-get install -y \
  python3-dev python3-pip \
  python3-numpy \
  libusb-1.0-0-dev \
  mosquitto mosquitto-clients \
  git curl

# Install libfreenect (WSL or Linux native)
git clone https://github.com/OpenKinect/libfreenect.git
cd libfreenect && mkdir build && cd build
cmake .. && make -j4 && sudo make install
sudo ldconfig
```

### 2. Python Packages

```bash
pip3 install \
  open3d \
  customtkinter \
  paho-mqtt \
  numpy \
  pillow \
  requests

# For GPIO servo control (if using turntable)
pip3 install RPi.GPIO
```

### 3. Kinect USB Setup

**On Windows (for testing):**
- Install Kinect drivers via Zadig (WinUSB)
- Device shows as "Xbox Kinect Audio/Motor/Camera"

**On Pi (via usbipd passthrough or native):**
- Plug Kinect into powered USB hub
- `lsusb` should show three 045e entries

### 4. Servo Wiring (Optional Turntable)

```
GPIO 17  → Servo Signal (PWM)
5V       → Servo Power
GND      → Ground
```

Enable PWM in `/boot/firmware/config.txt`:
```
dtoverlay=pwm,pin=17,func=2
```

## Usage

### Standalone Mode (Portable)

```bash
# Run touchscreen UI
python3 scanner_ui.py

# Or command-line
python3 -c "
from kinect_scanner import KinectScanner
scanner = KinectScanner(quality='medium', mode='standalone')
frames, meta = scanner.scan_360(turntable_steps=36)
scanner.save_scan()
"
```

**Workflow:**
1. Power on Pi + battery
2. Launch UI (auto-starts on boot)
3. Set quality slider
4. Tap "START SCAN"
5. Watch turntable rotate 360°
6. Mesh auto-reconstructed
7. Saved to USB SSD

### Hybrid Mode (At Workshop)

```bash
# Pi captures, publishes raw depth
python3 -c "
from kinect_scanner import KinectScanner
import paho.mqtt.client as mqtt

scanner = KinectScanner(mode='hybrid')
frames, meta = scanner.scan_360(steps=36)

# Publish depth stream
client = mqtt.Client()
client.connect('workshop-broker', 1883)
for frame in frames:
    client.publish('workshop/kinect/depth/raw', frame['depth'].tobytes())
"

# Desktop subscribes, reconstructs faster
python3 kinect_3d_reconstructor.py depth_stream.npz high
```

### Workshop Bus Integration

```bash
# Start gesture-triggered scanning
python3 workshop_scanner_bridge.py \
  --host localhost \
  --quality medium \
  --nas /mnt/nas/scans

# Gesture "scan" detected → auto-triggers 360° capture
# → publishes mesh to workshop/3d/models/latest
# → syncs to NAS → deletes local copy
```

## Quality Presets

| Preset | FPS | Voxel | Poisson | Recon Time | File Size | Use Case |
|--------|-----|-------|---------|------------|-----------|----------|
| **Low** | 10 | 0.01m | 7 | 5s | 2-5MB | Quick portable scans |
| **Medium** | 30 | 0.005m | 9 | 30s | 15-20MB | Balanced |
| **High** | 30 | 0.002m | 11 | 120s | 50-100MB | Archive quality |

**Quality Slider Effect:**
- Lower → faster, less detail, portable
- Higher → slower, high-quality, large files

## File Structure

```
./scans/
├── scan_20260316_001_medium_frames.npz    # Raw depth sequence
├── scan_20260316_001_metadata.json         # Capture info
├── mesh_20260316_001_medium.ply           # Binary mesh
├── mesh_20260316_001_medium.obj           # Text mesh
└── mesh_20260316_001_medium_info.json     # Mesh stats

# After NAS sync
/mnt/nas/scans/
└── 20260316_001/
    ├── frames.npz
    ├── mesh.ply
    └── metadata.json
```

## Workflow Examples

### Example 1: Portable Field Scanning

```bash
# Outside workshop, no network

python3 scanner_ui.py
# Set quality: LOW
# Tap START SCAN
# ~60 seconds later: 5MB mesh saved to USB SSD
# Power down, return to workshop
# Plug into Ethernet
# Auto-sync to NAS
```

### Example 2: Workshop Gesture Control

```bash
# At workshop, full network

python3 workshop_scanner_bridge.py --nas /mnt/nas

# User performs "scan" gesture (detected by Kinect)
# → Bridge captures 360° (5 min)
# → Open3D reconstructs (30s)
# → Mesh published to MQTT
# → ViewShift switches to "scanning" scene
# → WLED effects flash during scan
# → Results synced to NAS automatically
# → ViewShift returns to "workshop" scene
```

### Example 3: High-Quality Archive Scan

```bash
# Detailed scan for documentation

python3 -c "
from kinect_scanner import KinectScanner
from kinect_3d_reconstructor import Kinect3DReconstructor

scanner = KinectScanner(quality='high')
frames, meta = scanner.scan_360(turntable_steps=72)  # 72 steps for detail
scanner.save_scan()

reconstructor = Kinect3DReconstructor(quality='high')
mesh = reconstructor.from_depth_file('scan_...._high_frames.npz')
reconstructor.save_mesh(filename='model_hires')
"
# Result: 100MB mesh with high detail
```

## Configuration Files

### `~/.scanner_config.json`
```json
{
  "quality": "medium",
  "mode": "standalone",
  "turntable_steps": 36,
  "servo_pin": 17,
  "mqtt_host": "localhost",
  "nas_path": "/mnt/nas/scans",
  "auto_sync": true,
  "reconstruction_threads": 2
}
```

### `~/scans/.gitignore`
```
*.npz
*.ply
*.obj
```

## Troubleshooting

| Issue | Solution |
|-------|----------|
| Kinect not detected | Check USB hub power, test `lsusb`, verify drivers |
| Mesh has holes | Increase turntable steps (36 → 72), capture more angles |
| Slow reconstruction | Use LOW quality for real-time, HIGH for overnight |
| NAS sync fails | Check mount path, verify network, keep local copy |
| UI too small on 7" | Adjust window scaling in `scanner_ui.py` |
| Servo not rotating | Check GPIO pin, verify `/boot/config.txt` PWM setup |

## Integration with Workshop Bus

**System Flow:**

```
Kinect Hardware
    ↓
kinect_scanner.py (capture depth/RGB)
    ↓
kinect_3d_reconstructor.py (point cloud → mesh)
    ↓
workshop_scanner_bridge.py (MQTT publish)
    ↓
Workshop Bus
    ├→ workshop/3d/models/latest (mesh file)
    ├→ workshop/3d/scan/status (progress)
    └→ ViewShift API (scene switching)
        ├→ "scanning" scene (during capture)
        └→ "workshop" scene (after complete)
```

## Advanced

### Custom Quality Preset

```python
from kinect_3d_reconstructor import ReconstructionConfig, Kinect3DReconstructor

config = ReconstructionConfig(
    quality='ultra',
    poisson_depth=12,
    voxel_size=0.0005,
    point_density_threshold=15,
    mesh_simplification=False
)

reconstructor = Kinect3DReconstructor()
reconstructor.config = config
mesh = reconstructor.from_depth_sequence(frames)
```

### Batch Processing

```bash
# Reconstruct all scans in directory
for file in scans/scan_*_frames.npz; do
    quality=$(grep quality $(basename $file _frames.npz)_metadata.json | cut -d'"' -f4)
    python3 kinect_3d_reconstructor.py $file $quality
done
```

## Next Steps

- [ ] Build and test turntable servo
- [ ] Wire 7" touchscreen to CSI/USB
- [ ] Configure MQTT broker on Pi
- [ ] Mount Kinect on articulated arm
- [ ] Create 3D-printable turntable base
- [ ] Test NAS sync over Ethernet
- [ ] Integrate with ViewShift HTTP API
- [ ] PyInstaller standalone executable

## References

- libfreenect: https://github.com/OpenKinect/libfreenect
- Open3D: http://www.open3d.org/
- CustomTkinter: https://github.com/TomSchimansky/CustomTkinter
- Workshop Bus: ./workshop-bus.md

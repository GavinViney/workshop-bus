#!/usr/bin/env python3
"""
Kinect 3D Scanner - Capture System Test (no Open3D required)
Tests depth capture and frame storage
"""

import sys
import time
from pathlib import Path

print("=" * 60)
print("Kinect 3D Scanner - Capture System Test")
print("=" * 60)
print()

# Test 1: Dependencies
print("[1/5] Checking dependencies...")
try:
    import numpy as np
    print("  OK: numpy")
except ImportError:
    print("  FAIL: numpy - pip3 install numpy")
    sys.exit(1)

try:
    import customtkinter
    print("  OK: customtkinter")
except ImportError:
    print("  FAIL: customtkinter")

try:
    import paho.mqtt.client as mqtt
    print("  OK: paho-mqtt")
except ImportError:
    print("  FAIL: paho-mqtt")

try:
    import RPi.GPIO as GPIO
    print("  OK: RPi.GPIO")
except ImportError:
    print("  ! RPi.GPIO not available - GPIO/servo control disabled")

print()

# Test 2: Kinect Scanner Module
print("[2/5] Testing kinect_scanner module...")
try:
    from kinect_scanner import KinectScanner, QUALITY_PRESETS, ServoController

    # Test quality presets
    assert 'low' in QUALITY_PRESETS
    assert 'medium' in QUALITY_PRESETS
    assert 'high' in QUALITY_PRESETS
    print("  OK: Quality presets loaded")

    # Test scanner instantiation in mock mode
    scanner = KinectScanner(quality='low', mode='standalone')
    print("  OK: KinectScanner instantiated (mock mode)")

    # Test mock frame capture
    print("  Testing frame capture (mock)...")
    depth, rgb = scanner.capture_frame()
    assert depth is not None
    assert depth.shape == (480, 640)
    assert depth.dtype == np.uint16
    print(f"  OK: Mock frame - depth shape {depth.shape}, range {depth.min()}-{depth.max()} mm")

    # Test servo controller
    servo = ServoController()
    print("  OK: ServoController instantiated")

except Exception as e:
    print(f"  FAIL: {e}")
    import traceback
    traceback.print_exc()
    sys.exit(1)

print()

# Test 3: Storage
print("[3/5] Checking storage...")
scans_dir = Path('./scans')
try:
    scans_dir.mkdir(exist_ok=True)
    test_file = scans_dir / ".test"
    test_file.write_text("test")
    test_file.unlink()
    print(f"  OK: Storage writable at {scans_dir.absolute()}")
except Exception as e:
    print(f"  FAIL: {e}")
    sys.exit(1)

print()

# Test 4: Quick mock scan
print("[4/5] Running 10-frame mock scan...")
try:
    scanner = KinectScanner(quality='medium', mode='standalone')

    frames_captured = 0
    start = time.time()

    for i in range(10):
        depth, rgb = scanner.capture_frame()
        if depth is not None:
            frames_captured += 1
        print(f"  Frame {i+1}/10: captured={frames_captured}, depth_range={depth.min()}-{depth.max()}")

    duration = time.time() - start
    fps = frames_captured / duration if duration > 0 else 0

    print(f"  OK: {frames_captured}/10 frames captured in {duration:.1f}s ({fps:.1f} FPS)")

except Exception as e:
    print(f"  FAIL: {e}")
    import traceback
    traceback.print_exc()
    sys.exit(1)

print()

# Test 5: MQTT
print("[5/5] Testing MQTT connectivity...")
try:
    client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION1)
    client.connect("localhost", 1883, keepalive=1)
    client.disconnect()
    print("  OK: MQTT broker accessible (localhost:1883)")
except Exception as e:
    print(f"  ! MQTT broker not accessible: {e}")
    print("    (This is OK for standalone mode)")

print()
print("=" * 60)
print("OK: Capture system test complete!")
print("=" * 60)
print()
print("Ready to test:")
print("  1. Full scan with mock data (no hardware needed)")
print("  2. Reconstruction once Open3D is installed")
print("  3. Real Kinect hardware when available")
print()

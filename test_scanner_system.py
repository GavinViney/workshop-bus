#!/usr/bin/env python3
"""
Kinect 3D Scanner System Test Suite
Validates all components before full deployment
"""

import sys
import time
import json
from pathlib import Path

print("=" * 60)
print("Kinect 3D Scanner System - Test Suite")
print("=" * 60)
print()

# Test 1: Python dependencies
print("[1/7] Checking Python dependencies...")
try:
    import numpy as np
    print("  ✓ numpy")
except ImportError:
    print("  ✗ numpy - pip3 install numpy")
    sys.exit(1)

try:
    import customtkinter
    print("  ✓ customtkinter")
except ImportError:
    print("  ✗ customtkinter - pip3 install customtkinter")
    sys.exit(1)

try:
    import paho.mqtt.client as mqtt
    print("  ✓ paho-mqtt")
except ImportError:
    print("  ✗ paho-mqtt - pip3 install paho-mqtt")
    sys.exit(1)

try:
    import open3d as o3d
    print("  ✓ open3d")
except ImportError:
    print("  ! open3d - pip3 install open3d (needed for reconstruction)")
    o3d = None

print()

# Test 2: libfreenect
print("[2/7] Checking libfreenect...")
try:
    sys.path.insert(0, "/usr/local/lib/python3.12/dist-packages")
    import freenect_ctypes
    print("  ✓ libfreenect found")
    has_freenect = True
except ImportError:
    print("  ! libfreenect not found (mock mode will be used)")
    has_freenect = False

print()

# Test 3: GPIO/Servo
print("[3/7] Checking GPIO (servo control)...")
try:
    import RPi.GPIO as GPIO
    print("  ✓ RPi.GPIO available")
    has_gpio = True
    GPIO.setmode(GPIO.BCM)
    print("  ✓ GPIO mode set to BCM")
except ImportError:
    print("  ! RPi.GPIO not available - servo control disabled")
    has_gpio = False
except RuntimeError as e:
    print(f"  ! GPIO error: {e}")
    has_gpio = False

print()

# Test 4: Kinect Scanner Module
print("[4/7] Testing kinect_scanner module...")
try:
    from kinect_scanner import KinectScanner, QUALITY_PRESETS, ServoController

    # Test quality presets
    assert 'low' in QUALITY_PRESETS
    assert 'medium' in QUALITY_PRESETS
    assert 'high' in QUALITY_PRESETS
    print("  ✓ Quality presets loaded")

    # Test scanner instantiation
    scanner = KinectScanner(quality='low', mode='standalone')
    print("  ✓ KinectScanner instantiated")

    # Test mock frame capture
    depth, rgb = scanner.capture_frame()
    assert depth is not None or rgb is not None
    print("  ✓ Frame capture working")

    # Test servo controller (mock)
    servo = ServoController()
    print("  ✓ ServoController instantiated")

except Exception as e:
    print(f"  ✗ Error: {e}")
    sys.exit(1)

print()

# Test 5: 3D Reconstructor
print("[5/7] Testing kinect_3d_reconstructor module...")
if o3d:
    try:
        from kinect_3d_reconstructor import (
            Kinect3DReconstructor,
            KinectDepthToXYZ,
            RECONSTRUCTION_PRESETS
        )

        # Test presets
        assert 'low' in RECONSTRUCTION_PRESETS
        assert 'medium' in RECONSTRUCTION_PRESETS
        print("  ✓ Reconstruction presets loaded")

        # Test instantiation
        reconstructor = Kinect3DReconstructor(quality='low')
        print("  ✓ Kinect3DReconstructor instantiated")

        # Test depth to XYZ conversion
        test_depth = np.random.randint(700, 2500, (480, 640), dtype=np.uint16)
        points = KinectDepthToXYZ.to_xyz(test_depth)
        assert points.shape[1] == 3
        print("  ✓ Depth to XYZ conversion working")

    except Exception as e:
        print(f"  ✗ Error: {e}")
        sys.exit(1)
else:
    print("  ! Open3D not installed, skipping reconstruction tests")

print()

# Test 6: Storage
print("[6/7] Checking storage...")
scans_dir = Path('./scans')
try:
    scans_dir.mkdir(exist_ok=True)
    test_file = scans_dir / ".test"
    test_file.write_text("test")
    test_file.unlink()
    print(f"  ✓ Storage writable: {scans_dir.absolute()}")
except Exception as e:
    print(f"  ✗ Storage error: {e}")
    sys.exit(1)

print()

# Test 7: MQTT
print("[7/7] Testing MQTT connectivity...")
try:
    client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION1)
    client.connect("localhost", 1883, keepalive=1)
    client.disconnect()
    print("  ✓ MQTT broker accessible (localhost:1883)")
except Exception as e:
    print(f"  ! MQTT broker not accessible: {e}")
    print("    (This is OK for standalone mode)")

print()
print("=" * 60)
print("✓ System validation complete!")
print("=" * 60)
print()

# Summary
print("READY TO RUN:")
print()
if has_freenect:
    print("Option 1: REAL HARDWARE (Kinect connected)")
    print("  python3 scanner_ui.py")
    print()
else:
    print("Option 1: MOCK MODE (no Kinect)")
    print("  python3 scanner_ui.py")
    print("  (will generate realistic simulated depth data)")
    print()

print("Option 2: COMMAND-LINE TEST (quick)")
print("  python3 -c \"")
print("from kinect_scanner import KinectScanner")
print("scanner = KinectScanner(quality='low', mode='standalone')")
print("frames, meta = scanner.scan_360(turntable_steps=12)")
print("print(f'Captured {len(frames)} frames')")
print("  \"")
print()

if o3d:
    print("Option 3: RECONSTRUCT TEST MESH")
    print("  python3 test_reconstruction.py")
    print()

print("NEXT STEPS:")
print("  1. Run one of the options above")
print("  2. Check ./scans/ for output files")
print("  3. Review KINECT_SCANNER_README.md for full setup")
print()

# Optional: Run quick capture test
print("=" * 60)
response = input("Run quick 10-frame capture test now? (y/n): ")
if response.lower() == 'y':
    print()
    print("Starting quick test...")
    try:
        scanner = KinectScanner(quality='low', mode='standalone')
        print("Capturing 10 frames...")

        frames_captured = 0
        for i in range(10):
            depth, rgb = scanner.capture_frame()
            if depth is not None:
                frames_captured += 1
            print(f"  Frame {i+1}/10 - Captured: {frames_captured}")
            time.sleep(0.1)

        print()
        print(f"✓ Test complete: {frames_captured}/10 frames captured")
        print()

    except Exception as e:
        print(f"✗ Test failed: {e}")

print("=" * 60)

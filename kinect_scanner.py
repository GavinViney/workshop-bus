#!/usr/bin/env python3
"""
Kinect v1 3D Scanner for Pi 4
Portable depth capture + turntable control + quality presets

Modes:
- Standalone: Capture + mesh locally
- Hybrid: Capture on Pi, reconstruct on desktop via MQTT
- Workshop: Gesture-triggered via Workshop Bus

Quality presets adjustable via UI slider
"""

import sys
import json
import time
import threading
from pathlib import Path
from dataclasses import dataclass, asdict
from datetime import datetime
from typing import Optional, Tuple
import numpy as np

sys.path.insert(0, "/usr/local/lib/python3.12/dist-packages")

try:
    import freenect_ctypes
except ImportError:
    freenect_ctypes = None
    print("WARNING: libfreenect not available - mock mode only")

try:
    import RPi.GPIO as GPIO
except ImportError:
    GPIO = None


@dataclass
class QualityPreset:
    """Quality configuration for scanning"""
    name: str
    depth_scale: float  # 1.0 = 640x480, 0.5 = 320x240
    capture_fps: int
    reconstruction_time_sec: int
    description: str


# Quality presets
QUALITY_PRESETS = {
    'low': QualityPreset(
        name='low',
        depth_scale=0.5,
        capture_fps=10,
        reconstruction_time_sec=5,
        description='Quick portable scans (5s), lightweight mesh'
    ),
    'medium': QualityPreset(
        name='medium',
        depth_scale=1.0,
        capture_fps=30,
        reconstruction_time_sec=30,
        description='Balanced quality and speed (30s)'
    ),
    'high': QualityPreset(
        name='high',
        depth_scale=1.0,
        capture_fps=30,
        reconstruction_time_sec=120,
        description='High quality archive scans (2min), detailed mesh'
    ),
}


@dataclass
class ScanMetadata:
    """Metadata for a 3D scan"""
    scan_id: str
    timestamp: float
    quality: str
    mode: str  # 'standalone', 'hybrid', 'workshop'
    duration_sec: float
    frame_count: int
    turntable_steps: int
    depth_min: float
    depth_max: float
    file_size_bytes: int


class ServoController:
    """Control turntable servo motor via GPIO PWM"""

    def __init__(self, gpio_pin: int = 17, frequency: int = 50):
        self.pin = gpio_pin
        self.frequency = frequency
        self.pwm = None
        self.current_angle = 0
        self._setup()

    def _setup(self):
        """Initialize GPIO and PWM"""
        if not GPIO:
            print("WARNING: RPi.GPIO not available - servo control disabled")
            return

        try:
            GPIO.setmode(GPIO.BCM)
            GPIO.setup(self.pin, GPIO.OUT)
            self.pwm = GPIO.PWM(self.pin, self.frequency)
            self.pwm.start(0)
            print(f"Servo initialized on GPIO {self.pin}")
        except Exception as e:
            print(f"Servo init error: {e}")
            self.pwm = None

    def set_angle(self, angle: float):
        """Set servo angle (0-180 degrees)"""
        if not self.pwm:
            return

        # Convert angle to PWM duty cycle
        # Standard servo: 1ms (5%) = 0°, 1.5ms (7.5%) = 90°, 2ms (10%) = 180°
        duty = 5 + (angle / 180) * 5
        self.pwm.ChangeDutyCycle(duty)
        self.current_angle = angle

    def rotate_360(self, steps: int = 36, step_delay: float = 1.0):
        """Rotate full 360 degrees in steps"""
        angle_per_step = 360 / steps
        for i in range(steps):
            angle = (i * angle_per_step) % 360
            self.set_angle(angle)
            time.sleep(step_delay)

    def cleanup(self):
        """Clean up GPIO"""
        if self.pwm:
            self.pwm.stop()
        if GPIO:
            GPIO.cleanup()


class KinectScanner:
    """Kinect v1 depth capture engine"""

    def __init__(self, quality: str = 'medium', mode: str = 'standalone'):
        self.quality = QUALITY_PRESETS.get(quality, QUALITY_PRESETS['medium'])
        self.mode = mode
        self.running = False
        self.frames = []
        self.servo = ServoController()
        self.metadata = None

    def capture_frame(self) -> Tuple[Optional[np.ndarray], Optional[np.ndarray]]:
        """Capture single depth + RGB frame"""
        if freenect_ctypes is None:
            # Mock mode
            return self._capture_mock()
        else:
            return self._capture_real()

    def _capture_real(self) -> Tuple[Optional[np.ndarray], Optional[np.ndarray]]:
        """Capture from real Kinect hardware"""
        try:
            import ctypes

            depth_ptr = ctypes.POINTER(ctypes.c_void_p)()
            rgb_ptr = ctypes.POINTER(ctypes.c_void_p)()

            ret_depth = freenect_ctypes.freenect_sync_get_depth(
                ctypes.byref(depth_ptr), 0, 0
            )
            ret_rgb = freenect_ctypes.freenect_sync_get_video(
                ctypes.byref(rgb_ptr), 0, 0
            )

            if ret_depth == 0:
                depth = np.ctypes.as_array(
                    ctypes.cast(depth_ptr, ctypes.POINTER(ctypes.c_uint16 * (640 * 480))).contents
                ).reshape(480, 640)
            else:
                depth = None

            if ret_rgb == 0:
                rgb = np.ctypes.as_array(
                    ctypes.cast(rgb_ptr, ctypes.POINTER(ctypes.c_uint8 * (640 * 480 * 3))).contents
                ).reshape(480, 640, 3)
            else:
                rgb = None

            return depth, rgb

        except Exception as e:
            print(f"Real capture error: {e}")
            return None, None

    def _capture_mock(self) -> Tuple[np.ndarray, np.ndarray]:
        """Generate realistic mock depth + RGB"""
        depth = np.random.randint(700, 2500, (480, 640), dtype=np.uint16)
        rgb = np.random.randint(50, 200, (480, 640, 3), dtype=np.uint8)

        # Add person-like blob
        cy, cx = 240, 320
        y, x = np.ogrid[:480, :640]
        mask = ((x - cx) ** 2 / 60 ** 2 + (y - cy) ** 2 / 100 ** 2) <= 1
        depth[mask] = np.random.randint(800, 950, dtype=np.uint16)
        rgb[mask] = [200, 150, 100]

        return depth, rgb

    def scan_360(self, turntable_steps: int = 36, quality: Optional[str] = None):
        """Capture 360-degree scan with turntable"""
        if quality:
            self.quality = QUALITY_PRESETS.get(quality, self.quality)

        preset = self.quality
        self.frames = []
        self.running = True

        start_time = time.time()
        angle_per_step = 360 / turntable_steps
        frame_interval = 1.0 / preset.capture_fps

        print(f"Starting 360° scan ({turntable_steps} steps, {preset.name} quality)")

        for step in range(turntable_steps):
            if not self.running:
                break

            # Rotate turntable
            angle = (step * angle_per_step) % 360
            self.servo.set_angle(angle)

            # Capture frames for this step
            step_start = time.time()
            step_frames = 0

            while (time.time() - step_start) < 1.0:  # 1 second per turntable position
                depth, rgb = self.capture_frame()

                if depth is not None:
                    # Scale depth if needed
                    if preset.depth_scale < 1.0:
                        h, w = int(480 * preset.depth_scale), int(640 * preset.depth_scale)
                        depth = depth[::int(1/preset.depth_scale), ::int(1/preset.depth_scale)]

                    self.frames.append({
                        'depth': depth,
                        'rgb': rgb,
                        'timestamp': time.time(),
                        'step': step,
                        'angle': angle
                    })
                    step_frames += 1

                time.sleep(frame_interval)

            print(f"Step {step+1}/{turntable_steps}: {step_frames} frames @ {angle:.1f}°")

        duration = time.time() - start_time

        # Create metadata
        all_depths = [f['depth'] for f in self.frames if f['depth'] is not None]
        depth_min = min(d.min() for d in all_depths) if all_depths else 0
        depth_max = max(d.max() for d in all_depths) if all_depths else 0

        self.metadata = ScanMetadata(
            scan_id=datetime.now().strftime('%Y%m%d_%H%M%S'),
            timestamp=time.time(),
            quality=preset.name,
            mode=self.mode,
            duration_sec=duration,
            frame_count=len(self.frames),
            turntable_steps=turntable_steps,
            depth_min=float(depth_min),
            depth_max=float(depth_max),
            file_size_bytes=0
        )

        self.running = False
        print(f"Scan complete: {len(self.frames)} frames in {duration:.1f}s")

        return self.frames, self.metadata

    def save_scan(self, output_dir: str = './scans') -> str:
        """Save raw depth frames to disk"""
        output_path = Path(output_dir)
        output_path.mkdir(parents=True, exist_ok=True)

        if not self.frames or not self.metadata:
            print("No scan data to save")
            return None

        # Save frames as numpy
        scan_file = output_path / f"scan_{self.metadata.scan_id}_{self.metadata.quality}_frames.npz"
        frame_data = {
            f"frame_{i}": frame['depth']
            for i, frame in enumerate(self.frames)
        }
        np.savez(scan_file, **frame_data)

        # Save metadata
        meta_file = output_path / f"scan_{self.metadata.scan_id}_metadata.json"
        with open(meta_file, 'w') as f:
            json.dump(asdict(self.metadata), f, indent=2)

        print(f"Scan saved to {scan_file}")
        return str(scan_file)

    def stop(self):
        """Stop scanning"""
        self.running = False
        self.servo.cleanup()


if __name__ == '__main__':
    # Test: Quick scan in standalone mode
    scanner = KinectScanner(quality='low', mode='standalone')
    frames, metadata = scanner.scan_360(turntable_steps=12, quality='low')
    scanner.save_scan()
    print(f"Captured {len(frames)} frames")

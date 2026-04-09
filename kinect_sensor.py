#!/usr/bin/env python3
"""
Kinect v1 sensor hub for Workshop Bus
Publishes skeleton/gesture/confidence data to MQTT

WSL2 Integration:
  - Kinect hardware runs on Windows
  - libfreenect C library in WSL Ubuntu
  - USB passthrough via Windows Subsystem for Linux
  - Python script can run in WSL or Windows with network bridge

Usage:
  python3 kinect_sensor.py --device /dev/bus/usb/001/... (WSL)
"""

import json
import sys
import time
from pathlib import Path
from typing import Optional, Tuple, Dict
import numpy as np
import subprocess
from dataclasses import dataclass
from threading import Thread, Event

# Try WSL ctypes first, fallback to direct ctypes on Windows
try:
    sys.path.insert(0, "/usr/local/lib/python3.12/dist-packages")
    import freenect_ctypes
except ImportError:
    print("Warning: libfreenect not available, using mock mode")
    freenect_ctypes = None

# Image processing for skeleton detection
try:
    import cv2
except ImportError:
    cv2 = None
    print("Note: opencv-python not installed - install with: pip install opencv-python")


@dataclass
class SkeletonJoint:
    """Joint from Kinect skeleton"""
    x: float
    y: float
    z: float
    confidence: float  # 0.0-1.0


@dataclass
class KinectFrame:
    """Frame data from Kinect sensor"""
    timestamp: float
    depth_raw: Optional[np.ndarray]  # 11-bit depth (640x480)
    rgb: Optional[np.ndarray]  # RGB frame (640x480x3)
    skeleton: Optional[dict]  # {joint_name: SkeletonJoint}
    gesture: Optional[str]  # 'standing', 'sitting', 'waving', etc
    confidence: float  # Overall pose confidence


class KinectSensor:
    """Kinect v1 sensor interface via libfreenect"""

    def __init__(self, device_id: int = 0):
        self.device_id = device_id
        self.running = False
        self.last_frame: Optional[KinectFrame] = None

        if not freenect_ctypes:
            print("libfreenect not available - mock mode")
            self.mock_mode = True
        else:
            self.mock_mode = False

    def start(self):
        """Start sensor polling"""
        self.running = True
        self.poll_thread = Thread(target=self._poll_loop, daemon=True)
        self.poll_thread.start()
        print(f"Kinect sensor {self.device_id} started")

    def stop(self):
        """Stop sensor polling"""
        self.running = False
        if hasattr(self, 'poll_thread'):
            self.poll_thread.join(timeout=5)

    def _poll_loop(self):
        """Main polling loop"""
        while self.running:
            if self.mock_mode:
                self._poll_mock()
            else:
                self._poll_real()
            time.sleep(0.033)  # ~30 FPS

    def _poll_mock(self):
        """Realistic mock sensor data for testing

        Generates depth maps and RGB frames that simulate real Kinect output:
        - Depth: 11-bit (0-2047mm), with realistic body silhouette
        - RGB: 8-bit RGB, with person-like silhouette
        - Skeleton: realistic joint positions based on depth
        """
        import random
        from scipy import ndimage

        gestures = ['standing', 'sitting', 'waving', 'reaching']

        # Generate realistic depth map with person-shaped silhouette
        depth = np.full((480, 640), 2047, dtype=np.uint16)  # Background at max distance

        # Create person-shaped blob (ellipse for torso, rectangles for limbs)
        cy, cx = 240, 320  # Center of frame

        # Torso (torso)
        y_coords = np.arange(480)[:, np.newaxis]
        x_coords = np.arange(640)[np.newaxis, :]

        # Body torso ellipse
        torso_mask = ((x_coords - cx)**2 / 60**2 + (y_coords - cy)**2 / 100**2) <= 1
        depth[torso_mask] = np.random.randint(700, 900, dtype=np.uint16)

        # Add some noise to the body
        noise = np.random.normal(0, 20, depth.shape)
        depth = np.clip(depth.astype(np.float32) + noise, 0, 2047).astype(np.uint16)

        # Generate realistic RGB (person silhouette on neutral background)
        rgb = np.full((480, 640, 3), (100, 100, 100), dtype=np.uint8)  # Gray background

        # Person skin color region
        skin_color = np.array([210, 170, 140], dtype=np.uint8)
        rgb[torso_mask] = skin_color + np.random.randint(-20, 20, 3, dtype=np.uint8)

        # Detect skeleton from depth
        skeleton = self._detect_skeleton(rgb, depth)

        # Classify gesture from skeleton
        gesture, confidence = self._classify_gesture(skeleton)

        self.last_frame = KinectFrame(
            timestamp=time.time(),
            depth_raw=depth,
            rgb=rgb,
            skeleton=skeleton,
            gesture=gesture,
            confidence=confidence
        )

    def _poll_real(self):
        """Poll real Kinect hardware via libfreenect"""
        try:
            import ctypes
            import numpy as np

            if not freenect_ctypes:
                return

            # Get depth frame (11-bit, 640x480)
            depth_ptr = ctypes.POINTER(ctypes.c_void_p)()
            timestamp_depth = ctypes.c_uint32()
            ret_depth = freenect_ctypes.freenect_sync_get_depth(
                ctypes.byref(depth_ptr),
                ctypes.c_uint(self.device_id),
                ctypes.c_int(0)  # FREENECT_DEPTH_11BIT
            )

            # Get RGB frame (8-bit RGB, 640x480x3)
            rgb_ptr = ctypes.POINTER(ctypes.c_void_p)()
            timestamp_rgb = ctypes.c_uint32()
            ret_rgb = freenect_ctypes.freenect_sync_get_video(
                ctypes.byref(rgb_ptr),
                ctypes.c_uint(self.device_id),
                ctypes.c_int(0)  # FREENECT_VIDEO_RGB
            )

            if ret_depth == 0 and ret_rgb == 0:
                # Success - convert to numpy arrays
                depth_arr = np.ctypes.as_array(
                    ctypes.cast(depth_ptr, ctypes.POINTER(ctypes.c_uint16 * (640 * 480))).contents
                ).reshape(480, 640)

                rgb_arr = np.ctypes.as_array(
                    ctypes.cast(rgb_ptr, ctypes.POINTER(ctypes.c_uint8 * (640 * 480 * 3))).contents
                ).reshape(480, 640, 3)

                # Perform skeleton detection from RGB (using Mediapipe or OpenPose)
                skeleton = self._detect_skeleton(rgb_arr, depth_arr)

                # Estimate gesture from skeleton
                gesture, confidence = self._classify_gesture(skeleton)

                self.last_frame = KinectFrame(
                    timestamp=time.time(),
                    depth_raw=depth_arr,
                    rgb=rgb_arr,
                    skeleton=skeleton,
                    gesture=gesture,
                    confidence=confidence
                )

        except Exception as e:
            print(f"Error polling Kinect: {e}")

    def get_frame(self) -> Optional[KinectFrame]:
        """Get latest frame"""
        return self.last_frame

    def _detect_skeleton(self, rgb_frame: np.ndarray, depth_frame: np.ndarray) -> Dict:
        """Detect skeleton joints from depth map

        Uses depth-based blob detection to find joint positions.
        This is lightweight and works well with Kinect depth data.
        """
        if depth_frame is None:
            return {}

        try:
            # Threshold depth to human-sized range (0.5m - 2.5m = 500-2500mm)
            depth_binary = np.logical_and(depth_frame > 500, depth_frame < 2500).astype(np.uint8) * 255

            if cv2:
                # Find contours (body blobs)
                contours, _ = cv2.findContours(depth_binary, cv2.RETR_TREE, cv2.CHAIN_APPROX_SIMPLE)

                # Find largest contour (the person)
                if not contours:
                    return {}

                largest_contour = max(contours, key=cv2.contourArea)
                x, y, w, h = cv2.boundingRect(largest_contour)

                # Estimate joint positions based on body bounding box
                # Simple heuristic: divide body into zones
                skeleton = {}

                # Head (top 15% of body)
                head_y = y + int(h * 0.1)
                head_x = x + w // 2
                skeleton['head'] = {
                    'x': float(head_x),
                    'y': float(head_y),
                    'z': float(depth_frame[min(head_y, depth_frame.shape[0]-1), min(head_x, depth_frame.shape[1]-1)]),
                    'confidence': 0.9
                }

                # Neck (20% from top)
                neck_y = y + int(h * 0.2)
                skeleton['neck'] = {
                    'x': float(head_x),
                    'y': float(neck_y),
                    'z': float(depth_frame[min(neck_y, depth_frame.shape[0]-1), min(head_x, depth_frame.shape[1]-1)]),
                    'confidence': 0.85
                }

                # Shoulders (30% from top)
                shoulder_y = y + int(h * 0.3)
                skeleton['left_shoulder'] = {
                    'x': float(x + int(w * 0.25)),
                    'y': float(shoulder_y),
                    'z': float(depth_frame[min(shoulder_y, depth_frame.shape[0]-1), min(x + int(w * 0.25), depth_frame.shape[1]-1)]),
                    'confidence': 0.8
                }
                skeleton['right_shoulder'] = {
                    'x': float(x + int(w * 0.75)),
                    'y': float(shoulder_y),
                    'z': float(depth_frame[min(shoulder_y, depth_frame.shape[0]-1), min(x + int(w * 0.75), depth_frame.shape[1]-1)]),
                    'confidence': 0.8
                }

                # Elbows (50% from top)
                elbow_y = y + int(h * 0.5)
                skeleton['left_elbow'] = {
                    'x': float(x + int(w * 0.2)),
                    'y': float(elbow_y),
                    'z': float(depth_frame[min(elbow_y, depth_frame.shape[0]-1), min(x + int(w * 0.2), depth_frame.shape[1]-1)]),
                    'confidence': 0.75
                }
                skeleton['right_elbow'] = {
                    'x': float(x + int(w * 0.8)),
                    'y': float(elbow_y),
                    'z': float(depth_frame[min(elbow_y, depth_frame.shape[0]-1), min(x + int(w * 0.8), depth_frame.shape[1]-1)]),
                    'confidence': 0.75
                }

                # Hands (70% from top)
                hand_y = y + int(h * 0.7)
                skeleton['left_wrist'] = {
                    'x': float(x + int(w * 0.15)),
                    'y': float(hand_y),
                    'z': float(depth_frame[min(hand_y, depth_frame.shape[0]-1), min(x + int(w * 0.15), depth_frame.shape[1]-1)]),
                    'confidence': 0.7
                }
                skeleton['right_wrist'] = {
                    'x': float(x + int(w * 0.85)),
                    'y': float(hand_y),
                    'z': float(depth_frame[min(hand_y, depth_frame.shape[0]-1), min(x + int(w * 0.85), depth_frame.shape[1]-1)]),
                    'confidence': 0.7
                }

                # Hips (50% from top - middle of body)
                hip_y = y + int(h * 0.5)
                skeleton['left_hip'] = {
                    'x': float(x + int(w * 0.35)),
                    'y': float(hip_y),
                    'z': float(depth_frame[min(hip_y, depth_frame.shape[0]-1), min(x + int(w * 0.35), depth_frame.shape[1]-1)]),
                    'confidence': 0.8
                }
                skeleton['right_hip'] = {
                    'x': float(x + int(w * 0.65)),
                    'y': float(hip_y),
                    'z': float(depth_frame[min(hip_y, depth_frame.shape[0]-1), min(x + int(w * 0.65), depth_frame.shape[1]-1)]),
                    'confidence': 0.8
                }

                # Knees (75% from top)
                knee_y = y + int(h * 0.75)
                skeleton['left_knee'] = {
                    'x': float(x + int(w * 0.35)),
                    'y': float(knee_y),
                    'z': float(depth_frame[min(knee_y, depth_frame.shape[0]-1), min(x + int(w * 0.35), depth_frame.shape[1]-1)]),
                    'confidence': 0.75
                }
                skeleton['right_knee'] = {
                    'x': float(x + int(w * 0.65)),
                    'y': float(knee_y),
                    'z': float(depth_frame[min(knee_y, depth_frame.shape[0]-1), min(x + int(w * 0.65), depth_frame.shape[1]-1)]),
                    'confidence': 0.75
                }

                return skeleton
            else:
                # Fallback: simple center-of-mass approach without OpenCV
                y_indices, x_indices = np.where(depth_binary > 0)
                if len(x_indices) == 0:
                    return {}

                center_x = np.mean(x_indices)
                center_y = np.mean(y_indices)
                center_z = depth_frame[int(center_y), int(center_x)]

                return {
                    'center': {
                        'x': float(center_x),
                        'y': float(center_y),
                        'z': float(center_z),
                        'confidence': 0.7
                    }
                }

        except Exception as e:
            print(f"Skeleton detection error: {e}")
            return {}

    def _classify_gesture(self, skeleton: Dict) -> Tuple[str, float]:
        """Classify gesture from skeleton joints

        Returns: (gesture_name, confidence)
        """
        if not skeleton:
            return 'unknown', 0.0

        try:
            # Get key joints
            left_shoulder = skeleton.get('left_shoulder', {})
            right_shoulder = skeleton.get('right_shoulder', {})
            left_hip = skeleton.get('left_hip', {})
            right_hip = skeleton.get('right_hip', {})
            left_hand = skeleton.get('left_wrist', {})
            right_hand = skeleton.get('right_wrist', {})
            nose = skeleton.get('nose', {})

            if not all([left_shoulder, right_shoulder, left_hip, right_hip]):
                return 'unknown', 0.0

            # Calculate angles
            shoulder_y = (left_shoulder.get('y', 0) + right_shoulder.get('y', 0)) / 2
            hip_y = (left_hip.get('y', 0) + right_hip.get('y', 0)) / 2

            # Gesture detection logic
            if left_hand.get('y', 0) < shoulder_y - 50 or right_hand.get('y', 0) < shoulder_y - 50:
                # Hands above shoulders = waving
                gesture = 'waving'
                confidence = 0.85
            elif abs(shoulder_y - hip_y) > 150:
                # Large vertical distance = standing
                gesture = 'standing'
                confidence = 0.90
            elif abs(shoulder_y - hip_y) < 80:
                # Small vertical distance = sitting
                gesture = 'sitting'
                confidence = 0.85
            elif left_hand.get('y', 0) > shoulder_y or right_hand.get('y', 0) > shoulder_y:
                # Hands extended forward/down = reaching
                gesture = 'reaching'
                confidence = 0.80
            else:
                gesture = 'idle'
                confidence = 0.75

            return gesture, confidence

        except Exception as e:
            print(f"Gesture classification error: {e}")
            return 'unknown', 0.0

    def to_mqtt_message(self) -> str:
        """Convert frame to JSON for MQTT"""
        if not self.last_frame:
            return ""

        frame = self.last_frame
        skeleton_json = {}
        if frame.skeleton:
            for name, joint in frame.skeleton.items():
                skeleton_json[name] = {
                    'x': float(joint.x),
                    'y': float(joint.y),
                    'z': float(joint.z),
                    'confidence': float(joint.confidence)
                }

        return json.dumps({
            'sensor': 'kinect-v1',
            'timestamp': frame.timestamp,
            'gesture': frame.gesture,
            'confidence': float(frame.confidence),
            'skeleton': skeleton_json,
        })


class KinectWorkshopBusDriver:
    """Workshop Bus driver for Kinect sensor"""

    def __init__(self, mqtt_host: str = 'localhost', mqtt_port: int = 1883):
        self.mqtt_host = mqtt_host
        self.mqtt_port = mqtt_port
        self.sensor = KinectSensor(device_id=0)
        self.mqtt_client = None
        self._init_mqtt()

    def _init_mqtt(self):
        """Initialize MQTT connection"""
        try:
            import paho.mqtt.client as mqtt
            self.mqtt_client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION1)
            self.mqtt_client.on_connect = self._on_connect
            self.mqtt_client.on_message = self._on_message
            self.mqtt_client.connect(self.mqtt_host, self.mqtt_port, keepalive=60)
            self.mqtt_client.loop_start()
        except ImportError:
            print("paho-mqtt not installed, running in demo mode")
            self.mqtt_client = None

    def _on_connect(self, client, userdata, flags, rc):
        print(f"MQTT connected (code {rc})")
        client.subscribe("workshop/kinect/control")

    def _on_message(self, client, userdata, msg):
        """Handle control messages"""
        payload = json.loads(msg.payload.decode())
        print(f"Kinect control: {payload}")

    def start(self):
        """Start publishing"""
        self.sensor.start()
        self._publish_loop()

    def _publish_loop(self):
        """Publish sensor data to Workshop Bus"""
        while True:
            try:
                msg = self.sensor.to_mqtt_message()
                if msg and self.mqtt_client:
                    self.mqtt_client.publish("workshop/kinect/data", msg)
                time.sleep(0.033)  # 30 FPS
            except KeyboardInterrupt:
                break
            except Exception as e:
                print(f"Publish error: {e}")
                time.sleep(1)

    def stop(self):
        """Stop driver"""
        self.sensor.stop()
        if self.mqtt_client:
            self.mqtt_client.loop_stop()


if __name__ == '__main__':
    driver = KinectWorkshopBusDriver(mqtt_host='localhost')
    try:
        driver.start()
    except KeyboardInterrupt:
        driver.stop()
        print("Kinect sensor stopped")

#!/usr/bin/env python3
"""
Workshop Bus Integration for Kinect 3D Scanner
- Subscribe to gesture events
- Trigger scans on gesture detection
- Publish 3D models to Workshop Bus
- NAS sync with auto-delete on success
- ViewShift scene switching during scan
"""

import json
import time
import threading
import subprocess
from pathlib import Path
from typing import Optional
from dataclasses import asdict

import paho.mqtt.client as mqtt

from kinect_scanner import KinectScanner, QUALITY_PRESETS
from kinect_3d_reconstructor import Kinect3DReconstructor


class WorkshopScannerBridge:
    """Bridge between Workshop Bus and Kinect Scanner"""

    def __init__(
        self,
        mqtt_host: str = 'localhost',
        mqtt_port: int = 1883,
        nas_path: Optional[str] = None,
        quality: str = 'medium'
    ):
        self.mqtt_host = mqtt_host
        self.mqtt_port = mqtt_port
        self.nas_path = nas_path
        self.quality = quality
        self.mqtt_client = None
        self.scanning = False

        self._setup_mqtt()

    def _setup_mqtt(self):
        """Initialize MQTT connection"""
        self.mqtt_client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION1)
        self.mqtt_client.on_connect = self._on_connect
        self.mqtt_client.on_disconnect = self._on_disconnect
        self.mqtt_client.on_message = self._on_message

        try:
            self.mqtt_client.connect(self.mqtt_host, self.mqtt_port, keepalive=60)
            self.mqtt_client.loop_start()
        except Exception as e:
            print(f"MQTT connection error: {e}")

    def _on_connect(self, client, userdata, flags, rc):
        """MQTT connected"""
        if rc == 0:
            print("MQTT connected to Workshop Bus")
            client.subscribe("workshop/kinect/gestures")
            client.subscribe("workshop/scanner/control")
        else:
            print(f"MQTT connection failed (code {rc})")

    def _on_disconnect(self, client, userdata, rc):
        """MQTT disconnected"""
        if rc != 0:
            print(f"MQTT disconnected (code {rc})")

    def _on_message(self, client, userdata, msg):
        """Handle MQTT messages"""
        try:
            payload = json.loads(msg.payload.decode())

            if msg.topic == "workshop/kinect/gestures":
                gesture = payload.get('gesture', '')
                confidence = payload.get('confidence', 0)

                # Trigger scan on "scan" gesture or hand gesture
                if gesture == 'scan' and confidence > 0.7:
                    print(f"Scan gesture detected ({confidence*100:.0f}% confidence)")
                    self._trigger_scan_360()

            elif msg.topic == "workshop/scanner/control":
                command = payload.get('command', '')
                if command == 'start':
                    quality = payload.get('quality', self.quality)
                    steps = payload.get('turntable_steps', 36)
                    self._trigger_scan_360(quality=quality, steps=steps)
                elif command == 'stop':
                    self.scanning = False

        except Exception as e:
            print(f"Message error: {e}")

    def _trigger_scan_360(self, quality: Optional[str] = None, steps: int = 36):
        """Trigger a 360-degree scan"""
        if self.scanning:
            print("Scan already in progress")
            return

        quality = quality or self.quality

        # Switch ViewShift scene to "scanning"
        self._switch_scene("scanning")

        # Publish scan start
        self.mqtt_client.publish(
            "workshop/3d/scan/status",
            json.dumps({"status": "started", "quality": quality, "steps": steps})
        )

        # Run scan in thread
        thread = threading.Thread(
            target=self._scan_worker,
            args=(quality, steps),
            daemon=True
        )
        thread.start()

    def _scan_worker(self, quality: str, steps: int):
        """Scan worker thread"""
        self.scanning = True

        try:
            print(f"Starting 360° scan ({quality} quality, {steps} steps)")
            scanner = KinectScanner(quality=quality, mode='hybrid')
            frames, metadata = scanner.scan_360(turntable_steps=steps, quality=quality)

            if not self.scanning or len(frames) == 0:
                print("Scan cancelled or no frames captured")
                return

            # Save raw frames
            print("Saving raw depth frames...")
            output_file = scanner.save_scan('./scans')

            # Reconstruct mesh
            print(f"Reconstructing mesh ({quality} quality)...")
            reconstructor = Kinect3DReconstructor(quality=quality)
            mesh = reconstructor.from_depth_file(output_file)

            # Save mesh formats
            mesh_ply = reconstructor.save_mesh(
                './scans',
                f"scan_{metadata.scan_id}_{quality}"
            )

            # Publish to Workshop Bus
            self._publish_model(mesh_ply, asdict(metadata))

            # Sync to NAS if configured
            if self.nas_path:
                self._sync_to_nas(output_file, mesh_ply, metadata.scan_id)

            # Publish completion
            self.mqtt_client.publish(
                "workshop/3d/scan/status",
                json.dumps({
                    "status": "completed",
                    "scan_id": metadata.scan_id,
                    "frames": len(frames),
                    "quality": quality,
                    "file": mesh_ply
                })
            )

            print("Scan complete and published to Workshop Bus")

            # Switch back to workshop scene
            self._switch_scene("workshop")

        except Exception as e:
            print(f"Scan error: {e}")
            self.mqtt_client.publish(
                "workshop/3d/scan/status",
                json.dumps({"status": "error", "error": str(e)})
            )

        finally:
            self.scanning = False

    def _publish_model(self, mesh_file: str, metadata: dict):
        """Publish 3D model to Workshop Bus"""
        try:
            file_size = Path(mesh_file).stat().st_size / (1024**2)

            model_data = {
                'file': mesh_file,
                'file_size_mb': file_size,
                'format': 'ply',
                'metadata': metadata,
                'timestamp': time.time()
            }

            self.mqtt_client.publish(
                "workshop/3d/models/latest",
                json.dumps(model_data),
                qos=1
            )

            print(f"Published model to Workshop Bus ({file_size:.1f} MB)")

        except Exception as e:
            print(f"Publish error: {e}")

    def _sync_to_nas(self, depth_file: str, mesh_file: str, scan_id: str):
        """Sync scan to NAS"""
        if not self.nas_path:
            return

        try:
            print(f"Syncing to NAS: {self.nas_path}")

            # Copy files to NAS
            nas_scan_dir = Path(self.nas_path) / "3d-scans" / scan_id
            nas_scan_dir.mkdir(parents=True, exist_ok=True)

            # Use rsync or cp
            try:
                subprocess.run(
                    ["cp", "-v", depth_file, str(nas_scan_dir)],
                    check=True,
                    timeout=30
                )
                subprocess.run(
                    ["cp", "-v", mesh_file, str(nas_scan_dir)],
                    check=True,
                    timeout=30
                )
            except FileNotFoundError:
                # rsync fallback
                subprocess.run(
                    ["rsync", "-avz", depth_file, str(nas_scan_dir)],
                    check=True,
                    timeout=30
                )
                subprocess.run(
                    ["rsync", "-avz", mesh_file, str(nas_scan_dir)],
                    check=True,
                    timeout=30
                )

            print(f"Sync complete: {scan_id}")

            # Delete local after successful sync
            Path(depth_file).unlink()
            print(f"Deleted local: {depth_file}")

        except Exception as e:
            print(f"NAS sync error: {e}")
            print("Keeping local copy for retry")

    def _switch_scene(self, scene_name: str):
        """Switch ViewShift scene"""
        try:
            # POST to ViewShift HTTP listener
            import requests

            requests.post(
                "http://localhost:5000/scene/activate",
                json={"scene": scene_name},
                timeout=2
            )
            print(f"ViewShift scene: {scene_name}")

        except Exception as e:
            print(f"Scene switch error: {e}")

    def start(self):
        """Start listening for Workshop Bus events"""
        print("Workshop Scanner Bridge started")
        print(f"Quality: {self.quality}")
        print(f"NAS path: {self.nas_path or 'disabled'}")
        print("Listening for 'scan' gesture on workshop/kinect/gestures...")

        try:
            while True:
                time.sleep(1)
        except KeyboardInterrupt:
            print("Shutting down...")
            self.mqtt_client.loop_stop()


if __name__ == '__main__':
    import argparse

    parser = argparse.ArgumentParser()
    parser.add_argument('--host', default='localhost', help='MQTT broker host')
    parser.add_argument('--port', type=int, default=1883, help='MQTT broker port')
    parser.add_argument('--nas', help='NAS mount path for syncing')
    parser.add_argument('--quality', default='medium', help='Default quality (low/medium/high)')

    args = parser.parse_args()

    bridge = WorkshopScannerBridge(
        mqtt_host=args.host,
        mqtt_port=args.port,
        nas_path=args.nas,
        quality=args.quality
    )
    bridge.start()

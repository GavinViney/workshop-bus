#!/usr/bin/env python3
"""
Kinect Debug Visualizer
Real-time skeleton, gesture, and depth visualization

Subscribes to Workshop Bus MQTT: workshop/kinect/data
Displays live joint positions, gesture classification, confidence levels
"""

import customtkinter as ctk
import tkinter as tk
from tkinter import messagebox
import json
import time
from threading import Thread
from collections import deque
from datetime import datetime
import math

try:
    import paho.mqtt.client as mqtt
except ImportError:
    mqtt = None


class SkeletonCanvas(ctk.CTkCanvas):
    """Canvas for drawing skeleton joints and bones"""

    JOINTS = {
        'head': (320, 80),
        'neck': (320, 120),
        'left_shoulder': (280, 140),
        'right_shoulder': (360, 140),
        'left_elbow': (250, 180),
        'right_elbow': (390, 180),
        'left_hand': (240, 230),
        'right_hand': (400, 230),
        'spine': (320, 180),
        'left_hip': (300, 280),
        'right_hip': (340, 280),
        'left_knee': (290, 340),
        'right_knee': (350, 340),
        'left_foot': (280, 390),
        'right_foot': (360, 390),
    }

    # Bones (joint pairs to draw lines between)
    BONES = [
        ('head', 'neck'),
        ('neck', 'spine'),
        ('neck', 'left_shoulder'),
        ('neck', 'right_shoulder'),
        ('left_shoulder', 'left_elbow'),
        ('left_elbow', 'left_hand'),
        ('right_shoulder', 'right_elbow'),
        ('right_elbow', 'right_hand'),
        ('spine', 'left_hip'),
        ('spine', 'right_hip'),
        ('left_hip', 'left_knee'),
        ('left_knee', 'left_foot'),
        ('right_hip', 'right_knee'),
        ('right_knee', 'right_foot'),
    ]

    def __init__(self, parent, **kwargs):
        super().__init__(parent, **kwargs)
        self.current_skeleton = {}
        self.joint_radius = 6

    def draw_skeleton(self, skeleton_data):
        """Draw skeleton from JSON joint data

        skeleton_data: {
            'joint_name': {'x': float, 'y': float, 'z': float, 'confidence': float},
            ...
        }
        """
        self.current_skeleton = skeleton_data
        self.delete("all")

        # Draw background grid
        self._draw_grid()

        # Draw bones first (so they appear behind joints)
        self._draw_bones()

        # Draw joints
        self._draw_joints()

    def _draw_grid(self):
        """Draw background grid for reference"""
        color = "#2a2a2a"
        for x in range(0, 640, 80):
            self.create_line(x, 0, x, 480, fill=color, dash=(2, 2))
        for y in range(0, 480, 60):
            self.create_line(0, y, 640, y, fill=color, dash=(2, 2))

    def _draw_bones(self):
        """Draw lines between connected joints"""
        for joint1, joint2 in self.BONES:
            if joint1 in self.current_skeleton and joint2 in self.current_skeleton:
                j1 = self.current_skeleton[joint1]
                j2 = self.current_skeleton[joint2]

                # Scale from depth (0-2000mm) to canvas (0-640px)
                x1 = int(j1['x'])
                y1 = int(j1['y'])
                x2 = int(j2['x'])
                y2 = int(j2['y'])

                # Clamp to canvas
                x1 = max(0, min(640, x1))
                y1 = max(0, min(480, y1))
                x2 = max(0, min(640, x2))
                y2 = max(0, min(480, y2))

                avg_confidence = (j1.get('confidence', 0.5) + j2.get('confidence', 0.5)) / 2
                color = self._confidence_color(avg_confidence)
                self.create_line(x1, y1, x2, y2, fill=color, width=2)

    def _draw_joints(self):
        """Draw joint circles"""
        for joint_name, joint_data in self.current_skeleton.items():
            x = int(joint_data['x'])
            y = int(joint_data['y'])
            confidence = joint_data.get('confidence', 0.5)

            # Clamp to canvas
            x = max(self.joint_radius, min(640 - self.joint_radius, x))
            y = max(self.joint_radius, min(480 - self.joint_radius, y))

            color = self._confidence_color(confidence)

            # Draw circle
            self.create_oval(
                x - self.joint_radius, y - self.joint_radius,
                x + self.joint_radius, y + self.joint_radius,
                fill=color, outline="#fff", width=2
            )

            # Draw label
            self.create_text(
                x + 12, y, text=joint_name, fill="#ccc", anchor="w", font=("Arial", 8)
            )

    def _confidence_color(self, confidence):
        """Color based on confidence (0.0=red, 1.0=green)"""
        if confidence < 0.5:
            return "#ff6b6b"  # Red
        elif confidence < 0.8:
            return "#ffd93d"  # Yellow
        else:
            return "#6bcf7f"  # Green


class KinectVisualizer:
    """Debug UI for Kinect data"""

    def __init__(self, root, mqtt_host='localhost', mqtt_port=1883):
        self.root = root
        self.mqtt_host = mqtt_host
        self.mqtt_port = mqtt_port
        self.mqtt_client = None
        self.running = True

        # Data buffers
        self.last_frame = None
        self.frame_history = deque(maxlen=100)
        self.fps_counter = deque(maxlen=30)
        self.last_time = time.time()

        self._setup_ui()
        self._setup_mqtt()

    def _setup_ui(self):
        """Create UI elements"""
        self.root.title("Kinect Debug Visualizer")
        self.root.geometry("900x700")
        self.root.configure(fg_color="#1e1e1e")

        # Header
        header = ctk.CTkFrame(self.root, fg_color="#0d0d0d")
        header.pack(fill="x", padx=10, pady=10)

        title = ctk.CTkLabel(
            header, text="Kinect Debug Visualizer",
            font=("Arial", 16, "bold"), text_color="#00eeff"
        )
        title.pack(side="left", padx=10, pady=5)

        self.status_label = ctk.CTkLabel(
            header, text="● Disconnected",
            font=("Arial", 11), text_color="#ff6b6b"
        )
        self.status_label.pack(side="left", padx=10)

        # Main content
        content = ctk.CTkFrame(self.root)
        content.pack(fill="both", expand=True, padx=10, pady=10)

        # Left: Skeleton canvas
        canvas_frame = ctk.CTkFrame(content)
        canvas_frame.pack(side="left", fill="both", expand=True, padx=5)

        canvas_label = ctk.CTkLabel(
            canvas_frame, text="Skeleton View (640x480)",
            font=("Arial", 11, "bold"), text_color="#ccc"
        )
        canvas_label.pack(pady=5)

        self.canvas = SkeletonCanvas(
            canvas_frame, width=640, height=480,
            bg="#0a0a0a", highlightthickness=1, highlightbackground="#333"
        )
        self.canvas.pack(fill="both", expand=True)

        # Right: Info panel
        info_frame = ctk.CTkFrame(content, fg_color="#2a2a2a", width=250)
        info_frame.pack(side="right", fill="y", padx=5)
        info_frame.pack_propagate(False)

        # Gesture
        ctk.CTkLabel(
            info_frame, text="Gesture", font=("Arial", 10, "bold"),
            text_color="#00eeff"
        ).pack(pady=(10, 2), padx=10, anchor="w")

        self.gesture_label = ctk.CTkLabel(
            info_frame, text="--", font=("Arial", 18, "bold"),
            text_color="#6bcf7f"
        )
        self.gesture_label.pack(pady=(0, 15), padx=10, anchor="w")

        # Confidence
        ctk.CTkLabel(
            info_frame, text="Confidence", font=("Arial", 10, "bold"),
            text_color="#00eeff"
        ).pack(pady=(10, 2), padx=10, anchor="w")

        self.confidence_label = ctk.CTkLabel(
            info_frame, text="-- %", font=("Arial", 14),
            text_color="#ffd93d"
        )
        self.confidence_label.pack(pady=(0, 15), padx=10, anchor="w")

        # FPS
        ctk.CTkLabel(
            info_frame, text="Performance", font=("Arial", 10, "bold"),
            text_color="#00eeff"
        ).pack(pady=(10, 2), padx=10, anchor="w")

        self.fps_label = ctk.CTkLabel(
            info_frame, text="0 FPS", font=("Arial", 11),
            text_color="#ccc"
        )
        self.fps_label.pack(pady=(0, 5), padx=10, anchor="w")

        self.latency_label = ctk.CTkLabel(
            info_frame, text="Latency: -- ms", font=("Arial", 11),
            text_color="#ccc"
        )
        self.latency_label.pack(pady=(0, 15), padx=10, anchor="w")

        # Joint count
        ctk.CTkLabel(
            info_frame, text="Skeleton", font=("Arial", 10, "bold"),
            text_color="#00eeff"
        ).pack(pady=(10, 2), padx=10, anchor="w")

        self.joints_label = ctk.CTkLabel(
            info_frame, text="0 joints", font=("Arial", 11),
            text_color="#ccc"
        )
        self.joints_label.pack(pady=(0, 15), padx=10, anchor="w")

        # Timestamp
        ctk.CTkLabel(
            info_frame, text="Last Update", font=("Arial", 10, "bold"),
            text_color="#00eeff"
        ).pack(pady=(10, 2), padx=10, anchor="w")

        self.time_label = ctk.CTkLabel(
            info_frame, text="--:--:--", font=("Arial", 10),
            text_color="#ccc"
        )
        self.time_label.pack(pady=(0, 20), padx=10, anchor="w")

        # Connection button
        self.connect_btn = ctk.CTkButton(
            info_frame, text="Connect", command=self._toggle_connection,
            fg_color="#00eeff", text_color="#000", font=("Arial", 11, "bold")
        )
        self.connect_btn.pack(pady=5, padx=10, fill="x")

    def _setup_mqtt(self):
        """Initialize MQTT connection"""
        if not mqtt:
            messagebox.showerror("Error", "paho-mqtt not installed\nrun: pip install paho-mqtt")
            return

        self.mqtt_client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION1)
        self.mqtt_client.on_connect = self._on_connect
        self.mqtt_client.on_disconnect = self._on_disconnect
        self.mqtt_client.on_message = self._on_message

    def _toggle_connection(self):
        """Connect/disconnect from MQTT"""
        if self.mqtt_client:
            try:
                if self.mqtt_client.is_connected():
                    self.mqtt_client.disconnect()
                else:
                    self.mqtt_client.connect(self.mqtt_host, self.mqtt_port, keepalive=60)
                    self.mqtt_client.loop_start()
            except Exception as e:
                messagebox.showerror("Connection Error", str(e))

    def _on_connect(self, client, userdata, flags, rc):
        """MQTT connected"""
        if rc == 0:
            self.status_label.configure(text="● Connected", text_color="#6bcf7f")
            self.connect_btn.configure(text="Disconnect")
            client.subscribe("workshop/kinect/data")
        else:
            self.status_label.configure(text=f"● Error ({rc})", text_color="#ff6b6b")

    def _on_disconnect(self, client, userdata, rc):
        """MQTT disconnected"""
        self.status_label.configure(text="● Disconnected", text_color="#ff6b6b")
        self.connect_btn.configure(text="Connect")

    def _on_message(self, client, userdata, msg):
        """Received MQTT message"""
        try:
            data = json.loads(msg.payload.decode())
            self.last_frame = data
            self.frame_history.append(data)
            self._update_display(data)
        except Exception as e:
            print(f"Error parsing message: {e}")

    def _update_display(self, data):
        """Update visualizer with new data"""
        # Calculate FPS
        now = time.time()
        self.fps_counter.append(now)
        if len(self.fps_counter) > 1:
            fps = len(self.fps_counter) / (self.fps_counter[-1] - self.fps_counter[0])
            self.fps_label.configure(text=f"{fps:.1f} FPS")

        # Latency
        frame_time = data.get('timestamp', time.time())
        latency = (time.time() - frame_time) * 1000
        self.latency_label.configure(text=f"Latency: {latency:.0f} ms")

        # Gesture
        gesture = data.get('gesture', '--')
        self.gesture_label.configure(text=gesture.upper())

        # Confidence
        confidence = data.get('confidence', 0)
        self.confidence_label.configure(text=f"{confidence*100:.0f} %")

        # Skeleton
        skeleton = data.get('skeleton', {})
        self.canvas.draw_skeleton(skeleton)
        self.joints_label.configure(text=f"{len(skeleton)} joints")

        # Timestamp
        ts = datetime.fromtimestamp(frame_time).strftime("%H:%M:%S")
        self.time_label.configure(text=ts)

    def run(self):
        """Start visualizer"""
        self.root.mainloop()


if __name__ == '__main__':
    root = ctk.CTk()
    app = KinectVisualizer(root)
    app.run()

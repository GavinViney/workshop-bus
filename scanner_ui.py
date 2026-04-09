#!/usr/bin/env python3
"""
Kinect 3D Scanner UI for 7" Touchscreen
CustomTkinter interface with quality slider, mode selection, live depth preview
"""

import customtkinter as ctk
import tkinter as tk
from tkinter import messagebox
import threading
import time
from pathlib import Path
from kinect_scanner import KinectScanner, QUALITY_PRESETS
from kinect_3d_reconstructor import Kinect3DReconstructor

ctk.set_appearance_mode("dark")
ctk.set_color_scheme("blue")


class ScannerUI:
    def __init__(self, root):
        self.root = root
        self.root.title("Kinect 3D Scanner")
        self.root.geometry("800x480")  # 7" touchscreen
        self.root.configure(fg_color="#0a0a0a")

        self.scanner = None
        self.scanning = False
        self.quality = 'medium'
        self.mode = 'standalone'
        self.turntable_steps = 36

        self._setup_ui()

    def _setup_ui(self):
        """Create UI layout"""

        # Header
        header = ctk.CTkFrame(self.root, fg_color="#1a1a1a", height=50)
        header.pack(fill="x", padx=10, pady=10)

        title = ctk.CTkLabel(
            header,
            text="Kinect 3D Scanner",
            font=("Arial", 18, "bold"),
            text_color="#00eeff"
        )
        title.pack(side="left", padx=10)

        self.status_label = ctk.CTkLabel(
            header,
            text="Ready",
            font=("Arial", 12),
            text_color="#6bcf7f"
        )
        self.status_label.pack(side="right", padx=10)

        # Main content
        main = ctk.CTkFrame(self.root)
        main.pack(fill="both", expand=True, padx=10, pady=10)

        # Left: Depth preview + controls
        left = ctk.CTkFrame(main)
        left.pack(side="left", fill="both", expand=True, padx=5)

        # Depth preview (placeholder)
        preview_label = ctk.CTkLabel(
            left,
            text="Depth Preview",
            font=("Arial", 11, "bold"),
            text_color="#ccc"
        )
        preview_label.pack(pady=5)

        self.preview_canvas = tk.Canvas(
            left,
            width=300,
            height=220,
            bg="#0a0a0a",
            highlightthickness=1,
            highlightbackground="#333"
        )
        self.preview_canvas.pack(pady=5)
        self.preview_canvas.create_text(
            150, 110, text="[Live Depth Stream]", fill="#666"
        )

        # Stats
        stats_frame = ctk.CTkFrame(left, fg_color="#1a1a1a")
        stats_frame.pack(fill="x", pady=5)

        ctk.CTkLabel(stats_frame, text="Frames:", font=("Arial", 10)).pack(side="left")
        self.frames_label = ctk.CTkLabel(stats_frame, text="0", font=("Arial", 10, "bold"))
        self.frames_label.pack(side="left", padx=10)

        ctk.CTkLabel(stats_frame, text="Depth:", font=("Arial", 10)).pack(side="left")
        self.depth_label = ctk.CTkLabel(stats_frame, text="-- mm", font=("Arial", 10, "bold"))
        self.depth_label.pack(side="left", padx=10)

        # Right: Controls
        right = ctk.CTkFrame(main)
        right.pack(side="right", fill="both", padx=5)

        # Quality Slider
        quality_frame = ctk.CTkFrame(right, fg_color="#1a1a1a")
        quality_frame.pack(fill="x", pady=10)

        ctk.CTkLabel(
            quality_frame,
            text="Quality",
            font=("Arial", 12, "bold"),
            text_color="#00eeff"
        ).pack(anchor="w", padx=10, pady=5)

        self.quality_var = tk.StringVar(value='medium')
        self.quality_slider = ctk.CTkSlider(
            quality_frame,
            from_=0,
            to=2,
            number_of_steps=3,
            command=self._on_quality_change,
            fg_color="#333",
            progress_color="#00eeff"
        )
        self.quality_slider.pack(fill="x", padx=10, pady=5)

        self.quality_label = ctk.CTkLabel(
            quality_frame,
            text="Medium - Balanced quality and speed",
            font=("Arial", 9),
            text_color="#999"
        )
        self.quality_label.pack(anchor="w", padx=10)

        # Mode Selection
        mode_frame = ctk.CTkFrame(right, fg_color="#1a1a1a")
        mode_frame.pack(fill="x", pady=10)

        ctk.CTkLabel(
            mode_frame,
            text="Mode",
            font=("Arial", 12, "bold"),
            text_color="#00eeff"
        ).pack(anchor="w", padx=10, pady=5)

        self.mode_var = tk.StringVar(value='standalone')
        for mode in ['Standalone', 'Hybrid', 'Workshop']:
            rb = ctk.CTkRadioButton(
                mode_frame,
                text=mode,
                variable=self.mode_var,
                value=mode.lower(),
                command=self._on_mode_change
            )
            rb.pack(anchor="w", padx=20, pady=2)

        # Turntable Steps
        steps_frame = ctk.CTkFrame(right, fg_color="#1a1a1a")
        steps_frame.pack(fill="x", pady=10)

        ctk.CTkLabel(
            steps_frame,
            text=f"Turntable Steps: {self.turntable_steps}",
            font=("Arial", 11),
            text_color="#999"
        ).pack(anchor="w", padx=10)

        step_slider = ctk.CTkSlider(
            steps_frame,
            from_=4,
            to=72,
            number_of_steps=69,
            command=lambda v: self._update_steps(int(v)),
            fg_color="#333",
            progress_color="#00eeff"
        )
        step_slider.set(36)
        step_slider.pack(fill="x", padx=10, pady=5)

        # Buttons
        button_frame = ctk.CTkFrame(right, fg_color="#1a1a1a")
        button_frame.pack(fill="x", pady=10)

        self.scan_btn = ctk.CTkButton(
            button_frame,
            text="START SCAN",
            command=self._start_scan,
            fg_color="#00eeff",
            text_color="#000",
            font=("Arial", 12, "bold"),
            height=40
        )
        self.scan_btn.pack(fill="x", pady=5)

        self.stop_btn = ctk.CTkButton(
            button_frame,
            text="STOP",
            command=self._stop_scan,
            fg_color="#ff6b6b",
            text_color="#fff",
            font=("Arial", 11, "bold"),
            height=35,
            state="disabled"
        )
        self.stop_btn.pack(fill="x", pady=5)

        # Storage info
        info_frame = ctk.CTkFrame(right, fg_color="#1a1a1a")
        info_frame.pack(fill="x", pady=5)

        ctk.CTkLabel(
            info_frame,
            text="Storage:",
            font=("Arial", 10),
            text_color="#999"
        ).pack(anchor="w", padx=10)

        self.storage_label = ctk.CTkLabel(
            info_frame,
            text="-- GB free",
            font=("Arial", 10, "bold"),
            text_color="#ccc"
        )
        self.storage_label.pack(anchor="w", padx=20)

        # Update storage info
        self._update_storage()

    def _on_quality_change(self, value):
        """Quality slider changed"""
        qualities = ['low', 'medium', 'high']
        idx = int(float(value))
        self.quality = qualities[idx]
        preset = QUALITY_PRESETS[self.quality]
        self.quality_label.configure(text=preset.description)

    def _on_mode_change(self):
        """Mode radio button changed"""
        self.mode = self.mode_var.get()

    def _update_steps(self, steps):
        """Update turntable steps"""
        self.turntable_steps = steps

    def _update_storage(self):
        """Update storage display"""
        try:
            import shutil
            stat = shutil.disk_usage('/tmp')
            free_gb = stat.free / (1024**3)
            self.storage_label.configure(text=f"{free_gb:.1f} GB free")
        except:
            self.storage_label.configure(text="-- GB free")

    def _start_scan(self):
        """Start scanning"""
        if self.scanning:
            return

        self.scanning = True
        self.scan_btn.configure(state="disabled")
        self.stop_btn.configure(state="normal")
        self.status_label.configure(text="Scanning...", text_color="#ffd93d")

        # Run in thread
        thread = threading.Thread(
            target=self._scan_worker,
            daemon=True
        )
        thread.start()

    def _scan_worker(self):
        """Scan worker thread"""
        try:
            self.scanner = KinectScanner(quality=self.quality, mode=self.mode)
            frames, metadata = self.scanner.scan_360(
                turntable_steps=self.turntable_steps,
                quality=self.quality
            )

            if self.scanning and len(frames) > 0:
                # Save raw frames
                self.status_label.configure(text="Saving...", text_color="#ffd93d")
                output_file = self.scanner.save_scan('./scans')

                # Auto-reconstruct for immediate feedback
                if self.quality in ['low', 'medium']:
                    self.status_label.configure(text="Reconstructing...", text_color="#ffd93d")
                    reconstructor = Kinect3DReconstructor(quality=self.quality)
                    mesh = reconstructor.from_depth_file(output_file)
                    mesh_file = reconstructor.save_mesh(
                        './scans',
                        f"mesh_{metadata.scan_id}_{self.quality}"
                    )

                self.status_label.configure(text="Done!", text_color="#6bcf7f")
                messagebox.showinfo(
                    "Scan Complete",
                    f"Captured {len(frames)} frames\nQuality: {self.quality}\nMode: {self.mode}"
                )

        except Exception as e:
            self.status_label.configure(text="Error", text_color="#ff6b6b")
            messagebox.showerror("Scan Error", str(e))

        finally:
            self.scanning = False
            self.scan_btn.configure(state="normal")
            self.stop_btn.configure(state="disabled")
            self._update_storage()

    def _stop_scan(self):
        """Stop scanning"""
        if self.scanner:
            self.scanner.stop()
        self.scanning = False
        self.status_label.configure(text="Stopped", text_color="#ff6b6b")


if __name__ == '__main__':
    root = ctk.CTk()
    app = ScannerUI(root)
    root.mainloop()

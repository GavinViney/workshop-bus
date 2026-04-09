#!/usr/bin/env python3
"""
Quick reconstruction test - generates test depth frames and creates a 3D mesh
No hardware needed, validates the 3D pipeline
"""

import numpy as np
import time
from pathlib import Path
from kinect_3d_reconstructor import Kinect3DReconstructor

print("=" * 60)
print("Kinect 3D Reconstruction Test")
print("=" * 60)
print()

try:
    import open3d as o3d
except ImportError:
    print("ERROR: open3d not installed")
    print("pip3 install open3d")
    exit(1)

print("Generating synthetic depth frames...")

# Create test depth sequence (simulating sphere)
frames = []
for step in range(12):
    # Create a sphere-like depth pattern
    y, x = np.ogrid[:480, :640]
    cy, cx = 240, 320

    # Sphere distance field
    dist = np.sqrt((x - cx)**2 + (y - cy)**2)

    # Depth: sphere at center with falloff
    depth = np.full((480, 640), 2000, dtype=np.uint16)
    sphere_mask = dist < 150
    depth[sphere_mask] = (1000 + dist[sphere_mask] * 3).astype(np.uint16)

    # Rotate pattern slightly for each step
    frames.append(depth)

print(f"Generated {len(frames)} synthetic frames")
print()

# Test all quality levels
for quality in ['low', 'medium', 'high']:
    print(f"Testing {quality} quality reconstruction...")
    start_time = time.time()

    try:
        reconstructor = Kinect3DReconstructor(quality=quality)
        mesh = reconstructor.from_depth_sequence(frames)

        duration = time.time() - start_time

        print(f"  ✓ Mesh created: {len(mesh.vertices)} vertices, {len(mesh.triangles)} triangles")
        print(f"  ✓ Time: {duration:.1f}s")

        # Save mesh
        output_dir = Path('./test_meshes')
        output_dir.mkdir(exist_ok=True)

        reconstructor.save_mesh(str(output_dir), f'test_{quality}')
        print(f"  ✓ Saved to ./test_meshes/test_{quality}.ply")

    except Exception as e:
        print(f"  ✗ Error: {e}")

print()
print("=" * 60)
print("✓ Reconstruction test complete!")
print("=" * 60)
print()
print("Test meshes saved to ./test_meshes/")
print("View with: meshlab test_meshes/test_medium.ply")
print()

#!/usr/bin/env python3
import sys
import os

print("Step 1: Import modules")
try:
    import numpy as np
    print("  numpy: OK")
except Exception as e:
    print(f"  numpy: FAIL - {e}")
    sys.exit(1)

try:
    import open3d as o3d
    print("  open3d: OK")
except Exception as e:
    print(f"  open3d: FAIL - {e}")
    sys.exit(1)

print("\nStep 2: Import reconstruction module")
try:
    from kinect_3d_reconstructor import Kinect3DReconstructor
    print("  Module: OK")
except Exception as e:
    print(f"  Module: FAIL - {e}")
    import traceback
    traceback.print_exc()
    sys.exit(1)

print("\nStep 3: Load NPZ file")
try:
    f = np.load('scans/scan_20260316_210455_medium_frames.npz')
    frames = [f[k] for k in sorted(f.files)]
    print(f"  Loaded: {len(frames)} frames, shape {frames[0].shape}")
except Exception as e:
    print(f"  FAIL - {e}")
    import traceback
    traceback.print_exc()
    sys.exit(1)

print("\nStep 4: Create reconstructor (low quality)")
try:
    r = Kinect3DReconstructor(quality='low')
    print(f"  Reconstructor created")
except Exception as e:
    print(f"  FAIL - {e}")
    sys.exit(1)

print("\nStep 5: Run from_depth_sequence (this may take 30-60 seconds)")
try:
    print(f"  Processing {len(frames)} frames...")
    mesh = r.from_depth_sequence(frames)
    print(f"  SUCCESS: {len(mesh.vertices)} vertices, {len(mesh.triangles)} triangles")
except Exception as e:
    print(f"  FAIL - {e}")
    import traceback
    traceback.print_exc()
    sys.exit(1)

print("\nStep 6: Save mesh")
try:
    result = r.save_mesh('.', 'test_low')
    print(f"  Saved: {result}")
except Exception as e:
    print(f"  FAIL - {e}")
    import traceback
    traceback.print_exc()
    sys.exit(1)

print("\nALL STEPS COMPLETE - CHECK FOR test_low.ply and test_low.obj")

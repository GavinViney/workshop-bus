#!/usr/bin/env python3
print("TESTING RECONSTRUCTION - LIVE OUTPUT")
print()

try:
    import numpy as np
    print("1. numpy imported")

    import open3d as o3d
    print("2. open3d imported")

    from kinect_3d_reconstructor import Kinect3DReconstructor
    print("3. Reconstructor module imported")

    # Load the scan file
    data = np.load('scans/scan_20260316_210455_medium_frames.npz')
    frames = [data[k] for k in sorted(data.files)]
    print(f"4. Loaded {len(frames)} frames from file")

    # Try reconstruction
    print("\n5. Starting reconstruction...")
    r = Kinect3DReconstructor(quality='low')
    print("   - Reconstructor created")

    print("   - Converting depth to XYZ (188 frames)...")
    mesh = r.from_depth_sequence(frames)

    print(f"   - SUCCESS! Mesh created: {len(mesh.vertices)} vertices")

    # Save it
    print("\n6. Saving mesh files...")
    r.save_mesh('.', 'output_low')
    print("   - DONE!")

except Exception as e:
    print(f"\nERROR: {e}")
    import traceback
    traceback.print_exc()

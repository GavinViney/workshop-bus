#!/usr/bin/env python3
"""
3D Mesh Reconstruction from Kinect Depth Frames
Uses Open3D for point cloud and mesh generation
Configurable quality (low/medium/high) via Poisson reconstruction depth
"""

import json
import numpy as np
import time
from pathlib import Path
from typing import Optional, Tuple
from dataclasses import dataclass

try:
    import open3d as o3d
except ImportError:
    o3d = None
    print("WARNING: Open3D not installed - pip install open3d")


@dataclass
class ReconstructionConfig:
    """Mesh reconstruction parameters"""
    quality: str  # 'low', 'medium', 'high'
    poisson_depth: int  # Higher = more detail (7-11)
    voxel_size: float  # Downsampling size (0.001-0.01)
    point_density_threshold: int  # Min points in neighborhood
    mesh_simplification: bool  # Decimate mesh for portability


RECONSTRUCTION_PRESETS = {
    'low': ReconstructionConfig(
        quality='low',
        poisson_depth=7,
        voxel_size=0.01,
        point_density_threshold=5,
        mesh_simplification=True
    ),
    'medium': ReconstructionConfig(
        quality='medium',
        poisson_depth=9,
        voxel_size=0.005,
        point_density_threshold=8,
        mesh_simplification=True
    ),
    'high': ReconstructionConfig(
        quality='high',
        poisson_depth=11,
        voxel_size=0.002,
        point_density_threshold=10,
        mesh_simplification=False
    ),
}


class KinectDepthToXYZ:
    """Convert Kinect depth to 3D XYZ coordinates"""

    # Kinect v1 intrinsics (approximate)
    fx = 594.21  # focal length x
    fy = 591.04  # focal length y
    cx = 320.0   # principal point x
    cy = 240.0   # principal point y

    @classmethod
    def to_xyz(cls, depth: np.ndarray) -> np.ndarray:
        """Convert depth map to XYZ point cloud

        Args:
            depth: 480x640 uint16 depth map (mm)

        Returns:
            Nx3 float32 XYZ array
        """
        h, w = depth.shape
        x = np.arange(w) - cls.cx
        y = np.arange(h) - cls.cy

        xx, yy = np.meshgrid(x, y)

        # Z is depth (convert mm to meters)
        z = depth.astype(np.float32) / 1000.0

        # X, Y from depth and focal length
        xx_3d = (xx * z) / cls.fx
        yy_3d = (yy * z) / cls.fy

        # Filter out invalid depth (0 = no reading)
        valid = (depth > 0) & (depth < 10000)

        points = np.column_stack([xx_3d[valid], yy_3d[valid], z[valid]])
        return points.astype(np.float32)


class Kinect3DReconstructor:
    """Reconstruct 3D mesh from Kinect depth sequence"""

    def __init__(self, quality: str = 'medium'):
        if not o3d:
            raise ImportError("Open3D required: pip install open3d")

        self.config = RECONSTRUCTION_PRESETS.get(quality, RECONSTRUCTION_PRESETS['medium'])
        self.pcd = None
        self.mesh = None

    def from_depth_sequence(self, depth_frames: list) -> Optional[o3d.geometry.TriangleMesh]:
        """Build mesh from sequence of depth frames

        Args:
            depth_frames: List of 480x640 depth arrays

        Returns:
            Open3D TriangleMesh
        """
        print(f"Reconstructing from {len(depth_frames)} frames ({self.config.quality} quality)...")
        start_time = time.time()

        # Convert all frames to XYZ
        all_points = []
        for i, depth in enumerate(depth_frames):
            points = KinectDepthToXYZ.to_xyz(depth)
            if len(points) > 0:
                all_points.append(points)

            if (i + 1) % 10 == 0:
                print(f"  Processed {i+1}/{len(depth_frames)} frames")

        # Combine all points
        combined_points = np.vstack(all_points)
        print(f"Total points: {len(combined_points)}")

        # Create point cloud
        pcd = o3d.geometry.PointCloud()
        pcd.points = o3d.utility.Vector3dVector(combined_points)

        # Remove outliers (statistical outlier removal)
        print("Removing outliers...")
        pcd, _ = pcd.remove_statistical_outlier(
            nb_neighbors=self.config.point_density_threshold,
            std_ratio=2.0
        )
        print(f"Points after outlier removal: {len(pcd.points)}")

        # Downsample (voxelization)
        print(f"Downsampling (voxel size {self.config.voxel_size})...")
        pcd = pcd.voxel_down_sample(self.config.voxel_size)
        print(f"Points after downsampling: {len(pcd.points)}")

        # Estimate normals
        print("Estimating normals...")
        pcd.estimate_normals(
            search_param=o3d.geometry.KDTreeSearchParamHybrid(radius=0.1, max_nn=30)
        )

        # Poisson surface reconstruction
        print(f"Poisson reconstruction (depth {self.config.poisson_depth})...")
        mesh, _ = o3d.geometry.TriangleMesh.create_from_point_cloud_poisson(
            pcd, depth=self.config.poisson_depth
        )

        # Remove unreliable vertices
        print("Cleaning mesh...")
        mesh = mesh.remove_degenerate_triangles()
        mesh = mesh.remove_duplicate_vertices()
        mesh = mesh.remove_unreferenced_vertices()

        # Simplify if needed
        if self.config.mesh_simplification:
            target_count = len(mesh.triangles) // 2
            print(f"Simplifying mesh to {target_count} triangles...")
            mesh = mesh.simplify_quadric_mesh_decimation(target_count)

        duration = time.time() - start_time

        print(f"Reconstruction complete: {len(mesh.triangles)} triangles in {duration:.1f}s")

        self.pcd = pcd
        self.mesh = mesh
        return mesh

    def from_depth_file(self, npz_file: str) -> Optional[o3d.geometry.TriangleMesh]:
        """Load depth sequence from npz file and reconstruct"""
        data = np.load(npz_file)
        frame_keys = sorted([k for k in data.files if k.startswith('frame_')])
        depth_frames = [data[k] for k in frame_keys]
        return self.from_depth_sequence(depth_frames)

    def save_mesh(self, output_dir: str = './scans', filename: str = 'mesh') -> str:
        """Save mesh in multiple formats"""
        if not self.mesh:
            print("No mesh to save")
            return None

        output_path = Path(output_dir)
        output_path.mkdir(parents=True, exist_ok=True)

        # Save as PLY (binary, compressed)
        ply_file = output_path / f"{filename}.ply"
        o3d.io.write_triangle_mesh(str(ply_file), self.mesh, compressed=True)
        print(f"Saved: {ply_file}")

        # Save as OBJ (text, compatible with most viewers)
        obj_file = output_path / f"{filename}.obj"
        o3d.io.write_triangle_mesh(str(obj_file), self.mesh)
        print(f"Saved: {obj_file}")

        # Save mesh info
        info = {
            'vertices': len(self.mesh.vertices),
            'triangles': len(self.mesh.triangles),
            'quality': self.config.quality,
            'file_size_mb': ply_file.stat().st_size / (1024**2),
        }

        info_file = output_path / f"{filename}_info.json"
        with open(info_file, 'w') as f:
            json.dump(info, f, indent=2)

        return str(ply_file)

    def save_pointcloud(self, output_dir: str = './scans', filename: str = 'pointcloud') -> str:
        """Save point cloud"""
        if not self.pcd:
            print("No point cloud to save")
            return None

        output_path = Path(output_dir)
        output_path.mkdir(parents=True, exist_ok=True)

        pcd_file = output_path / f"{filename}.pcd"
        o3d.io.write_point_cloud(str(pcd_file), self.pcd, compressed=True)
        print(f"Saved point cloud: {pcd_file}")

        return str(pcd_file)

    def visualize(self):
        """Display mesh and point cloud"""
        if not self.mesh and not self.pcd:
            print("No geometry to visualize")
            return

        geometries = []
        if self.pcd:
            geometries.append(self.pcd)
        if self.mesh:
            geometries.append(self.mesh)

        o3d.visualization.draw_geometries(geometries)


if __name__ == '__main__':
    # Test: Load depth sequence and reconstruct
    import sys

    if len(sys.argv) < 2:
        print("Usage: python kinect_3d_reconstructor.py <npz_file> [quality]")
        print("Quality: low, medium, high")
        sys.exit(1)

    try:
        npz_file = sys.argv[1]
        quality = sys.argv[2] if len(sys.argv) > 2 else 'medium'

        print(f"Input file: {npz_file}")
        print(f"Quality: {quality}")
        print()

        # Check if file exists
        if not Path(npz_file).exists():
            print(f"ERROR: File not found: {npz_file}")
            sys.exit(1)

        reconstructor = Kinect3DReconstructor(quality=quality)
        print("Reconstructor created, starting reconstruction...")

        mesh = reconstructor.from_depth_file(npz_file)

        if mesh is None:
            print("ERROR: Reconstruction failed, mesh is None")
            sys.exit(1)

        print(f"\nMesh generated: {len(mesh.vertices)} vertices, {len(mesh.triangles)} triangles")

        # Extract directory and filename for proper save location
        npz_path = Path(npz_file)
        output_dir = npz_path.parent

        result = reconstructor.save_mesh(str(output_dir), f'mesh_{quality}')
        print(f"\nReconstruction complete!")
        print(f"Saved to: {result}")

    except Exception as e:
        print(f"ERROR: {e}")
        import traceback
        traceback.print_exc()
        sys.exit(1)

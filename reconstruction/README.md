# Authorised Synthetic Indoor Reconstruction Experiment (RECON-001)

This package is a self-contained, deterministic Python reconstruction benchmark under `reconstruction/`. It generates an original synthetic indoor two-zone hall (`6.0 m x 5.0 m x 3.2 m`) with a partition doorway, five stair steps, raised landing, plinth, procedural textures, six overlapping calibrated pinhole cameras, and ground-truth collision primitives, then reconstructs geometry, collision, and projected textures and exports a validated binary glTF 2.0 (`.glb`) plus explicit collision metadata (`collision.json`).

## Reproduction commands

Run from the repository root (`C:\Pratham\RE-1\agent-bootstrap\worktrees\gemini`) in PowerShell:

```powershell
# Run the complete unit and integration test suite
python -m unittest discover -s reconstruction/tests -v

# Run the full clean-depth experiment (writes views, atlas, GLB, collision, metrics)
python -m reconstruction.cli run --output-dir runs/recon_visual --width 320 --height 240 --voxel-size 0.10 --run-blender

# Run a noisy-depth sensitivity experiment (2 cm Gaussian depth noise)
python -m reconstruction.cli run --output-dir runs/recon_visual_noisy --width 320 --height 240 --voxel-size 0.10 --noise-std 0.02 --seed 42

# Validate an exported GLB binary independently
python -m reconstruction.cli validate --glb runs/recon_visual/reconstructed_scene.glb
```

Expected error cases (all exit non-zero cleanly):

```powershell
python -m reconstruction.cli run --output-dir runs/bad --voxel-size -0.1
python -m reconstruction.cli validate --glb runs/missing.glb
```

## Pipeline modules

- `reconstruction/scene.py`: Original synthetic indoor scene definition (`SyntheticScene`, `ArchitecturalPlane`, `StairStep`, `DoorOpening`, `CollisionBox`, `CameraSpec`).
- `reconstruction/renderer.py`: Vectorized analytical raycaster producing RGB PNG views, camera-frame Z-depth maps (`.npy` and 8-bit preview PNG), surface normals, and ground-truth JSON manifests.
- `reconstruction/calibration.py`: Normalized DLT + RQ + Levenberg-Marquardt camera calibration and deterministic RANSAC + SVD architectural plane extraction.
- `reconstruction/multiview.py`: Shi-Tomasi subpixel corner detection, RGB-ZNCC patch descriptors, epipolar-guided correspondence matching, and linear DLT triangulation.
- `reconstruction/depth_recon.py`: Multi-view TSDF volumetric fusion (`voxel_size=0.10 m`) with zero-crossing quad surface extraction and ground-truth surface evaluation.
- `reconstruction/collision.py`: Downward grounded-core completion (without closing doorway overhangs), greedy 3D AABB box merging, stair-tread peak detection, and doorway traversability verification.
- `reconstruction/texture_proj.py`: Per-quad UV atlas packing with 1 px clamped gutters and depth-occlusion-aware visibility-weighted multi-view projection.
- `reconstruction/gltf_export.py`: Binary glTF 2.0 (`.glb`) writer (`Z-up` to glTF `Y-up` conversion `(x, z, -y)`), explicit `collision.json` writer, and deep binary/buffer/PNG parser `validate_glb`.
- `reconstruction/blender_automation.py` & `reconstruction/blender_runner.py`: Headless `bpy` import/collision/export script and host runner with SHA-256/license provenance and explicit OS blocker reporting.
- `reconstruction/cli.py`: Single documented CLI (`run`, `validate`).

## Observed reconstruction accuracy

Measured against ground truth on `synthetic_indoor_stair_door_v1` at `320x240`, `voxel_size=0.10 m` after the RECON-VISUAL-001 topology, collision and atlas corrections:

| Stage | Metric | Clean depth (`noise=0.0 m`) | Noisy depth (`noise=0.02 m`) |
|---|---|---:|---:|
| Runtime | End-to-end elapsed time | 7.684 s | 9.068 s |
| Camera calibration (`0.25 px` noise) | Mean reprojection RMSE / center error | 0.192 px / 0.0114 m | 0.192 px / 0.0114 m |
| Plane extraction | GT plane recall / normal / offset err | 9/9 (100%) / 0.016 deg / 0.0010 m | 8/9 (88.9%) / 0.357 deg / 0.0141 m |
| Multi-view sparse triangulation | Verified matches / median 3D error | 145 / 0.0628 m | 145 / 0.0628 m |
| Depth TSDF mesh | Recon-to-GT mean / median / RMSE | 0.0269 m / 0.0195 m / 0.0342 m | 0.0278 m / 0.0202 m / 0.0345 m |
| Collision generation | Interior solid IoU / free-space IoU | 0.8603 / 0.9879 | 0.8694 / 0.9888 |
| Semantics | Doorway traversable / stairs detected | True / 5 of 5 | True / 5 of 5 |
| Texture projection | UV charts / PSNR | 252 / 39.49 dB | 453 / 39.33 dB |
| GLB validation | Valid glTF 2.0 / triangles / size | True / 28,700 / 2.65 MB | True / 26,090 / 2.47 MB |

The connected-mesh correction reduced clean welded boundary edges from 48,214 of 60,323 (79.93%) to 798 of 43,449 (1.84%), with zero duplicate/zero-area triangles and zero non-manifold edges. Both previously missing support probes now hit mesh and collision; the sampled 2.36 cm doorway collision protrusion is eliminated. All 17 reconstruction tests and all 14/20 native adapter checks pass on the corrected artifact, and the original artifact remains accepted by the adapter's input-derived checks.

## Limitations from unseen surfaces

- Across the 6 camera views, **74.35%** of sampled interior ground-truth surfaces are directly observed, leaving **25.65%** unseen. The narrow occluded gap behind the landing `[5.8, 6.0]` below 1.0 m remains open rather than being filled without evidence.
- On observed GT surfaces, mean distance to the reconstructed mesh is **0.0177 m**, versus **0.2219 m** on unseen surfaces (overall **0.0701 m**). Evidence-conditioned plane completion covers the previously missing floor/ceiling regions without claiming full unseen-surface recovery.
- **16.80%** of reconstructed atlas texels receive the explicit neutral fallback `[96, 88, 104]` rather than projected texture. This visibly labels unobserved floor/ceiling/wall patches and occluded corners.
- **798** perimeter/occluded boundary edges remain, primarily behind the west plinth and unobserved corners. Under 2 cm depth noise, ceiling plane recall falls to 8/9 and automatic ceiling completion does not fire.
- Sparse multi-view correspondence triangulation retains periodic-texture epipolar aliasing outliers; dense TSDF depth fusion remains the more accurate source for the exported mesh.

## Method status classification

- **Confirmed by output**:
  - Synthetic indoor scene, 6-view raycast RGB + depth rendering, and ground-truth JSON export.
  - Normalized DLT + LM camera calibration and RANSAC + SVD architectural plane extraction.
  - Shi-Tomasi + RGB-ZNCC epipolar-guided correspondence triangulation.
  - Volumetric TSDF depth fusion (`clean` and `0.02 m` noisy depth) and zero-crossing mesh extraction.
  - Grounded-core collision box generation, doorway passability check, and 5-step stair height detection.
  - Occlusion-aware multi-view texture atlas projection and deep-validated binary glTF 2.0 (`.glb`) + `collision.json` export.
  - Native Godot 4.6.3 ARM64 import, collision instantiation, doorway/stair traversal and camera clearance: 14 headless and 20 rendered adapter checks on the corrected artifact.
- **Plausible but unmeasured**:
  - Integrating an external monocular depth estimator such as Depth Anything V2 Small (Apache 2.0 weights) on ARM64 via ONNX Runtime/PyTorch; not installed or benchmarked in this minimal environment. Note: larger Depth Anything V2 variants (`Base`, `Large`) carry **CC BY-NC 4.0** noncommercial weights and were not downloaded.
  - Independent visual acceptance by Nemotron; both provider attempts remain blocked by refusal/quota. Kimi visually inspected the corrected native renders.
- **Unsupported / blocked on this host**:
  - **Live Blender execution**: Official portable Blender `4.5.17` Windows ARM64 was downloaded into ignored `.runtime/blender-4.5.17-windows-arm64/` and SHA-256 verified, and `reconstruction/blender_automation.py` is implemented and syntactically validated (`ast.parse`), but invoking `blender.exe` on this host terminates immediately with Windows NTSTATUS `0xC0E90002` (`STATUS_SYSTEM_INTEGRITY_POLICY_VIOLATION` — Application Control policy blocking unsigned bundled DLLs such as `python311.dll`, `BlendThumb.dll`, and `blender.shared/*.dll`).
  - **Proprietary Resident Evil assets**: Explicitly excluded and untouched per task constraints.

## Dependency provenance and licenses

All Python dependencies were pre-installed in the host Python `3.12.10` environment (`pip.exe` is blocked by host Application Control; no external Python wheels were downloaded):

| Component | Version | Source / Origin | License | Verification |
|---|---|---|---|---|
| Python | 3.12.10 | Host installation | PSF-2.0 | `python --version` |
| `numpy` | 2.5.4 | Pre-installed wheel | BSD-3-Clause | `python -m pip list` |
| `scipy` | 1.18.1 | Pre-installed wheel | BSD-3-Clause | `python -m pip list` |
| `pillow` | 12.3.0 | Pre-installed wheel | HPND / MIT-CMU | `python -m pip list` |
| `shapely` | 2.2.0 | Pre-installed wheel | BSD-3-Clause | `python -m pip list` |
| `matplotlib` | 3.11.2 | Pre-installed wheel | PSF-based | `python -m pip list` |
| `packaging` | 26.3 | Pre-installed wheel | Apache-2.0 / BSD-2-Clause | `python -m pip list` |
| Blender portable (ARM64) | 4.5.17 | `https://download.blender.org/release/Blender4.5/blender-4.5.17-windows-arm64.zip` | GPL-3.0-or-later (`license/licenses.json`) | SHA-256 `300c2e1e4fb5c2bb8eefcc843169690e2787bd9495b38589d780bc37b5de7b72` verified; execution blocked (`0xC0E90002`) |

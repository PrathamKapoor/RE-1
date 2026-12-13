# Public research and host findings

## Existing implementations

- Mr. Curious demonstrated an over-the-shoulder Spencer Mansion in RE4 Ultimate HD Edition in 2018. The demo description called it a test build. 2020 coverage described the beta as private. I found no public full release, source repository, or reusable geometry in the sources reviewed. [Developer demonstration](https://www.youtube.com/watch?v=k0GBlkhQ9to) · [2020 beta coverage](https://www.relyonhorror.com/latest-news/go-over-the-shoulder-in-resident-evil-remix/)
- NightSight's published RE1 Remake Recomp targets native Apple Silicon and Metal and describes preserving MT Framework behavior. Its stated scope is a macOS port. It supplies no verified Windows camera replacement in this review. [Project repository](https://github.com/NightSightProductions/RE1-Remake-Recomp)
- The REmake Level Atlas documents progression and reports importing 1,641 backgrounds from the PS3 remaster. It explicitly lists PC as unsupported for its importer. It identifies the Crypt and West Wing Outer Stairway as real-time 3D. A reuse license for the atlas data remains unverified. [Atlas README](https://github.com/tatleoat/remake-level-atlas)
- Albam and Albam Redux are public Blender modding projects. Redux lists an MIT software license. RE1 PC animation conversion and room import remain untested. [Albam](https://github.com/Brachi/albam) · [Albam Redux](https://github.com/HenryOfCarim/albam_redux)
- MTF SoundTool lists SNGW among the inputs accepted by its music-list editor, while the converter documents WAVE, FWSE, XSEW and MADP. Format support should be evaluated per operation. [MTF SoundTool](https://github.com/LuBuCake/MTF.SoundTool) · [vgmstream](https://vgmstream.org/)
- The public evidence reviewed establishes camera-related graphics changes and a fan demonstration. It does not establish a supported PC remaster mod that provides continuous third-person camera movement across the campaign. Fixed-view images supply no pixels for unseen surfaces. [PCGamingWiki](https://www.pcgamingwiki.com/wiki/RE1_Remake)

## Tools applicable to an original game

- fSpy estimates single-image camera parameters from perspective lines. COLMAP uses overlapping views for structure from motion and multi-view stereo. Depth Anything V2 estimates visible depth from a single image. Its Small weights use Apache 2.0 and the larger listed variants use CC BY-NC 4.0. Each could be benchmarked on original or licensed scenes with matched camera and geometry ground truth. [fSpy](https://fspy.io/) · [COLMAP](https://github.com/colmap/colmap) · [Depth Anything V2](https://github.com/DepthAnything/Depth-Anything-V2)
- The laptop runs Windows 11 ARM64 on an eight-core Snapdragon X X1-26-100 with about 16 GB RAM and integrated Adreno X1-45 graphics. Dedicated VRAM is unverified. Epic recommends 32 GB RAM and 8 GB graphics memory; Unreal was not benchmarked. Godot 4.6.3 Standard ARM64 was selected after native headless and rendered experiments. Its signed editor completed the 22-check gameplay route at 1280×720 through Compatibility/OpenGL on the Adreno GPU. Across 1,164 post-warm-up samples, mean frame interval was 16.641 ms and p95 was 16.852 ms; engine-to-first-draw was 1.837 s. The unsigned exported ARM64 launcher was blocked by Windows Application Control, so exported-build acceptance remains open. [Epic specifications](https://dev.epicgames.com/documentation/unreal-engine/hardware-and-software-specifications-for-unreal-engine) · [Godot Windows downloads](https://godotengine.org/download/windows/) · [Godot TPS sample](https://github.com/godotengine/tps-demo)

## Interoperability validation update

- Current upstream Albam is the first candidate for further model/archive experiments, ahead of Redux. Its MIT code implements RE1 MOD210 model handling, TEX157 serialization and version-7 ARC operations, but RE1 LMT animation import/export is not registered (both LMT paths are RE5-only) and there is no RE1 room importer. The add-on manifest declares x64 hosts; native ARM64 add-on support and in-game results are unverified. No game-data licence is implied. [Upstream Albam](https://github.com/Brachi/albam) · [Redux](https://github.com/HenryOfCarim/albam_redux)
- REmake Level Atlas currently provides 122-room/134-door progression and outline metadata, not reconstructed room geometry, camera matrices or collision. Its PC importer remains unsupported and the repository has no express software/data reuse licence. Public accessibility and credits are not a reuse grant. [Atlas](https://github.com/tatleoat/remake-level-atlas)
- MTF SoundTool is GPLv3 and does not list RE1 HD as supported; SNGW appears in STQ metadata synchronization, not the converter's supported audio inputs. By contrast, vgmstream r2168 successfully decoded the authorised byte-identical `.sngw` Ogg fixture to 30.0 seconds of 8 kHz mono PCM16 (240,000 samples). This confirms decode-only support for that fixture, not SNGW encoding, STQ editing, or every RE1 variant. Evidence: `runs/ASSET-001/sngw-info.json` and `sngw-decoded.wav`. [MTF SoundTool](https://github.com/LuBuCake/MTF.SoundTool) · [vgmstream](https://github.com/vgmstream/vgmstream)
- Current fan trainers/graphics modifications do not document campaign-wide continuous third-person camera control. Two exact-room models carry uploader-declared CC BY terms, but uploader authority and third-party content rights remain unverified; no complete, cleanly licensed Spencer Mansion reconstruction was found. RE-inspired CC BY placeholder rooms are a separate option for tests and must not be represented as REmake rooms.
- Flash could not assist the final metadata pass because its free quota was exhausted. Kimi led the public-source review with an OMP research subagent; no proprietary files were inspected, extracted or uploaded.

## Reverse Engineer Anything integration

- REA 7.0.0 was pinned from the official npm package (`sha512-aIQx6EVG94lYF0B6CR9LZY0Su+rfhekljIgEdCrAvB/YwIeL9heJYgDDXvKn/2XIbuggNLAs512JmWmAodGMng==`, SHA-1 `fe74b2e21ce53b0cc65d454b07f75b8841369da3`). The package was downloaded with lifecycle scripts disabled; its entry point, runtime admission, prepare and prepack scripts were reviewed before execution. Official Node 24.23.0 ARM64 was hash-verified (`aae1d7736df4a9ba8d29aa4e15690b067f3444d19c1988ffddc9edfa7e9fc348`). The official setup registered REA for OMP, and the current session mounted 274 MCP tools. [REA repository](https://github.com/morluto/rea) · [installation documentation](https://rea.tools/get-started/)
- REA successfully inventoried the original JavaScript fixture and statically analysed the original 3,584-byte managed fixture through OMP MCP without executing it. The managed result recovered both `ChargeCounter` methods and two call edges with complete selected-type coverage. Evidence is in `state/rea/sample-js-inventory.json` and `state/rea/sample-managed-analysis.json`; source and authorisation records are under `samples/`.
- Deeper JavaScript analysis is blocked because Windows Application Control refuses REA's package-matched native worker control. The official x64 Node 24.23.0 runtime was also tested under emulation; doctor identified the same policy block. Ghidra 12.2 was not installed: REA documents its Windows boundary as experimental x64 and the required native controls are unavailable on this host. This is an infrastructure limitation, not evidence about any target binary. No proprietary target was analysed.

## RECON-RGB — partition from calibrated imagery

The experiment reuses `synthetic_indoor_stair_door_v1` and evaluates only its three-box partition. The capture command writes two 640×480 RGB images and two calibration exposures. At each stationary camera, an independent surveyed target supplies eight known noncoplanar marker positions in a metric Z-up frame. The synthetic capture rasterises flat coloured disks so their centroids can be observed. The treatment assumes a pinhole lens without distortion and identical camera settings between the calibration and room exposures.

- **Observed.** The calibration marker centroids are measured in the calibration PNGs. Six corresponding corners were clicked from each room image in order of low/high world-Y wall top, low/high jamb top, and low/high jamb foot. The left RGB supplies the west-face texture. The right RGB is the source for the recorded clicks. The method reads those clicks instead of opening the right PNG again.
- **Estimated.** The existing DLT/RQ/LM routine recovers each camera, and the existing stereo DLT triangulates the six matched corners with positive depth, at least 5° of parallax and at most 2 px of reprojection error. The fit constrains the west face to constant X, uses the two upper wall corners for lateral extent and top, and averages corresponding jamb coordinates. The six points have a 31 mm RMS spread about the fitted plane. Camera fit residuals were 0.061 and 0.064 px, with camera-center errors of 2.8 and 2.2 mm measured afterward.
- **Authored.** The survey frame is Z-up with a known alignment to the wall axes. The topology is two wall panels and a lintel, with square jambs, a shared floor datum per model, a uniform 0.18 m extrusion into +X and flat hidden-face colours. The visible colour is sampled from one view and retains baked illumination. The direct model uses the same export and collider layout with flat colours. Its nominal takeoff uses the left framing, roughly 2.5 m of assumed stand-off and a nominal 220 px focal length. The visible wall spans about 413 px and the door about 83×174 px. A front-on approximation and manual rounding gave a 4.70×3.05 m wall, a 0.94×1.98 m opening and a west face at X=2.80 m. The author had seen the fixture source, so this is a sighted quick blockout with nominal dimensions. It represents one level of direct modelling effort.

The reconstruction entry point accepts only the observation bundle. The capture stage uses renderer internals to synthesise RGB and writes no scene geometry, depth or camera matrices to that bundle. The reconstruction tests run in a temporary bundle, audit observation file opens with poison sidecars present, compare byte-identical outputs, and reject extra oracle fields. `planar_evaluation.py` uses the fixture geometry and true camera parameters after both models have been exported and timed. The held-out camera has a different position, orientation and focal length from both training views.

| Metric | RGB stereo | Direct blockout |
|---|---:|---:|
| Opening width error | 5.3 mm | 60.0 mm |
| Opening height error | 11.9 mm | 120.0 mm |
| West-face X error | 0.7 mm | 100.0 mm |
| Solid collision volume intersection over union | 0.881 | 0.242 |
| Held-out silhouette intersection over union | 0.964 | 0.911 |
| Held-out depth RMSE on common hit pixels | 1.0 mm | 99.3 mm |
| Held-out reference pixels hit | 99.24% | 94.01% |
| Held-out RGB MAE on common hit pixels (8-bit scale) | 3.55 | 50.73 |
| Build, export and validate, median of seven warm trials | 167.1 ms | 7.2 ms |
| Godot load, instantiate and attach colliders, one headless sample | 3.755 ms | 1.869 ms |
| GLB bytes | 22,400 | 5,500 |

Solid IoU is the intersection over union of the disjoint box volumes in world coordinates. It is sensitive to normal-direction offsets in a thin wall. The RGB result measures the projected atlas against the flat-colour blockout and includes differences in the material treatment. The build timing excludes image capture, human work, process startup, evaluation and Godot. Implementation cost was 66 nonblank source lines excluding comments for the four stereo-specific functions versus 7 for the direct builder, plus 41 shared lines for meshing, atlas production and export wiring. This counts added function body and declaration lines, excludes the reused pipeline, harness and fixtures, and does not estimate staff time. Stereo required 12 manual 2D picks and the reusable calibration target. The direct model required seven manually placed geometry coordinates and a wall thickness. Each result has 36 triangles, three static box colliders and a 576×288 embedded atlas. Godot 4.6.3 loaded the materials and passed all four ray checks for both models. Its log also reports a Windows root-certificate-store read error during startup.

Run from the `b-research` root in PowerShell. Use a fresh output directory for independent runs, or reuse the path below to refresh the experiment artifacts.

```powershell
python -B -m reconstruction.planar_fixture runs/RECON-RGB/observations
python -B -m reconstruction.planar_experiment runs/RECON-RGB/observations runs/RECON-RGB/stereo
python -B -m reconstruction.planar_baseline runs/RECON-RGB/direct
python -B -m reconstruction.planar_evaluation runs/RECON-RGB --repeats 7
python -B -m unittest discover -s reconstruction/tests -v
python -B -m unittest discover -s tests -v

$env:APPDATA = Join-Path $PWD '.runtime/planar'
$env:LOCALAPPDATA = $env:APPDATA
New-Item -ItemType Directory -Force $env:APPDATA | Out-Null
$editor = 'C:/Pratham/RE-1/agent-bootstrap/state/engines/godot-4.6.3/editor/Godot_v4.6.3-stable_windows_arm64_console.exe'
& $editor --headless --path reconstruction/planar_godot --log-file (Join-Path $PWD 'runs/RECON-RGB/godot.log') --script res://check.gd -- (Join-Path $PWD 'runs/RECON-RGB')
```

`runs/RECON-RGB/metrics.json` records raw timings, errors, asset sizes and hashes. `stereo/estimate.json` records the camera estimates and triangulated landmarks. Each model directory contains `partition.glb`, `collision.json` and `atlas.png`. `reconstruction/planar_godot/check.gd` demonstrates GLB loading and converts the supplied Godot-axis bounds into static box colliders. `godot_headless.json` records the physics and asset checks. `renders/held_out_comparison.png` and `held_out_{oracle,stereo,direct}.png` are CPU raycasts of the isolated partition and exported atlas. `renders/held_out_context.png` shows the fixture from the same camera. The comparison shows some texture stretching at the trim and solid-colour jambs.

The demonstrated scope is one aligned synthetic partition with strong overlap, manual correspondences, accessible calibration targets and known scale. The held-out test samples one west-side camera. The experiment does not establish automatic matching, monocular depth, unknown-camera calibration from the room images alone, recovery of hidden geometry, stairs or whole-room reconstruction. Headless timings measure setup only. Interactive frame time and player-scale traversal were not measured.

## Local observations

- D is the Windows System Reserved volume. All work remains under C:. The sibling installation folder was inventoried by extension and file length only: 4,641 files totalling 24,353,799,427 bytes. Executable provenance and installation authorisation are still unverified; those files were neither executed nor extracted.
- OMP 19.4.9 and NVIDIA `nvidia/moonshotai/kimi-k3.1-pro` returned `KIMI_OK`. Codex, Antigravity and both OpenCode routes were invoked noninteractively. OpenRouter's free daily limit and OpenCode Zen's free quota interrupted two sessions; one Nemotron session was resumed through Zen, while the interrupted Flash refinement was retained and tested rather than rerun unnecessarily.

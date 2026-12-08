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
- The laptop runs Windows 11 ARM64 on an eight-core Snapdragon X X1-26-100 with about 16 GB RAM and integrated Adreno X1-45 graphics. Dedicated VRAM is unverified. Epic recommends 32 GB RAM and 8 GB graphics memory. Godot offers an official Windows ARM64 editor and a public third-person shooter sample. Godot is a candidate for a benchmark with an original test level. No engine has been selected or benchmarked. [Epic specifications](https://dev.epicgames.com/documentation/unreal-engine/hardware-and-software-specifications-for-unreal-engine) · [Godot Windows downloads](https://godotengine.org/download/windows/) · [Godot TPS sample](https://github.com/godotengine/tps-demo)

## Local observations

- D is the Windows System Reserved volume with approximately 20 MiB free. The isolated bootstrap uses the C workspace, which had about 742 GiB free during inspection.
- The sibling installation folder was inventoried by extension and file length. The audit counted 4,641 files totalling 24,353,799,427 bytes. Executable provenance is unverified and the folder includes replacement-looking executable and Steam library files. Files were neither executed nor extracted.
- Full five-agent readiness remains pending. The NVIDIA model identifier and access were unverified and the Oh My Pi executable was absent from PATH. Pi Coding Agent 1.2.0 is a separate runtime and its model listing reported no available models.

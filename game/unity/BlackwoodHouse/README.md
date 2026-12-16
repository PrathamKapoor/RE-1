# Blackwood House — Unity visual slice

Unity **6000.7.0f1**, native Windows ARM64, URP, Mono, Direct3D 11. Original interconnected survival-horror slice with a licensed Gawain character and modern third-person controller. The entrance hall, dining room and corridor connect to an upper study, storage room and safe room. This is not the Spencer Mansion campaign and does not contain RE1 assets.

The accepted opening chapter passes **49/49 physical assertions**, the dining-key baseline passes **44/44** at Medium, High, and 800×600, and the final candidate passes **121/121 EditMode** and **4/4 PlayMode** tests. See the [production evidence gallery](evidence/production/README.md) for screenshots, video, reports, telemetry, save fixtures, and build records.

## Launch

From `agent-bootstrap` after building:

```powershell
& "build\Unity-WindowsARM64\BlackwoodHouse.exe"
```

Controls: **WASD** camera-relative movement, **Shift** run, **mouse** continuous camera, **RMB** shoulder aim, **LMB** fire, **R** reload/retry, **E** interact/use, **E/Space** skip the safe-room clock, **Tab/I** inventory, **F5** save, **F9** load, **Esc** pause/resume, **F1** Low graphics, **F2** Medium graphics, **F3** High graphics. One steward encounter, hitscan combat, timed reloads, a six-slot inventory and a hall-fuse/relay/dining-door gate are implemented. The safe room has two independent routes: use the dining key, or restore power, read the displaced study ledger and pull storage service line III. The service route triggers a steward investigation and an automatic safe-room checkpoint with a skippable clock payoff. Title New Game, Continue, death/retry, graphics profiles and independent SFX/ambient levels are included. Original spatial ambience, surface footsteps and event cues are included. Ammo boxes bank up to 255 reserve rounds; standard reload transfers available reserve into the magazine. Save schema v4 preserves chapter flags, steward state and expanded-room checkpoints; valid v1/v2/v3 saves migrate with their prior room and resource behavior. The full campaign and original RE1 integration remain incomplete.

## Restore local asset payloads

Binary payloads are intentionally excluded from Git. Restore them from `agent-bootstrap` before building:

```powershell
python game\unity\tools\download_polyhaven.py
python game\unity\tools\download_people.py
python game\unity\tools\download_gawain.py
```

The downloaders verify published hashes or Git LFS revisions. Gawain restoration is local-only under its EULA.

## Rebuild scene and player

Run from `agent-bootstrap`:

```powershell
$unity = "C:\Program Files\Unity\Hub\Editor\6000.7.0f1\Editor\Unity.exe"
$project = "$PWD\game\unity\BlackwoodHouse"
& $unity -batchmode -quit -projectPath $project -executeMethod BlackwoodHouse.Editor.VisualSliceBuilder.Build
& $unity -batchmode -quit -projectPath $project -executeMethod BlackwoodHouse.Editor.PlayerBuilder.BuildWindowsArm64
```

The player builder writes `build/Unity-WindowsARM64/BlackwoodHouse.exe` and `build-report.json` with `architecture=ARM64` and `Mono2x`.

## Verify

```powershell
& $unity -batchmode -projectPath $project -runTests -testPlatform EditMode -testFilter BlackwoodHouse.Tests -testResults "$PWD\.runtime\unity\editmode-results.xml"
& $unity -batchmode -projectPath $project -runTests -testPlatform PlayMode -testFilter BlackwoodHouse.Tests -testResults "$PWD\.runtime\unity\playmode-results.xml" -blackwood-save-dir "$PWD\.runtime\unity\playmode-save" -blackwood-audio-evidence "$PWD\.runtime\unity\audio-capture"
python tools\unity_physical_accept.py --self-test --launcher build\Unity-WindowsARM64\BlackwoodHouse.exe --evidence .runtime\unity\harness-self-test
python tools\unity_physical_accept.py --launcher build\Unity-WindowsARM64\BlackwoodHouse.exe --evidence .runtime\unity\physical-001
python tools\unity_physical_accept.py --chapter-route --launcher build\Unity-WindowsARM64\BlackwoodHouse.exe --evidence .runtime\unity\physical-chapter-001
python tools\unity_physical_accept.py --width 800 --height 600 --launcher build\Unity-WindowsARM64\BlackwoodHouse.exe --evidence .runtime\unity\physical-800x600
& "build\Unity-WindowsARM64\BlackwoodHouse.exe" -blackwood-capture "$PWD\.runtime\unity\offline-capture" -blackwood-save-dir "$PWD\.runtime\unity\offline-capture\save"
& "build\Unity-WindowsARM64\BlackwoodHouse.exe" -blackwood-capture "$PWD\.runtime\unity\title-800x600" -blackwood-menu -blackwood-save-dir "$PWD\.runtime\unity\title-800x600\save" -screen-width 800 -screen-height 600 -screen-fullscreen 0
```

Physical acceptance hashes the complete package tree and gameplay assembly, launches a fresh process with an isolated save directory, verifies foreground focus, uses only physical keyboard/mouse input and asserts read-only telemetry for title/New Game, movement, pickups, inventory blocking, relay installation, combat, actual enemy-caused death and retry, room traversal, save/load, title Continue, stairs, pause/resume and graphics switching. `--chapter-route` preserves the living steward and exercises the register, displaced ledger, service line III, investigation, clock skip, automatic v4 saves and chapter-aware Continue instead of the key unlock. Use `--quality Low`, `--quality Medium` or `--quality High` for performance comparisons and `--width`/`--height` for resolution coverage. The harness captures only the game client and fails on any unmet assertion or focus loss; its self-test covers the resolution-scaled pause-menu click. The report records startup time, frame-time percentiles and peak working-set memory. Offline capture uses the real player camera without physical input; adding `-blackwood-menu` captures the IMGUI title at the requested resolution. Offline images are rendered evidence, not a substitute for physical acceptance.

Append `--video` to the physical command to record `gameplay.mp4` from sequential game-client frames. Recording requires `python -m pip install --user imageio-ffmpeg`; the MP4 uses the measured capture rate so its duration remains real-time.

## Asset restrictions

- Poly Haven CC0 assets: `ThirdPartyNotices/PolyHaven.json`.
- PeopleSansPeople Apache-2.0 subset: `ThirdPartyNotices/PeopleSansPeople.json`.
- Gawain: local-only source assets under `Assets/ThirdParty/Gawain`, excluded from Git under its embedded-media/non-commercial EULA. Licence and attribution: `ThirdPartyNotices/Gawain-LICENSE.md` and `ThirdPartyNotices/Gawain.json`.
- `hanging_picture_frame_01` and `hanging_picture_frame_02` are rejected because imported glass spans tens of metres and occludes the scene. `fancy_picture_frame_01` is used instead.

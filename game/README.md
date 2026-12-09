# Relay Annex

## Native Windows ARM64

The Godot 4.6.3 Standard project is in `game/godot/`. The player and drone are Godot `CharacterBody3D` nodes. The shoulder camera is a `Camera3D` with a collision sweep. The facility uses original procedural placeholder geometry, a physics-driven shutter and six visible stair treads over an incline collider.

From the worktree root, with the official editor and an installed Windows ARM64 template:

```powershell
powershell.exe -NoProfile -ExecutionPolicy Bypass -File game/godot/native.ps1 test
powershell.exe -NoProfile -ExecutionPolicy Bypass -File game/godot/native.ps1 export
```

The script stages the project, caches and build under ignored `game/.runtime/native/`. Pass `-Editor <path>` if the editor lives elsewhere. Run the staged project from the signed editor for interactive play. Escape opens sensitivity and FOV controls. Use the movement, aim, fire, interaction and reset keys in the table below.

Kimi ran 26 headless and 26 rendered checks. Physical Windows scancode/mouse events also moved through the shutter, fired, reset and opened settings; evidence is under `runs/NATIVE-OS/evidence-console-scancode/`. The exact portable build passed the same 26 rendered checks. Windows Application Control still blocks the unsigned single-file export, so the working package uses unmodified signed Godot binaries and `RelayAnnex.pck` via `build/RelayAnnex/Play.cmd`. [Portable build evidence](../build/RelayAnnex/BUILD-INFO.json)

The environment layout, collision builders and procedural art are in `facility.gd` and `placeholder.gd`. The player, drone, shutter, pickup and HUD each have their own script.

## Reconstruction adapter (experimental)

`reconstruction_environment.gd` imports the authorised synthetic GLB and its collision sidecar; `reconstruction_room.tscn` is a separate scene and does not replace Relay Annex. The controller's camera mesh mask and step-height support are opt-in. The adapter instantiated all 402 collision boxes and passed 14 headless plus 20 rendered checks, including a continuous doorway/stair route and camera clearance against both JSON collision and visible triangles.

```powershell
$editor = "C:/Pratham/RE-1/agent-bootstrap/state/engines/godot-4.6.3/editor/Godot_v4.6.3-stable_windows_arm64_console.exe"
$fixture = "C:/Pratham/RE-1/agent-bootstrap/runs/recon_visual"
$evidence = "C:/Pratham/RE-1/agent-bootstrap/runs/ENV-001/local-rendered"
New-Item -ItemType Directory -Force $evidence | Out-Null
& $editor --headless --path game/godot --fixed-fps 60 --quit-after 600 --script res://checks/reconstruction_route.gd -- --reconstruction $fixture --evidence $evidence
& $editor --path game/godot --resolution 1280x720 --max-fps 120 --quit-after 2400 --script res://checks/reconstruction_route.gd -- --reconstruction $fixture --evidence $evidence
# Interactive: & $editor --path game/godot res://reconstruction_room.tscn -- --reconstruction $fixture
```

The corrected artifact passes 17 reconstruction tests and all 14/20 adapter checks. Welded boundary edges fell to 1.84%, both named support gaps are closed, and the sampled 2.36 cm collision protrusion is removed. **16.80%** of atlas texels remain explicit unobserved fallback, 798 perimeter/occluded boundary edges remain, and noisy ceiling completion is limited; this is not full unseen-surface recovery. Kimi inspected the corrected renders. Independent Nemotron visual review remains refusal/quota blocked, and physical OS input is unverified for this adapter. [Corrected reconstruction result](../runs/RECON-VISUAL-001/result.json)

## Signal Station progression slice

`progression.tscn` is a separate three-room original slice with functional doors, a stack-limited inventory, a fuse-and-relay puzzle and versioned checkpoints. Save revisions are staged and published under unique immutable filenames; loading validates the newest complete revision without changing live state on failure. Fresh-process restoration, corrupt/incompatible files, death/reset and inventory limits are covered.

```powershell
powershell.exe -NoProfile -ExecutionPolicy Bypass -File game/godot/progression.ps1 test
powershell.exe -NoProfile -ExecutionPolicy Bypass -File game/godot/progression.ps1 render
powershell.exe -NoProfile -ExecutionPolicy Bypass -File game/godot/progression.ps1 play
```

The integrated route passed 35 state checks, 5 fresh-process checks, 15 headless controller checks and 20 rendered checks, with seven screenshots. At 1280×720 it measured 963.444 ms first draw, 16.665 ms mean and 16.738 ms p95 over 1,018 post-warm-up intervals. Input was Godot-injected; physical OS input is unmeasured for this slice. [Progression result](../runs/PROG-001/result.json)

## Reconstructed progression slice

`reconstruction_progression.tscn` combines the corrected GLB/collision with the progression systems. A fuse-and-relay puzzle unlocks a continuous west–east doorway; inventory, acquired items, door/puzzle state, pose and vitals persist in immutable checkpoints. A fresh Godot process restores the east checkpoint and rejects corrupt, incompatible or inconsistent saves without mutating live state.

```powershell
powershell.exe -NoProfile -ExecutionPolicy Bypass -File game/godot/reconstruction_progression.ps1 test
powershell.exe -NoProfile -ExecutionPolicy Bypass -File game/godot/reconstruction_progression.ps1 render
# Interactive:
& $editor --path game/godot res://reconstruction_progression.tscn -- --reconstruction $fixture
```

The integrated slice passed all 81 legacy checks and 22 new integration checks. Its rendered route measured 1.204 s first draw and 16.738 ms p95 over 370 samples at 1280×720. Input was Godot-injected; physical OS input is unverified for this slice. [Unified result](../runs/UNIFY-001/result.json)

## Historical browser prototype
Relay Annex is an original third-person controller test with two rooms, a working shutter, a narrow hall, six steps, a drone and two pickups. All models and scenery are procedural placeholder boxes. The offline build uses Canvas 2D for presentation and requires a desktop browser with Pointer Lock.

## Run the build

From the worktree root in PowerShell:

```powershell
node game/build.cjs
```

Open `game/.runtime/build/RelayAnnex.html` in Chrome and choose **Capture mouse and start**. The build is a single HTML file with no network dependencies. `game/index.html` is the unbundled source entry.

| Input | Action |
|---|---|
| WASD | Move relative to mouse yaw |
| Shift + WASD | Run |
| Mouse | Look |
| Hold right mouse | Ease into shoulder aim |
| Hold left mouse | Fire at a fixed cadence using charges |
| E | Use the nearest reachable door or pickup shown in the prompt |
| R | Reset the level and keep the session's camera settings |
| Esc | Release the mouse and pause |
| F2 | Toggle frame interval, startup, coordinates, yaw/pitch, FOV, aim blend, camera distance, ground state and shot count |

Mouse sensitivity, vertical walk FOV and vertical aim FOV are adjustable below the surface. From spawn, approach the shutter until its interaction prompt appears, open it, and continue through the hall and up the steps. Aim at the drone in the upper room. The entry room has spare charges on the left. The upper room has a repair kit on the right. Press E near the shutter again to close it. It waits while a living actor occupies the threshold.

## Verification

```powershell
node --test game/tests/*.test.cjs
node game/build.cjs
$env:CTRL_PACKAGED_HTML = (Resolve-Path game/.runtime/build/RelayAnnex.html).Path
node --test game/tests/*.test.cjs
node game/run-headless.cjs
```

The packaged test evaluates the exact HTML script contents against a simulated DOM and Canvas adapter. It exercises the real gameplay and produces pixels using the production rasterizer. The Node surface runner scripts the room-to-room route, checks the staircase and drone outcome, and saves rendered PNGs and a timing report in `game/.runtime/capture/`.

On Windows ARM64 with Node 24.21.0, one freshly started process reached the first game frame at 87.399 ms from Node's process time origin. After 31 warm-up frames, 391 route frames at 480×270 averaged 3.592 ms for one simulation step plus rasterization, with p95 of 4.378 ms. Final process RSS was 83,456,000 bytes. Measurements exclude PNG encoding, browser presentation, refresh pacing and input latency. Live Chrome interaction and browser presentation timing remain unverified on this host. The fallback build is HTML and has no native Windows executable export.

## Source boundaries

- `gameplay.js` runs fixed-step simulation, collision, camera collision and settings, interactions and combat.
- `level.js` defines collision volumes and spawns separately from decorative boxes. Change the layout by supplying a new level descriptor. Replace placeholder visuals via the scene adapter while retaining collision bounds and actor state. Authored mesh rendering would require an expansion of the current box renderer or a new scene adapter.
- `render.js` rasterizes and depth-tests world geometry. `browser.js` owns input and display. `run-headless.cjs` uses the same simulation, camera, scene and renderer for PNG capture.

[Engine feasibility](ENGINE_FEASIBILITY.md) · [Source and binary inventory](SOURCES.json)

# Relay Annex

## Native Windows ARM64

The Godot 4.6.3 Standard project is in `game/godot/`. The player and drone are Godot `CharacterBody3D` nodes. The shoulder camera is a `Camera3D` with a collision sweep. The facility uses original procedural placeholder geometry, a physics-driven shutter and six visible stair treads over an incline collider.

From the worktree root, with the official editor and an installed Windows ARM64 template:

```powershell
powershell.exe -NoProfile -ExecutionPolicy Bypass -File game/godot/native.ps1 test
powershell.exe -NoProfile -ExecutionPolicy Bypass -File game/godot/native.ps1 export
```

The script stages the project, caches and build under ignored `game/.runtime/native/`. Pass `-Editor <path>` if the editor lives elsewhere. Run the staged project from the signed editor for interactive play. Escape opens sensitivity and FOV controls. Use the movement, aim, fire, interaction and reset keys in the table below.

Kimi ran the rendered route in the signed editor. It drove the game with Godot input events and fixture positioning, and recorded five viewport screenshots, first-draw time and frame intervals. Windows Application Control blocked the earlier unsigned release before launch. The regenerated export and physical OS keyboard and mouse input remain unverified. [Native evidence and build hashes](../CTRL-REFINE-1.result.json)

The environment layout, collision builders and procedural art are in `facility.gd` and `placeholder.gd`. The player, drone, shutter, pickup and HUD each have their own script.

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

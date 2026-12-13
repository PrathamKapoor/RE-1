# Current project status

## Accepted playable foundation

Blackwood House is an original procedural survival-horror technical prototype, not the Spencer Mansion campaign and not an RE1 asset integration. It currently provides interconnected rooms, third-person movement and aiming, a skeletal character, one steward encounter, puzzles, limited inventory, save/load, and keyboard-accessible menus.

**Launch:** `state/engines/godot-4.6.3/editor/Godot_v4.6.3-stable_windows_arm64_console.exe --main-pack worktrees/b-package/game/.runtime/native/build/RelayAnnex.pck`

**Package:** source `1aaba4893d2d2f3a422b6ddee3ee951e5d2c465f`; SHA-256 `8252a0a26103d0d7b951a7238ce188cb6c3a01707ddeab00a58a263860011913`. Use the signed Godot runtime; the unsigned single-file EXE remains blocked by Windows Application Control.

| Area | Accepted evidence |
|---|---|
| Physical gameplay | **34/34 outcomes**, including combat, progression, checkpoint restore, inventory, journal, settings, pause, and clean exit |
| Ordinary performance | **58.34 FPS**, **24.57 ms P95**, **30.34 ms P99**, **496.55 ms worst frame**, **49,958,715-byte** engine static peak |
| Harness and visual gates | **89 acceptance tests**; **145 Phase B tests**; independent Nemotron visual pass on actual package frames |
| Continuous recording | **34/34 outcomes**; real-time-capped MJPEG AVI, **101.73 s at 30 FPS**, with `movie_fixed_simulation=true` |
| RGB reconstruction | Depth/camera-ground-truth-free partition experiment; input-boundary tests and all eight Godot collision checks reproduced; direct blockout comparison committed |
| Character and camera | **48 controller checks**, including skeletal loading, camera collision, shoulder-anchor recovery, corner visibility, and close-boom framing |

Evidence: [ordinary report](worktrees/b-production/runs/B-PROD-FINAL-PERF-005/B-PROD-PHYSICAL-001-20261213T133357471267Z-d97542e2/evidence/report.json) · [real-time movie report](worktrees/b-production/runs/B-PROD-REALTIME-MOVIE-002/B-PROD-PHYSICAL-001-20261213T125220559836Z-8fb0a006/evidence/report.json) · [AVI](worktrees/b-production/runs/B-PROD-REALTIME-MOVIE-002/B-PROD-PHYSICAL-001-20261213T125220559836Z-8fb0a006/evidence/gameplay.avi).

## Open gates

| Gate | Current state |
|---|---|
| Environment correction | Geometry regressions are green; focused texture-projection repair remains in progress |
| Recording duration | The meaningful route is approximately two minutes, below the five-minute target; do not pad it with idle time or resets |
| Frame spikes | Occasional worst frames exceed 300 ms; P95/P99 and movie-mode timing are reported separately |
| RE1 installation provenance | Only directory metadata is established; affected operations still require explicit owner/provenance authorisation |
| Single-file launcher | Unsigned export is blocked by Windows Application Control; use the signed runtime and PCK |
| Campaign completion | No proprietary RE1 architecture, rooms, Chris, or campaign content is integrated |

Production integration is currently at `c5cb9cfe205256e63443cae2350c84f138a90ae8`; the packaged game code remains pinned above so evidence can be reproduced exactly. `PROGRESS.md` contains the concise current milestone. `RESEARCH.md` and `SOURCE_INVENTORY.json` record the RGB experiment and its limits. The execution ledger records actual external agent invocations rather than planned delegation.

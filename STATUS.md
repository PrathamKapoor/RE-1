# Current project status

## Accepted playable foundation

Blackwood House is an original procedural survival-horror technical prototype, not the Spencer Mansion campaign and not an RE1 asset integration. It provides interconnected rooms, third-person movement and aiming, a skeletal character, one steward encounter, puzzles, limited inventory, save/load, and keyboard-accessible menus.

**Launch:** `state/engines/godot-4.6.3/editor/Godot_v4.6.3-stable_windows_arm64_console.exe --main-pack worktrees/b-package/game/.runtime/native/build/RelayAnnex.pck`

**Package:** source `1aaba4893d2d2f3a422b6ddee3ee951e5d2c465f`; SHA-256 `8252a0a26103d0d7b951a7238ce188cb6c3a01707ddeab00a58a263860011913`. Use the signed Godot runtime; the unsigned single-file EXE remains blocked by Windows Application Control.

| Area | Accepted evidence |
|---|---|
| Ordinary physical gameplay | **34/34 outcomes**, including combat, progression, checkpoint restore, inventory, journal, settings, pause, and clean exit |
| Recorded physical gameplay | **41/41 outcomes** with combat, progression, UI, and full camera surveys in seven distinct spaces |
| Ordinary performance | **58.34 FPS**, **24.57 ms P95**, **30.34 ms P99**, **496.55 ms worst frame**, **49,958,715-byte** engine static peak |
| Harness and visual gates | **147 Phase B tests**; **15 browser-reference tests**; independent Nemotron visual pass on actual package frames; item inspection recaptured after redraw |
| Continuous recording | **41/41 outcomes**, **253.53 s at 30 FPS**, `movie_fixed_simulation=true`; approximately five minutes without idle padding or repeated resets |
| Environment reconstruction | Corrected GLB/collision/atlas; **89.59% observed texel coverage**, **40.36 dB PSNR**, **zero fallback pixels**; adapter and progression checks pass |
| RGB reconstruction | Depth/camera-ground-truth-free partition experiment; input-boundary tests and all eight Godot collision checks reproduced; direct blockout comparison committed |
| Character and camera | **48 controller checks**, including skeletal loading, camera collision, shoulder-anchor recovery, corner visibility, and close-boom framing |

Evidence: [ordinary report](worktrees/b-production/runs/B-PROD-FINAL-PERF-005/B-PROD-PHYSICAL-001-20261213T133357471267Z-d97542e2/evidence/report.json) · [extended movie report](worktrees/b-production/runs/B-PROD-FIVE-MINUTE-004/B-PROD-PHYSICAL-001-20261213T163007297530Z-9a404646/evidence/report.json) · [AVI](worktrees/b-production/runs/B-PROD-FIVE-MINUTE-004/B-PROD-PHYSICAL-001-20261213T163007297530Z-9a404646/evidence/gameplay.avi) · [environment comparison](worktrees/b-env/runs/B-ENV-002/texture-finish/comparisons/contact-sheet.png).

## Open gates

| Gate | Current state |
|---|---|
| Campaign scope | The original prototype has one enemy and a short puzzle loop; it is not a complete mansion campaign |
| Frame spikes | Occasional worst frames exceed 300 ms; ordinary and movie-mode timing are reported separately |
| RE1 installation provenance | Only directory metadata is established; affected operations require explicit owner/provenance authorisation |
| Single-file launcher | Unsigned export is blocked by Windows Application Control; use the signed runtime and PCK |
| Campaign assets | No proprietary RE1 architecture, rooms, Chris, or campaign content is integrated |

Production changes are committed on the production HEAD; the packaged game code remains pinned above for exact reproduction. `PROGRESS.md` contains the concise milestone. `RESEARCH.md` and `SOURCE_INVENTORY.json` record reconstruction provenance and limitations. `EXECUTION_AUDIT.json` and `state/execution-ledger.jsonl` record actual external agent invocations rather than planned delegation.

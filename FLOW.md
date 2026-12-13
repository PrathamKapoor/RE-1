# Development flow

## Current stage: integrated acceptance complete

1. **Foundation integrated:** camera/collision repair, recessed-door interaction, animated character, combat telemetry, keyboard menus, and wall-clock performance diagnostics.
2. **Gameplay accepted:** exact packaged build passes 34/34 ordinary physical outcomes and 41/41 recorded outcomes, including seven environmental camera surveys.
3. **Reconstruction accepted:** corrected environment boundaries/textures and a depth-independent RGB partition experiment have focused tests and Godot collision evidence.
4. **Records and publication:** `STATUS.md`, `PROGRESS.md`, `SOURCE_INVENTORY.json`, and `EXECUTION_AUDIT.json` are being synchronized with the accepted production HEAD before the focused commits are pushed.

## Dependencies and evidence

- Launch: `state/engines/godot-4.6.3/editor/Godot_v4.6.3-stable_windows_arm64_console.exe --main-pack worktrees/b-package/game/.runtime/native/build/RelayAnnex.pck`.
- Package source: `1aaba4893d2d2f3a422b6ddee3ee951e5d2c465f`; PCK SHA-256 `8252a0a26103d0d7b951a7238ce188cb6c3a01707ddeab00a58a263860011913`.
- Ordinary gameplay: `worktrees/b-production/runs/B-PROD-FINAL-PERF-005/`.
- Extended recording: `worktrees/b-production/runs/B-PROD-FIVE-MINUTE-004/`.
- Environment comparison: `worktrees/b-env/runs/B-ENV-002/texture-finish/`.
- Test gate: `python -B phase_b_test_gate.py` plus the exact-package physical route in `game/acceptance/mansion_route.py`.

## Next production slice

Expand meaningful enemy encounters and mansion content without breaking the pinned foundation. Keep physical acceptance read-only: no teleporting, item grants, forced doors, or progression edits. Record only measured outcomes and actual rendered frames. The Spencer Mansion campaign remains blocked by installation provenance and asset permissions, not by the reusable gameplay foundation.

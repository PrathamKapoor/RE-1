# Current project status

## Unity production slice — implemented and independently verified

Production engine: **Unity 6000.7.0f1**, native Windows ARM64, URP 17.7, Mono2x, Direct3D 11. Godot is retained only as rollback and behavioral reference.

**Launch:** `build/Unity-WindowsARM64/BlackwoodHouse.exe`

Controls: WASD, Shift run, mouse camera, RMB aim, LMB fire, R reload/retry, E interact/use, Tab/I inventory, F5 save, F9 load, Esc pause, F1 Low, F2 Medium, F3 High.

| Gate | Verified result | Evidence |
|---|---|---|
| Deterministic tests | **67/67 passed** | `reports/unity-production-final/editmode-results.xml` |
| Low profile | **44/44 physical assertions**, **45.210 FPS** | `reports/unity-production-final/profiles/low/report.json` |
| Ordinary Medium | **44/44 physical assertions**, **35.636 FPS** | `reports/unity-production-final/profiles/medium-ordinary/report.json` |
| High profile | **44/44 physical assertions**, **28.701 FPS** | `reports/unity-production-final/profiles/high/report.json` |
| Independent code review | Codex findings addressed before final build | `reports/unity-production-final/result.json` |
| Independent visual review | Nemotron found **no major visual bugs**; minor menu-contrast suggestion | `reports/unity-production-final/visual-review.jsonl` |
| Gameplay recording | 108.719 s, 1280×720, 870 frames, 8.002 FPS measured capture; decode verified | `reports/unity-production-final/gameplay.mp4` |
| Native player | ARM64 PE; **724,082,131 bytes**; Mono2x | `build/Unity-WindowsARM64/build-report.json` |
| Package identity | Tree `4dc683cad331af5ab9f54f58802b0ee37aae748fa6720a8bc8ed7f15b24d8b6e`; assembly `a19d9bc97b2fd0857bd21b9c34a52f2e6842f53675c97628c4a6bf084765cc7c` | `reports/unity-production-final/report.json` |

The physical harness verifies title/New Game, movement, camera, fuse and ammo pickups, inventory blocking, relay unlock, combat, actual enemy-caused death, checkpoint retry, dining key, study/storage/safe-room traversal, checkpoint load, title Continue, pause/resume and graphics switching. It uses physical input and read-only telemetry, hashes the complete package tree and fails on any unmet assertion.

## External implementation and review

- Flash recovered main-menu and graphics work; interrupted invocations were completed and verified by A0.
- Gemini implemented the data-driven study/storage/safe-room expansion.
- Codex independently identified integration blockers that were fixed before the final passing build.
- Nemotron independently inspected the actual title, study, storage, safe-room, retry and profile frames and found no major visual bugs.
- Execution records are preserved in `EXECUTION_AUDIT.json` and the persistent execution ledger.

## Remaining limitations

- This is a complete **short original technical slice**, not a full campaign or RE1 recreation.
- High profile is below 30 FPS at **28.701 FPS**; Low and ordinary Medium exceed 30 FPS.
- Menu non-highlighted text could have stronger contrast. Further animation, architecture and audio polish remains.
- RE1 interoperability remains subject to provenance and permissions; no proprietary RE1 assets are included.

See `PROGRESS.md` for the concise milestone and `game/unity/BlackwoodHouse/README.md` for exact build and verification commands.

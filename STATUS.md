# Current project status

## Unity production build — implemented and independently verified

Production engine: **Unity 6000.7.0f1**, native Windows ARM64, URP, Mono2x, Direct3D 11. Godot is retained only as a rollback and behavioural reference.

**Launch:** `build/Unity-WindowsARM64/BlackwoodHouse.exe`

Controls: WASD movement, Shift run, mouse camera, RMB aim, LMB fire, R reload, E interact/use, Tab/I inventory, F5 save, F9 load, Esc pause/resume. Ammo boxes bank reserve rounds; R transfers reserve rounds into the magazine.

| Gate | Verified result | Evidence |
|---|---|---|
| C4 combat and visuals | **16/16 EditMode tests**, **14/14 physical assertions**; Nemotron found no critical visual blockers | `reports/unity-c4-combat/` |
| Current deterministic tests | **32/32 passed**, including reserve exhaustion, partial reload, ammo banking, cap and v1 migration | `reports/unity-progression/editmode-results.xml` |
| Current physical gameplay | **24/24 assertions passed** in both recorded and ordinary runs | `reports/unity-progression/physical-005/report.json`, `reports/unity-progression/performance-002/report.json` |
| Independent implementation review | Gemini passed progression; Flash confirmed all four ammunition-review fixes and fresh evidence | `reports/unity-progression/flash-rereview.jsonl` |
| Gameplay recording | Real game-client MP4, 1280×720, 45.344 s, 8.005 FPS measured capture; decoded frames verified | `reports/unity-progression/physical-005/gameplay.mp4` |
| Native player | ARM64 PE; **709,445,559 bytes**; Mono2x, DX11 | `build/Unity-WindowsARM64/build-report.json` |
| Package identity | Tree `403410abd4d146a31e14677bdc439cbdc08cf6e771cd722869be3caeb655f669`; assembly `5db70dbc82f46161989b46f4626ad8c53e9870debedcf349c3f137e01d5de111` | `reports/unity-progression/performance-002/report.json` |
| Ordinary performance | **40.615 FPS**, **33.061 ms P95**, **34.312 ms P99**, **34.715 ms worst**; **2.812 s startup**; **1.323 GB peak** | `reports/unity-progression/performance-002/report.json` |

The physical harness hashes the complete package tree and gameplay assembly, launches a fresh process, verifies foreground focus, uses physical input, reads only telemetry and isolates save data per run. Any required assertion or focus failure fails the run.

## External implementation and review

- Codex implemented the progression slice through an audited external session; its worktree commit was blocked by `index.lock`, so the reviewed files were integrated by A0.
- Gemini independently reviewed progression and returned no findings.
- Flash rejected four initial ammunition issues. A0 implemented the fixes and tests; Flash confirmed all four source fixes. Fresh **32-test** and two **24-assertion** runs resolved its remaining stale-evidence objection.
- Execution records are preserved under `reports/unity-progression/`, `EXECUTION_AUDIT.json` and the persistent execution ledger.

## Resolved verification blocker

Earlier runs were interrupted by Windows' persistent **“Your battery is running low”** dialog. The dialog has cleared. Explicit foreground recovery remains in the harness, and both final routes completed without focus errors.

## Open production work

- Main menu, additional interconnected puzzles and broader campaign content are not complete.
- Low/Medium/High graphics profiles and their comparative measurements are not implemented.
- RE1 interoperability and original campaign integration remain blocked by the established provenance/permission gates; no RE1 proprietary assets are included.
- Non-blocking visual polish remains: stiff arm poses, possible stair-hand/frame contact, soft paintings and crushed shadow detail.
- Gawain raw assets remain local-only under their EULA and ignored by Git.

See `PROGRESS.md` for the concise milestone and `game/unity/BlackwoodHouse/README.md` for exact rebuild and verification commands.

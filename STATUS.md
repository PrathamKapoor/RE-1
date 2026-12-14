# Current project status

## Unity production build — implemented; progression physical gate partially verified

Production engine: **Unity 6000.7.0f1**, native Windows ARM64, URP, Mono2x, Direct3D 11. Godot is retained only as a rollback and behavioural reference.

**Launch:** `build/Unity-WindowsARM64/BlackwoodHouse.exe`

Controls: WASD movement, Shift run, mouse camera, RMB aim, LMB fire, R reload, E interact/use, Tab/I inventory, F5 save, F9 load, Esc pause/resume.

| Gate | Verified result | Evidence |
|---|---|---|
| C4 combat and visuals | **16/16 EditMode tests**, **14/14 physical assertions**; Nemotron found no critical visual blockers | `reports/unity-c4-combat/` |
| C4 gameplay recording | Real game-client MP4, 1280×720, 35.57 s, 8.014 FPS measured capture; decoded frames verified | `reports/unity-c4-combat/gameplay.mp4` |
| Progression deterministic tests | **27/27 passed** | `reports/unity-progression/editmode-results.xml` |
| Progression physical outcomes | **19 passed** through fuse, inventory, relay, combat, save, load and post-load movement | `reports/unity-progression/physical-001/report.json` |
| Full expanded route | **Partially verified**: 24-outcome completion blocked by persistent Windows low-battery dialog | `reports/unity-progression/result.json` |
| Native player | ARM64 PE; **709,444,535 bytes**; Mono2x, DX11 | `build/Unity-WindowsARM64/build-report.json` |
| Progression package identity | Tree `dc3c24c8ee43b08c111b54176f5c1d883abd8e642a8d03395ea785317303063d`; assembly `f5bc8ee76b25ae2a640ddcc2c49eb572ed80fef9b551d08aab0ddf79dc99f18b` | `reports/unity-progression/physical-001/report.json` |
| C4 ordinary performance | **40.734 FPS**, **33.350 ms P95**, **34.280 ms P99**, **34.401 ms worst**; **3.359 s startup**; **1.294 GB peak** | `reports/unity-c4-combat/package-identity/report.json` |

The physical harness hashes the complete package tree and gameplay assembly, launches a fresh process, verifies foreground focus, uses physical input, reads only telemetry and isolates save data per run. Any required assertion or focus failure fails the run.

## External implementation and review

- Codex implemented the progression slice through an audited external session; 11 progression tests and standalone compilation were reported by the worker.
- Gemini independently reviewed the actual diff and returned no findings. The integrated Unity build and all 27 EditMode tests subsequently passed.
- Execution records and the independent review are preserved under `reports/unity-progression/` and the persistent execution ledger.

## Open production work

- Complete the remaining physical stair/pause route after the Windows low-battery dialog clears. Later attempts aborted before assertions; the first attempt passed 19 outcomes before interruption.
- Main menu, additional puzzles, meaningful ammunition scarcity, broader campaign content and RE1 integration are not complete.
- Progression-build performance acceptance is incomplete. The interrupted sample reported 20.332 FPS and is not a final baseline.
- Non-blocking visual polish remains: stiff arm poses, possible stair-hand/frame contact, soft paintings and crushed shadow detail.
- Gawain raw assets remain local-only under their EULA and ignored by Git. No RE1 proprietary assets are included.

See `PROGRESS.md` for the concise milestone and `game/unity/BlackwoodHouse/README.md` for exact rebuild and verification commands.

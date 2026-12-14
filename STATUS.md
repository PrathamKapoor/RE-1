# Current project status

## Accepted Unity visual slice — implemented and physically verified

Production engine: **Unity 6000.7.0f1**, native Windows ARM64, URP, Mono2x, Direct3D 11. Godot is retained only as a rollback and behavioural reference.

**Launch:** `build/Unity-WindowsARM64/BlackwoodHouse.exe`

Controls: WASD camera-relative movement, Shift run, mouse continuous third-person camera, Esc release cursor, left click recapture.

| Gate | Verified result | Evidence |
|---|---|---|
| Scene and asset build | Native scene generated; oversized props rejected before save | `game/unity/BlackwoodHouse/Assets/Scenes/VisualSlice.unity` |
| EditMode tests | **7/7 passed** | `runs/C-PHYSICAL-001/editmode-results.xml` |
| Independent visual review | **ACCEPT WITH ISSUES**; all five blocking defects resolved | `runs/C-VISUAL-REVIEW-003/` |
| Native player | ARM64 PE; **693,944,816-byte** build; Mono2x, DX11 | `build/Unity-WindowsARM64/build-report.json` |
| Physical gameplay | **9/9 assertions**, no errors, clean exit | `runs/C-PHYSICAL-001/evidence/report.json` |
| Steady-state performance | **49.091 FPS**, **28.444 ms P95**, **29.679 ms P99**, **30.122 ms worst**; **3.219 s startup**; **1.246 GB peak** | `runs/C-PHYSICAL-001/performance/report.json` |
| Package identity | Launcher `c117ac28aedbd05fa04488fcb04ddec9b2dfb10548a635f56a6ec4d9fac5789f`; UnityPlayer `15a69f44bd7a44224ad9a05a2fa94d38f7b6089d8a81e0295b6997aab9af28c5` | `runs/C-PHYSICAL-001/evidence/report.json` |

Physical outcomes: fresh launch, walking, running, camera-relative strafing, backward movement, continuous mouse camera, dining-room entry and return, stair ascent, cursor release and clean exit. The harness hashes the exact executable, clicks the owned game client into focus, uses physical input and reads only game telemetry.

## Open production work

- Combat, enemies, inventory, puzzles, save/load and campaign progression are not yet migrated into Unity.
- Non-blocking visual polish remains: dim areas and muddy furniture silhouettes.
- A separate startup-adjacent 2.131-second shader hitch was observed; steady-state frame times are bounded as above.
- Gawain raw assets are local-only under their non-commercial embedded-media EULA and ignored by Git. The playable package embeds them as permitted; no RE1 proprietary assets are included.

See `PROGRESS.md` for the concise milestone and `game/unity/BlackwoodHouse/README.md` for exact rebuild and verification commands.

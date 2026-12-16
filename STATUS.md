# Current project status

## Unity opening-chapter checkpoint — local build verified; physical acceptance blocked

Production engine: **Unity 6000.7.0f1**, native Windows ARM64, URP 17.7, Mono2x, Direct3D 11. Godot is retained only as rollback and behavioral reference.

**Source:** `b57b6d471e9c172d77b315cfd288afda31513029` on `production/blackwood-house-continuation`  
**Launch:** `build/Unity-WindowsARM64/BlackwoodHouse.exe`

The player can restore power, read the optional SERVICE 03 register, revisit the study for a displaced `LINE III` ledger, pull storage service line III without consuming the dining key, trigger a living steward's investigation, and enter the safe room for an automatic checkpoint and skippable clock payoff. The dining-key route remains independent. Save schema v4 preserves chapter flags, steward state and resources while migrating valid v1/v2/v3 saves. Original spatial audio, surface footsteps, pause-safe menu cues and independent SFX/ambient levels are included.

Controls: WASD, Shift run, mouse camera, RMB aim, LMB fire, R reload/retry, E interact/use, E/Space skip clock, Tab/I inventory, F5 save, F9 load, Esc pause, F1 Low, F2 Medium, F3 High.

| Gate | Verified result | Evidence |
|---|---|---|
| Scene generation | Passed | `.runtime/unity/next-20261215-production/milestone-chapter/checkpoint-scene.log` |
| EditMode | **120/120 passed**, including v1/v2/v3 migration, chapter state, enemy snapshots and register priority | `.runtime/unity/next-20261215-production/milestone-chapter/checkpoint-editmode.xml` |
| PlayMode | **3/3 passed**, including paused-menu PCM, live voice gain and wall-blocked displacement | `.runtime/unity/next-20261215-production/milestone-chapter/checkpoint-playmode.xml` |
| Native player | ARM64 PE, Mono2x, build succeeded | `.runtime/unity/next-20261215-production/milestone-chapter/checkpoint-player-build.log` |
| Package identity | 194 files, **724,318,021 bytes**; tree `015c6380a68f514256bbe0450e0e0ad7f748a61531cbdeed274a01713b23df65`; gameplay assembly `a3f49d12a15bc0d3cfdb0445dade12a35e50e058a9528db9c630cbba89c710ca` | `.runtime/unity/next-20261215-production/milestone-chapter/package-hashes.json` |
| Rendered evidence | 14 real-player offline frames; chapter landmarks and steward keyring inspected | `.runtime/unity/next-20261215-production/milestone-chapter/offline-capture-checkpoint/` |
| Independent code review | Relay-priority finding repaired; no other concrete chapter defect found | `ChapterCodeReview` session result |
| Independent rendered review | All original High/Medium findings resolved after scene repairs and re-review | `ChapterVisualReview` session result |
| Physical acceptance | **Not run successfully on this candidate.** Windows is locked on `Windows Default Lock Screen`; both chapter attempts stopped before any assertion. | `.runtime/unity/next-20261215-production/milestone-chapter/physical-chapter-medium*/report.json` |

A0 integrated the chapter, repaired audio/visual/interaction findings, rebuilt and tested the player. A1/Codex implemented the bounded chapter source. Independent code and visual reviewers checked the final evidence. No commit has been pushed.

## Performance and rollback

Current-chapter performance is **unmeasured** because physical input is blocked. The last playable audio baseline measured **42.273 FPS on Medium** and the prior optimized High profile measured **34.633 FPS**, both at 1280×720 with recording disabled. These are baseline measurements, not claims about the chapter candidate.

The known playable audio package is preserved at `.runtime/unity/next-20261215-production/milestone-audio/Unity-WindowsARM64/`; its physical route passed **44/44** assertions. The earlier protected baseline remains available as well.

## Remaining problems and next playable goal

This is an original opening chapter, not a complete campaign. Physical route, death/retry, Continue, 800×600 acceptance, unscripted exploration and current performance still require an unlocked interactive Windows session. The harness's resolution-aware click defect is fixed, but its rerun is blocked by the same lock.

Next: unlock the workstation, then run the baseline route, `--chapter-route`, and `--width 800 --height 600` route from `game/unity/BlackwoodHouse/README.md`. Verify chapter persistence through death/retry and Continue, inspect normal-distance landmark readability and steward traversal, and record Medium/High performance with recording status. Do not push until the owner explicitly authorizes publication.

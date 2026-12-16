# Current project status

## Unity opening-chapter checkpoint — physically accepted

Production engine: **Unity 6000.7.0f1**, native Windows ARM64, URP 17.7, Mono2x, Direct3D 11. Godot is retained only as rollback and behavioral reference.

**Source:** `139611bd4158f93d8b8c2232d331ac166540e26b` on `production/blackwood-house-continuation`  
**Launch:** `build/Unity-WindowsARM64/BlackwoodHouse.exe`

The player can restore power, read the optional SERVICE 03 register, revisit the study for a displaced `LINE III` ledger, pull storage service line III without consuming the dining key, trigger a living steward's investigation, and enter the safe room for an automatic checkpoint and skippable clock payoff. The dining-key route remains independent. Save schema v4 preserves chapter flags, steward state and resources while migrating valid v1/v2/v3 saves. Original spatial audio, surface footsteps, pause-safe menu cues and independent SFX/ambient levels are included.

Controls: WASD, Shift run, mouse camera, RMB aim, LMB fire, R reload/retry, E interact/use, E/Space skip clock, Tab/I inventory, F5 save, F9 load, Esc pause, F1 Low, F2 Medium, F3 High.

| Gate | Verified result | Evidence |
|---|---|---|
| Scene generation | Passed | `.runtime/unity/next-20261215-production/milestone-chapter/escape-scene.log` |
| EditMode | **121/121 passed**, including migration, chapter state, enemy snapshots, register priority and investigation escape lane | `.runtime/unity/next-20261215-production/milestone-chapter/escape-editmode.xml` |
| PlayMode | **4/4 passed**, including paused-menu PCM, wall displacement and real-scene clock/death/retry/Continue persistence | `.runtime/unity/next-20261215-production/milestone-chapter/escape-playmode.xml` |
| Native player | ARM64 PE, Mono2x, build succeeded | `.runtime/unity/next-20261215-production/milestone-chapter/escape-player-build.log` |
| Package identity | 194 files, **724,319,077 bytes**; tree `1650577563ae42f5b659850ff11f3733324c7c745045334997c9494de48e1ec8`; gameplay assembly `658179f4c3c98536a623a8483e247ea24d5c0317f5b6700ade8e26bf1b93f046` | `.runtime/unity/next-20261215-production/milestone-chapter/package-hashes.json` |
| Chapter physical route | **49/49 passed**, Medium; live-steward investigation, service route, automatic saves, clock and Continue | `.runtime/unity/next-20261215-production/milestone-chapter/physical-chapter-medium-escape-lane/report.json` |
| Baseline physical route | **44/44 passed**, Medium; **44/44 passed**, High | `.runtime/unity/next-20261215-production/milestone-chapter/physical-baseline-medium-final/report.json`; `.runtime/unity/next-20261215-production/milestone-chapter/physical-baseline-high-retry-aware/report.json` |
| 800×600 physical route | **44/44 passed**, including resolution-scaled pause click; title readable and unclipped | `.runtime/unity/next-20261215-production/milestone-chapter/physical-800x600-camera-fixed/report.json` |
| Adaptive exploration | Furniture navigation, fuse/inventory, relay/register, dining patrol and natural death observed | `.runtime/unity/next-20261215-production/milestone-chapter/exploration/report.json` |
| Rendered evidence | 14 real-player offline frames; chapter landmarks and steward keyring inspected | `.runtime/unity/next-20261215-production/milestone-chapter/offline-capture-checkpoint/` |
| Independent code review | Relay-priority finding repaired; no other concrete chapter defect found | `ChapterCodeReview` session result |
| Independent rendered review | All original High/Medium findings resolved after scene repairs and re-review | `ChapterVisualReview` session result |

A0 integrated the chapter, repaired audio/visual/interaction findings, rebuilt and tested the player. A1/Codex implemented the bounded chapter source. Independent code and visual reviewers checked the final evidence. No commit has been pushed.

## Performance and rollback

Physical routes measured **40.303 FPS chapter Medium** (p95 **33.435 ms**), **41.970 FPS baseline Medium** (p95 **33.326 ms**), **34.409 FPS baseline High** (p95 **41.601 ms**), and **51.078 FPS at 800×600 Medium** (p95 **27.442 ms**). Recording was disabled; these are telemetry samples during the routes, not complete per-frame captures.

The known playable audio package is preserved at `.runtime/unity/next-20261215-production/milestone-audio/Unity-WindowsARM64/`; its physical route passed **44/44** assertions. The earlier protected baseline remains available as well.

## Remaining problems and next playable goal

This is an original, physically accepted opening chapter, not a complete campaign. Both routes, death/retry, Continue, migrated saves, live-steward investigation, the clock checkpoint, 800×600 input, adaptive exploration and current Medium/High performance are verified. The service-bell investigation now stops at the storage entrance rather than trapping the player beside line III.

Next: expand the interconnected campaign with another discovery/puzzle/revisit/encounter/relief sequence while preserving both opening routes. Do not push until the owner explicitly authorizes publication.

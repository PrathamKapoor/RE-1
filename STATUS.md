# Current project status

## Playable technical foundation

**Package:** `build/RelayAnnex/`

**Physical acceptance:** all three packed launchers passed Windows keyboard/mouse input with verified foreground focus and DPI-correct 1280×720 client captures. W/E movement and interaction, RMB/LMB aiming/firing, relative mouse motion, F5/F9, R reset and Esc pause/settings were exercised; every owned launcher exited with code 0. Evidence: `build/RelayAnnex-updated-evidence/os-{annex,reconstruction,signal}-physical/`.

Original procedural placeholders and authorised synthetic reconstruction only; this is not the Spencer Mansion campaign. The package includes the unmodified signed Godot 4.6.3 ARM64 runtime, direct per-scene packs, corrected reconstruction assets, licence notices, tested hashes and evidence links in `BUILD-INFO.json`.

| Area | Verified result | Evidence |
|---|---|---|
| Native gameplay | 26/26 headless checks | Movement, continuous camera, shoulder aim, collision, stairs, narrow corridors, shutter, combat, enemy/player damage, pickups, death/reset |
| Portable rendered build | 26/26 checks and five screenshots | `build/RelayAnnex-evidence/` |
| Physical OS input | All three scenes passed W/E, RMB/LMB, relative mouse, F5/F9, R and Esc with exit 0 | `build/RelayAnnex-updated-evidence/os-*-physical/` |
| Pause regression | 8/8 assertions in Signal Station and Reconstruction; physical pause HUD captured in both | `game/godot/checks/progression_pause_test.gd` |
| Portable performance | 1.008 s engine-to-first-draw; 16.636 ms mean; 16.845 ms p95 at 1280×720, 1,182 samples | `build/RelayAnnex-evidence/route.json` |
| Browser reference prototype | 15/15 tests; real Chromium movement/camera/fire | `game/tests/`, live browser smoke |
| Reconstruction | 17/17 tests; corrected GLB/collision/atlas; boundary edges reduced from 79.93% to 1.84% | `reconstruction/`, `runs/recon_visual/`, `runs/recon_visual_noisy/` |
| Independent reconstruction review | Nemotron **pass** after five confirmed image reads; no concrete visible defects; unseen-surface limits retained | `worktrees/nemotron/RECON-REVIEW.json`, `runs/RECON-REVIEW-RETRY/result.json` |
| REA | Pinned 7.0.0 + OMP MCP; managed-static sample recovered two methods/two call edges | `state/rea/`, `samples/` |
| Audio reuse | vgmstream r2168 decoded authorised SNGW/Ogg to 30.0 s mono PCM16 | `runs/ASSET-001/` |
| Execution audit | 35 verified external invocations: 29 completed and 6 failed; 3 separate OMP-internal subagents; no simulated external agents | `EXECUTION_AUDIT.json`, `state/execution-ledger.jsonl` |
| Ledger integrity | Duplicate-free canonical regeneration, including explicit out-of-worktree provider file attribution | `tools/audit_execution.py`, canonical ledger validation |
| Resource governance | 24 scheduler/ledger/audit tests passed; allocation and verification decisions preserved | `tools/resource_manager.py`, `HEXSEMBLY_RESOURCE_MANAGEMENT.md` |
| Visual QA | 48/48 tests; independent reviewer verdict **pass** | `visual_qa/`, `runs/VISQA-REVIEW-3/result.json` |
| Reconstruction adapter | 14 headless + 20 rendered checks on corrected artifact; all input-derived colliders and camera clearance | `game/godot/reconstruction_*`, `runs/recon_visual/main-rendered/` |
| Signal Station progression | 35 state + 5 restart + 15 headless + 20 rendered checks; fresh-process save/load | `game/godot/progression*`, `runs/PROG-001/` |
| Progression performance | 963.444 ms first draw; 16.665 ms mean; 16.738 ms p95 at 1280×720 | `runs/PROG-001/render-20261209-011907-599-26340/route.json` |

Gameplay source checkpoint: `d24539415e9a5e1fa2703c1ef7136101c5752298`.
Reconstruction checkpoint: `47e537a44a4d238f432dae7af2ea81af8a0f091c`.
Workflow/interoperability checkpoint: `2bca6451659ac62a62c4cdcaa062e2970ce8959a`.
Visual-QA checkpoint: `1fa23e6f3cdf35fd8b3f69740eac9bc96b139506`.
Native adapter checkpoint: `46b5107b46245e6681ab26d30c2495038c585217`.
Corrected reconstruction checkpoint: `afedd23bf64ae8fed33eb618d758650471b80066`.
Progression checkpoint: `d13d1ee143fb487de3503618f49c6c551c79e773`.
Execution/resource governance checkpoint: `92a7e25ff26b46bd8779cfa2d7a544c01f5b447d`.
Current acceptance/audit code checkpoint: `ae6e7cbc43034869f987c5481596142ebc9ec356`.

## Local RECON-RGB checkpoint

Local `b-research` evidence for RECON-RGB is available in `runs/RECON-RGB/` and documented in `RESEARCH.md`. The stereo partition used RGB observations and surveyed target coordinates, with fixture geometry and camera truth reserved for evaluation. Both model exports passed the isolated Godot material and physics checks. Reconstruction and repository suites passed 21 and 207 tests respectively. This checkpoint is local and awaiting integration review.

## Open gates

| Gate | Current state | Required next evidence |
|---|---|---|
| Single-file exported launcher | Windows Application Control blocks the unsigned Godot export before launch | An authorised trusted signing/execution environment; do not bypass policy. The portable signed-runtime build is physically accepted |
| Blender automation | Application Control blocks bundled Blender DLLs | Runnable authorised host or signed/allowed Blender distribution |
| RE1 installation provenance | Only directory metadata is verified | Owner/provenance and affected operation authorisations before target analysis or asset reuse |

## Next integration milestone

Automatic dispatch is integrated through `dispatcher.py`, `queue_cli.py`, and `orchestration.json`: 126 focused tests and 197 full-project tests passed, Codex issued a final pass in `worktrees/flash/ORCH-ACCEPT-TELEMETRY.json`, and a real Flash task published `{"answer":42}` after deterministic acceptance. The first relative-path smoke correctly failed closed when OpenCode wrote outside its assigned worktree; automatic OpenCode tasks must use explicit absolute output paths. Evidence is in `runs/ORCH-REAL-SMOKE/status.json`. Do not inspect Resident Evil binaries or assets until provenance and affected authorisations are explicit. The accepted technical build validates reusable gameplay only; it does not complete the owner's Spencer Mansion objective.

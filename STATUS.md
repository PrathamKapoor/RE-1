# Current project status

## Playable technical foundation

**Package:** `build/RelayAnnex/`

**Interactive warning:** every packed interactive scene currently hits a native Godot application-error dialog before input. Automated rendered routes pass, but packed play is not accepted while Codex and Gemini investigate `PACKFIX-001`/`PACKFIX-REVIEW`.

Original procedural placeholders and authorised synthetic reconstruction only; this is not the Spencer Mansion campaign. The package includes the unmodified signed Godot 4.6.3 ARM64 runtime, per-scene packs, corrected reconstruction assets, licence notices, and evidence in `BUILD-INFO.json`.

| Area | Verified result | Evidence |
|---|---|---|
| Native gameplay | 26/26 headless checks | Movement, continuous camera, shoulder aim, collision, stairs, narrow corridors, shutter, combat, enemy/player damage, pickups, death/reset |
| Portable rendered build | 26/26 checks and five screenshots | `build/RelayAnnex-evidence/` |
| Physical OS input | W/E traversed the shutter; RMB/LMB fired; R reset; Esc opened settings | `runs/NATIVE-OS/evidence-console-scancode/` |
| Portable performance | 1.008 s engine-to-first-draw; 16.636 ms mean; 16.845 ms p95 at 1280×720, 1,182 samples | `build/RelayAnnex-evidence/route.json` |
| Browser reference prototype | 15/15 tests; real Chromium movement/camera/fire | `game/tests/`, live browser smoke |
| Reconstruction | 17/17 tests; corrected GLB/collision/atlas; boundary edges reduced from 79.93% to 1.84% | `reconstruction/`, `runs/recon_visual/`, `runs/recon_visual_noisy/` |
| REA | Pinned 7.0.0 + OMP MCP; managed-static sample recovered two methods/two call edges | `state/rea/`, `samples/` |
| Audio reuse | vgmstream r2168 decoded authorised SNGW/Ogg to 30.0 s mono PCM16 | `runs/ASSET-001/` |
| Execution audit | 29 verified external invocations: 24 completed and 5 failed; 3 separate OMP-internal subagents; no simulated external agents | `EXECUTION_AUDIT.json`, `state/execution-ledger.jsonl` |
| Resource governance | 11 scheduler tests + 8 ledger/audit tests passed; six allocation decisions preserved | `tools/resource_manager.py`, `HEXSEMBLY_RESOURCE_MANAGEMENT.md` |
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
Execution audit snapshot: `ae36d94bac77ad8e0084e32ce184e09542dcde40`.

## Open gates

| Gate | Current state | Required next evidence |
|---|---|---|
| Packed interactive play | Native application-error dialog before input on every packed scene; automated routes and source-based input work separately | Codex implementation and Gemini independent root-cause investigation, then physical OS-input acceptance |
| Orchestration automation | Three refinement rounds ended with remaining Codex findings. The experimental dispatcher is not accepted; the preserved manual queue and real smoke evidence remain | No automatic integration control without a new reviewed fix plan |
| Independent reconstruction visual review | Corrected renders pass physics/import checks and Kimi inspection. Residual unseen-surface limits are documented. Nemotron's first review hit content safety; a bounded same-provider retry hit quota | Independent visual verdict when the assigned provider is available; do not circumvent refusals |
| Single-file exported launcher | Windows Application Control blocks the unsigned Godot export before launch | An authorised trusted signing/execution environment; do not bypass policy. The portable signed-runtime build works separately |
| Blender automation | Application Control blocks bundled Blender DLLs | Runnable authorised host or signed/allowed Blender distribution |
| RE1 installation provenance | Only directory metadata is verified | Owner/provenance and affected operation authorisations before target analysis or asset reuse |

## Next integration milestone

First resolve the packed interactive crash and prove all three launchers through physical OS input. Then retain the unified reconstruction/progression package, complete the independent visual verdict when available, and review any future orchestration fix plan against the preserved manual queue. Do not inspect Resident Evil binaries or assets until provenance and affected authorisations are explicit.

# Current project status

## Playable technical foundation

**Run:** `build/RelayAnnex/Play.cmd`

Original procedural placeholders only; this is not the Spencer Mansion campaign. The portable package includes the unmodified signed Godot 4.6.3 ARM64 runtime and `RelayAnnex.pck`, with licence notices and hashes in `BUILD-INFO.json`.

| Area | Verified result | Evidence |
|---|---|---|
| Native gameplay | 26/26 headless checks | Movement, continuous camera, shoulder aim, collision, stairs, narrow corridors, shutter, combat, enemy/player damage, pickups, death/reset |
| Portable rendered build | 26/26 checks and five screenshots | `build/RelayAnnex-evidence/` |
| Physical OS input | W/E traversed the shutter; RMB/LMB fired; R reset; Esc opened settings | `runs/NATIVE-OS/evidence-console-scancode/` |
| Portable performance | 1.008 s engine-to-first-draw; 16.636 ms mean; 16.845 ms p95 at 1280×720, 1,182 samples | `build/RelayAnnex-evidence/route.json` |
| Browser reference prototype | 15/15 tests; real Chromium movement/camera/fire | `game/tests/`, live browser smoke |
| Reconstruction | 15/15 tests; clean/noisy GLB, collision and texture experiments | `reconstruction/`, `runs/recon_demo/`, `runs/recon_noisy/` |
| REA | Pinned 7.0.0 + OMP MCP; managed-static sample recovered two methods/two call edges | `state/rea/`, `samples/` |
| Audio reuse | vgmstream r2168 decoded authorised SNGW/Ogg to 30.0 s mono PCM16 | `runs/ASSET-001/` |
| Visual QA | 48/48 tests; independent reviewer verdict **pass** | `visual_qa/`, `runs/VISQA-REVIEW-3/result.json` |
| Reconstruction adapter | 14 headless + 20 rendered checks; 402 colliders, continuous doorway/stair route and camera clearance | `game/godot/reconstruction_*`, `runs/ENV-001/` |

Gameplay source checkpoint: `d24539415e9a5e1fa2703c1ef7136101c5752298`.
Reconstruction checkpoint: `47e537a44a4d238f432dae7af2ea81af8a0f091c`.
Workflow/interoperability checkpoint: `2bca6451659ac62a62c4cdcaa062e2970ce8959a`.
Visual-QA checkpoint: `1fa23e6f3cdf35fd8b3f69740eac9bc96b139506`.
Native adapter checkpoint: `46b5107b46245e6681ab26d30c2495038c585217`.

## Open gates

| Gate | Current state | Required next evidence |
|---|---|---|
| Orchestration automation | Flash round one passed 46 tests but Codex found further races/lifecycle/parser defects; Gemini refinement round two is assigned | Codex third review, focused suite, migration of the preserved queue |
| Reconstruction visual quality | Physics/import checks pass, but seam/coverage defects and off-route support gaps remain. Nemotron's first review hit content safety; a bounded same-provider retry hit quota | Gemini geometry correction, Kimi visual inspection, then an available independent visual review without bypassing refusals |
| Single-file exported launcher | Windows Application Control blocks the unsigned Godot export before launch | An authorised trusted signing/execution environment; do not bypass policy. The portable signed-runtime build works separately |
| Blender automation | Application Control blocks bundled Blender DLLs | Runnable authorised host or signed/allowed Blender distribution |
| RE1 installation provenance | Only directory metadata is verified | Owner/provenance and affected operation authorisations before target analysis or asset reuse |

## Next integration milestone

Correct the reconstruction's measured seam/support defects and revalidate the existing Godot adapter. Then add room-graph progression, inventory, saving, and one deterministic puzzle without proprietary content. Preserve the portable build and rerun physical-input acceptance after integration. Do not inspect Resident Evil binaries or assets until provenance and affected authorisations are explicit.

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

Gameplay source checkpoint: `d24539415e9a5e1fa2703c1ef7136101c5752298`.
Reconstruction checkpoint: `47e537a44a4d238f432dae7af2ea81af8a0f091c`.

## Open gates

| Gate | Current state | Required next evidence |
|---|---|---|
| Orchestration automation | Flash round one passed 46 tests but Codex found further races/lifecycle/parser defects; Gemini refinement round two is assigned | Codex third review, focused suite, migration of the preserved queue |
| Visual QA | Codex resolved 14/15 initial findings; same-ID UV-island and material-threshold edge cases are in final correction | Same independent reviewer recheck and full suite |
| Nemotron reconstruction review | Provider content-safety rejection after reading authorised synthetic views | Recorded refusal remains; no alternative-provider circumvention |
| Single-file exported launcher | Windows Application Control blocks the unsigned Godot export before launch | An authorised trusted signing/execution environment; do not bypass policy. The portable signed-runtime build works separately |
| Blender automation | Application Control blocks bundled Blender DLLs | Runnable authorised host or signed/allowed Blender distribution |
| RE1 installation provenance | Only directory metadata is verified | Owner/provenance and affected operation authorisations before target analysis or asset reuse |

## Next integration milestone

Integrate the authorised synthetic reconstruction into the Godot environment adapter, then validate native traversal and visual-QA reports against its GLB/collision output. Add room-graph progression, inventory, saving, and one deterministic puzzle without proprietary content. Preserve the portable build and rerun physical-input acceptance after integration. Do not inspect Resident Evil binaries or assets until provenance and affected authorisations are explicit.

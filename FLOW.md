# Development flow

## Current stage: opening-chapter checkpoint; physical acceptance pending

1. **Foundation preserved:** third-person movement/camera, character animation, combat, inventory, title/death menus, room identities and the known playable packages remain intact.
2. **Core improvements integrated:** responsive UI, repaired room materials/lighting, measured profile optimizations, original spatial audio, surface footsteps and reviewed menu/mix behavior.
3. **Opening chapter implemented:** the powered register, displaced study ledger and storage service line III provide an independent safe-room route with steward investigation, automatic v4 checkpoints and a skippable clock payoff. The dining-key route remains available.
4. **Verification recorded:** 120/120 EditMode and 4/4 PlayMode tests pass, including real-scene clock/death/retry/Continue persistence; native build and offline player captures succeed; independent code and visual findings are resolved. The 800×600 title and resolution-click self-test also pass. Physical input is blocked by the locked Windows desktop, so the chapter is not yet physically accepted.

## Dependencies and evidence

- Launch: `build/Unity-WindowsARM64/BlackwoodHouse.exe`.
- Source: `b21a3f5d5d9bfcd9483305e2be0d4974e4669047` on `production/blackwood-house-continuation`.
- Checkpoint evidence: `.runtime/unity/next-20261215-production/milestone-chapter/`.
- Rollback: `.runtime/unity/next-20261215-production/milestone-audio/Unity-WindowsARM64/`.
- Build/test/capture commands: `game/unity/BlackwoodHouse/README.md`.

## Next production slice

Unlock the interactive Windows session and run the baseline, service-bell and 800×600 physical routes. Inspect unscripted exploration and steward traversal, and record current Medium/High performance with recording status. Expand the campaign only after that playable checkpoint is accepted. Do not push without explicit owner authorization.

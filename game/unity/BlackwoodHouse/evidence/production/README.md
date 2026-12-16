# Blackwood House production evidence

Accepted Unity production evidence for the opening chapter, captured on Windows ARM64 with Unity 6000.7.0f1. Screenshots are real player captures; reports and telemetry are preserved beside them.

## Final acceptance

| Route | Graphics | Assertions | Average FPS | Evidence |
|---|---|---:|---:|---|
| Service-bell opening chapter | Medium | 49/49 | 40.303 | [Screenshots and report](chapter/physical-medium/) |
| Dining-key baseline | Medium | 44/44 | 41.970 | [Screenshots and report](chapter/baseline-medium/) |
| Dining-key baseline | High | 44/44 | 34.409 | [Screenshots and report](chapter/baseline-high/) |
| Dining-key baseline, 800×600 | Medium | 44/44 | 51.078 | [Screenshots and report](chapter/physical-800x600/) |
| Character animation milestone | Medium | 44/44 | See report | [Screenshots and report](animation/physical-medium/) |
| Environment milestone | Medium | 44/44 | See report | [Screenshots and report](environment/physical-medium/) |
| Audio milestone | Medium | 44/44 | See report | [Screenshots and report](audio/physical-medium/) |

Recording was disabled for the final performance measurements. The current candidate also passes **121/121 EditMode** and **4/4 PlayMode** tests; XML results and logs are in [`chapter/`](chapter/).

## Gallery

### Entrance hall and powered service register

![Powered service register](chapter/exploration/09-register-look.png)

### Dining-room steward encounter

![Dining-room steward encounter](chapter/exploration/10-dining-door.png)

### Service-line investigation

![Steward investigation](chapter/physical-medium/09-steward-investigation.png)

### Safe-room clock checkpoint

![Safe-room clock checkpoint](chapter/physical-medium/10-safe-room-clock.png)

### Pause menu at 800×600

![Pause menu at 800 by 600](chapter/physical-800x600/10-paused.png)

## Additional evidence

- [Final visual survey](chapter/visual-survey/): room, material, register, ledger, service-line, steward, and clock captures.
- [Adaptive exploration](chapter/exploration/): independently directed movement, interaction, inventory, camera, and encounter captures.
- [Gameplay video](animation/gameplay.mp4) and [motion sheet](animation/motion-sheet.jpg).
- `asset-manifest.json`, `package-hashes.json`, build reports/logs, telemetry, and save fixtures accompany the relevant milestones.
- Project status and next steps remain in the repository's `STATUS.md`, `FLOW.md`, and `PROGRESS.md`.

This package contains accepted evidence sets, not the superseded failed runs. Unity caches, executable player bundles, machine-local databases, worker transcripts, credentials, and proprietary source payloads remain excluded by the repository rules. The project README explains how to restore licensed assets and rebuild the player.

# Production decisions

- **Engine:** retain native Godot 4.6.3 ARM64 with the Compatibility renderer. Unreal is not the production target. The signed Godot runtime plus PCK is the supported package because the unsigned single-file EXE is blocked by Windows Application Control.
- **Content:** Blackwood House is an original technical survival-horror prototype. Do not present it as the Spencer Mansion campaign. Proprietary RE1 analysis or asset reuse requires explicit provenance and affected-operation authorisation.
- **Camera:** combine swept collision with direct player visibility, hide the avatar at unusable compressed boom distances, and recover the shoulder anchor by subtracting the rear boom. Combat tracking uses the anchor and the steward capsule's angular tolerance, not player-centered aim or repeated fixed retries.
- **Navigation and interaction:** use room-side door interaction thresholds with wall occlusion checks. Physical acceptance uses measured waypoints rather than fragile timing-only movement where needed.
- **Acceptance:** use physical OS input and read-only telemetry. No teleporting, item grants, forced doors, or progression edits. Every required outcome and game-only visual record must pass; a zero process exit alone is insufficient.
- **Recording:** use real-time-capped 30 FPS MJPEG, not 60 FPS fixed simulation that compresses wall time. Label movie-fixed timing separately from ordinary interactive performance.
- **Environment:** prefer measured visual coherence. Authored completion must be labelled and never counted as recovered observation. The RGB experiment covers one partition and one held-out view, not general room reconstruction.
- **Publication:** retain focused commits under the owner's existing attribution. Do not include generated caches, credentials, unrelated desktop captures, or proprietary content.

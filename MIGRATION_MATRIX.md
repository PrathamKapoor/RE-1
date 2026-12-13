# Godot → Unity Engine Migration Matrix and Reusable Specifications

## 0. Document control

| Field | Value |
|---|---|
| Worktree | `C:/Pratham/RE-1/agent-bootstrap/worktrees/unity-analysis` |
| HEAD / Godot source pin | `a96cea23d5cf9f86cc5d301e0b6f87871cc9c324` (verified with `git rev-parse HEAD`) |
| Accepted project | **Blackwood House** — original procedural survival-horror technical prototype. *Not* the Spencer Mansion campaign and *not* an RE1 asset integration (`STATUS.md`). |
| Target stack | Unity C# with **Starter Assets – Third Person Controller**, **Cinemachine**, **Input System**, **Animator (Humanoid rig)**, **AI Navigation**, **URP** |
| Author / route | A4 / Flash (`opencode/hy4-flash-free`); analysis and documentation only |
| Scope of this document | Read-only inspection of the accepted Godot project and its acceptance harness. No Godot development, no Unity installation, no commits. |
| Companion document | `ROLLBACK.md` (returns this worktree to the pin above) |

This is a **specification and porting plan**, not a claim of Unity parity. No Unity runtime was installed or duplicated, no Unity package was downloaded, and nothing was compiled or executed to prove the mapped behaviour. Every "Unity target" entry states what must be built; acceptance parity remains unmeasured until Kimi integrates a real Unity build.

---

## 1. Source and evidence baseline

### 1.1 Files inspected (all at the pin above, inside this worktree)

| Area | Files |
|---|---|
| Player | `game/godot/player.gd`, `player_humanoid.gd`, `placeholder.gd` |
| Progression | `game/godot/progression.gd`, `progression_state.gd`, `progression_save.gd`, `progression_layout.gd`, `progression_hud.gd`, `progression_world.gd` |
| Mansion | `game/godot/mansion.gd`, `mansion_state.gd`, `mansion_layout.gd`, `mansion_world.gd`, `mansion_enemy.gd`, `mansion_audio.gd`, `mansion_ui.gd`, `mansion_hud.gd` |
| Earlier prototypes | `game/godot/annex.gd`, `facility.gd`, `interface.gd`, `drone.gd`, `pickup.gd`, `shutter.gd`, `combat_feedback.gd` |
| Reconstruction adapter | `game/godot/reconstruction_environment.gd`, `reconstruction_progression*.gd`, `reconstruction_room.gd` |
| Deterministic checks | `game/godot/checks/*.gd` (21 scripts: `headless.gd`, `route.gd`, `character_controller.gd`, `character_render.gd`, `combat_feedback_test.gd`, `combat_telegraph_capture.gd`, `mansion_*`, `progression_*`, `reconstruction_*`) |
| Harness | `game/acceptance/*.py` (16 modules), `game/acceptance/tests/*.py` (10 modules), `phase_b_test_gate.py`, `game/godot/native.ps1` |
| Provenance | `SOURCE_INVENTORY.json`, `STATUS.md`, `PROGRESS.md`, `RESEARCH.md`, `game/README.md`, `game/ENGINE_FEASIBILITY.md`, `visual_qa/report.py` |

### 1.2 Accepted evidence to preserve as the migration oracle

From `STATUS.md` / `PROGRESS.md` (all measured on the *Godot* package; Unity numbers do not exist yet):

- **34/34** ordinary physical gameplay outcomes and **41/41** recorded physical gameplay outcomes. `game/acceptance/mansion_route.py::route()` defines **41 milestones = 34 gameplay outcomes + 7 camera surveys** (the seven spaces are entrance, dining, storage, west hall, library, landing, safe).
- **58.34 FPS**, **24.57 ms P95**, **30.34 ms P99**, **496.55 ms worst frame**, **49,958,715-byte** engine static peak.
- **147 Phase B tests**, **15 browser-reference tests**, **48 controller checks** (CHAR-001).
- Continuous recording: **41/41 outcomes**, **253.53 s at 30 FPS**, `movie_fixed_simulation=true`.
- Reconstruction: **89.59% observed texel coverage**, **40.36 dB PSNR**, **zero fallback pixels**, corrected GLB/atlas/collision.
- Independent Nemotron visual pass on actual package frames; Godot-injected events and physical OS input are **different evidence levels** and must be reported separately (`AGENTS.md`).

**Migration rule:** a Unity build is not "accepted" by matching code shape. It must satisfy the same predicates on the same route with its own pins, hashes and measured frames, and must label injected-event results separately from physical-input results.

---

## 2. Git LFS and dependency availability (Unity installation not duplicated)

Verbs actually executed during this analysis: `git lfs version`, `git lfs ls-files --all`, `git rev-parse HEAD`, `git status --short`, plus filesystem listings of standard Unity install paths, `state/engines`, `game/godot/assets`, and the `unity-assets` / `unity-migration` worktrees.

| Item | Observed state | Migration consequence |
|---|---|---|
| Git LFS | `git-lfs/3.7.1 (GitHub; windows arm64; go 1.25.1; git b84b3384)` installed and usable | Available; no install action needed |
| LFS rule | `.gitattributes`: `*.avi filter=lfs diff=lfs merge=lfs -text` (also `*.cache -text`) | Only AVI recordings are LFS-managed |
| LFS objects | 2 tracked pointers: `094ee7a574… gameplay_demonstration.avi`, `02b6b6b023… gameplay_progression.avi` (under `reports/progress-audit-20h/recordings/`) | Evidence only. Not game assets; do **not** import into Unity. Materialize with `git lfs pull` if inspected; never edit the pointers. |
| Game assets | KayKit GLB/GLTF/textures and RobotExpressive GLB are **regular Git blobs**, not LFS (largest: `Rogue_Hooded.glb`, 3,597,652 B) | Safe to copy into a Unity project; re-hash after import and record in `SOURCE_INVENTORY.json` |
| Unity editor / Hub | Absent at `C:\Program Files\Unity`, `C:\Program Files\Unity Hub`, `C:\Program Files (x86)\Unity`, `C:\Program Files\Unity Technologies`; `Unity`/`UnityHub` not on PATH | **Do not install or duplicate Unity** in this task. Unity work must occur in a separately approved environment. |
| Local engines | `state/engines/godot-4.6.3` only | No Unity engine to verify against; parity claims must stay "unmeasured" |
| Unity project files | No `*.cs`, `*.asmdef`, `manifest.json`, `packages-lock.json` or `*.unity` in this worktree or in `worktrees/unity-assets` / `worktrees/unity-migration` | Unity packages are **not pre-fetched**. Acquire Starter Assets Third Person, Cinemachine, Input System, AI Navigation and URP through the owner-approved Unity Package Manager route; record exact versions, integrity hashes and licences in `SOURCE_INVENTORY.json` before any integration. |
| Package mapping (planned, unverified) | Starter Assets Third Person → `ThirdPersonController`, `StarterAssetsInputs`; Cinemachine → `CinemachineBrain`, `CinemachineVirtualCamera`, `CinemachineThirdPersonFollow`, custom `CinemachineExtension`; Input System → `InputActionAsset`, `PlayerInput`, `InputSystemUIInputModule`; Animator → Humanoid `Avatar` + controller; AI Navigation → `NavMeshSurface`, `NavMeshAgent`; URP → `UniversalRenderPipelineAsset`, `ScriptableRenderPass`, `UniversalAdditionalCameraData` | Names are targets, not evidence of availability. Confirm against the installed package versions before implementation. |

**Licence/provenance guard:** all ported assets must remain original/CC0 with inventories intact — KayKit Adventurers CC0-1.0 (`LICENSE.txt` retained, hashes in `SOURCE_INVENTORY.json`), RobotExpressive CC0-1.0 (regression fixture only). No proprietary RE1 content, `D:` content, credentials or decoders are referenced by this plan.

---

## 3. Classification legend

| Tag | Meaning |
|---|---|
| **UNCHANGED** | Pure data/specification that ports verbatim: numeric constants, room/door/pickup tables, save schema, visual-QA thresholds, audio seeds. Copy values, not Godot code. |
| **ADAPT** | Same intent and data, new engine API: Input System bindings, UI focus, JSON serializer, `AudioClip.Create`, URP materials, ScriptableObject definitions. |
| **REIMPLEMENT** | Engine-specific behaviour with no 1:1 component: shoulder-camera collision solver, portal crossing/line-of-sight, FSM steering/perception/leash, hitscan tracer, checkpoint validator, telemetry writer. Requires a focused test before implementation (`AGENTS.md`). |
| **REUSE** | Asset or measured artefact safe to carry across, with hash/provenance attached. |
| **REJECT** | Visually rejected, superseded or out-of-scope; **do not port**. Test logic may still be mined where it constrains a ported system. |

---

## 4. System matrix

### 4.1 Input and command routing

| ID | Godot source (symbol / values) | Unity target | Class | Notes / acceptance anchor |
|---|---|---|---|---|
| IN-01 | `progression.gd::KEYS` — W/S/A/D, Shift, E, 1, 2, F5, F9, R, Esc; mouse right = aim, left = fire | `InputActionAsset` maps `Gameplay` + `UI`; bindings `<Keyboard>/w|s|a|d|shift|e|1|2|f5|f9|r|escape`, `<Mouse>/rightButton|leftButton|delta`; `PlayerInput` + `InputSystemUIInputModule` | **UNCHANGED** keys / **ADAPT** bindings | Physical key codes are the acceptance contract (`mansion_route.py` uses VK codes `0x41/0x44/0x57/0x53/0x45/0x74/0x78/0x1B/0xA0/0x09/0x28/0x0D`). |
| IN-02 | `_unhandled_input` + `COMMANDS` list; `pending` deque; one command consumed per `_physics_process` | `CommandQueue` MonoBehavior fed by `InputAction.CallbackContext`; one dequeue per `FixedUpdate` | **REIMPLEMENT** | Input System is callback-driven; Godot event polling has no direct equivalent. Preserve "one command per tick" ordering. |
| IN-03 | `player.look(relative)` — sensitivity clamped `[0.001, 0.008]`, default `0.0025`; scale `s * lerp(1, 0.58, aim)`; yaw wrap `±PI`; pitch clamp `±1.25` | Same formula in `ThirdPersonController`-derived look handler using `Mouse.current.delta.ReadValue()` | **UNCHANGED** constants / **REIMPLEMENT** handler | CHAR-001 asserts FOV interpolation and look limits; `set_mouse_sensitivity` must update live. |
| IN-04 | Pause toggles `player.active`, mouse mode visible/captured; `--automated` skips pointer capture | `Time.timeScale`/custom `InputEnabled`, `Cursor.lockState`; Editor/headless flag for automated runs | **ADAPT** | Keep automated vs physical evidence levels distinct. |

### 4.2 Character movement

| ID | Godot source | Unity target | Class | Notes |
|---|---|---|---|---|
| MV-01 | `CharacterBody3D`; capsule radius `0.29`, height `1.66`, centre `y=0.83`; `collision_layer=2`, `mask=WORLD(1)|DRONE(4)` | Starter Assets `ThirdPersonController` + `CharacterController` (radius 0.29, height 1.66, centre 0.83) + explicit physics layers | **UNCHANGED** dimensions / **ADAPT** component | Starter Assets defaults differ; override every value explicitly. |
| MV-02 | `floor_snap_length=0.35`, `floor_constant_speed=true`, gravity `-18.0 m/s²` | CharacterController step offset / custom gravity integrator `18.0`; no Godot floor-snap equivalent | **REIMPLEMENT** | Test grounded-state transitions at fixed tick. |
| MV-03 | Speeds: walk `2.65`, sprint `4.55`, aim `1.58` (`lerpf(speed, 1.58, aim)`); camera-relative `Basis(UP,yaw) * controls` | Override `moveSpeed`, `sprintSpeed`, aim blend; camera-relative vector from Cinemachine brain yaw | **UNCHANGED** values / **ADAPT** API | `changed-heading-movement`, `walk-speed`, `sprint-speed` milestones assert distance bands. |
| MV-04 | `step_height=0.24` (mansion); `try_step` swept lift+advance (`CAPSULE_RADIUS*0.5`) with down-normal and height checks | Custom `StepUpController` (or documented approximation via `CharacterController.stepOffset=0.24`) | **REIMPLEMENT** | `CharacterController.stepOffset` does **not** reproduce the swept foot test; stair/side-step tests are mandatory (study steps and main staircase milestones). |
| MV-05 | Facing `lerp_angle(..., 1-exp(-26*dt))`; aim uses `yaw` as heading | Same exponential smoothing in `ThirdPersonController` rotation layer | **UNCHANGED** constant / **ADAPT** | CHAR-001 checks walk/run/idle and skeletal clip selection. |
| MV-06 | Damage reaction: hit flash `0.27`, death visual offset/rotation | Animator triggers `Hit_A`, `Death_A`; no health-driven pose in Starter Assets | **REIMPLEMENT** | See `player.damage()` and `player_humanoid.play_hit/play_death`. |

### 4.3 Camera

| ID | Godot source | Unity target | Class | Notes |
|---|---|---|---|---|
| CAM-01 | Anchor height `1.43`; shoulder `0.65` hip → `1.05` aim; up `0.31` → `0.16`; rear `3.20` → `2.20`; FOV `66` → `42`; near `0.055`, far `55` | `CinemachineVirtualCamera` + `CinemachineThirdPersonFollow` with explicit `ShoulderOffset`, `CameraHeight`, `CameraDistance`; `CinemachineBrain` lens FOV blend; `UniversalAdditionalCameraData` | **UNCHANGED** constants / **ADAPT** fields | CHAR-001: open-space lens ≈ `(0.65, 1.74, 3.20)` and `camera_base ≈ (0.65, 1.74, 0)`. |
| CAM-02 | Custom segment-by-segment solve: sphere sweep radius `0.15`, margin `0.015`, candidate shoulders `[0.6, 0.3, 0]` + opposite side, anchor line-of-sight, rear-limit `lerp(0.90,1.0,right_fraction)` | Custom `ShoulderBoomCollisionExtension : CinemachineExtension` using `Physics.SphereCast` / `Physics.Raycast` and candidate scoring | **REIMPLEMENT** | **No 1:1 Cinemachine feature.** `CinemachineCollider` is not equivalent to the anchor-visibility + shoulder-recovery algorithm; port the algorithm, not the component. |
| CAM-03 | Recovery `1-exp(-14*dt)`; `camera_reset_pending` hard reset; `camera_fraction` smoothing | Same exponential recovery + explicit `ResetCameraPose()` on load/reset | **UNCHANGED** constant / **REIMPLEMENT** | `apply_state()` calls `request_camera_reset()`. |
| CAM-04 | Avatar hidden when `desired_rear*fraction > 1.05` fails, lens distance `>0.92` and `>1.18` | Avatar visibility gate in the extension / `ThirdPersonController` model root | **UNCHANGED** thresholds / **ADAPT** | Corner/side-wall/close-boom checks in CHAR-001. |

### 4.4 Combat and hit feedback

| ID | Godot source | Unity target | Class | Notes |
|---|---|---|---|---|
| CMB-01 | `SHOT_INTERVAL=0.21`; ammo start `8`, max `12`; `damage(30)` on `has_method("damage")`; `shot_message` strings | `PlayerCombat` MonoBehavior with cooldown, ammunition, `Physics.Raycast` on `LayerMask(WORLD|DRONE)` and `IDamageable` | **UNCHANGED** numbers / **REIMPLEMENT** | One physical shot increments `shots`, decrements `ammo`; three aimed shots kill the Steward (90 HP). |
| CMB-02 | Muzzle ray `muzzle → target + dir*0.02`, `hit_from_inside=true`; sight ray from camera 40 m | `Physics.Raycast` from bone socket muzzle with `QueryTriggerInteraction.Ignore`; camera sight ray for aim target | **REIMPLEMENT** | Point-blank ray-origin regression check exists (`mansion_combat.gd::check_point_blank`). |
| CMB-03 | Tracer amber unshaded box, `(0.021,0.021,length)`, visible `0.075 s`; display muzzle obstruction check vs WORLD | `LineRenderer` + URP Unlit material + `Coroutine` lifetime; obstruction ray before choosing emitter | **ADAPT** visual / **REIMPLEMENT** logic | Tracer is a visual aid; gameplay ray must stay the established hit ray. |
| CMB-04 | `humanoid.fire_animation()` → clip `1H_Ranged_Shoot`; hit/death clips | Animator triggers on Humanoid controller (`1H_Ranged_Shoot`, `Hit_A`, `Death_A`) | **ADAPT** | Successive shots restart the clip; animation play state is asserted in CHAR-001. |
| CMB-05 | `combat_feedback.gd`: hit marker `0.18/0.26 s`, incoming direction FRONT/BEHIND/LEFT/RIGHT, critical vignette ≤30 HP | UGUI/UI Toolkit overlay + `AudioSource` | **UNCHANGED** thresholds / **ADAPT** | Old drone-facing feedback; port only if the Unity HUD keeps the same signals. |

### 4.5 Enemy state machine (the Steward)

| ID | Godot source | Unity target | Class | Notes |
|---|---|---|---|---|
| ENE-01 | States `patrol → chase → search → windup → recover → stagger → dead`; `phase(next, duration)` | `StewardFSM` MonoBehavior with serialised enum/state strings and `phase_left` | **UNCHANGED** state names / **REIMPLEMENT** | Telemetry exposes `enemy_state` verbatim; predicates compare `state == "dead"`. |
| ENE-02 | `MAX_HEALTH=90`, player strike `21`, `ATTACK_RANGE=1.28`, `WINDUP=0.72`, `RECOVERY=0.95`, `STAGGER=0.37` | `[SerializeField]` values on `StewardFSM` | **UNCHANGED** | Three `30`-damage shots kill; strike damage and recovery timing are asserted in MANSION-COMBAT. |
| ENE-03 | Awareness `+3.8/-2.0` per second; `notices = clear && (dist<2.65 || facing·dir>0.28)` | Same maths in `Perception()`; `Physics.Raycast` eye→target | **UNCHANGED** maths / **REIMPLEMENT** | `has_clear_view` uses eye `+1.56`, target `+1.32`, range 6 m, `|dy|<0.65`, room-rect gate. |
| ENE-04 | Kinematic `steer()` with leash `Rect2`, speeds `0.67 / 1.55 / 0.82`, portal yield (leash x `+1.0`, width `-1.0`, refuge z) | AI Navigation `NavMeshSurface` + `NavMeshAgent` **or** retained kinematic steering; custom portal-yield override | **REIMPLEMENT** | NavMesh does not reproduce leash/portal-yield semantics; decide explicitly and test both storage-portal cases. |
| ENE-05 | Capsule r `0.26`, h `1.92`; `collision_layer=HITSCAN(4)`; corpse layer `0` | CharacterController/capsule collider with matching layers; disable collider on death | **UNCHANGED** geometry / **ADAPT** | Corpse must clear the physical path and stop attacking. |
| ENE-06 | Procedural joint animation (`torso/head/arms/elbows/legs/knees`, gait/breath, per-state poses) | Animator controller with Idle/Walk/Attack/Stagger/Death clips (Humanoid or generic rig) | **REIMPLEMENT** | Reset must restore the exact neutral pose (`steward_pose()` in MANSION-COMBAT). |
| ENE-07 | Load/reset revive: health, awareness, home, velocity, phase, patrol target, last seen, strike heading, pose | `StewardFSM.Reset()` invoked from `ApplyState()` | **UNCHANGED** invariant / **ADAPT** | Checkpoint load and run reset must both produce `steward_is_fresh()`. |

### 4.6 Inventory and item rules

| ID | Godot source | Unity target | Class | Notes |
|---|---|---|---|---|
| INV-01 | `SLOTS=2`, `MAX_HEALTH=100`, `MAX_AMMO=12`; `take()` stack limits; `_consume()` | Pure C# `InventoryModel` + ScriptableObject `ItemDefinition` | **UNCHANGED** rules / **ADAPT** | Medkit `+30`, charge pack `+4`; puzzle items cannot be consumed by `use_item`. |
| INV-02 | `mansion_state`: `STORABLE=[medkit, ammo_pack]`, `STORAGE_LIMIT=12`; store/retrieve checks against collected totals | Same invariants in `SafeRoomStorage` | **UNCHANGED** limits / **REIMPLEMENT** validation | Restore must reject duplicated/stored puzzle keys; conservation `powered + inventory.fuse == collected.fuse`. |
| INV-03 | Vitals sync `state.set_vitals(player.health, player.ammo)` each physics tick | `ProgressionState.SetVitals()` called from `FixedUpdate` | **ADAPT** | Reject non-finite pose, out-of-range vitals, revival after death. |

### 4.7 Pickups and interaction targeting

| ID | Godot source | Unity target | Class | Notes |
|---|---|---|---|---|
| PKP-01 | `mansion_layout.PICKUPS` — 7 entries: `entrance_med`, `dining_fuse`, `west_charge`, `storage_iron_key`, `study_emblem`, `library_charge`, `safe_charge` (room, item, world `at`) | `PickupInteractable` MonoBehaviours placed at identical coordinates; ScriptableObject table as single source of truth | **UNCHANGED** data / **ADAPT** | `dining_fuse` and `storage_iron_key` are physical-route milestones. |
| PKP-02 | `mansion.gd::interaction_target()` — nearest 2-D distance `<1.36`, room/acquired filters, door line-of-sight, label `"Take <label>"` | `InteractionController` scorer with `Physics.Raycast` occlusion and nearest-visible selection | **REIMPLEMENT** | `interaction_id/kind/label` are telemetry fields; "inventory full" notice must remain visible. |
| PKP-03 | Legacy `pickup.gd` (repair/charge, `+40 HP` / `+5 ammo`) | — | **REJECT** | Superseded Relay Annex prototype; not in the accepted mansion. |
| PKP-04 | `mansion_world.build_pickup` procedural plinth/label | Unity primitives + URP materials + TMPro/UI label | **ADAPT** | Visual only; no gameplay dependency. |

### 4.8 Door connections and portals

| ID | Godot source | Unity target | Class | Notes |
|---|---|---|---|---|
| DOR-01 | `mansion_layout.DOORS` — 7 doors: `dining_double`, `landing_stairs`, `service_passage`, `storage_door`, `library_lock` (requires+consumes `iron_key`), `study_arch` (lintel `0.90`), `signal_gate` (needs power + `study_emblem`) | `DoorDefinition` ScriptableObjects with `rooms`, `at`, `axis`, `size`, `needsPower`, `requiresItem`, `consumeItem`, `portalAt`, `lintelY`, `label` | **UNCHANGED** data | This table *is* the reusable connection specification; port values verbatim. |
| DOR-02 | `progression_state.open_door()` guards: alive, known door, current room in `rooms`, not already open, power/item prerequisites; consume on open | `DoorController.TryOpen(ProgressionState)` | **UNCHANGED** logic / **ADAPT** | Locked/power messages are asserted ("No power…", "Requires iron key"). |
| DOR-03 | `cross_doorway` + `crosses_portal` + `in_aperture` (`lateral<0.70`, y window) + `valid_position` (`distance<0.48`, `lateral<0.76`) | Custom `DoorwayPortal` trigger + geometric validation in `FixedUpdate` | **REIMPLEMENT** | Do not replace with naive trigger transitions; the storage-door tests require portal contact, simultaneous E+move and wall occlusion. |
| DOR-04 | `world.build_mansion_door` panels; on open `collision_layer=0` and shapes disabled | Door panel with BoxCollider + Animator; disable collider on unlock | **ADAPT** | MANSION-STORAGE-DOOR checks `panel_shapes_disabled`. |
| DOR-05 | `has_door_line_of_sight` — eye `+1.05`, ray mask WORLD, exclude player+panel | `Physics.Raycast` with exclusion via layer or `Physics.RaycastAll` filtering | **REIMPLEMENT** | Off-aperture interaction must fail behind a wall. |

### 4.9 Puzzle dependencies (reusable graph specification)

| Node | Requirement | Godot source | Unity target |
|---|---|---|---|
| Dining fuse | enter `dining`, take `dining_fuse` | `PICKUPS`, `take()` | `ProgressionGraph.Collect()` |
| Entrance relay | room `entrance`, carry `fuse`, consume it → `powered=true` | `install_fuse()` | `InstallFuse()` |
| Library | unlock `library_lock` with `iron_key` (consumed) from `storage` | `open_door()` | `OpenDoor()` |
| Study emblem | take `study_emblem` in `library` | `take()` | `Collect()` |
| Study arch | open `study_arch` → walk up `1.08 m` to `landing` | `DOORS`, study steps in world | `DoorController` + step geometry |
| Safe-room door | `signal_gate` requires `powered` **and** `study_emblem` in inventory | `open_door()`, `valid_progress()` | `OpenDoor()` + validator |
| Beacon | room `safe`, `powered`, `signal_gate` open, not completed → `completed=true` | `activate_beacon()` | `ActivateBeacon()` |
| Reachability | BFS from `entrance` over open doors; `valid_progress` and `valid_checkpoint_pose` reject inconsistent saves | `mansion_layout.reachable/valid_progress`, `progression_state._read_snapshot` | Pure C# `ProgressionValidator` |

Classification: **UNCHANGED** specification / **REIMPLEMENT** C# validator. This graph, with the door/pickup tables, is the most valuable reusable artefact in the migration: it is engine-agnostic and must be copied exactly, then tested with `mansion_state_test.gd` assertions.

### 4.10 Save schema and checkpoint store

| ID | Godot source | Unity target | Class |
|---|---|---|---|
| SAV-01 | `version=1`, `layout="mansion-v1"`, directory `user://mansion-progression`; keys `room, position[3], yaw, pitch, health, ammo, inventory{}, acquired{}, doors{}, powered, completed, storage{}` | `[Serializable] CheckpointData` + `System.Text.Json` (or `JsonUtility` with explicit wrapper), path `Application.persistentDataPath/mansion-progression` | **UNCHANGED** schema / **ADAPT** serialisation |
| SAV-02 | Immutable revision filename `%020d-%s.json` (20-digit generation + 16 random bytes hex), `REVISION_LENGTH=58`, temp file + `rename_absolute`, generation `max(unix_us, previous+1)` | `CheckpointStore.Write()` — `RandomNumberGenerator` + `File.Move` atomic publish; sort by generation | **UNCHANGED** naming / **REIMPLEMENT** |
| SAV-03 | `MAX_BYTES=16384`; symlink refusal; errors `OK / ERR_FILE_NOT_FOUND / ERR_FILE_CORRUPT / ERR_FILE_UNRECOGNIZED / ERR_INVALID_DATA` | Length cap, `FileInfo.LinkTarget` check, typed `CheckpointResult` enum | **UNCHANGED** limits / **ADAPT** IO |
| SAV-04 | Fail-closed restore on a fresh candidate: version/layout/room, bool flags, exact door key set, ≤2 inventory slots, reachability, pickup reachability, stack limits, fuse conservation, finite pose, `valid_checkpoint_pose` shape/ray queries, vitals | `CheckpointValidator.Validate()` operating on a *new* model; commit fields only after every check passes | **REIMPLEMENT** |
| SAV-05 | `snapshot()` / `restore()` round trip; two revisions remain visible; corrupt JSON and extreme positions leave live state untouched | Mirrored EditMode tests using fixture files | **UNCHANGED** invariant / **REIMPLEMENT** |

Telemetry reader contract (`game/acceptance/telemetry.py`) expects `^\d{20}-[0-9a-f]{32}\.json$` and `layout=="mansion-v1"`; the Unity store must emit the same filename shape and field types or the ported harness will reject it.

### 4.11 Telemetry and performance

| ID | Godot source | Unity target | Class | Notes |
|---|---|---|---|---|
| TEL-01 | `mansion.gd::write_acceptance_telemetry` every `0.10 s`; `state.snapshot()` + `paused, ui_mode, shots, aim, run_pressed, horizontal_speed, enemy_health, enemy_state, enemy_position[3], camera_position[3], camera_base[3], interaction_id, interaction_kind, interaction_label, notice, checkpoint_file, checkpoint_sha256` | `AcceptanceTelemetry` MonoBehavior writing generation-stamped JSON to `--acceptance-telemetry <dir>` (58-char filenames) | **UNCHANGED** field spec / **REIMPLEMENT** writer | Harness cross-checks these fields against measured state; any missing key fails the outcome. |
| TEL-02 | `performance.json`: `timing="wall_clock_process_frames"`, `movie_fixed_simulation`, `sample_count`, `average_fps`, `frame_time_mean/p95/p99/max_ms`, `startup_to_first_frame_ms`, `memory_static_bytes`, `memory_static_peak_bytes` | Same keys from `Time.unscaledDeltaTime`, `Profiler` counters, `GC.GetTotalMemory`; mark unavailable counters explicitly | **UNCHANGED** keys / **REIMPLEMENT** | Unity has no exact `Performance.MEMORY_STATIC_MAX`; report the chosen counter and limits, never fabricate parity. |
| TEL-03 | `--movie-fixed-timing` label; `--fixed-fps 60` headless checks | Equivalent CLI flags on the Unity player | **UNCHANGED** discipline | `movie_fixed_simulation=true` must remain an explicit label, not an implicit claim. |

### 4.12 Physical acceptance harness

| ID | Godot source | Unity target | Class | Notes |
|---|---|---|---|---|
| ACC-01 | `mansion_route.py::route()` — 41 milestones (34 outcomes + 7 surveys), predicates, attempt bindings, sandbox isolation | Same milestone names/predicates driving the Unity player via `input.py`/`win32.py` | **UNCHANGED** route spec / **ADAPT** process + pins | Unity pin becomes executable/build hash, not PCK + source commit; `verify_mansion_report` logic ports unchanged. |
| ACC-02 | Pins: `--package`, `--executable`, `--expected-package-sha256`, `--expected-executable-sha256`, `--expected-source-commit` | Keep explicit Unity build/exe/source pins and refuse launch on mismatch | **ADAPT** | `test_provenance.py` tests must still pass (wrong hash/commit → no launch, no mutation). |
| ACC-03 | Focus verification, game-client-only capture, redraw interval, bounded recovery, owned-process reaping | Unchanged harness modules; `capture.py` targets the Unity window client rect | **REIMPLEMENT** capture target / **UNCHANGED** rules | Desktop capture is rejected as evidence (`test_desktop_capture_is_rejected_as_evidence`). |
| ACC-04 | Checkpoint verification: newest revision, sha256 of raw bytes, field-by-field restore comparison, `position/yaw/pitch` tolerance `1e-4` | Same verification over the Unity checkpoint dir | **UNCHANGED** acceptance spec / **ADAPT** path | Guards against a later save superseding the intentional checkpoint. |
| ACC-05 | Godot-injected `--automated` checks vs physical OS input | Keep both, label separately | **UNCHANGED** evidence discipline | `AGENTS.md`: different evidence levels; never merge them. |

### 4.13 HUD, menus and audio

| ID | Godot source | Unity target | Class | Notes |
|---|---|---|---|---|
| UI-01 | `mansion_ui` modes `none/main/pause/inventory/item/journal/settings/death`; Tab opens inventory; Enter inspects; Esc pause; arrow/Enter navigation; focus on first action | UI Toolkit or uGUI + `EventSystem` + `InputSystemUIInputModule`; explicit `UIMode` state machine and `EventSystem.current.SetSelectedGameObject` | **UNCHANGED** mode names / **REIMPLEMENT** navigation | Keyboard-only navigation and visible focus are acceptance requirements. |
| UI-02 | Settings mutate live `player.settings` (sensitivity, hip FOV, aim FOV) | `SettingsController` writes into the same player/camera config at runtime | **UNCHANGED** ranges (`sens 0.001–0.008`, hip `50–95`, aim `28–65`) / **ADAPT** | `set_mouse_sensitivity`/`set_field_of_view` parity test exists in MANSION-UI. |
| UI-03 | `mansion_hud` notice `4.0 s`, interaction prompt, vitals | UGUI HUD bound to `ProgressionState` | **UNCHANGED** timings / **ADAPT** | "full", "no power", "checkpoint saved/loaded" strings are asserted by predicates. |
| AUD-01 | `mansion_audio` procedural PCM: rate `22050`, 8 kinds with fixed seeds 101–108 and fixed durations, footstep cadence `0.34/0.50 s`, ambient `-25 dB` (`-28` in safe) | `AudioClip.Create` with the identical sample generator, `AudioSource`/`AudioSource.PlayClipAtPoint`; `AudioMixer` levels | **UNCHANGED** DSP spec / **ADAPT** API | Deterministic and licence-free; no runtime downloads. Correlate shot/hurt cues with `shots`/`health` deltas as today. |

### 4.14 Environment, reconstruction and visual QA

| ID | Godot source | Unity target | Class | Notes |
|---|---|---|---|---|
| ENV-01 | `mansion_world` builds 7 rooms, walls, lintel openings, connectors, stairs and props from `mansion_layout` | Unity scene/prefabs generated from the same tables + URP Lit materials + MeshCollider; editor generator script | **UNCHANGED** layout / **REIMPLEMENT** builder | The layout table, not the GDScript builder, is the reusable spec. |
| ENV-02 | Corrected reconstruction GLB/atlas/collision: SHA-256 `44f9f5df…`, `e1b68bb5…`, `6ef4d198…`; 89.59% texel coverage, 40.36 dB PSNR, 0 fallback pixels | Import GLB + atlas into URP; URP Lit/Decal materials; MeshCollider from `collision.json` | **REUSE** with hashes / **ADAPT** materials | Authored completion is labelled, *not* recovered observation; thin seams and unseen-surface uncertainty remain (`SOURCE_INVENTORY.json`). |
| VQA-01 | `visual_qa/report.py` categories: `camera_obstruction`, `geometry_clipping`, `wall_alignment`, `stair_alignment`, `texture_distortion`, `incorrect_occlusion`, `animation_camera_consistency`; default thresholds and severities | URP `ScriptableRenderPass` capture of colour + depth + normals + object-ID + UV into `RenderTexture`; port the same detectors and report schema | **UNCHANGED** schema/thresholds / **REIMPLEMENT** capture | `evidence.source` must stay `pixels / auxiliary_maps / scene_metadata / camera_metadata / fused / none`; auxiliary maps are never labelled image detections. |
| VQA-02 | `tests/test_visual_qa*.py` (48 + 9 tests), clean/defective/boundary fixtures, strict exit codes | Keep Python analyser; generate Unity frames with the same metadata; add Unity-side `FrameCaptureTests` | **UNCHANGED** cases / **ADAPT** frame source | Fail-closed on malformed reports and missing sidecars; strict mode must reject forged pass summaries. |
| WEB-01 | `game/*.js` browser prototype | — | **REJECT** | Historical/reference only; native Godot was the integration path (`AGENTS.md`). |

---

## 5. Visually rejected or superseded assets and content — **do not port**

Every row below is grounded in repository evidence. "Reject" means *do not migrate as shipped content*; where a deterministic check still constrains a ported system, the test case is listed in §6 instead.

| Asset / content | Evidence | Decision |
|---|---|---|
| `assets/robot-expressive/RobotExpressive.glb` (CC0-1.0, SHA-256 `047f5e5f…`) | `SOURCE_INVENTORY.json`: "Robot proxy, not Chris Redfield… RobotExpressive remains only a regression fixture"; `character_controller.gd`: "CC0 robot remains available only as a regression fixture" | **REJECT** as Unity player. Keep only as an off-scene regression fixture if a parity check needs it; never present it as the shipped operator. |
| Procedural fallback humanoid (`player_humanoid.gd` built-in torso/head/limbs) and procedural Steward costume (`mansion_enemy.gd::build_steward`) | Both are hidden/replaced once the KayKit skeletal model loads (`_load_character()` hides torso/head/limbs); they are failure fallbacks | **REJECT** as final visuals. Unity may keep a primitive fallback for headless tests, but the accepted look is the licensed skeleton. |
| Pre-repair reconstruction GLB/collision/atlas | `game/README.md` records 16.80% fallback texels, 798 boundary edges and noisy ceiling completion before repair; `STATUS.md` cites the corrected artifact | **REJECT** superseded revisions. Port only the corrected assets with hashes from `SOURCE_INVENTORY.json`. |
| Signal Station prototype (`progression.tscn`, rooms `intake/stores/signal`, `progression_layout/state/world/hud.gd`) | Superseded by `mansion.tscn` / Blackwood House; `progression_state_test.gd` still validates its invariants | **REJECT** as playable content. Port its state/save validation assertions only. |
| Relay Annex technical scene (`annex.tscn`, `annex.gd`, `facility.gd`, `interface.gd`, `drone.gd`, `shutter.gd`, `combat_feedback.gd`) and `build/RelayAnnex/Play.cmd --smoke` route | `STATUS.md` explicitly calls this "the older technical-scene route, not the current Blackwood House acceptance gate"; browser code is historical/reference (`AGENTS.md`) | **REJECT** as shipped content. Its headless checks may seed Unity technical-route tests, but it is not the acceptance gate. |
| Legacy `pickup.gd` (repair kit / charge pack with `+40 HP`, `+5 ammo`) | Replaced by `mansion_layout.PICKUPS` + `mansion_state.take()` | **REJECT** gameplay behaviour. |
| Unauthorised RE1/proprietary content, `D:` material, DRM-protected files | `AGENTS.md` non-negotiable boundaries; no provenance/authorisation recorded | **REJECT / OUT OF SCOPE.** Do not inspect, extract, upload or distribute. |

**Reusable (approved) assets:** KayKit Adventurers `Rogue_Hooded.glb` (`93e6e252…`), `crossbow_1handed.gltf` (`04fb009d…`), `crossbow_1handed.bin` (`0401a7f6…`), `rogue_texture.png` (`a4032e87…`), `LICENSE.txt` (`ae322141…`) — CC0-1.0, local playable/weapon/animation use permitted; corrected reconstruction GLB/atlas/collision (`44f9f5df…` / `e1b68bb5…` / `6ef4d198…`). Re-hash after Unity import and record results in `SOURCE_INVENTORY.json`.

---

## 6. Deterministic test cases to port

Porting order follows `AGENTS.md`: **write the focused failing Unity test first**, then implement, then retest; at most three refinement rounds without measured progress. Use Unity Test Framework (EditMode for pure model/validator/serializer tests, PlayMode for physics, camera, FSM and captures).

### 6.1 Godot native checks invoked by `game/godot/native.ps1 test`

| Gate script | Unity test class(es) to create | Key assertions to preserve |
|---|---|---|
| `checks/headless.gd` → `combat_feedback_test.gd`, `route.gd` (`Native route failures: 0`) | `CombatFeedbackTests`, `TechnicalRouteTests` | Camera-relative movement & sensitivity, walk/run & shoulder FOV, world/camera collision, shutter/stairs, aim/cadence/ammo, pursuit/health/death, charge/repair interactions. Optional: this is the *technical* route, not the acceptance gate. |
| `checks/character_controller.gd` (`CHAR-001 controller failures: 0`, 48 checks) | `PlayerControllerTests`, `CameraBoomTests`, `HumanoidAnimationTests` | Skeletal model loads; walk/run/idle clip selection; clipped FOV interpolates 66→42 and settles; weapon on `handslot.r`; emitter converges on sight line; camera contracts at wall and recovers gradually; side-wall rear distance `>2.6`; single-shot animation restart; hit/death clips; robot remains a regression fixture; shoulder anchor `(0.65,1.74,3.20)`; corner/occluder cases; paused restore refreshes on first physics tick. |
| `checks/mansion_state_test.gd` (`MANSION-STATE`) | `MansionStateTests` | Empty entrance start; locked library without key; key collection/use/consumption; fuse→relay→power→`signal_gate`→beacon; storage limits; puzzle items not storable; checkpoint restore of room/power/completion/doors/consumed key/emblem/storage; reject contradictory room, lost power, duplicated storage, stored key; spatial room resolution. |
| `checks/progression_state_test.gd` (`PROG-001`, plus `--read-restart`) | `ProgressionStateTests`, `CheckpointRestartTests` | Room graph/neighbour rules; stack overflow and duplicate pickup; fuse consumed once; medkit/ammo effects; invalid vitals/non-finite pose; immutable revisions; corrupt JSON, incompatible version, extreme position and inconsistent puzzle state leave live state intact; fresh-process restart. |
| `checks/progression_pause_test.gd` | `PauseTests` | Pause freezes gameplay and resume preserves state. |
| `checks/mansion_combat.gd` (`MANSION-COMBAT`) | `StewardCombatTests` | Closed panel blocks sight/awareness/damage; cover blocks sight; `patrol→chase→windup` and 16-tick reaction window; pause freezes mid-windup; strike damages player/vitals; recovery prevents repeat damage; dodge makes strike miss; one charge → `stagger`, three → `dead`; corpse collider cleared; reset restores fresh pose; failed load leaves encounter intact; checkpoint load restores vitals; doorway/point-blank/leash/storage-portal/portal-resume cases. |
| `checks/mansion_route.gd` (`MANSION-ROUTE`) | `MansionRouteInjectedTests` | Godot-injected route with **no teleports or item grants**: grounding, all doors, fuse/key/emblem pickups, full-inventory rejection, unpowered door, study/main stairs, save/load exact pose, pause/resume, 1280×720 captures. Report `input` must still say injected. |
| `checks/mansion_telemetry_test.gd` (`MANSION-TELEMETRY`) | `TelemetryEmissionTests` | Live entrance state, enemy/camera/base triplets present, real movement observed, pause/ui_mode observed, wall-clock performance keys and percentile ordering. |
| `checks/mansion_ui_test.gd` (`MANSION-UI`) | `UIModeTests`, `SettingsTests`, `StorageUITests` | Mode transitions via real input, keyboard focus, store/retrieve, medkit-at-full-health explanation, live sensitivity/FOV, journal, save/load, death/retry. |
| `checks/mansion_storage_door_test.gd` (`MANSION-STORAGE-DOOR`) | `StorageDoorRegressionTests` | Exact physical approach reproduction, E + immediate westward traversal, contact-range open, panel collider disabled, wall occlusion blocks interaction. |
| `checks/mansion_audio_test.gd`, `mansion_scene_test.gd`, `mansion_render.gd`, `character_render.gd`, `combat_telegraph_capture.gd` | `AudioCueTests`, `SceneIntegrityTests`, `RenderCaptureTests` | Deterministic soundscape; one Steward; render/capture metadata; telegraph capture. |
| `checks/reconstruction_*` (`ENV-001`, progression route, visual test) | `ReconstructionAdapterTests` | Only if the reconstruction adapter is ported to URP; otherwise explicitly mark out of scope. |

### 6.2 Harness and visual gates (`python -B phase_b_test_gate.py`)

Keep the Python harness; port only the game-side seams (telemetry reader path/format, capture target, save directory, process pins). Suites: `unittest discover -s game/acceptance/tests`, `tests.test_visual_qa_strict`, `tests.test_visual_qa` (**147 Phase B tests** total with the other suites).

| Cluster | Representative cases (verbatim names) | Port requirement |
|---|---|---|
| Provenance | `test_records_exact_hashes_and_git_head`, `test_rejects_wrong_expected_package_hash`, `test_rejects_wrong_expected_source_commit`, `test_does_not_mutate_packaged_files`, `test_missing_pin_prevents_launch`, `test_alternate_argv_cannot_run_an_unpinned_executable` | Unity build/exe/source pins; no launch on mismatch. |
| Sandbox / runner | `test_run_id_cannot_escape_the_run_base`, `test_each_run_has_a_unique_fresh_directory`, `test_pre_existing_directory_is_rejected_not_reused`, `test_redirects_godot_user_data_without_inheriting_real_save_dir`, `test_reused_save_directory_is_impossible_between_runs`, `test_interrupt_after_passing_outcome_records_failure_and_closes`, `test_cleanup_error_is_recorded_and_owned_process_is_reaped` | Unity's persistent data path must be sandboxed identically. |
| Focus / capture | `test_focus_is_verified_before_every_physical_input`, `test_focus_loss_during_hold_releases_all_and_fails`, `test_capture_is_game_client_only_and_focus_verified`, `test_capture_allows_the_game_to_redraw_before_reading_pixels`, `test_engine_capture_is_preferred_over_desktop_grab`, `test_failure_capture_with_lost_focus_writes_marker_not_desktop_image`, `test_degenerate_client_bounds_are_rejected` | Unity window client capture; desktop grab never accepted. |
| Window ownership | `test_ignores_same_titled_window_owned_by_another_process`, `test_fails_when_only_an_unowned_window_matches`, `test_ambiguous_owned_windows_are_rejected`, `test_descendant_pid_set_is_used_for_ownership`, `test_unrecoverable_focus_loss_is_fatal` | Owned-process fencing unchanged. |
| Telemetry | `test_reads_latest_checkpoint_without_writing`, `test_latest_is_chosen_by_checkpoint_generation`, `test_malformed_checkpoint_fails_closed`, `test_rejects_invalid_version_and_state_types`, `test_mansion_schema_is_supported_without_weakening_defaults`, `test_live_directory_uses_generation_stamped_read_only_snapshots`, `test_unexpected_layout_is_rejected`, `test_rejects_read_when_save_location_is_outside_run` | Same schema and read-only semantics. |
| Report forgery | `test_action_labels_alone_are_not_a_successful_outcome`, `test_forged_outcome_without_telemetry_is_rejected`, `test_summary_cannot_override_a_failed_outcome`, `test_desktop_capture_is_rejected_as_evidence`, `test_attempt_claiming_a_pass_is_rejected`, `test_missing_provenance_or_fresh_sandbox_is_rejected`, `test_recorded_failure_is_never_accepted`, `test_checkpoint_restore_requires_revision_and_all_resources`, `test_report_verifier_rejects_missing_or_reordered_routes` | Verifier ports unchanged; only the evidence producer changes. |
| Visual QA | `test_camera_obstruction_catches_defect`, `test_geometry_clipping_catches_near_plane_clip`, `test_geometry_clipping_catches_floor_penetration`, `test_wall_alignment_catches_tilted_wall`, `test_stair_alignment_catches_uneven_rises`, `test_texture_distortion_catches_stretch`, `test_incorrect_occlusion_catches_wrong_layering`, `test_camera_consistency_catches_large_motion`, boundary/clean controls, strict-mode cases | Generate Unity frames with declared metadata; thresholds and fail-closed behaviour unchanged. |

### 6.3 Physical OS-input route (highest evidence level)

`game/acceptance/mansion_route.py::route()` milestones, in order:

`physical-new-game`, `fresh-launch`, `entrance-survey`, `changed-heading-movement`, `walk-speed`, `sprint-speed`, `locomotion-checkpoint-restore`, `move-to-dining`, `dining-open`, `shoulder-aim`, `weapon-fire`, `dining-fuse`, `dining-survey`, `service-open`, `storage-key`, `storage-survey`, `steward-combat`, `west-hall-survey`, `library-unlock`, `study-emblem`, `library-survey`, `inventory-full`, `study-arch`, `upper-locked`, `relay-powered`, `landing-stairs`, `landing-survey`, `safe-door`, `safe-complete`, `safe-survey`, `move-away`, `checkpoint-load`, `inventory-open`, `inventory-inspect`, `inventory-close`, `journal-open`, `journal-close`, `settings-open`, `settings-close`, `pause-open`, `pause-resume`.

Predicates must survive the port verbatim: fresh entrance `health=100, ammo=8, no acquired`; walk/sprint distance bands; one shot consumes one charge; three shots kill the Steward while the player survives; iron key consumed; inventory-full notice contains "full"; unpowered safe door notice contains "no power"; safe completion writes a **new** checkpoint; F9 restores exactly (position/yaw/pitch tolerance `1e-4`) with all resources; pause/resume preserves room and position `<0.05`.

### 6.4 Determinism controls to carry over

- `game/godot/native.ps1 test` runs with `--fixed-fps 60 --quit-after 3600`; captures are **1280×720**.
- Audio is seeded (101–108) and original; no network fetches.
- `--movie-fixed-timing` / `movie_fixed_simulation=true` is an explicit label for recorded runs; ordinary wall-clock performance is reported separately.
- Physical route forbids teleports and item grants; injected route states that fact in its report.
- Every new Unity behaviour needs a focused failing test before implementation; reviewers need a reproducible defect or measurable improvement; Kimi resolves disputes.

---

## 7. Open decisions, risks and non-claims

1. **Camera parity is the highest risk.** Cinemachine has no equivalent to the anchor-visibility/shoulder-recovery solver in `player.gd`. Budget a dedicated `ShoulderBoomCollisionExtension` and treat CHAR-001 camera checks as the contract.
2. **Starter Assets is a base, not a port.** Its `ThirdPersonController` supplies character movement but not aiming, firing, step-sweep, shoulder animation or inventory. Expect a subclass plus side components; do not claim "uses Starter Assets" as acceptance evidence.
3. **NavMesh vs kinematic steering.** AI Navigation can path around the mansion but cannot express the Steward's leash `Rect2`, portal yield or exact chase speeds. Decide per ENE-04 and document the choice before testing.
4. **Serializers differ.** `System.Text.Json`/`JsonUtility` ordering and number formatting can change checkpoint bytes and therefore sha256; the harness compares raw bytes. Pin a canonical writer.
5. **Performance counters differ.** Unity cannot report Godot's exact `MEMORY_STATIC_MAX`; emit the chosen counter with its name and mark unmeasured states honestly.
6. **LFS recordings are evidence, not assets.** `git lfs pull` materialises AVI only; do not import them into Unity or treat them as animation sources.
7. **No Unity install / no verification.** No package was fetched and no Unity build was run. Every Unity column is a design target; only the Godot baseline numbers in §1 are measured facts.
8. **Integration authority.** Kimi alone integrates. Do not stage/commit, do not edit other worktrees, the integration database, `state/`, `runs/`, or another worker's files.

**Bottom line:** the reusable output is the *data and invariants* — input map, movement/camera constants, door/pickup tables, puzzle graph, save schema, telemetry fields, route predicates and visual-QA thresholds. The *behaviour* must be reimplemented and re-measured in Unity; nothing in this matrix should be read as a completed port.

using System;
using System.IO;
using UnityEngine;
using UnityEngine.InputSystem;

namespace BlackwoodHouse
{
    [DefaultExecutionOrder(-100)]
    [RequireComponent(typeof(ThirdPersonMotor), typeof(PlayerCombat))]
    public sealed class ProgressionController : MonoBehaviour
    {
        [Serializable]
        public struct WorldPickup
        {
            public PickupId Id;
            public GameObject Object;

            public WorldPickup(PickupId id, GameObject pickup)
            {
                Id = id;
                Object = pickup;
            }
        }

        [SerializeField] private WorldPickup[] pickups;
        [SerializeField] private Transform relay;
        [SerializeField] private GameObject relayPoweredIndicator;
        [SerializeField] private GameObject diningGate;
        [SerializeField] private Transform diningPrompt;
        [SerializeField] private GameObject safeRoomGate;
        [SerializeField] private Transform safeRoomPrompt;
        [SerializeField] private EnemyController enemy;
        [SerializeField] private ThirdPersonCameraRig cameraRig;
        [SerializeField] private OpeningChapterController chapter;

        private readonly GameplayMenuState menu = new GameplayMenuState();
        private const float Reach = 1.6f;
        private ProgressionSaveStore store;
        private ThirdPersonMotor motor;
        private PlayerCombat combat;
        private Animator playerAnimator;
        private int blockedFrame = -1;
        private float previousTimeScale;
        private bool worldFrozen;
        private bool ownsEnemyFreeze;
        private bool restoredSafeRoomCheckpoint;
        private string status;
        private float statusUntil;

        public FuseProgression Progression { get; private set; } = new FuseProgression();
        public bool Paused => menu.Paused;
        public bool PlayerDead => combat.Vitality.IsDead;
        public bool InventoryOpen => menu.InventoryOpen;
        public bool MenuVisible { get; private set; }
        private bool BlocksWorldInteraction => menu.BlocksGameplay || MenuVisible || Time.frameCount <= blockedFrame;
        public bool BlocksGameplay => BlocksWorldInteraction || ClockPlaying;
        public OpeningChapterFlags ChapterFlags => chapter != null ? chapter.State.Flags : OpeningChapterFlags.None;
        public bool ClockPlaying => chapter != null && chapter.State.ClockPlaying;
        public bool SafeRoomAccessible => OpeningChapterState.CanAccessSafeRoom(Progression, ChapterFlags);
        public int SaveGeneration { get; private set; }
        public string LastSaveError { get; private set; } = "";
        public string Prompt { get; private set; } = "";
        public float LastInteractionTime { get; private set; } = float.NegativeInfinity;
        public string Status => Time.unscaledTime < statusUntil ? status : "";

        public void Configure(WorldPickup[] worldPickups, Transform relayPoint, GameObject poweredIndicator,
            GameObject gate, Transform gatePrompt, EnemyController encounter, ThirdPersonCameraRig rig)
        {
            pickups = worldPickups;
            relay = relayPoint;
            relayPoweredIndicator = poweredIndicator;
            diningGate = gate;
            diningPrompt = gatePrompt;
            enemy = encounter;
            cameraRig = rig;
        }

        public void ConfigureSafeRoom(GameObject gate, Transform prompt)
        {
            safeRoomGate = gate;
            safeRoomPrompt = prompt;
        }

        public void ConfigureOpeningChapter(OpeningChapterController openingChapter) => chapter = openingChapter;

        private void Awake()
        {
            motor = GetComponent<ThirdPersonMotor>();
            combat = GetComponent<PlayerCombat>();
            playerAnimator = GetComponentInChildren<Animator>();
            try
            {
                store = new ProgressionSaveStore(ProgressionSaveStore.ResolveDirectory(
                    Environment.GetCommandLineArgs(), Application.persistentDataPath));
            }
            catch (Exception ex) when (ex is ArgumentException || ex is NotSupportedException || ex is IOException)
            {
                LastSaveError = "Invalid save directory.";
                ShowStatus(LastSaveError);
            }
            ApplyWorldState();
        }

        private void OnDisable()
        {
            if (chapter != null)
                chapter.CancelClock();
            SetWorldFrozen(false);
        }

        private void Update()
        {
            if (combat.Vitality.IsDead && chapter != null)
                chapter.CancelClock();
            Keyboard keyboard = Keyboard.current;
            if (MenuVisible)
            {
                Prompt = "";
                return;
            }

            if (keyboard != null && (keyboard.escapeKey.wasPressedThisFrame
                || keyboard.tabKey.wasPressedThisFrame || keyboard.iKey.wasPressedThisFrame))
            {
                if (keyboard.escapeKey.wasPressedThisFrame)
                    menu.Escape();
                else
                    menu.ToggleInventory();
                blockedFrame = Time.frameCount;
                SetWorldFrozen(menu.BlocksGameplay);
                UpdateCursor();
            }

            if (keyboard != null && keyboard.f9Key.wasPressedThisFrame)
                Load();
            else if (keyboard != null && keyboard.f5Key.wasPressedThisFrame)
                Save();

            Prompt = "";
            if (keyboard != null && InventoryOpen && Time.frameCount > blockedFrame)
            {
                for (int i = 0; i < InventoryState.Capacity; i++)
                    if (keyboard[(Key)((int)Key.Digit1 + i)].wasPressedThisFrame)
                        SelectSlot(i);
                if (keyboard.eKey.wasPressedThisFrame || keyboard.enterKey.wasPressedThisFrame)
                    UseSelectedItem();
            }
            if (BlocksWorldInteraction || combat.Vitality.IsDead)
                return;

            if (chapter != null && chapter.State.ServiceRouteOpen)
            {
                Vector3 position = transform.position;
                bool inside = new PlayerPose(position.x, position.y, position.z, 0f).RoomCode == 6;
                bool entered = chapter.EnterSafeRoom(inside);
                if (!inside)
                    restoredSafeRoomCheckpoint = false;
                if (entered)
                {
                    if (playerAnimator != null)
                        playerAnimator.SetFloat("Speed", 0f);
                    if (!restoredSafeRoomCheckpoint)
                        Save("Safe room checkpoint saved.");
                }
                if (ClockPlaying)
                {
                    bool skip = !entered && keyboard != null
                        && (keyboard.eKey.wasPressedThisFrame || keyboard.spaceKey.wasPressedThisFrame);
                    if (chapter.PlayClock(entered ? 0f : Time.deltaTime, skip))
                    {
                        blockedFrame = Time.frameCount;
                        Save("Safe room checkpoint saved.");
                    }
                    else
                        Prompt = "E / Space  Continue";
                    return;
                }
            }
            if (keyboard != null)
                UpdateInteraction(keyboard.eKey.wasPressedThisFrame);
        }

        internal void InterruptClockForHit()
        {
            if (ClockPlaying)
            {
                chapter.CancelClock();
                Prompt = "";
            }
        }

        public void Resume()
        {
            if (!Paused)
                return;
            menu.Escape();
            blockedFrame = Time.frameCount + 1;
            SetWorldFrozen(false);
            UpdateCursor();
        }

        /// <summary>True when a compatible checkpoint is present for Continue.</summary>
        public bool HasSave() => store != null && store.TryRead(out _, out _);

        /// <summary>Gives the production menu exclusive control of input and time.</summary>
        public void SetMenuVisible(bool visible)
        {
            if (MenuVisible == visible)
                return;
            MenuVisible = visible;
            if (visible)
            {
                menu.CloseAll();
                if (chapter != null)
                    chapter.CancelClock();
            }
            blockedFrame = Time.frameCount;
            SetWorldFrozen(visible);
            UpdateCursor();
        }

        public bool TryLoadFromMenu(out string error)
        {
            bool loaded = Load();
            error = loaded ? "" : LastSaveError;
            return loaded;
        }

        public void SelectSlot(int slot)
        {
            if (InventoryOpen)
                Progression.Inventory.Select(slot);
        }

        public void UseSelectedItem()
        {
            if (!InventoryOpen || combat.Vitality.IsDead)
                return;
            var inventory = Progression.Inventory;
            switch (inventory.SelectedItem)
            {
                case ItemKind.Medkit:
                    if (inventory.TryUseMedkit(combat.Vitality.Health, out int health))
                    {
                        combat.RestoreHealth(health);
                        ShowStatus("Medkit used.");
                    }
                    else
                        ShowStatus("Health is already full.");
                    break;
                case ItemKind.Ammunition:
                    if (combat.Weapon.ReserveAmmo >= WeaponState.MaxReserve)
                        ShowStatus("Reserve ammunition full.");
                    else if (inventory.TryUseAmmunition())
                    {
                        int added = combat.Weapon.AddReserve(WeaponState.Capacity);
                        ShowStatus($"{added} reserve rounds added.");
                    }
                    break;
                case ItemKind.Fuse:
                    ShowStatus("Install the fuse at the hall relay.");
                    break;
                case ItemKind.Key:
                    ShowStatus("There is no lock for this key here.");
                    break;
            }
        }

        private void SetWorldFrozen(bool frozen)
        {
            if (frozen == worldFrozen)
                return;
            worldFrozen = frozen;
            BlackwoodAudio.SetPaused(frozen);
            if (frozen)
            {
                previousTimeScale = Time.timeScale;
                Time.timeScale = 0f;
                ownsEnemyFreeze = enemy != null && enemy.enabled;
                if (ownsEnemyFreeze)
                    enemy.enabled = false;
            }
            else
            {
                Time.timeScale = previousTimeScale;
                if (ownsEnemyFreeze && enemy != null)
                    enemy.enabled = true;
                ownsEnemyFreeze = false;
            }
        }

        private void UpdateCursor()
        {
            bool blocked = menu.BlocksGameplay || MenuVisible;
            Cursor.lockState = blocked ? CursorLockMode.None : CursorLockMode.Locked;
            Cursor.visible = blocked;
        }

        private void UpdateInteraction(bool pressed)
        {
            float nearest = Reach;
            PickupId pickup = PickupId.None;
            bool nearRelay = IsReachable(relay, ref nearest);
            bool nearRegister = chapter != null && IsReachable(chapter.RegisterPoint, ref nearest);
            foreach (WorldPickup candidate in pickups ?? Array.Empty<WorldPickup>())
            {
                if (!Progression.Inventory.IsCollected(candidate.Id) && IsReachable(candidate.Object.transform, ref nearest))
                    pickup = candidate.Id;
            }
            if (pickup != PickupId.None)
            {
                string name = InventoryState.DisplayName(InventoryState.KindOf(pickup));
                Prompt = Progression.Inventory.Count == InventoryState.Capacity
                    ? $"Inventory full · {name}" : $"E  Pick up {name}";
                if (pressed)
                {
                    bool collected = Progression.Inventory.TryCollect(pickup);
                    ShowStatus(collected ? $"Picked up {name}." : "Inventory full.");
                    if (collected)
                    {
                        LastInteractionTime = Time.time;
                        if (BlackwoodAudio.Active != null)
                            BlackwoodAudio.Active.Play("pickup", transform.position);
                        Prompt = "";
                        ApplyWorldState();
                    }
                }
            }
            else if (RelayHasPriority(Progression.Powered, nearRelay, nearRegister))
            {
                Prompt = Progression.Powered ? "Relay online · Dining door unlocked"
                    : Progression.FuseOwned ? "E  Install fuse" : "Hall relay · Fuse required";
                if (pressed && Progression.TryInstallFuse())
                {
                    LastInteractionTime = Time.time;
                    if (BlackwoodAudio.Active != null)
                        BlackwoodAudio.Active.Play("relay", relay.position);
                    if (chapter != null)
                        chapter.RingBell(chapter.RegisterPoint);
                    ApplyWorldState();
                    Prompt = "Relay online · Dining door unlocked";
                    ShowStatus("Power restored. Dining door unlocked.");
                }
            }
            else if (chapter != null && UpdateChapterInteraction(pressed))
            {
                return;
            }
            else if (IsReachable(diningPrompt, ref nearest))
            {
                Prompt = Progression.DiningDoorUnlocked ? "Dining room" : "Dining door locked · Restore power at the hall relay";
            }
            else if (IsReachable(safeRoomPrompt, ref nearest))
            {
                Prompt = SafeRoomAccessible ? "Safe room unlocked"
                    : Progression.Inventory.Contains(ItemKind.Key) ? "E  Unlock safe room" : "Safe room locked · Dining key required";
                if (pressed && !SafeRoomAccessible && Progression.TryUnlockSafeRoom())
                {
                    LastInteractionTime = Time.time;
                    if (BlackwoodAudio.Active != null)
                        BlackwoodAudio.Active.Play("door_unlock", safeRoomPrompt.position);
                    ApplyWorldState();
                    Prompt = "Safe room unlocked";
                    ShowStatus("Safe room unlocked.");
                }
            }
        }

        internal static bool RelayHasPriority(bool powered, bool nearRelay, bool nearRegister)
        {
            return nearRelay && (!powered || !nearRegister);
        }

        private bool UpdateChapterInteraction(bool pressed)
        {
            float nearest = Reach;
            OpeningChapterState state = chapter.State;
            if (Progression.Powered && IsReachable(chapter.RegisterPoint, ref nearest))
            {
                Prompt = "E  Read service register";
                if (pressed)
                {
                    state.ReadRegister(Progression.Powered);
                    ShowStatus(state.ServiceRouteOpen ? "SERVICE 03 OPEN" : "SERVICE 03 SEALED");
                }
            }
            else if (IsReachable(chapter.LedgerPoint, ref nearest))
            {
                Prompt = "E  Read displaced ledger";
                if (pressed)
                {
                    state.ReadLedger();
                    ShowStatus(state.ServiceRouteOpen ? "III — STORAGE SERVICE / LINE OPEN"
                        : "III — STORAGE SERVICE / RETURN BEFORE THE CLOCK STRIKES");
                    ApplyWorldState();
                }
            }
            else if (IsReachable(chapter.LinePoint, ref nearest))
            {
                Prompt = state.ServiceRouteOpen ? "Line III · SERVICE 03 OPEN"
                    : !state.LedgerRead ? "Three service lines"
                    : !Progression.Powered ? "Line III · No relay power" : "E  Pull line III";
                if (pressed && state.TryOpenServiceRoute(Progression.Powered))
                {
                    chapter.RingBell(chapter.LinePoint);
                    if (enemy != null)
                        enemy.BeginInvestigation();
                    ApplyWorldState();
                    Prompt = "Line III · SERVICE 03 OPEN";
                }
            }
            else
            {
                return false;
            }
            if (pressed)
                LastInteractionTime = Time.time;
            return true;
        }

        private bool IsReachable(Transform point, ref float nearest)
        {
            if (point == null)
                return false;
            Vector3 eye = transform.position + Vector3.up * 0.95f;
            Vector3 offset = point.position - eye;
            float distance = offset.magnitude;
            if (distance >= nearest || Physics.Linecast(eye, point.position, ~(1 << 2), QueryTriggerInteraction.Ignore))
                return false;
            nearest = distance;
            return true;
        }

        private void ApplyWorldState()
        {
            if (pickups != null)
                foreach (WorldPickup pickup in pickups)
                    pickup.Object.SetActive(!Progression.Inventory.IsCollected(pickup.Id));
            if (relayPoweredIndicator != null)
                relayPoweredIndicator.SetActive(Progression.Powered);
            if (diningGate != null)
                diningGate.SetActive(!Progression.DiningDoorUnlocked);
            if (safeRoomGate != null)
                safeRoomGate.SetActive(!SafeRoomAccessible);
            if (chapter != null)
                chapter.ApplyWorldState(Progression.Powered);
        }

        private void Save(string success = "Game saved.")
        {
            if (store == null)
                return;
            Vector3 position = transform.position;
            var pose = new PlayerPose(position.x, position.y, position.z, transform.eulerAngles.y);
            var save = new ProgressionSave(pose, Progression, combat.Vitality.Health, combat.Weapon.Ammo,
                combat.Weapon.Shots, SaveGeneration, combat.Weapon.ReserveAmmo, ChapterFlags,
                enemy != null ? enemy.CaptureSnapshot() : StewardSnapshot.Baseline);
            bool saved = store.TryWrite(save, out int generation, out string error);
            LastSaveError = error;
            if (saved)
                SaveGeneration = generation;
            ShowStatus(saved ? success : error);
        }

        private bool Load()
        {
            if (store == null)
                return false;
            bool loaded = store.TryRead(out ProgressionSave save, out string error);
            LastSaveError = error;
            ShowStatus(loaded ? "Game loaded." : error);
            if (!loaded)
                return false;

            blockedFrame = Time.frameCount;
            Progression = save.Progression;
            restoredSafeRoomCheckpoint = save.Pose.RoomCode == 6;
            if (chapter != null)
                chapter.Restore(save.ChapterFlags);
            ApplyWorldState();
            motor.RestorePose(new Vector3(save.Pose.X, save.Pose.Y, save.Pose.Z), save.Pose.Yaw);
            combat.RestoreFromSave(save.Health, save.Ammo, save.Shots, save.ReserveAmmo);
            if (enemy != null)
                enemy.RestoreSnapshot(save.Enemy);
            Physics.SyncTransforms();
            if (cameraRig != null)
                cameraRig.Configure(transform);
            SaveGeneration = save.Generation;
            return true;
        }

        private void ShowStatus(string message)
        {
            status = message;
            statusUntil = Time.unscaledTime + 3f;
        }
    }
}

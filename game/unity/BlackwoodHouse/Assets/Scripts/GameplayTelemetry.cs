using System;
using System.IO;
using UnityEngine;

namespace BlackwoodHouse
{
    public sealed class GameplayTelemetry : MonoBehaviour
    {
        [Serializable]
        private sealed class Snapshot
        {
            public string utc;
            public int frame;
            public float fps;
            public Vector3 playerPosition;
            public Vector3 movementInput;
            public Vector3 velocity;
            public string collisionFlags;
            public string collisionObject;
            public Vector3 collisionNormal;
            public float playerYaw;
            public Vector3 cameraPosition;
            public float cameraYaw;
            public float cameraPitch;
            public float locomotionSpeed;
            public bool grounded;
            public bool cursorLocked;
            public string room;
            public bool aiming;
            public float aimWeight;
            public float cameraFov;
            public int ammo;
            public int magazineCapacity;
            public int reserveAmmo;
            public int shots;
            public bool reloading;
            public int health;
            public bool playerDead;
            public int enemyHealth;
            public bool enemyAlive;
            public string enemyState;
            public Vector3 enemyPosition;
            public float enemyYaw;
            public int enemyInvestigationStep;
            public float enemyStateSecondsLeft;
            public string[] inventorySlots;
            public int inventoryCount;
            public bool fuseOwned;
            public bool powered;
            public bool diningDoorUnlocked;
            public bool safeRoomUnlocked;
            public bool diningKeyUsed;
            public int chapterFlags;
            public bool registerRead;
            public bool ledgerRead;
            public bool serviceRouteOpen;
            public bool clockAnswered;
            public bool clockPlaying;
            public bool paused;
            public bool inventoryOpen;
            public int saveGeneration;
            public string lastSaveError;
            public bool mainMenuOpen;
            public bool settingsOpen;
            public bool deathScreenOpen;
            public bool canContinue;
            public string graphicsProfile;
            public float renderScale;
            public int msaaSampleCount;
            public float shadowDistance;
            public int shadowCascades;
            public int mainLightShadowmapResolution;
        }

        private CharacterController controller;
        private ThirdPersonMotor motor;
        private Animator animator;
        private ThirdPersonCameraRig cameraRig;
        private PlayerCombat combat;
        private ProgressionController progression;
        private EnemyController enemy;
        private string path;
        private float nextWrite;

        private void Awake()
        {
            controller = GetComponent<CharacterController>();
            motor = GetComponent<ThirdPersonMotor>();
            animator = GetComponentInChildren<Animator>();
            combat = GetComponent<PlayerCombat>();
            progression = GetComponent<ProgressionController>();
            string[] args = Environment.GetCommandLineArgs();
            for (int i = 0; i < args.Length - 1; i++)
            {
                if (args[i] == "-blackwood-telemetry")
                {
                    path = args[i + 1];
                    Directory.CreateDirectory(Path.GetDirectoryName(path));
                    break;
                }
            }
            if (string.IsNullOrEmpty(path))
                enabled = false;
        }

        private void Update()
        {
            if (Time.unscaledTime < nextWrite)
                return;
            nextWrite = Time.unscaledTime + 0.2f;
            if (cameraRig == null)
                cameraRig = FindAnyObjectByType<ThirdPersonCameraRig>();
            if (enemy == null)
                enemy = FindAnyObjectByType<EnemyController>();
            Vector3 position = transform.position;
            string room = new PlayerPose(position.x, position.y, position.z, 0f).Room;
            FuseProgression state = progression != null ? progression.Progression : null;
            OpeningChapterFlags chapter = progression != null ? progression.ChapterFlags : OpeningChapterFlags.None;
            StewardSnapshot steward = enemy != null ? enemy.CaptureSnapshot() : default;
            MainMenuController mainMenu = MainMenuController.Active;
            GraphicsQualityController graphics = GraphicsQualityController.Active;
            GraphicsProfile quality = graphics?.CurrentProfile;
            var slots = new string[InventoryState.Capacity];
            for (int i = 0; i < slots.Length; i++)
                slots[i] = (state?.Inventory.GetSlot(i) ?? ItemKind.Empty).ToString();
            var snapshot = new Snapshot
            {
                utc = DateTime.UtcNow.ToString("O"),
                frame = Time.frameCount,
                fps = 1f / Mathf.Max(Time.unscaledDeltaTime, 0.0001f),
                playerPosition = position,
                movementInput = motor != null ? motor.MovementInput : Vector3.zero,
                velocity = motor != null ? motor.Velocity : Vector3.zero,
                collisionFlags = motor != null ? motor.LastCollisionFlags.ToString() : "MissingMotor",
                collisionObject = motor != null ? motor.LastCollisionName : "MissingMotor",
                collisionNormal = motor != null ? motor.LastCollisionNormal : Vector3.zero,
                playerYaw = transform.eulerAngles.y,
                cameraPosition = cameraRig != null ? cameraRig.transform.position : Vector3.zero,
                cameraYaw = cameraRig != null ? cameraRig.Yaw : 0f,
                cameraPitch = cameraRig != null ? cameraRig.Pitch : 0f,
                locomotionSpeed = animator != null ? animator.GetFloat("Speed") : 0f,
                grounded = controller != null && controller.isGrounded,
                cursorLocked = Cursor.lockState == CursorLockMode.Locked,
                room = room,
                aiming = combat != null && combat.Aiming,
                aimWeight = cameraRig != null ? cameraRig.AimWeight : 0f,
                cameraFov = cameraRig != null ? cameraRig.GetComponent<Camera>().fieldOfView : 0f,
                ammo = combat != null ? combat.Weapon.Ammo : 0,
                magazineCapacity = combat != null ? WeaponState.Capacity : 0,
                reserveAmmo = combat != null ? combat.Weapon.ReserveAmmo : 0,
                shots = combat != null ? combat.Weapon.Shots : 0,
                reloading = combat != null && combat.Weapon.IsReloading,
                health = combat != null ? combat.Vitality.Health : 0,
                playerDead = combat != null && combat.Vitality.IsDead,
                enemyHealth = steward.Health,
                enemyAlive = steward.Alive,
                enemyState = enemy != null ? enemy.CurrentState : "absent",
                enemyPosition = steward.Position,
                enemyYaw = steward.Yaw,
                enemyInvestigationStep = steward.InvestigationStep,
                enemyStateSecondsLeft = steward.StateSecondsLeft,
                inventorySlots = slots,
                inventoryCount = state?.Inventory.Count ?? 0,
                fuseOwned = state?.FuseOwned ?? false,
                powered = state?.Powered ?? false,
                diningDoorUnlocked = state?.DiningDoorUnlocked ?? false,
                safeRoomUnlocked = progression != null && progression.SafeRoomAccessible,
                diningKeyUsed = state?.SafeRoomUnlocked ?? false,
                chapterFlags = (int)chapter,
                registerRead = (chapter & OpeningChapterFlags.RegisterRead) != 0,
                ledgerRead = (chapter & OpeningChapterFlags.LedgerRead) != 0,
                serviceRouteOpen = (chapter & OpeningChapterFlags.ServiceRouteOpen) != 0,
                clockAnswered = (chapter & OpeningChapterFlags.ClockAnswered) != 0,
                clockPlaying = progression != null && progression.ClockPlaying,
                paused = progression != null && progression.Paused,
                inventoryOpen = progression != null && progression.InventoryOpen,
                saveGeneration = progression != null ? progression.SaveGeneration : 0,
                lastSaveError = progression != null ? progression.LastSaveError : "",
                mainMenuOpen = mainMenu != null && mainMenu.MainMenuOpen,
                settingsOpen = mainMenu != null && mainMenu.SettingsOpen,
                deathScreenOpen = mainMenu != null && mainMenu.DeathScreenOpen,
                canContinue = mainMenu != null && mainMenu.CanContinue,
                graphicsProfile = quality != null ? quality.Level.ToString() : GraphicsProfiles.Default.ToString(),
                renderScale = quality != null ? quality.RenderScale : 1f,
                msaaSampleCount = quality != null ? quality.MsaaSampleCount : 2,
                shadowDistance = quality != null ? quality.ShadowDistance : 50f,
                shadowCascades = quality != null ? quality.ShadowCascades : 2,
                mainLightShadowmapResolution = quality != null ? quality.MainLightShadowmapResolution : 2048,
            };
            string temporary = path + ".tmp";
            File.WriteAllText(temporary, JsonUtility.ToJson(snapshot));
            if (File.Exists(path))
                File.Replace(temporary, path, null);
            else
                File.Move(temporary, path);
        }
    }
}

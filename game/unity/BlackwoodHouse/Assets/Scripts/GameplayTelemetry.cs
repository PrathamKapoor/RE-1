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
            public string enemyState;
            public Vector3 enemyPosition;
            public string[] inventorySlots;
            public int inventoryCount;
            public bool fuseOwned;
            public bool powered;
            public bool diningDoorUnlocked;
            public bool paused;
            public bool inventoryOpen;
            public int saveGeneration;
            public string lastSaveError;
        }

        private CharacterController controller;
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
            var slots = new string[InventoryState.Capacity];
            for (int i = 0; i < slots.Length; i++)
                slots[i] = (state?.Inventory.GetSlot(i) ?? ItemKind.Empty).ToString();
            var snapshot = new Snapshot
            {
                utc = DateTime.UtcNow.ToString("O"),
                frame = Time.frameCount,
                fps = 1f / Mathf.Max(Time.unscaledDeltaTime, 0.0001f),
                playerPosition = position,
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
                enemyHealth = enemy != null ? enemy.Vitality.Health : 0,
                enemyState = enemy != null ? enemy.CurrentState : "absent",
                enemyPosition = enemy != null ? enemy.transform.position : Vector3.zero,
                inventorySlots = slots,
                inventoryCount = state?.Inventory.Count ?? 0,
                fuseOwned = state?.FuseOwned ?? false,
                powered = state?.Powered ?? false,
                diningDoorUnlocked = state?.DiningDoorUnlocked ?? false,
                paused = progression != null && progression.Paused,
                inventoryOpen = progression != null && progression.InventoryOpen,
                saveGeneration = progression != null ? progression.SaveGeneration : 0,
                lastSaveError = progression != null ? progression.LastSaveError : "",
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

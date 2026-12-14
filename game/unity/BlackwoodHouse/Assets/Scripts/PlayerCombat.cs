using UnityEngine;
using UnityEngine.InputSystem;

namespace BlackwoodHouse
{
    public sealed class PlayerCombat : MonoBehaviour
    {
        public WeaponState Weapon { get; private set; } = new WeaponState(8);
        public DamageableState Vitality { get; private set; } = new DamageableState(100);
        public bool Aiming { get; private set; }
        public float LastFireTime { get; private set; } = float.NegativeInfinity;
        public Transform Muzzle;
        public Camera GameplayCamera;

        private ThirdPersonMotor motor;
        private LineRenderer tracer;
        private Light muzzleFlash;
        private float tracerUntil;
        private float flashUntil;

        private void Awake()
        {
            motor = GetComponent<ThirdPersonMotor>();
            var tracerObject = new GameObject("ShotTracer");
            tracerObject.transform.SetParent(transform, false);
            tracer = tracerObject.AddComponent<LineRenderer>();
            tracer.positionCount = 2;
            tracer.useWorldSpace = true;
            tracer.startWidth = 0.012f;
            tracer.endWidth = 0.006f;
            tracer.numCapVertices = 2;
            tracer.material = new Material(Shader.Find("Universal Render Pipeline/Lit"));
            tracer.material.SetColor("_BaseColor", new Color(1f, 0.64f, 0.2f));
            tracer.material.EnableKeyword("_EMISSION");
            tracer.material.SetColor("_EmissionColor", new Color(1f, 0.64f, 0.2f) * 2f);
            tracer.enabled = false;
            var flashObject = new GameObject("MuzzleFlash");
            flashObject.transform.SetParent(transform, false);
            muzzleFlash = flashObject.AddComponent<Light>();
            muzzleFlash.type = LightType.Point;
            muzzleFlash.color = new Color(1f, 0.52f, 0.15f);
            muzzleFlash.intensity = 2.5f;
            muzzleFlash.range = 2f;
            muzzleFlash.shadows = LightShadows.None;
            muzzleFlash.enabled = false;
        }

        private void Update()
        {
            Weapon.CompleteReload(Time.time);
            tracer.enabled = Time.time < tracerUntil;
            muzzleFlash.enabled = Time.time < flashUntil;
            if (Vitality.IsDead)
            {
                Aiming = false;
                return;
            }

            Aiming = Cursor.lockState == CursorLockMode.Locked && Mouse.current != null && Mouse.current.rightButton.isPressed;
            if (Keyboard.current != null && Keyboard.current.rKey.wasPressedThisFrame)
                Weapon.StartReload(Time.time);
            if (Aiming && Mouse.current.leftButton.wasPressedThisFrame)
                Fire();
        }

        public bool Fire()
        {
            if (GameplayCamera == null || !Weapon.TryFire(Time.time))
                return false;
            LastFireTime = Time.time;
            Ray ray = GameplayCamera.ViewportPointToRay(new Vector3(0.5f, 0.5f, 0f));
            Vector3 end = ray.origin + ray.direction * 40f;
            if (Physics.Raycast(ray, out RaycastHit hit, 40f, ~(1 << 2), QueryTriggerInteraction.Ignore))
            {
                end = hit.point;
                var enemy = hit.collider.GetComponentInParent<EnemyController>();
                if (enemy != null)
                    enemy.TakeDamage(30);
            }
            Vector3 start = Muzzle != null ? Muzzle.position : ray.origin;
            tracer.SetPosition(0, start);
            tracer.SetPosition(1, end);
            tracerUntil = Time.time + 0.075f;
            if (Muzzle != null)
                muzzleFlash.transform.position = start;
            flashUntil = Time.time + 0.055f;
            return true;
        }

        public void TakeDamage(int amount)
        {
            if (!Vitality.ApplyDamage(amount, Time.time))
                return;
            if (Vitality.IsDead)
            {
                Aiming = false;
                if (motor != null)
                    motor.enabled = false;
            }
        }
    }
}

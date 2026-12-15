using UnityEngine;
using UnityEngine.InputSystem;

namespace BlackwoodHouse
{
    [RequireComponent(typeof(Camera))]
    public sealed class ThirdPersonCameraRig : MonoBehaviour
    {
        [SerializeField] private Transform target;
        [SerializeField] private float distance = 2.9f;
        [SerializeField] private float shoulder = 0.55f;
        [SerializeField] private float pivotHeight = 1.55f;
        [SerializeField] private float sensitivity = 0.11f;
        [SerializeField] private float hipFov = 58f;
        [SerializeField] private float aimFov = 45f;
        [SerializeField] private float sphereRadius = 0.2f;
        [SerializeField] private float collisionSkin = 0.08f;
        [SerializeField] private LayerMask obstructionMask = ~(1 << 2);

        private Camera cameraComponent;
        private float yaw;
        private float pitch = 12f;
        private float currentDistance;
        private float distanceVelocity;
        private PlayerCombat combat;
        private float aimWeight;

        public float Yaw => yaw;
        public float Pitch => pitch;
        public float AimWeight => aimWeight;

        public void Configure(Transform followTarget)
        {
            target = followTarget;
            combat = target.GetComponent<PlayerCombat>();
            yaw = target.eulerAngles.y;
            currentDistance = distance;
            Snap();
        }

        /// <summary>Applies already-clamped values from the production menu settings.</summary>
        public void ApplyMenuSettings(MainMenuSettings settings)
        {
            if (settings == null)
                return;
            sensitivity = settings.MouseSensitivity;
            hipFov = settings.HipFov;
            aimFov = settings.AimFov;
        }

        private void Awake()
        {
            cameraComponent = GetComponent<Camera>();
            cameraComponent.nearClipPlane = 0.08f;
            if (target != null)
                combat = target.GetComponent<PlayerCombat>();
            currentDistance = distance;
        }

        private void Start()
        {
            if (target != null)
                Snap();
        }

        private void LateUpdate()
        {
            if (target == null)
                return;

            aimWeight = ResolveAimWeight(combat != null && combat.Aiming, aimWeight, Time.deltaTime, 8f);
            if (Cursor.lockState == CursorLockMode.Locked && Mouse.current != null)
            {
                Vector2 delta = Mouse.current.delta.ReadValue() * sensitivity * Mathf.Lerp(1f, 0.65f, aimWeight);
                yaw += delta.x;
                pitch = Mathf.Clamp(pitch - delta.y, -28f, 62f);
            }
            cameraComponent.fieldOfView = ResolveAimFov(hipFov, aimFov, aimWeight);

            Quaternion orbit = Quaternion.Euler(pitch, yaw, 0f);
            Vector3 pivot = target.position + Vector3.up * pivotHeight;
            Vector3 shoulderDirection = orbit * Vector3.right;
            float targetShoulder = Mathf.Lerp(shoulder, 0.75f, aimWeight);
            float clearedShoulder = targetShoulder;
            if (Physics.SphereCast(pivot, sphereRadius, shoulderDirection, out RaycastHit shoulderHit, targetShoulder,
                    obstructionMask, QueryTriggerInteraction.Ignore))
                clearedShoulder = ResolveBoomDistance(targetShoulder, shoulderHit.distance, collisionSkin);

            Vector3 focus = pivot + shoulderDirection * clearedShoulder;
            float desiredDistance = Mathf.Lerp(distance, 1.85f, aimWeight);
            Vector3 boomDirection = orbit * Vector3.back;
            if (Physics.SphereCast(focus, sphereRadius, boomDirection, out RaycastHit hit, desiredDistance,
                    obstructionMask, QueryTriggerInteraction.Ignore))
                desiredDistance = ResolveBoomDistance(desiredDistance, hit.distance, collisionSkin);

            if (desiredDistance < currentDistance)
            {
                currentDistance = desiredDistance;
                distanceVelocity = 0f;
            }
            else
            {
                currentDistance = Mathf.SmoothDamp(currentDistance, desiredDistance, ref distanceVelocity, 0.16f);
            }

            transform.position = focus + boomDirection * currentDistance;
            transform.rotation = orbit;
        }

        private void Snap()
        {
            if (target == null)
                return;
            currentDistance = distance;
            Quaternion orbit = Quaternion.Euler(pitch, yaw, 0f);
            Vector3 focus = target.position + Vector3.up * pivotHeight + orbit * Vector3.right * shoulder;
            transform.position = focus - orbit * Vector3.forward * currentDistance;
            transform.rotation = orbit;
        }

        public static float ResolveAimFov(float hipFov, float aimFov, float weight)
        {
            return Mathf.Lerp(hipFov, aimFov, Mathf.Clamp01(weight));
        }

        public static float ResolveAimWeight(bool aiming, float current, float deltaTime, float sharpness)
        {
            return Mathf.MoveTowards(current, aiming ? 1f : 0f, Mathf.Max(0f, sharpness * deltaTime));
        }

        public static float ResolveBoomDistance(float desiredDistance, float? hitDistance, float skin)
        {
            if (!hitDistance.HasValue)
                return desiredDistance;
            return Mathf.Clamp(hitDistance.Value - skin, 0f, desiredDistance);
        }
    }
}

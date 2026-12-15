using UnityEngine;
using UnityEngine.InputSystem;

namespace BlackwoodHouse
{
    [RequireComponent(typeof(CharacterController))]
    public sealed class ThirdPersonMotor : MonoBehaviour
    {
        [SerializeField] private Camera gameplayCamera;
        [SerializeField] private Animator animator;
        [SerializeField] private float walkSpeed = 2.1f;
        [SerializeField] private float runSpeed = 4.4f;
        [SerializeField] private float rotationSharpness = 14f;

        private CharacterController controller;
        private PlayerCombat combat;
        private ProgressionController progression;
        private float verticalVelocity;
        private Vector3 modelRestPosition;
        private Quaternion modelRestRotation;

        public Vector3 Velocity { get; private set; }
        public Vector3 MovementInput { get; private set; }
        public CollisionFlags LastCollisionFlags => controller.collisionFlags;
        public string LastCollisionName { get; private set; } = "";
        public Vector3 LastCollisionNormal { get; private set; }

        private void OnControllerColliderHit(ControllerColliderHit hit)
        {
            if (hit.normal.y < 0.5f || LastCollisionName == "")
            {
                LastCollisionName = hit.collider.name;
                LastCollisionNormal = hit.normal;
            }
        }

        public void Configure(Camera camera, Animator characterAnimator)
        {
            gameplayCamera = camera;
            animator = characterAnimator;
        }

        private void Awake()
        {
            controller = GetComponent<CharacterController>();
            combat = GetComponent<PlayerCombat>();
            progression = GetComponent<ProgressionController>();
            if (animator != null)
            {
                modelRestPosition = animator.transform.localPosition;
                modelRestRotation = animator.transform.localRotation;
            }
        }

        private void Start()
        {
            bool menuVisible = progression != null && progression.MenuVisible;
            Cursor.lockState = menuVisible ? CursorLockMode.None : CursorLockMode.Locked;
            Cursor.visible = menuVisible;
        }

        private void Update()
        {
            if (Keyboard.current == null || (progression != null && progression.BlocksGameplay))
                return;

            if (progression == null && Keyboard.current.escapeKey.wasPressedThisFrame)
            {
                Cursor.lockState = CursorLockMode.None;
                Cursor.visible = true;
            }
            if (Mouse.current != null && Mouse.current.leftButton.wasPressedThisFrame && Cursor.lockState != CursorLockMode.Locked)
            {
                Cursor.lockState = CursorLockMode.Locked;
                Cursor.visible = false;
            }

            Vector2 input = new Vector2(
                (Keyboard.current.dKey.isPressed ? 1f : 0f) - (Keyboard.current.aKey.isPressed ? 1f : 0f),
                (Keyboard.current.wKey.isPressed ? 1f : 0f) - (Keyboard.current.sKey.isPressed ? 1f : 0f));
            input = Vector2.ClampMagnitude(input, 1f);
            bool aiming = combat != null && combat.Aiming;
            bool running = (Keyboard.current.leftShiftKey.isPressed || Keyboard.current.rightShiftKey.isPressed) && !aiming;
            float yaw = gameplayCamera != null ? gameplayCamera.transform.eulerAngles.y : transform.eulerAngles.y;
            Vector3 direction = CameraRelativeDirection(input, yaw);
            MovementInput = direction;

            if (aiming)
            {
                Quaternion facing = Quaternion.Euler(0f, yaw, 0f);
                transform.rotation = Quaternion.Slerp(transform.rotation, facing, 1f - Mathf.Exp(-rotationSharpness * Time.deltaTime));
            }
            else if (direction.sqrMagnitude > 0.001f)
            {
                Quaternion facing = Quaternion.LookRotation(direction, Vector3.up);
                transform.rotation = Quaternion.Slerp(transform.rotation, facing, 1f - Mathf.Exp(-rotationSharpness * Time.deltaTime));
            }

            if (controller.isGrounded && verticalVelocity < 0f)
                verticalVelocity = -2f;
            else
                verticalVelocity += Physics.gravity.y * Time.deltaTime;

            float speed = running ? runSpeed : walkSpeed * (aiming ? 0.65f : 1f);
            Velocity = direction * speed + Vector3.up * verticalVelocity;
            Vector3 previousPosition = transform.position;
            LastCollisionName = "";
            LastCollisionNormal = Vector3.zero;
            controller.Move(Velocity * Time.deltaTime);

            if (animator != null)
            {
                Vector3 horizontalDisplacement = transform.position - previousPosition;
                horizontalDisplacement.y = 0f;
                float targetHorizontalSpeed = direction.magnitude * speed;
                float actualHorizontalSpeed = horizontalDisplacement.magnitude / Mathf.Max(Time.deltaTime, 0.0001f);
                float locomotion = targetHorizontalSpeed > 0.001f
                    ? Mathf.Clamp01(actualHorizontalSpeed / targetHorizontalSpeed) * (running ? 2f : 1f)
                    : 0f;
                animator.SetFloat("Speed", locomotion, 0.12f, Time.deltaTime);
            }
        }

        internal void RestorePose(Vector3 position, float yaw)
        {
            controller.enabled = false;
            transform.SetPositionAndRotation(position, Quaternion.Euler(0f, yaw, 0f));
            verticalVelocity = 0f;
            Velocity = Vector3.zero;
            if (animator != null)
                animator.SetFloat("Speed", 0f);
            controller.enabled = true;
        }

        internal void ResetRevivedModel()
        {
            if (animator == null)
                return;
            animator.transform.SetLocalPositionAndRotation(modelRestPosition, modelRestRotation);
            animator.enabled = true;
            animator.Rebind();
            // The death pose keeps its blend progress for the lifetime of the overlay.
            var overlay = animator.GetComponent<CharacterCombatAnimator>();
            if (overlay != null)
            {
                overlay.enabled = false;
                Destroy(overlay);
                animator.gameObject.AddComponent<CharacterCombatAnimator>();
            }
        }

        public static Vector3 CameraRelativeDirection(Vector2 input, float cameraYawDegrees)
        {
            input = Vector2.ClampMagnitude(input, 1f);
            Quaternion yaw = Quaternion.Euler(0f, cameraYawDegrees, 0f);
            Vector3 direction = yaw * Vector3.right * input.x + yaw * Vector3.forward * input.y;
            return Vector3.ClampMagnitude(direction, 1f);
        }
    }
}

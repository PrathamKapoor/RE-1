using UnityEngine;

namespace BlackwoodHouse
{
    [RequireComponent(typeof(CharacterController))]
    public sealed class EnemyController : MonoBehaviour
    {
        public DamageableState Vitality { get; private set; } = new DamageableState(90);
        public string CurrentState { get; private set; } = "patrol";
        public Vector3 PatrolEnd;
        public float AttackWindup { get; private set; }

        private CharacterController controller;
        private Animator animator;
        private PlayerCombat player;
        private Vector3 home;
        private Vector3 lastSeen;
        private Vector3 patrolTarget;
        private Vector3 previousPosition;
        private float awareness;
        private float stateUntil;
        private float verticalVelocity;
        private bool attackApplied;

        private void Awake()
        {
            controller = GetComponent<CharacterController>();
            animator = GetComponentInChildren<Animator>();
            home = transform.position;
            patrolTarget = PatrolEnd;
            lastSeen = home;
            previousPosition = home;
        }

        private void Start()
        {
            player = FindAnyObjectByType<PlayerCombat>();
        }

        private void Update()
        {
            if (CurrentState == "dead")
            {
                SetAnimation(0f);
                return;
            }
            if (player == null || player.Vitality.IsDead)
            {
                SetAnimation(0f);
                return;
            }

            Vector3 offset = player.transform.position - transform.position;
            offset.y = 0f;
            float distance = offset.magnitude;
            bool clear = HasClearView(offset);
            float now = Time.time;
            Vector3 motion = Vector3.zero;

            switch (CurrentState)
            {
                case "patrol":
                    awareness = Mathf.Clamp01(awareness + Time.deltaTime * (clear && distance < 7f ? 2f : -1f));
                    if (awareness >= 1f)
                        SetState("chase");
                    else if (Vector3.Distance(transform.position, patrolTarget) < 0.15f)
                        patrolTarget = patrolTarget == home ? PatrolEnd : home;
                    else
                        motion = DirectionTo(patrolTarget) * 0.65f;
                    break;
                case "chase":
                    if (clear)
                        lastSeen = player.transform.position;
                    if (distance <= 1.35f && clear)
                    {
                        SetState("windup", 0.72f);
                        attackApplied = false;
                    }
                    else if (!clear)
                    {
                        SetState("search", 1.7f);
                    }
                    else
                    {
                        motion = DirectionTo(lastSeen) * 1.8f;
                    }
                    break;
                case "search":
                    if (clear)
                        SetState("chase");
                    else if (now >= stateUntil)
                        SetState("patrol");
                    else
                        motion = DirectionTo(lastSeen) * 0.8f;
                    break;
                case "windup":
                    AttackWindup = Mathf.Clamp01(1f - (stateUntil - now) / 0.72f);
                    if (now >= stateUntil)
                    {
                        if (!attackApplied && distance <= 1.5f && clear)
                            player.TakeDamage(10);
                        attackApplied = true;
                        AttackWindup = 0f;
                        SetState("recovery", 0.95f);
                    }
                    break;
                case "recovery":
                    if (now >= stateUntil)
                        SetState("chase");
                    break;
                case "stagger":
                    if (now >= stateUntil)
                        SetState("chase");
                    break;
            }

            if (CurrentState != "windup" && CurrentState != "recovery" && CurrentState != "stagger")
                Move(motion);
            if (motion.sqrMagnitude > 0.001f)
                Face(motion);
            Vector3 displacement = transform.position - previousPosition;
            displacement.y = 0f;
            float speed = displacement.magnitude / Mathf.Max(Time.deltaTime, 0.0001f);
            SetAnimation(speed > 1.2f ? 2f : speed > 0.05f ? 1f : 0f);
            previousPosition = transform.position;
        }

        private bool HasClearView(Vector3 offset)
        {
            if (offset.sqrMagnitude > 81f)
                return false;
            Vector3 eye = transform.position + Vector3.up * 1.5f;
            Vector3 target = player.transform.position + Vector3.up * 1.2f;
            if (Physics.Raycast(eye, (target - eye).normalized, out RaycastHit hit, offset.magnitude + 0.5f, ~0, QueryTriggerInteraction.Ignore))
                return hit.collider.GetComponentInParent<PlayerCombat>() != null;
            return false;
        }

        private Vector3 DirectionTo(Vector3 target)
        {
            Vector3 direction = target - transform.position;
            direction.y = 0f;
            return direction.sqrMagnitude > 0.001f ? direction.normalized : Vector3.zero;
        }

        private void Move(Vector3 motion)
        {
            if (controller.isGrounded && verticalVelocity < 0f)
                verticalVelocity = -2f;
            else
                verticalVelocity += Physics.gravity.y * Time.deltaTime;
            controller.Move((motion + Vector3.up * verticalVelocity) * Time.deltaTime);
        }

        private void Face(Vector3 motion)
        {
            Quaternion facing = Quaternion.LookRotation(motion, Vector3.up);
            transform.rotation = Quaternion.Slerp(transform.rotation, facing, 1f - Mathf.Exp(-10f * Time.deltaTime));
        }

        private void SetAnimation(float speed)
        {
            if (animator != null)
                animator.SetFloat("Speed", speed, 0.12f, Time.deltaTime);
        }

        private void SetState(string state, float duration = 0f)
        {
            CurrentState = state;
            stateUntil = Time.time + duration;
            if (state == "windup" && BlackwoodAudio.Active != null)
                BlackwoodAudio.Active.Play("steward_cue", transform.position);
        }

        public void TakeDamage(int amount)
        {
            if (!Vitality.ApplyDamage(amount, Time.time))
                return;
            lastSeen = player.transform.position;
            awareness = 1f;
            if (Vitality.IsDead)
            {
                SetState("dead");
                controller.enabled = false;
                SetAnimation(0f);
            }
            else
            {
                SetState("stagger", 0.35f);
            }
        }
    }
}

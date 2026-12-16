using UnityEngine;

namespace BlackwoodHouse
{
    public enum StewardMode : byte
    {
        Patrol, Chase, Search, Windup, Recovery, Stagger, Dead, Investigate
    }

    public readonly struct StewardSnapshot
    {
        private static readonly ExpansionLayout Layout = ExpansionLayout.CreateMansionLayout();
        public int Health { get; }
        public bool Alive { get; }
        public Vector3 Position { get; }
        public float Yaw { get; }
        public StewardMode Mode { get; }
        public int InvestigationStep { get; }
        public float StateSecondsLeft { get; }

        public StewardSnapshot(int health, bool alive, Vector3 position, float yaw, StewardMode mode,
            int investigationStep, float stateSecondsLeft)
        {
            Health = health;
            Alive = alive;
            Position = position;
            Yaw = yaw;
            Mode = mode;
            InvestigationStep = investigationStep;
            StateSecondsLeft = stateSecondsLeft;
        }

        internal static StewardSnapshot Baseline => new StewardSnapshot(EnemyController.MaximumHealth, true,
            EnemyController.SpawnPosition, 0f, StewardMode.Patrol, 0, 0f);

        internal bool IsValid(bool serviceOpen)
        {
            bool investigating = InvestigationStep > 0 && InvestigationStep < EnemyController.InvestigationFinished;
            return Health >= 0 && Health <= EnemyController.MaximumHealth
                && Alive == (Health > 0) && Alive == (Mode != StewardMode.Dead)
                && Mode >= StewardMode.Patrol && Mode <= StewardMode.Investigate
                && Yaw >= 0f && Yaw < 360f
                && InvestigationStep >= 0 && InvestigationStep <= EnemyController.InvestigationFinished
                && (serviceOpen || InvestigationStep == 0)
                && (!Alive || !serviceOpen || InvestigationStep != 0)
                && (!Alive || investigating == (Mode == StewardMode.Investigate))
                && StateSecondsLeft >= 0f && StateSecondsLeft <= EnemyController.DurationOf(Mode)
                && IsMansionPosition(Position);
        }

        private static bool IsMansionPosition(Vector3 position)
        {
            if (!(position.x >= -13.1f && position.x <= 16.1f && position.y >= -0.25f && position.y <= 3.3f
                && position.z >= -7.1f && position.z <= 19.1f))
                return false;
            foreach (RoomDefinition room in Layout.Rooms)
            {
                if (room.ContainsPoint(position, -0.1f))
                    return position.y <= room.MinY + 0.35f
                        || room.Id == ExpansionLayout.EntranceHallId && position.x < -2.9f
                        && position.z >= -4.2f && position.z <= 3.4f;
            }
            return false;
        }
    }

    [RequireComponent(typeof(CharacterController))]
    public sealed class EnemyController : MonoBehaviour
    {
        internal const int MaximumHealth = 90;
        internal static readonly Vector3 SpawnPosition = new Vector3(8.2f, 0.08f, 6.5f);
        private static readonly string[] ModeNames =
            { "patrol", "chase", "search", "windup", "recovery", "stagger", "dead", "investigate" };
        private const float InvestigationLegSeconds = 14f;
        internal const int InvestigationFinished = 10;

        public DamageableState Vitality { get; private set; } = new DamageableState(MaximumHealth);
        public string CurrentState => ModeNames[(int)mode];
        public Vector3 PatrolEnd;
        public float AttackWindup { get; private set; }
        public int InvestigationStep { get; private set; }

        [SerializeField] private Vector3[] investigationRoute;

        private CharacterController controller;
        private Animator animator;
        private Vector3 modelRestPosition;
        private Quaternion modelRestRotation;
        private PlayerCombat player;
        private Vector3 home;
        private Vector3 lastSeen;
        private Vector3 patrolTarget;
        private Vector3 previousPosition;
        private float awareness;
        private float stateUntil;
        private float verticalVelocity;
        private bool attackApplied;
        private StewardMode mode;
        private Vector3 postInvestigationAnchor;

        public void ConfigureInvestigation(Vector3[] waypoints) => investigationRoute = waypoints;

        private void Awake()
        {
            controller = GetComponent<CharacterController>();
            animator = GetComponentInChildren<Animator>();
            if (animator != null)
            {
                modelRestPosition = animator.transform.localPosition;
                modelRestRotation = animator.transform.localRotation;
            }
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
            if (mode == StewardMode.Dead)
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

            switch (mode)
            {
                case StewardMode.Investigate:
                    motion = Investigate(now);
                    break;
                case StewardMode.Patrol:
                    awareness = Mathf.Clamp01(awareness + Time.deltaTime * (clear && distance < 7f ? 2f : -1f));
                    if (awareness >= 1f)
                        SetState(StewardMode.Chase);
                    else if (InvestigationStep == InvestigationFinished)
                        motion = DirectionTo(postInvestigationAnchor) * 0.65f;
                    else if (Vector3.Distance(transform.position, patrolTarget) < 0.15f)
                        patrolTarget = patrolTarget == home ? PatrolEnd : home;
                    else
                        motion = DirectionTo(patrolTarget) * 0.65f;
                    break;
                case StewardMode.Chase:
                    if (clear)
                        lastSeen = player.transform.position;
                    if (distance <= 1.35f && clear)
                    {
                        SetState(StewardMode.Windup);
                        attackApplied = false;
                    }
                    else if (!clear)
                    {
                        SetState(StewardMode.Search);
                    }
                    else
                    {
                        motion = DirectionTo(lastSeen) * 1.8f;
                    }
                    break;
                case StewardMode.Search:
                    if (clear)
                        SetState(StewardMode.Chase);
                    else if (now >= stateUntil)
                        SetState(StewardMode.Patrol);
                    else
                        motion = DirectionTo(lastSeen) * 0.8f;
                    break;
                case StewardMode.Windup:
                    AttackWindup = Mathf.Clamp01(1f - (stateUntil - now) / 0.72f);
                    if (now >= stateUntil)
                    {
                        if (!attackApplied && distance <= 1.5f && clear)
                        {
                            player.GetComponent<ProgressionController>()?.InterruptClockForHit();
                            player.TakeDamage(10);
                        }
                        attackApplied = true;
                        AttackWindup = 0f;
                        SetState(StewardMode.Recovery);
                    }
                    break;
                case StewardMode.Recovery:
                    if (now >= stateUntil)
                        SetState(StewardMode.Chase);
                    break;
                case StewardMode.Stagger:
                    if (now >= stateUntil)
                        SetState(StewardMode.Chase);
                    break;
            }

            if (mode != StewardMode.Windup && mode != StewardMode.Recovery && mode != StewardMode.Stagger)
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

        internal static float DurationOf(StewardMode state)
        {
            switch (state)
            {
                case StewardMode.Search: return 1.7f;
                case StewardMode.Windup: return 0.72f;
                case StewardMode.Recovery: return 0.95f;
                case StewardMode.Stagger: return 0.35f;
                case StewardMode.Investigate: return InvestigationLegSeconds;
                default: return 0f;
            }
        }

        private void SetState(StewardMode state)
        {
            mode = state;
            stateUntil = Time.time + DurationOf(state);
            if (state == StewardMode.Windup)
                BlackwoodAudio.Active?.Play("steward_cue", transform.position);
        }

        public void BeginInvestigation()
        {
            if (Vitality.IsDead || InvestigationStep != 0)
                return;
            AttackWindup = 0f;
            awareness = 0f;
            if (investigationRoute == null || investigationRoute.Length != InvestigationFinished - 1)
            {
                EndInvestigation();
                return;
            }
            int start = -1;
            float nearest = float.PositiveInfinity;
            Vector3 origin = transform.position + Vector3.up * 0.85f;
            for (int i = 0; i < investigationRoute.Length; i++)
            {
                Vector3 direction = investigationRoute[i] - transform.position;
                direction.y = 0f;
                float distance = direction.magnitude;
                if (distance >= nearest || Physics.SphereCast(origin, 0.29f, direction.normalized, out _, distance,
                    ~(1 << 2), QueryTriggerInteraction.Ignore))
                    continue;
                nearest = distance;
                start = i;
            }
            if (start < 0)
            {
                EndInvestigation();
                return;
            }
            InvestigationStep = start + 1;
            SetState(StewardMode.Investigate);
            BlackwoodAudio.Active?.Play("steward_cue", transform.position);
        }

        private Vector3 Investigate(float now)
        {
            if (now >= stateUntil || investigationRoute == null || InvestigationStep > investigationRoute.Length)
            {
                EndInvestigation();
                return Vector3.zero;
            }
            Vector3 target = investigationRoute[InvestigationStep - 1];
            Vector3 gap = target - transform.position;
            gap.y = 0f;
            if (gap.sqrMagnitude > 0.12f * 0.12f)
                return gap.normalized * 1.35f;
            if (++InvestigationStep > investigationRoute.Length)
                EndInvestigation();
            else
                SetState(StewardMode.Investigate);
            return Vector3.zero;
        }

        private void EndInvestigation()
        {
            InvestigationStep = InvestigationFinished;
            postInvestigationAnchor = lastSeen = transform.position;
            SetState(StewardMode.Search);
        }

        public StewardSnapshot CaptureSnapshot()
            => new StewardSnapshot(Vitality.Health, !Vitality.IsDead, transform.position,
                Mathf.Repeat(transform.eulerAngles.y, 360f), mode, InvestigationStep,
                Mathf.Clamp(stateUntil - Time.time, 0f, DurationOf(mode)));

        public void RestoreSnapshot(StewardSnapshot snapshot)
        {
            if (controller == null)
                controller = GetComponent<CharacterController>();
            bool wasDead = Vitality.IsDead;
            Vitality = new DamageableState(MaximumHealth);
            Vitality.ApplyDamage(MaximumHealth - snapshot.Health, float.NegativeInfinity);
            controller.enabled = false;
            transform.SetPositionAndRotation(snapshot.Position, Quaternion.Euler(0f, snapshot.Yaw, 0f));
            controller.enabled = snapshot.Alive;
            mode = snapshot.Mode;
            InvestigationStep = snapshot.InvestigationStep;
            stateUntil = Time.time + snapshot.StateSecondsLeft;
            previousPosition = lastSeen = postInvestigationAnchor = snapshot.Position;
            patrolTarget = PatrolEnd;
            awareness = verticalVelocity = 0f;
            attackApplied = false;
            AttackWindup = mode == StewardMode.Windup ? 1f - snapshot.StateSecondsLeft / DurationOf(mode) : 0f;
            if (wasDead && snapshot.Alive && animator != null)
            {
                var overlay = animator.GetComponent<CharacterCombatAnimator>();
                if (overlay != null)
                {
                    overlay.ResetPose();
                    overlay.enabled = true;
                }
                animator.transform.SetLocalPositionAndRotation(modelRestPosition, modelRestRotation);
                animator.enabled = true;
                animator.Rebind();
            }
            else if (!snapshot.Alive && animator != null)
            {
                var overlay = animator.GetComponent<CharacterCombatAnimator>();
                if (overlay != null)
                    overlay.enabled = false;
                animator.enabled = false;
                animator.transform.SetLocalPositionAndRotation(modelRestPosition + Vector3.down * 0.55f,
                    modelRestRotation * Quaternion.Euler(80f, 0f, 0f));
            }
        }

        public void TakeDamage(int amount)
        {
            if (!Vitality.ApplyDamage(amount, Time.time))
                return;
            if (player != null)
                lastSeen = player.transform.position;
            awareness = 1f;
            if (Vitality.IsDead)
            {
                SetState(StewardMode.Dead);
                controller.enabled = false;
                SetAnimation(0f);
            }
            else if (mode != StewardMode.Investigate)
            {
                SetState(StewardMode.Stagger);
            }
        }
    }
}

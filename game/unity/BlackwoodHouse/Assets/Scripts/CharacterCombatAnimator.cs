using System.Collections.Generic;
using UnityEngine;

namespace BlackwoodHouse
{
    public sealed class CharacterCombatAnimator : MonoBehaviour
    {
        private readonly Dictionary<string, Transform> bones = new Dictionary<string, Transform>();
        private readonly Dictionary<Transform, Quaternion> beforeOverlay = new Dictionary<Transform, Quaternion>();
        private Animator animator;
        private PlayerCombat playerCombat;
        private EnemyController enemy;
        private ProgressionController progression;
        private ThirdPersonMotor motor;
        private ThirdPersonCameraRig cameraRig;
        private Vector3 initialPosition;
        private Quaternion initialRotation;
        private float aimWeight;
        private float deathProgress;
        private float nextStepTime;

        private void Awake()
        {
            animator = GetComponentInChildren<Animator>();
            playerCombat = GetComponentInParent<PlayerCombat>();
            enemy = GetComponentInParent<EnemyController>();
            progression = GetComponentInParent<ProgressionController>();
            motor = GetComponentInParent<ThirdPersonMotor>();
            cameraRig = FindAnyObjectByType<ThirdPersonCameraRig>();
            initialPosition = transform.localPosition;
            initialRotation = transform.localRotation;
            foreach (Transform child in GetComponentsInChildren<Transform>(true))
            {
                if (!bones.ContainsKey(child.name))
                    bones.Add(child.name, child);
            }
        }

        // Undo only our last frame's edits before normal Animator evaluation.
        // Unkeyed bones retain their local pose and keyed bones get fresh animation.
        private void Update() => RestoreOverlay();

        private void OnDisable() => RestoreOverlay();

        private void RestoreOverlay()
        {
            foreach (var entry in beforeOverlay)
                if (entry.Key != null)
                    entry.Key.localRotation = entry.Value;
            beforeOverlay.Clear();
        }

        internal void ResetPose()
        {
            RestoreOverlay();
            aimWeight = 0f;
            deathProgress = 0f;
            nextStepTime = 0f;
        }

        // Animation events on the imported walk/run clips land here on GawainHuman.
        public void sound_step()
        {
            if (BlackwoodAudio.Active == null || (progression != null && progression.BlocksGameplay))
                return;
            var controller = GetComponentInParent<CharacterController>();
            if (controller == null || !controller.isGrounded)
                return;
            float speed;
            if (motor != null)
            {
                speed = motor.ActualHorizontalSpeed;
            }
            else
            {
                Vector3 velocity = controller.velocity;
                velocity.y = 0f;
                speed = velocity.magnitude;
            }
            if (speed < 0.25f || Time.time < nextStepTime)
                return;
            BlackwoodAudio.Active.PlayFootstepAt(transform.position);
            nextStepTime = Time.time + Mathf.Lerp(0.55f, 0.34f, Mathf.InverseLerp(0.5f, 4.4f, speed));
        }

        private void LateUpdate()
        {
            DamageableState damage = playerCombat != null ? playerCombat.Vitality : enemy != null ? enemy.Vitality : null;
            if (damage != null && damage.IsDead)
            {
                deathProgress = Mathf.MoveTowards(deathProgress, 1f, Time.deltaTime * 1.6f);
                if (animator != null)
                    animator.enabled = false;
                transform.localRotation = initialRotation * Quaternion.Euler(80f * deathProgress, 0f, 0f);
                transform.localPosition = initialPosition + Vector3.down * (0.55f * deathProgress);
                return;
            }

            bool aiming = playerCombat != null && playerCombat.Aiming;
            aimWeight = ThirdPersonCameraRig.ResolveAimWeight(aiming, aimWeight, Time.deltaTime, 8f);
            float recoil = playerCombat == null ? 0f : 1f - Mathf.Clamp01((Time.time - playerCombat.LastFireTime) / 0.15f);
            float hit = damage == null ? 0f : 1f - Mathf.Clamp01((Time.time - damage.LastDamageTime) / 0.35f);
            float reload = playerCombat != null && playerCombat.Weapon.IsReloading
                ? Mathf.Sin(Mathf.Clamp01((playerCombat.Weapon.ReloadCompleteTime - Time.time) / 1.2f) * Mathf.PI)
                : 0f;
            float attack = enemy != null && enemy.CurrentState == "windup" ? enemy.AttackWindup : 0f;

            if (aimWeight > 0.001f)
            {
                Vector3 aimDirection = cameraRig != null ? cameraRig.transform.forward : transform.forward;
                AimSegment("jnt_RightArm", "jnt_RightForeArm", aimDirection, aimWeight);
                AimSegment("jnt_RightForeArm", "jnt_RightHand", aimDirection, aimWeight);
                AimSegment("jnt_LeftArm", "jnt_LeftForeArm", aimDirection, aimWeight);
                AimSegment("jnt_LeftForeArm", "jnt_LeftHand", aimDirection, aimWeight);
                Pose("jnt_Spine", Quaternion.Euler(0f, 0f, -8f), aimWeight);
                if (cameraRig != null)
                    Pose("jnt_Head", Quaternion.Euler(cameraRig.Pitch * 0.35f, 0f, 0f), aimWeight);
            }
            if (recoil > 0.001f)
            {
                Pose("jnt_RightArm", Quaternion.Euler(-12f * recoil, 0f, 0f), 1f);
                Pose("jnt_LeftArm", Quaternion.Euler(-12f * recoil, 0f, 0f), 1f);
                Pose("jnt_Spine", Quaternion.Euler(-5f * recoil, 0f, 0f), 1f);
            }
            if (reload > 0.001f)
                Pose("jnt_LeftArm", Quaternion.Euler(-25f * reload, 0f, 0f), 1f);
            if (hit > 0.001f)
                Pose("jnt_Spine", Quaternion.Euler(12f * hit, 0f, 10f * hit), 1f);
            if (attack > 0.001f)
            {
                Pose("jnt_RightArm", Quaternion.Euler(-70f * attack, 0f, 0f), 1f);
                Pose("jnt_LeftArm", Quaternion.Euler(-70f * attack, 0f, 0f), 1f);
            }
            float interaction = progression == null ? 0f : 1f - Mathf.Clamp01((Time.time - progression.LastInteractionTime) / 0.45f);
            if (interaction > 0.001f && aimWeight < 0.5f)
            {
                AimSegment("jnt_RightArm", "jnt_RightForeArm", transform.forward, interaction);
                AimSegment("jnt_RightForeArm", "jnt_RightHand", transform.forward, interaction);
            }
        }

        private void AimSegment(string boneName, string childName, Vector3 direction, float weight)
        {
            if (!bones.TryGetValue(boneName, out Transform bone) || !bones.TryGetValue(childName, out Transform child))
                return;
            Vector3 currentDirection = child.position - bone.position;
            if (currentDirection.sqrMagnitude < 0.000001f || direction.sqrMagnitude < 0.000001f)
                return;
            Quaternion desired = Quaternion.FromToRotation(currentDirection.normalized, direction.normalized) * bone.rotation;
            beforeOverlay.TryAdd(bone, bone.localRotation);
            bone.rotation = Quaternion.Slerp(bone.rotation, desired, Mathf.Clamp01(weight));
        }

        private void Pose(string boneName, Quaternion offset, float weight)
        {
            if (bones.TryGetValue(boneName, out Transform bone))
            {
                beforeOverlay.TryAdd(bone, bone.localRotation);
                bone.localRotation *= Quaternion.Slerp(Quaternion.identity, offset, Mathf.Clamp01(weight));
            }
        }
    }
}

using System.Linq;
using System.Reflection;
using NUnit.Framework;
using UnityEditor;
using UnityEditor.SceneManagement;
using UnityEngine;
using UnityEngine.SceneManagement;

namespace BlackwoodHouse.Tests
{
    public sealed class CharacterAnimationTests
    {
        private Scene scene;
        private ThirdPersonMotor motor;
        private Animator animator;
        private CharacterCombatAnimator overlay;
        private ProgressionController progression;

        [SetUp]
        public void SetUp()
        {
            scene = EditorSceneManager.OpenPreviewScene("Assets/Scenes/VisualSlice.unity");
            motor = scene.GetRootGameObjects().Single(o => o.GetComponent<ThirdPersonMotor>() != null)
                .GetComponent<ThirdPersonMotor>();
            animator = motor.GetComponentInChildren<Animator>();
            overlay = animator.GetComponent<CharacterCombatAnimator>();
            progression = motor.GetComponent<ProgressionController>();
            Invoke(motor, "Awake");
            Invoke(overlay, "Awake");
        }

        [TearDown]
        public void TearDown() => EditorSceneManager.ClosePreviewScene(scene);

        private static void Invoke(Component target, string method, params object[] args) =>
            target.GetType().GetMethod(method, BindingFlags.NonPublic | BindingFlags.Instance).Invoke(target, args);

        private Transform Bone(string name) =>
            animator.GetComponentsInChildren<Transform>(true).Single(b => b.name == "jnt_" + name);

        private void Frame(float interactionAge)
        {
            typeof(ProgressionController).GetProperty("LastInteractionTime").SetValue(progression, Time.time - interactionAge);
            Invoke(overlay, "Update");
            Invoke(overlay, "LateUpdate");
        }

        [Test]
        public void ProductionPlayerHasBoundIdleAndWalk()
        {
            var controller = AssetDatabase.LoadAssetAtPath<RuntimeAnimatorController>("Assets/Generated/HumanLocomotion.controller");
            Assert.IsTrue(animator.avatar.isValid && !animator.avatar.isHuman);
            foreach (var clip in controller.animationClips.Distinct())
            foreach (string name in new[] { "RightArm", "RightForeArm", "LeftArm", "LeftForeArm" })
            {
                string path = AnimationUtility.CalculateTransformPath(Bone(name), animator.transform);
                Assert.IsTrue(AnimationUtility.GetCurveBindings(clip).Any(b => b.path == path &&
                    b.propertyName.StartsWith("m_LocalRotation")), clip.name + " missing " + path);
            }
            Assert.AreSame(controller, animator.runtimeAnimatorController);
            animator.Rebind();
            animator.Update(0f);
            foreach (string side in new[] { "Right", "Left" })
            {
                Vector3 reach = Bone(side + "Hand").position - Bone(side + "Arm").position;
                Debug.Log($"Idle {side} reach {reach.normalized:F3}");
                Assert.Greater(Vector3.Dot(reach.normalized, Vector3.down), 0.7f);
            }
        }

        [Test]
        public void RestorePoseClearsSpeedWhileAnimatorIsDisabled()
        {
            animator.SetFloat("Speed", 2f);
            animator.enabled = false;

            Invoke(motor, "RestorePose", Vector3.zero, 0f);

            Assert.AreEqual(0f, animator.GetFloat("Speed"));
        }

        [Test]
        public void RepeatedInteractionWithoutAnimatorWritesRestoresLocalPoseAfterTurnAndLoad()
        {
            Transform arm = Bone("RightArm"), elbow = Bone("RightForeArm");
            Quaternion start = arm.localRotation, bent = elbow.localRotation;
            for (int i = 0; i < 2; ++i)
            {
                Frame(0f);
                Assert.Greater(Quaternion.Angle(start, arm.localRotation), 15f);
                motor.transform.Rotate(0f, 70f, 0f);
                Frame(0.25f);
                Invoke(motor, "RestorePose", Vector3.zero, 125f);
                Frame(0.6f);
                Assert.Less(Quaternion.Angle(start, arm.localRotation), 0.1f);
                Assert.Less(Quaternion.Angle(bent, elbow.localRotation), 0.1f);
            }
        }
    }
}

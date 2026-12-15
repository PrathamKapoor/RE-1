using System.IO;
using UnityEditor;
using UnityEngine;

namespace BlackwoodHouse.Editor
{
    public static partial class VisualSliceBuilder
    {
        private static void BuildPlayerCombat(Transform player, Camera camera)
        {
            var combat = player.GetComponent<PlayerCombat>();
            if (combat == null)
                combat = player.gameObject.AddComponent<PlayerCombat>();
            combat.GameplayCamera = camera;
            var model = player.GetComponentInChildren<Animator>().gameObject;
            if (model.GetComponent<CharacterCombatAnimator>() == null)
                model.AddComponent<CharacterCombatAnimator>();
            if (player.GetComponent<CombatHud>() == null)
                player.gameObject.AddComponent<CombatHud>();

            Transform hand = FindChildByName(model.transform, "jnt_RightHand");
            if (hand == null)
                throw new FileNotFoundException("Gawain right-hand weapon attachment bone is missing");
            var pistol = PlaceModel("service_pistol", Vector3.zero, 0f, 0.22f, hand, collision: false);
            pistol.name = "ServicePistol";
            pistol.transform.localPosition = new Vector3(0.035f, 0.02f, 0.03f);
            pistol.transform.localRotation = Quaternion.identity;
            var muzzle = new GameObject("Muzzle").transform;
            muzzle.SetParent(pistol.transform, false);
            muzzle.localPosition = new Vector3(0f, 0.03f, -0.24f);
            combat.Muzzle = muzzle;
        }

        private static void BuildEnemyEncounter()
        {
            var enemy = new GameObject("StewardEnemy");
            enemy.transform.position = new Vector3(8.2f, 0.08f, 6.5f);
            var controller = enemy.AddComponent<CharacterController>();
            controller.height = 1.8f;
            controller.radius = 0.3f;
            controller.center = new Vector3(0f, 0.9f, 0f);
            controller.stepOffset = 0.35f;
            controller.slopeLimit = 46f;
            controller.skinWidth = 0.04f;

            Animator animator = BuildGawainCharacter(enemy.transform);
            // BuildPlayer already created this asset. Recreating it invalidates the player's reference.
            const string locomotionPath = GeneratedRoot + "/HumanLocomotion.controller";
            animator.runtimeAnimatorController = AssetDatabase.LoadAssetAtPath<RuntimeAnimatorController>(locomotionPath);
            if (animator.runtimeAnimatorController == null)
                throw new FileNotFoundException("Missing player locomotion controller", locomotionPath);
            animator.applyRootMotion = false;
            animator.cullingMode = AnimatorCullingMode.AlwaysAnimate;
            animator.gameObject.AddComponent<CharacterCombatAnimator>();
            foreach (Renderer renderer in animator.GetComponentsInChildren<Renderer>())
            {
                Material[] materials = renderer.sharedMaterials;
                for (int i = 0; i < materials.Length; i++)
                {
                    if (materials[i] == null || !materials[i].name.Contains("Shirt"))
                        continue;
                    materials[i] = Object.Instantiate(materials[i]);
                    materials[i].SetColor("_BaseColor", new Color(0.45f, 0.48f, 0.52f, 1f));
                }
                renderer.sharedMaterials = materials;
            }
            var behavior = enemy.AddComponent<EnemyController>();
            behavior.PatrolEnd = new Vector3(8.2f, 0.08f, 5f);
        }

        private static Transform FindChildByName(Transform root, string name)
        {
            foreach (Transform child in root.GetComponentsInChildren<Transform>(true))
            {
                if (child.name == name)
                    return child;
            }
            return null;
        }
    }
}

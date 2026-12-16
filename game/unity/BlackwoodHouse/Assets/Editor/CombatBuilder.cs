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
            BuildStewardCoat(animator.transform);
            var behavior = enemy.AddComponent<EnemyController>();
            behavior.PatrolEnd = new Vector3(8.2f, 0.08f, 5f);
            behavior.ConfigureInvestigation(CreateStewardInvestigationRoute());
        }

        internal static Vector3[] CreateStewardInvestigationRoute()
        {
            ExpansionLayout layout = ExpansionLayout.CreateMansionLayout();
            Vector3 diningDoor = layout.GetDoor("door_hall_dining").Position;
            Vector3 corridorDoor = layout.GetDoor("door_hall_corridor").Position;
            Vector3 storageDoor = layout.GetDoor("door_corridor_storage").Position;
            return new[]
            {
                new Vector3(8.2f, 0f, 0.1f),
                diningDoor + Vector3.right * 0.65f,
                diningDoor - Vector3.right * 0.65f,
                new Vector3(1.9f, 0f, 0f),
                new Vector3(1.9f, 0f, 5.8f),
                corridorDoor - Vector3.forward * 0.5f,
                corridorDoor + Vector3.forward * 0.6f,
                storageDoor + Vector3.forward * 0.65f,
                storageDoor + Vector3.forward * 1.2f
            };
        }

        private static void BuildStewardCoat(Transform model)
        {
            Material coat = SolidMaterial("StewardCoatWool", new Color(0.38f, 0.42f, 0.46f), 0.13f);
            Material collar = SolidMaterial("StewardCoatCollar", new Color(0.55f, 0.51f, 0.43f), 0.17f);
            Transform spine = RequireStewardBone(model, "jnt_Spine");
            Transform left = RequireStewardBone(model, "jnt_LeftArm");
            Transform right = RequireStewardBone(model, "jnt_RightArm");
            Vector3 shoulders = (left.position + right.position) * 0.5f;
            float width = Vector3.Distance(left.position, right.position);
            Vector3 waist = new Vector3(shoulders.x, spine.position.y, shoulders.z);

            CoatSection("CoatBody", spine, (shoulders + waist) * 0.5f - Vector3.up * 0.035f,
                new Vector3(width * 1.35f, shoulders.y - waist.y + 0.11f, 0.265f), coat, Quaternion.identity);
            CoatSection("CoatSkirt", spine, waist - Vector3.up * 0.18f,
                new Vector3(width * 1.46f, 0.32f, 0.29f), coat, Quaternion.identity);
            CoatSection("TurnedCollar", spine, shoulders + Vector3.up * 0.025f,
                new Vector3(width * 0.84f, 0.085f, 0.235f), collar, Quaternion.identity);

            Material keyBrass = SolidMaterial("StewardServiceKeyBrass", new Color(0.72f, 0.53f, 0.22f), 0.55f);
            Vector3 keyAnchor = waist + new Vector3(width * 0.48f, -0.04f, -0.17f);
            CoatSection("StewardKeyRing", spine, keyAnchor, new Vector3(0.075f, 0.012f, 0.075f),
                keyBrass, Quaternion.Euler(90f, 0f, 0f));
            for (int i = 0; i < 3; i++)
            {
                Vector3 keyCenter = keyAnchor + new Vector3((i - 1) * 0.035f, -0.1f, -0.01f);
                CoatSection("StewardKey" + i, spine, keyCenter, new Vector3(0.018f, 0.14f, 0.014f),
                    keyBrass, Quaternion.Euler(0f, 0f, (i - 1) * 12f));
                CoatSection("StewardKeyTooth" + i, spine, keyCenter + new Vector3(0.018f, -0.055f, 0f),
                    new Vector3(0.045f, 0.022f, 0.014f), keyBrass, Quaternion.identity);
            }

            foreach (Transform arm in new[] { left, right })
            {
                string side = arm == left ? "Left" : "Right";
                Transform elbow = RequireStewardBone(model, "jnt_" + side + "ForeArm");
                Vector3 sleeve = elbow.position - arm.position;
                CoatSection(side + "CoatSleeve", arm, Vector3.Lerp(arm.position, elbow.position, 0.43f),
                    new Vector3(0.154f, sleeve.magnitude * 0.96f, 0.154f), coat,
                    Quaternion.FromToRotation(Vector3.up, sleeve));
            }
            foreach (SkinnedMeshRenderer renderer in model.GetComponentsInChildren<SkinnedMeshRenderer>())
            {
                Material[] materials = renderer.sharedMaterials;
                for (int i = 0; i < materials.Length; i++)
                {
                    if (materials[i] == null || !materials[i].name.Contains("Shirt"))
                        continue;
                    materials[i] = coat;
                }
                renderer.sharedMaterials = materials;
            }
        }

        private static Transform RequireStewardBone(Transform model, string name)
            => FindChildByName(model, name) ?? throw new FileNotFoundException("Missing steward coat attachment bone", name);

        private static void CoatSection(string name, Transform bone, Vector3 center, Vector3 size,
            Material material, Quaternion rotation)
        {
            GameObject part = Cylinder(name, null, center, size, material, rotation, collision: false);
            part.transform.SetParent(bone, true);
            GameObjectUtility.SetStaticEditorFlags(part, 0);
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

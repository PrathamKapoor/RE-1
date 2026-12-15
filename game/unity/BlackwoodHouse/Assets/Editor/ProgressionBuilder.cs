using UnityEditor;
using UnityEngine;

namespace BlackwoodHouse.Editor
{
    public static partial class VisualSliceBuilder
    {
        private static void BuildProgression(GameObject player)
        {
            var root = new GameObject("HallProgression").transform;
            Material wood = ArchitectureMaterial("lacquered_cherry_wood");
            Material metal = SolidMaterial("RelayIron", new Color(0.13f, 0.16f, 0.17f), 0.38f, 0.65f);
            Material brass = SolidMaterial("ProgressionBrass", new Color(0.57f, 0.35f, 0.13f), 0.47f, 0.72f);
            Material amber = EmissiveMaterial("FuseAmber", new Color(1f, 0.55f, 0.13f), 1.35f);
            Material red = EmissiveMaterial("RelayOffline", new Color(0.84f, 0.1f, 0.06f), 0.7f);
            Material green = EmissiveMaterial("RelayOnline", new Color(0.12f, 0.85f, 0.34f), 1.25f);
            Material medkit = SolidMaterial("MedkitRed", new Color(0.56f, 0.12f, 0.09f));
            Material marking = SolidMaterial("MedkitMarking", new Color(0.83f, 0.8f, 0.69f));
            Material ammo = SolidMaterial("AmmoTin", new Color(0.31f, 0.39f, 0.22f));

            Cube("HallFuseStand", root, new Vector3(2.6f, 0.25f, -2.25f), new Vector3(0.38f, 0.5f, 0.38f), wood);
            Transform fuse = ProgressionPoint("HallFuse", root, new Vector3(2.6f, 0.58f, -2.25f));
            Cube("FuseCore", fuse, Vector3.zero, new Vector3(0.26f, 0.1f, 0.1f), amber, false);
            foreach (float x in new[] { -0.115f, 0.115f })
                Cube("Terminal", fuse, new Vector3(x, 0f, 0f), new Vector3(0.075f, 0.13f, 0.13f), brass, false);

            Transform relay = ProgressionPoint("HallRelay", root, new Vector3(5.65f, 1.18f, 2.1f));
            Cube("RelayChassis", relay, new Vector3(0.13f, 0f, 0f), new Vector3(0.18f, 0.56f, 0.53f), metal, false);
            Cube("FuseSocket", relay, new Vector3(0.03f, -0.055f, 0f), new Vector3(0.04f, 0.12f, 0.27f), brass, false);
            Cube("OfflineIndicator", relay, new Vector3(0.025f, 0.15f, 0f), new Vector3(0.045f, 0.075f, 0.075f), red, false);
            GameObject online = Cube("PoweredIndicator", relay, new Vector3(0.008f, 0.15f, 0f),
                new Vector3(0.04f, 0.075f, 0.075f), green, false);
            online.SetActive(false);

            // HallEast has a centered 2.4 m by 2.8 m opening on X = 6.
            Transform gate = ProgressionPoint("EastDiningGate", root, new Vector3(6f, 0f, 0f));
            Cube("GateBlocker", gate, new Vector3(0f, 1.4f, 0f), new Vector3(0.16f, 2.8f, 2.4f), wood);
            foreach (float z in new[] { -0.78f, 0f, 0.78f })
                Cube("GateMullion", gate, new Vector3(-0.09f, 1.4f, z), new Vector3(0.045f, 2.7f, 0.08f), metal, false);
            foreach (float y in new[] { 0.29f, 1.08f, 2.47f })
                Cube("GateBand", gate, new Vector3(-0.095f, y, 0f), new Vector3(0.055f, 0.08f, 2.35f), metal, false);
            Transform gatePrompt = ProgressionPoint("DiningGatePrompt", root, new Vector3(5.65f, 1f, 0f));

            Transform key = ProgressionPoint("DiningKey", root, new Vector3(8.3f, 0.19f, 2.5f));
            Cube("KeyShaft", key, Vector3.zero, new Vector3(0.18f, 0.03f, 0.04f), brass, false);
            Cube("KeyBow", key, new Vector3(-0.1f, 0f, 0f), new Vector3(0.08f, 0.035f, 0.095f), brass, false);
            Cube("KeyBit", key, new Vector3(0.082f, 0f, 0.03f), new Vector3(0.04f, 0.03f, 0.06f), brass, false);

            var pickups = new[]
            {
                new ProgressionController.WorldPickup(PickupId.HallFuse, fuse.gameObject),
                new ProgressionController.WorldPickup(PickupId.DiningKey, key.gameObject),
                BuildSupply(PickupId.HallMedkit, root, new Vector3(-2.5f, 0.14f, -4.3f), medkit, marking),
                BuildSupply(PickupId.HallAmmo, root, new Vector3(2.4f, 0.11f, 3.2f), ammo, brass),
                BuildSupply(PickupId.HallSpareAmmo, root, new Vector3(-2.6f, 0.11f, 4.1f), ammo, brass),
                BuildSupply(PickupId.CorridorMedkit, root, new Vector3(-0.65f, 0.14f, 9.5f), medkit, marking),
                BuildSupply(PickupId.CorridorAmmo, root, new Vector3(0.65f, 0.11f, 11.55f), ammo, brass)
            };

            // Runtime-hidden objects must not be baked into static batches or used as static occluders.
            foreach (Transform part in root.GetComponentsInChildren<Transform>(true))
                GameObjectUtility.SetStaticEditorFlags(part.gameObject, 0);

            ThirdPersonCameraRig rig = player.GetComponent<PlayerCombat>().GameplayCamera.GetComponent<ThirdPersonCameraRig>();
            player.AddComponent<ProgressionController>().Configure(pickups, relay, online, gate.gameObject, gatePrompt,
                Object.FindAnyObjectByType<EnemyController>(), rig);
        }

        private static void BuildSafeRoomKeyGate(GameObject player)
        {
            DoorDefinition door = ExpansionLayout.CreateMansionLayout().GetDoor("door_storage_safe");
            var root = new GameObject("SafeKeyProgression").transform;
            Material wood = ArchitectureMaterial("dark_paneled_wood");
            GameObject gate = Cube("SafeRoomKeyGate", root,
                new Vector3(door.Position.x, door.Position.y + 1.1f, door.Position.z),
                new Vector3(0.16f, 2.2f, door.Width), wood);
            Transform prompt = ProgressionPoint("SafeRoomKeyPrompt", root,
                new Vector3(door.Position.x - 0.4f, door.Position.y + 1f, door.Position.z));
            player.GetComponent<ProgressionController>().ConfigureSafeRoom(gate, prompt);
        }

        private static Transform ProgressionPoint(string name, Transform parent, Vector3 position)
        {
            Transform point = new GameObject(name).transform;
            point.SetParent(parent, false);
            point.localPosition = position;
            return point;
        }

        private static ProgressionController.WorldPickup BuildSupply(PickupId id, Transform parent, Vector3 position,
            Material casing, Material marking)
        {
            Transform root = ProgressionPoint(id.ToString(), parent, position);
            bool heals = InventoryState.KindOf(id) == ItemKind.Medkit;
            Cube("Case", root, Vector3.zero, heals ? new Vector3(0.33f, 0.2f, 0.25f) : new Vector3(0.25f, 0.15f, 0.17f),
                casing, false);
            Cube("Marking", root, new Vector3(0f, heals ? 0.102f : 0.077f, 0f),
                new Vector3(0.15f, 0.01f, 0.045f), marking, false);
            if (heals)
                Cube("Crossbar", root, new Vector3(0f, 0.106f, 0f), new Vector3(0.045f, 0.01f, 0.15f), marking, false);
            return new ProgressionController.WorldPickup(id, root.gameObject);
        }
    }
}

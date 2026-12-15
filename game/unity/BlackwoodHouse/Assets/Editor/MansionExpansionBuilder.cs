using System;
using System.Collections.Generic;
using UnityEditor;
using UnityEngine;

namespace BlackwoodHouse.Editor
{
    public static partial class VisualSliceBuilder
    {
        private const string ExpansionRootName = "MansionExpansion";

        [MenuItem("Blackwood House/Build Mansion Expansion")]
        public static void BuildMansionExpansion()
        {
            ExpansionLayout layout = ExpansionLayout.CreateMansionLayout();
            IReadOnlyList<string> errors = layout.Validate();
            if (errors.Count > 0)
                throw new InvalidOperationException("Invalid mansion expansion layout: " + string.Join("; ", errors));

            EnsureFolder("Assets", "Generated");
            EnsureFolder(GeneratedRoot, "Materials");
            EnsureFolder(MaterialRoot, "Maps");

            GameObject existingExpansion = GameObject.Find(ExpansionRootName);
            if (existingExpansion != null)
                UnityEngine.Object.DestroyImmediate(existingExpansion);

            var root = new GameObject(ExpansionRootName).transform;
            var archRoot = new GameObject("Architecture").transform;
            archRoot.SetParent(root, false);
            var propsRoot = new GameObject("Props").transform;
            propsRoot.SetParent(root, false);
            var lightsRoot = new GameObject("Lights").transform;
            lightsRoot.SetParent(root, false);
            var markersRoot = new GameObject("InteractionPlaceholders").transform;
            markersRoot.SetParent(root, false);

            Material parquet = ArchitectureMaterial("herringbone_parquet");
            Material wallpaper = ArchitectureMaterial("decrepit_wallpaper");
            Material darkWood = ArchitectureMaterial("dark_paneled_wood");
            Material trim = ArchitectureMaterial("lacquered_cherry_wood");
            Material marble = ArchitectureMaterial("marble_01");
            Material plaster = ArchitectureMaterial("patterned_plaster_wall");
            Material fabric = ArchitectureMaterial("fabric_pattern_07");
            Material marbleTiles = ArchitectureMaterial("marble_01");
            Tile(marbleTiles, new Vector2(3f, 3f));

            Material crateWood = SolidMaterial("ExpansionCrateWood", new Color(0.24f, 0.17f, 0.11f), 0.28f);
            Material safeIron = SolidMaterial("ExpansionSafeIron", new Color(0.14f, 0.16f, 0.18f), 0.42f, 0.72f);
            Material safeBrass = SolidMaterial("ExpansionSafeBrass", new Color(0.62f, 0.44f, 0.18f), 0.52f, 0.8f);
            Material deskBlotter = SolidMaterial("StudyDeskBlotter", new Color(0.08f, 0.22f, 0.14f), 0.18f);

            RoomDefinition study = layout.GetRoom(ExpansionLayout.StudyRoomId);
            RoomDefinition storage = layout.GetRoom(ExpansionLayout.StorageRoomId);
            RoomDefinition safeRoom = layout.GetRoom(ExpansionLayout.SafeRoomId);

            DoorDefinition hallStudyDoor = layout.GetDoor("door_hall_study");
            DoorDefinition corridorStorageDoor = layout.GetDoor("door_corridor_storage");
            DoorDefinition storageSafeDoor = layout.GetDoor("door_storage_safe");

            ClearCorridorNorthBlockingDoor(corridorStorageDoor);
            RebuildHallWestWithUpperLandingDoor(archRoot, wallpaper, darkWood, trim, hallStudyDoor);
            BuildUpperLandingNorthRail(archRoot, trim);

            BuildStudyRoom(archRoot, propsRoot, lightsRoot, markersRoot, study, hallStudyDoor,
                parquet, darkWood, trim, plaster, marble, fabric, deskBlotter);
            BuildStorageRoom(archRoot, propsRoot, lightsRoot, markersRoot, storage, corridorStorageDoor, storageSafeDoor,
                darkWood, plaster, trim, crateWood);
            BuildSafeRoom(archRoot, propsRoot, lightsRoot, markersRoot, safeRoom, storageSafeDoor,
                marbleTiles, plaster, trim, fabric, safeIron, safeBrass);

            Debug.Log("BLACKWOOD_MANSION_EXPANSION_BUILT");
        }

        private static void ClearCorridorNorthBlockingDoor(DoorDefinition door)
        {
            foreach (GameObject candidate in UnityEngine.Object.FindObjectsByType<GameObject>(FindObjectsSortMode.None))
            {
                if (candidate == null || candidate.name != "large_castle_door")
                    continue;
                Vector3 pos = candidate.transform.position;
                if (Mathf.Abs(pos.x - door.Position.x) < 1.2f &&
                    Mathf.Abs(pos.z - door.Position.z) < 1.2f &&
                    pos.y < 1.0f)
                {
                    UnityEngine.Object.DestroyImmediate(candidate);
                }
            }
        }

        private static void RebuildHallWestWithUpperLandingDoor(
            Transform archRoot, Material wallpaper, Material darkWood, Material trim, DoorDefinition hallStudyDoor)
        {
            GameObject existing = GameObject.Find("HallWest");
            if (existing != null)
                UnityEngine.Object.DestroyImmediate(existing);

            var root = new GameObject("HallWest").transform;
            root.position = new Vector3(hallStudyDoor.Position.x, 0f, 0f);

            const float wallMinZ = -7f;
            const float wallMaxZ = 7f;
            const float wallHeight = 5f;
            const float thickness = 0.2f;
            float floorY = hallStudyDoor.Position.y;
            float doorMinZ = hallStudyDoor.Position.z - hallStudyDoor.Width * 0.5f;
            float doorMaxZ = hallStudyDoor.Position.z + hallStudyDoor.Width * 0.5f;

            // Lower full-length ground-floor wall (y in [0, 3.0])
            Cube("HallWestLowerStructure", root, new Vector3(0f, floorY * 0.5f, 0f),
                new Vector3(thickness, floorY, wallMaxZ - wallMinZ), wallpaper);

            // Upper piers flanking the landing doorway (y in [3.0, 5.0])
            float upperHeight = wallHeight - floorY;
            float southLen = doorMinZ - wallMinZ;
            float southCenterZ = (wallMinZ + doorMinZ) * 0.5f;
            Cube("HallWestUpperSouthStructure", root, new Vector3(0f, floorY + upperHeight * 0.5f, southCenterZ),
                new Vector3(thickness, upperHeight, southLen), wallpaper);

            float northLen = wallMaxZ - doorMaxZ;
            float northCenterZ = (doorMaxZ + wallMaxZ) * 0.5f;
            Cube("HallWestUpperNorthStructure", root, new Vector3(0f, floorY + upperHeight * 0.5f, northCenterZ),
                new Vector3(thickness, upperHeight, northLen), wallpaper);

            // Preserve Entrance Hall interior ground-floor panelling (+X side, x = +0.135)
            const float frontX = 0.135f;
            Cube("Wainscot", root, new Vector3(frontX, 0.62f, 0f), new Vector3(0.07f, 1.24f, 14f), darkWood, false);
            Cube("SkirtingBoard", root, new Vector3(frontX * 1.18f, 0.1f, 0f), new Vector3(0.1f, 0.2f, 14f), trim, false);
            Cube("DadoRail", root, new Vector3(frontX * 1.18f, 1.22f, 0f), new Vector3(0.1f, 0.11f, 14f), trim, false);
            const int panels = 11;
            for (int i = 0; i <= panels; i++)
            {
                float z = wallMinZ + (wallMaxZ - wallMinZ) * i / panels;
                Cube("PanelStile", root, new Vector3(frontX * 1.25f, 0.66f, z), new Vector3(0.055f, 1f, 0.065f), trim, false);
            }

            // Crown moulding split cleanly around the upper landing doorway
            Cube("CrownMouldingUpperSouth", root, new Vector3(frontX, wallHeight - 0.11f, southCenterZ),
                new Vector3(0.15f, 0.16f, southLen), trim, false);
            Cube("CrownMouldingLowerSouth", root, new Vector3(frontX, wallHeight - 0.27f, southCenterZ),
                new Vector3(0.1f, 0.09f, southLen), trim, false);
            Cube("CrownMouldingUpperNorth", root, new Vector3(frontX, wallHeight - 0.11f, northCenterZ),
                new Vector3(0.15f, 0.16f, northLen), trim, false);
            Cube("CrownMouldingLowerNorth", root, new Vector3(frontX, wallHeight - 0.27f, northCenterZ),
                new Vector3(0.1f, 0.09f, northLen), trim, false);

            // Non-blocking doorway casing around the 1.8m x 2.0m upper opening
            float halfW = hallStudyDoor.Width * 0.5f;
            Cube("HallWestDoorJambSouth", archRoot, new Vector3(hallStudyDoor.Position.x, floorY + 1f, hallStudyDoor.Position.z - halfW - 0.04f),
                new Vector3(0.28f, 2f, 0.08f), trim, false);
            Cube("HallWestDoorJambNorth", archRoot, new Vector3(hallStudyDoor.Position.x, floorY + 1f, hallStudyDoor.Position.z + halfW + 0.04f),
                new Vector3(0.28f, 2f, 0.08f), trim, false);
            Cube("HallWestDoorLintelTrim", archRoot, new Vector3(hallStudyDoor.Position.x, wallHeight - 0.04f, hallStudyDoor.Position.z),
                new Vector3(0.28f, 0.08f, hallStudyDoor.Width + 0.16f), trim, false);
        }

        private static void BuildUpperLandingNorthRail(Transform archRoot, Material trim)
        {
            var railRoot = new GameObject("UpperLandingNorthRail").transform;
            railRoot.SetParent(archRoot, false);
            for (float x = -5.5f; x <= -3.4f; x += 0.5f)
            {
                Cylinder("LandingNorthBaluster", railRoot, new Vector3(x, 3.52f, 3.14f),
                    new Vector3(0.075f, 1.04f, 0.075f), trim);
            }
            Vector3 railStart = new Vector3(-5.88f, 4.04f, 3.14f);
            Vector3 railEnd = new Vector3(-3.03f, 4.04f, 3.14f);
            Vector3 railDelta = railEnd - railStart;
            Cube("LandingNorthHandrail", railRoot, (railStart + railEnd) * 0.5f,
                new Vector3(0.1f, 0.1f, railDelta.magnitude), trim,
                true, Quaternion.LookRotation(railDelta.normalized, Vector3.up));
        }

        private static void BuildStudyRoom(
            Transform archRoot,
            Transform propsRoot,
            Transform lightsRoot,
            Transform markersRoot,
            RoomDefinition study,
            DoorDefinition hallStudyDoor,
            Material parquet,
            Material darkWood,
            Material trim,
            Material plaster,
            Material marble,
            Material fabric,
            Material deskBlotter)
        {
            RoomFloor("Study", study.FloorCenter, study.Width, study.Depth, study.Height, parquet, plaster);
            Transform studyFloorObj = GameObject.Find("Study")?.transform;
            if (studyFloorObj != null)
                studyFloorObj.SetParent(archRoot, true);

            // Solid North, South, West walls (dark paneled upper + cherry trim)
            CreateTrackedWall(archRoot, "StudyNorth", new Vector3(study.FloorCenter.x, study.MinY, study.MaxZ),
                study.Width, study.Height, 0f, darkWood, trim, trim, 0f, 0f, -1f);
            CreateTrackedWall(archRoot, "StudySouth", new Vector3(study.FloorCenter.x, study.MinY, study.MinZ),
                study.Width, study.Height, 0f, darkWood, trim, trim, 0f, 0f, 1f);
            CreateTrackedWall(archRoot, "StudyWest", new Vector3(study.MinX, study.MinY, study.FloorCenter.z),
                study.Depth, study.Height, 90f, darkWood, trim, trim, 0f, 0f, 1f);

            // East wall above HallWest (y in [5.0, 6.4]) + interior study finish on x = -6.135
            var eastRoot = new GameObject("StudyEastFinish").transform;
            eastRoot.SetParent(archRoot, false);
            Cube("StudyEastUpper", eastRoot, new Vector3(study.MaxX, 5.7f, study.FloorCenter.z),
                new Vector3(0.2f, 1.4f, study.Depth), darkWood);

            float doorMinZ = hallStudyDoor.Position.z - hallStudyDoor.Width * 0.5f;
            float doorMaxZ = hallStudyDoor.Position.z + hallStudyDoor.Width * 0.5f;
            AddZWallPanelStrip(eastRoot, study.MaxX - 0.135f, -1f, study.MinY, study.Height, study.MinZ, doorMinZ, trim, trim);
            AddZWallPanelStrip(eastRoot, study.MaxX - 0.135f, -1f, study.MinY, study.Height, doorMaxZ, study.MaxZ, trim, trim);
            Cube("StudyEastHeaderCrown", eastRoot, new Vector3(study.MaxX - 0.135f, study.MaxY - 0.11f, hallStudyDoor.Position.z),
                new Vector3(0.15f, 0.16f, hallStudyDoor.Width), trim, false);

            // Coffered timber ceiling beams
            for (float x = study.MinX + 1.5f; x <= study.MaxX - 1.5f; x += 2f)
                Cube("StudyCofferBeamX", eastRoot, new Vector3(x, study.MaxY - 0.08f, study.FloorCenter.z),
                    new Vector3(0.14f, 0.16f, study.Depth - 0.4f), trim, false);
            for (float z = study.MinZ + 1.5f; z <= study.MaxZ - 1.5f; z += 2f)
                Cube("StudyCofferBeamZ", eastRoot, new Vector3(study.FloorCenter.x, study.MaxY - 0.08f, z),
                    new Vector3(study.Width - 0.4f, 0.16f, 0.14f), trim, false);

            // West wall architectural pilasters framing a recessed reading niche
            Cube("StudyWestPilasterNorth", eastRoot, new Vector3(study.MinX + 0.16f, study.MinY + study.Height * 0.5f, 3.6f),
                new Vector3(0.22f, study.Height - 0.2f, 0.32f), marble);
            Cube("StudyWestPilasterSouth", eastRoot, new Vector3(study.MinX + 0.16f, study.MinY + study.Height * 0.5f, 0.4f),
                new Vector3(0.22f, study.Height - 0.2f, 0.32f), marble);

            // Woven rug
            Cube("StudyWovenRug", eastRoot, new Vector3(-9.2f, study.MinY + 0.016f, 2.0f),
                new Vector3(4.2f, 0.028f, 4.2f), fabric, false);

            // Props (clear central path from doorway (-6.0, 3.0, 2.2) to desk at (-10.5, 3.0, 2.0))
            float y = study.MinY;
            PlaceModel("wooden_bookshelf_worn", new Vector3(-11.4f, y, 4.95f), 180f, 2.35f, propsRoot);
            PlaceModel("wooden_bookshelf_worn", new Vector3(-9.5f, y, 4.95f), 180f, 2.35f, propsRoot);
            PlaceModel("wooden_bookshelf_worn", new Vector3(-7.6f, y, 4.95f), 180f, 2.35f, propsRoot);
            PlaceModel("wooden_bookshelf_worn", new Vector3(-11.2f, y, -0.95f), 0f, 2.35f, propsRoot);

            PlaceModel("dining_table", new Vector3(-10.5f, y, 2.0f), 90f, 0.78f, propsRoot);
            Cube("StudyDeskBlotter", propsRoot, new Vector3(-10.4f, y + 0.785f, 2.0f), new Vector3(0.55f, 0.012f, 0.85f), deskBlotter, false);
            PlaceModel("dining_chair_02", new Vector3(-11.55f, y, 2.0f), 90f, 1.0f, propsRoot);
            PlaceModel("vintage_oil_lamp", new Vector3(-10.35f, y + 0.78f, 1.42f), 0f, 0.42f, propsRoot, collision: false);
            PlaceModel("decorative_book_set_01", new Vector3(-10.55f, y + 0.78f, 2.58f), -18f, 0.2f, propsRoot, collision: false);
            PlaceModel("brass_candleholders", new Vector3(-10.65f, y + 0.78f, 2.0f), 0f, 0.36f, propsRoot, collision: false);

            PlaceModel("gothic_coffee_table", new Vector3(-8.2f, y, -0.35f), 0f, 0.55f, propsRoot);
            PlaceModel("decorative_book_set_01", new Vector3(-8.2f, y + 0.55f, -0.35f), 25f, 0.18f, propsRoot, collision: false);
            PlaceModel("vintage_grandfather_clock_01", new Vector3(-6.65f, y, -0.92f), 0f, 2.25f, propsRoot);
            PlaceModel("gothic_statue", new Vector3(-12.2f, y, -0.65f), 45f, 1.75f, propsRoot);
            PlaceModel("fancy_picture_frame_01", new Vector3(-12.82f, y + 1.45f, 2.0f), 90f, 1.3f, propsRoot, collision: false);
            PlaceModel("fancy_picture_frame_01", new Vector3(-9.5f, y + 1.45f, -1.34f), 0f, 1.25f, propsRoot, collision: false);

            // Overhead chandelier
            PlaceModel("brass_candleholders", new Vector3(-9.2f, y + 2.15f, 2.0f), 0f, 0.58f, propsRoot, collision: false);
            Cube("StudyChandelierRod", propsRoot, new Vector3(-9.2f, y + 3.05f, 2.0f), new Vector3(0.045f, 0.68f, 0.045f), trim, false);

            // Interaction placeholder for future note/key puzzle
            CreatePlaceholderMarker(markersRoot, "StudyDeskLedgerPoint", new Vector3(-10.35f, y + 0.85f, 2.0f));

            // Lighting: 1 shadow-casting chandelier + warm desk lamp + doorway fill
            AddTrackedLight(lightsRoot, "StudyChandelierWarm", new Vector3(-9.2f, y + 2.05f, 2.0f),
                new Color(1f, 0.68f, 0.32f), 5.5f, 9.5f, shadows: true);
            AddTrackedLight(lightsRoot, "StudyDeskLampGlow", new Vector3(-10.35f, y + 1.25f, 1.42f),
                new Color(1f, 0.60f, 0.24f), 1.9f, 4.5f, shadows: false);
            AddTrackedLight(lightsRoot, "StudyDoorwayEntryFill", new Vector3(-6.8f, y + 1.9f, 2.2f),
                new Color(0.95f, 0.76f, 0.52f), 2.2f, 5f, shadows: false);
        }

        private static void BuildStorageRoom(
            Transform archRoot,
            Transform propsRoot,
            Transform lightsRoot,
            Transform markersRoot,
            RoomDefinition storage,
            DoorDefinition corridorStorageDoor,
            DoorDefinition storageSafeDoor,
            Material darkWood,
            Material plaster,
            Material trim,
            Material crateWood)
        {
            RoomFloor("StorageRoom", storage.FloorCenter, storage.Width, storage.Depth, storage.Height, darkWood, plaster);
            Transform storageObj = GameObject.Find("StorageRoom")?.transform;
            if (storageObj != null)
                storageObj.SetParent(archRoot, true);

            // South wall flanks CorridorNorth (x in [-1.5, 1.5] already has CorridorNorth with 1.6m x 2.4m doorway)
            CreateTrackedWall(archRoot, "StorageSouthWest", new Vector3(-2.75f, 0f, storage.MinZ),
                2.5f, storage.Height, 0f, plaster, darkWood, trim, 0f, 0f, 1f);
            CreateTrackedWall(archRoot, "StorageSouthEast", new Vector3(2.5f, 0f, storage.MinZ),
                2.0f, storage.Height, 0f, plaster, darkWood, trim, 0f, 0f, 1f);
            CreateTrackedWall(archRoot, "StorageNorth", new Vector3(storage.FloorCenter.x, 0f, storage.MaxZ),
                storage.Width, storage.Height, 0f, plaster, darkWood, trim, 0f, 0f, -1f);
            CreateTrackedWall(archRoot, "StorageWest", new Vector3(storage.MinX, 0f, storage.FloorCenter.z),
                storage.Depth, storage.Height, 90f, plaster, darkWood, trim, 0f, 0f, 1f);
            CreateTrackedWall(archRoot, "StorageEast", new Vector3(storage.MaxX, 0f, storageSafeDoor.Position.z),
                storage.Depth, storage.Height, 90f, plaster, darkWood, trim,
                storageSafeDoor.Width, storageSafeDoor.Height, -1f);

            // North side finish on CorridorNorth (z = 13.135) + doorway trim
            var finishRoot = new GameObject("StorageCorridorReturnFinish").transform;
            finishRoot.SetParent(archRoot, false);
            float doorMinX = corridorStorageDoor.Position.x - corridorStorageDoor.Width * 0.5f;
            float doorMaxX = corridorStorageDoor.Position.x + corridorStorageDoor.Width * 0.5f;
            AddXWallPanelStrip(finishRoot, storage.MinZ + 0.135f, 1f, 0f, storage.Height, -1.5f, doorMinX, darkWood, trim);
            AddXWallPanelStrip(finishRoot, storage.MinZ + 0.135f, 1f, 0f, storage.Height, doorMaxX, 1.5f, darkWood, trim);
            Cube("StorageCorridorHeaderCrown", finishRoot, new Vector3(0f, storage.MaxY - 0.11f, storage.MinZ + 0.135f),
                new Vector3(corridorStorageDoor.Width, 0.16f, 0.15f), trim, false);
            AddDoorTrimAlongX(archRoot, corridorStorageDoor.Position, corridorStorageDoor.Width, corridorStorageDoor.Height, trim);
            AddDoorTrimAlongZ(archRoot, storageSafeDoor.Position, storageSafeDoor.Width, storageSafeDoor.Height, trim);

            // Exposed timber rafters
            for (float z = storage.MinZ + 1f; z <= storage.MaxZ - 1f; z += 1.5f)
                Cube("StorageRafter", finishRoot, new Vector3(storage.FloorCenter.x, storage.MaxY - 0.08f, z),
                    new Vector3(storage.Width - 0.3f, 0.16f, 0.16f), trim, false);

            // Props along perimeter walls keeping center path (0,0,13) -> (3.5,0,16) completely clear
            PlaceModel("wooden_bookshelf_worn", new Vector3(-3.45f, 0f, 14.8f), 90f, 2.2f, propsRoot);
            PlaceModel("wooden_bookshelf_worn", new Vector3(-3.45f, 0f, 17.2f), 90f, 2.2f, propsRoot);
            PlaceModel("painted_wooden_cabinet", new Vector3(-1.9f, 0f, 18.42f), 180f, 1.3f, propsRoot);
            PlaceModel("painted_wooden_cabinet", new Vector3(1.25f, 0f, 18.42f), 180f, 1.3f, propsRoot);
            PlaceModel("vintage_cabinet_01", new Vector3(-2.75f, 0f, 13.68f), 0f, 1.4f, propsRoot);

            // Stacked storage crates with collision in NW and NE corners
            BuildCrate(propsRoot, "StorageCrateNWLarge", new Vector3(-3.2f, 0.38f, 18.25f), new Vector3(0.88f, 0.76f, 0.88f), crateWood, trim);
            BuildCrate(propsRoot, "StorageCrateNWSmall", new Vector3(-3.2f, 1.01f, 18.25f), new Vector3(0.56f, 0.5f, 0.56f), crateWood, trim);
            BuildCrate(propsRoot, "StorageCrateNELarge", new Vector3(2.75f, 0.36f, 18.25f), new Vector3(0.86f, 0.72f, 0.86f), crateWood, trim);
            BuildCrate(propsRoot, "StorageCrateSE", new Vector3(2.85f, 0.32f, 13.72f), new Vector3(0.75f, 0.64f, 0.75f), crateWood, trim);

            PlaceModel("vintage_oil_lamp", new Vector3(2.75f, 0.72f, 18.25f), 0f, 0.42f, propsRoot, collision: false);
            PlaceModel("vintage_oil_lamp", new Vector3(-1.9f, 1.3f, 18.42f), 180f, 0.42f, propsRoot, collision: false);
            PlaceModel("decorative_book_set_01", new Vector3(-2.75f, 1.4f, 13.68f), 14f, 0.2f, propsRoot, collision: false);

            // Hanging overhead lantern (high enough for clear walk-under)
            PlaceModel("lantern_chandelier_01", new Vector3(-0.25f, 2.38f, 16.0f), 0f, 0.72f, propsRoot, collision: false);

            // Interaction placeholder for future supply/item pickup
            CreatePlaceholderMarker(markersRoot, "StorageSupplyShelfPoint", new Vector3(-3.05f, 1.0f, 16.0f));

            // Lighting: cool utilitarian palette
            AddTrackedLight(lightsRoot, "StorageLanternMain", new Vector3(-0.25f, 2.35f, 16.0f),
                new Color(0.92f, 0.88f, 0.76f), 4.8f, 8.5f, shadows: true);
            AddTrackedLight(lightsRoot, "StorageWestMoonBounce", new Vector3(-2.6f, 2.4f, 16.2f),
                new Color(0.48f, 0.62f, 0.86f), 2.2f, 6.0f, shadows: false);
            AddTrackedLight(lightsRoot, "StorageCrateLamp", new Vector3(2.75f, 1.18f, 18.25f),
                new Color(1f, 0.72f, 0.40f), 1.4f, 4.0f, shadows: false);
        }

        private static void BuildSafeRoom(
            Transform archRoot,
            Transform propsRoot,
            Transform lightsRoot,
            Transform markersRoot,
            RoomDefinition safeRoom,
            DoorDefinition storageSafeDoor,
            Material marbleTiles,
            Material plaster,
            Material trim,
            Material fabric,
            Material safeIron,
            Material safeBrass)
        {
            RoomFloor("SafeRoom", safeRoom.FloorCenter, safeRoom.Width, safeRoom.Depth, safeRoom.Height, marbleTiles, plaster);
            Transform safeObj = GameObject.Find("SafeRoom")?.transform;
            if (safeObj != null)
                safeObj.SetParent(archRoot, true);

            CreateTrackedWall(archRoot, "SafeSouth", new Vector3(safeRoom.FloorCenter.x, 0f, safeRoom.MinZ),
                safeRoom.Width, safeRoom.Height, 0f, plaster, trim, trim, 0f, 0f, 1f);
            CreateTrackedWall(archRoot, "SafeNorth", new Vector3(safeRoom.FloorCenter.x, 0f, safeRoom.MaxZ),
                safeRoom.Width, safeRoom.Height, 0f, plaster, trim, trim, 0f, 0f, -1f);
            CreateTrackedWall(archRoot, "SafeEast", new Vector3(safeRoom.MaxX, 0f, safeRoom.FloorCenter.z),
                safeRoom.Depth, safeRoom.Height, 90f, plaster, trim, trim, 0f, 0f, -1f);

            // Safe Room interior panelling on the East side of StorageEast (x = 3.635)
            var westFinish = new GameObject("SafeWestFinish").transform;
            westFinish.SetParent(archRoot, false);
            float doorMinZ = storageSafeDoor.Position.z - storageSafeDoor.Width * 0.5f;
            float doorMaxZ = storageSafeDoor.Position.z + storageSafeDoor.Width * 0.5f;
            AddZWallPanelStrip(westFinish, safeRoom.MinX + 0.135f, 1f, 0f, safeRoom.Height, safeRoom.MinZ, doorMinZ, trim, trim);
            AddZWallPanelStrip(westFinish, safeRoom.MinX + 0.135f, 1f, 0f, safeRoom.Height, doorMaxZ, safeRoom.MaxZ, trim, trim);
            Cube("SafeWestHeaderCrown", westFinish, new Vector3(safeRoom.MinX + 0.135f, safeRoom.MaxY - 0.11f, storageSafeDoor.Position.z),
                new Vector3(0.15f, 0.16f, storageSafeDoor.Width), trim, false);

            // Sanctuary area rug
            Cube("SafeRoomWovenRug", westFinish, new Vector3(6.4f, 0.016f, 16.25f),
                new Vector3(3.2f, 0.028f, 2.8f), fabric, false);

            // Sanctuary desk, chair, ledger, oil lamp, storage cabinet, iron lockbox
            PlaceModel("dining_table", new Vector3(8.35f, 0f, 16.25f), -90f, 0.76f, propsRoot);
            PlaceModel("dining_chair_02", new Vector3(7.35f, 0f, 16.25f), 90f, 1.0f, propsRoot);
            PlaceModel("vintage_oil_lamp", new Vector3(8.35f, 0.76f, 15.72f), 0f, 0.42f, propsRoot, collision: false);
            PlaceModel("decorative_book_set_01", new Vector3(8.35f, 0.76f, 16.68f), 8f, 0.19f, propsRoot, collision: false);
            PlaceModel("wooden_candlestick", new Vector3(8.52f, 0.76f, 16.18f), 0f, 0.34f, propsRoot, collision: false);

            PlaceModel("vintage_cabinet_01", new Vector3(6.2f, 0f, 18.42f), 180f, 1.4f, propsRoot);
            PlaceModel("mantel_clock_01", new Vector3(6.2f, 1.4f, 18.36f), 180f, 0.38f, propsRoot, collision: false);
            PlaceModel("painted_wooden_cabinet", new Vector3(7.65f, 0f, 14.08f), 0f, 1.22f, propsRoot);
            PlaceModel("brass_candleholders", new Vector3(7.65f, 1.22f, 14.08f), 0f, 0.42f, propsRoot, collision: false);

            PlaceModel("fancy_picture_frame_01", new Vector3(4.85f, 1.45f, 18.84f), 180f, 1.2f, propsRoot, collision: false);
            PlaceModel("fancy_picture_frame_01", new Vector3(9.34f, 1.45f, 17.85f), -90f, 1.2f, propsRoot, collision: false);

            // Overhead chandelier
            PlaceModel("brass_candleholders", new Vector3(6.5f, 2.25f, 16.25f), 0f, 0.48f, propsRoot, collision: false);
            Cube("SafeChandelierRod", propsRoot, new Vector3(6.5f, 2.86f, 16.25f), new Vector3(0.04f, 0.38f, 0.04f), trim, false);

            // Brushed iron safe / lockbox in SE corner
            BuildIronSafe(propsRoot, new Vector3(8.92f, 0f, 14.18f), safeIron, safeBrass);

            // Interaction placeholders for future save ledger & item storage box
            CreatePlaceholderMarker(markersRoot, "SafeRoomLedgerPoint", new Vector3(8.15f, 0.85f, 16.25f));
            CreatePlaceholderMarker(markersRoot, "SafeRoomStorageBoxPoint", new Vector3(6.2f, 0.9f, 18.05f));

            // Lighting: warm golden sanctuary oasis
            AddTrackedLight(lightsRoot, "SafeRoomChandelierWarm", new Vector3(6.5f, 2.15f, 16.25f),
                new Color(1f, 0.70f, 0.34f), 5.0f, 8.0f, shadows: true);
            AddTrackedLight(lightsRoot, "SafeRoomDeskLamp", new Vector3(8.35f, 1.22f, 15.72f),
                new Color(1f, 0.62f, 0.22f), 2.2f, 4.5f, shadows: false);
            AddTrackedLight(lightsRoot, "SafeRoomCornerCandle", new Vector3(7.65f, 1.62f, 14.08f),
                new Color(1f, 0.58f, 0.22f), 1.3f, 3.5f, shadows: false);
        }

        private static void CreateTrackedWall(
            Transform parent, string name, Vector3 center, float length, float height, float yaw,
            Material plaster, Material panelling, Material trim, float doorwayWidth, float doorwayHeight, float interiorSide)
        {
            CreateWall(name, center, length, height, yaw, plaster, panelling, trim, doorwayWidth, doorwayHeight, interiorSide);
            GameObject created = GameObject.Find(name);
            if (created != null)
                created.transform.SetParent(parent, true);
        }

        private static void AddZWallPanelStrip(
            Transform parent, float xPos, float inwardSignX, float floorY, float wallHeight,
            float minZ, float maxZ, Material panelling, Material trim)
        {
            float length = maxZ - minZ;
            if (length <= 0.01f)
                return;
            float centerZ = (minZ + maxZ) * 0.5f;
            float trimOffset = inwardSignX * 0.025f;
            Cube("PanelWainscotZ", parent, new Vector3(xPos, floorY + 0.62f, centerZ), new Vector3(0.07f, 1.24f, length), panelling, false);
            Cube("PanelSkirtingZ", parent, new Vector3(xPos + trimOffset, floorY + 0.1f, centerZ), new Vector3(0.1f, 0.2f, length), trim, false);
            Cube("PanelDadoZ", parent, new Vector3(xPos + trimOffset, floorY + 1.22f, centerZ), new Vector3(0.1f, 0.11f, length), trim, false);
            Cube("CrownUpperZ", parent, new Vector3(xPos, floorY + wallHeight - 0.11f, centerZ), new Vector3(0.15f, 0.16f, length), trim, false);
            Cube("CrownLowerZ", parent, new Vector3(xPos, floorY + wallHeight - 0.27f, centerZ), new Vector3(0.1f, 0.09f, length), trim, false);
        }

        private static void AddXWallPanelStrip(
            Transform parent, float zPos, float inwardSignZ, float floorY, float wallHeight,
            float minX, float maxX, Material panelling, Material trim)
        {
            float length = maxX - minX;
            if (length <= 0.01f)
                return;
            float centerX = (minX + maxX) * 0.5f;
            float trimOffset = inwardSignZ * 0.025f;
            Cube("PanelWainscotX", parent, new Vector3(centerX, floorY + 0.62f, zPos), new Vector3(length, 1.24f, 0.07f), panelling, false);
            Cube("PanelSkirtingX", parent, new Vector3(centerX, floorY + 0.1f, zPos + trimOffset), new Vector3(length, 0.2f, 0.1f), trim, false);
            Cube("PanelDadoX", parent, new Vector3(centerX, floorY + 1.22f, zPos + trimOffset), new Vector3(length, 0.11f, 0.1f), trim, false);
            Cube("CrownUpperX", parent, new Vector3(centerX, floorY + wallHeight - 0.11f, zPos), new Vector3(length, 0.16f, 0.15f), trim, false);
            Cube("CrownLowerX", parent, new Vector3(centerX, floorY + wallHeight - 0.27f, zPos), new Vector3(length, 0.09f, 0.1f), trim, false);
        }

        private static void AddDoorTrimAlongX(Transform parent, Vector3 threshold, float width, float height, Material trim)
        {
            float halfW = width * 0.5f;
            Cube("DoorJambLeft", parent, new Vector3(threshold.x - halfW - 0.04f, threshold.y + height * 0.5f, threshold.z),
                new Vector3(0.08f, height, 0.28f), trim, false);
            Cube("DoorJambRight", parent, new Vector3(threshold.x + halfW + 0.04f, threshold.y + height * 0.5f, threshold.z),
                new Vector3(0.08f, height, 0.28f), trim, false);
            Cube("DoorLintelTrim", parent, new Vector3(threshold.x, threshold.y + height + 0.04f, threshold.z),
                new Vector3(width + 0.16f, 0.08f, 0.28f), trim, false);
        }

        private static void AddDoorTrimAlongZ(Transform parent, Vector3 threshold, float width, float height, Material trim)
        {
            float halfW = width * 0.5f;
            Cube("DoorJambSouth", parent, new Vector3(threshold.x, threshold.y + height * 0.5f, threshold.z - halfW - 0.04f),
                new Vector3(0.28f, height, 0.08f), trim, false);
            Cube("DoorJambNorth", parent, new Vector3(threshold.x, threshold.y + height * 0.5f, threshold.z + halfW + 0.04f),
                new Vector3(0.28f, height, 0.08f), trim, false);
            Cube("DoorLintelTrim", parent, new Vector3(threshold.x, threshold.y + height + 0.04f, threshold.z),
                new Vector3(0.28f, 0.08f, width + 0.16f), trim, false);
        }

        private static void BuildCrate(Transform parent, string name, Vector3 center, Vector3 size, Material wood, Material trim)
        {
            GameObject crate = Cube(name, parent, center, size, wood, collision: true);
            Cube(name + "TopBand", crate.transform, new Vector3(0f, 0.44f, 0f), new Vector3(1.04f, 0.1f, 1.04f), trim, collision: false);
            Cube(name + "BottomBand", crate.transform, new Vector3(0f, -0.44f, 0f), new Vector3(1.04f, 0.1f, 1.04f), trim, collision: false);
        }

        private static void BuildIronSafe(Transform parent, Vector3 floorPos, Material iron, Material brass)
        {
            var root = new GameObject("SafeLockbox").transform;
            root.SetParent(parent, false);
            root.position = floorPos;
            Cube("SafeBody", root, new Vector3(0f, 0.52f, 0f), new Vector3(0.72f, 1.04f, 0.68f), iron, collision: true);
            Cube("SafeDoorPlate", root, new Vector3(0f, 0.52f, 0.35f), new Vector3(0.58f, 0.88f, 0.04f), iron, collision: false);
            Cylinder("SafeDial", root, new Vector3(0f, 0.58f, 0.38f), new Vector3(0.14f, 0.04f, 0.14f), brass,
                Quaternion.Euler(90f, 0f, 0f), collision: false);
            Cube("SafeHandle", root, new Vector3(-0.16f, 0.58f, 0.39f), new Vector3(0.04f, 0.18f, 0.04f), brass, collision: false);
        }

        private static void CreatePlaceholderMarker(Transform parent, string name, Vector3 position)
        {
            var marker = new GameObject(name).transform;
            marker.SetParent(parent, false);
            marker.position = position;
        }

        private static void AddTrackedLight(
            Transform parent, string name, Vector3 position, Color color, float intensity, float range, bool shadows)
        {
            Light light = PointLight(name, position, color, intensity, range);
            light.shadows = shadows ? LightShadows.Soft : LightShadows.None;
            light.transform.SetParent(parent, true);
        }
    }
}

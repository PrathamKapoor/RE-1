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
            Material safeRugMat = SolidMaterial("SafeRoomSanctuaryRug", new Color(0.23f, 0.24f, 0.20f), 0.12f);
            Material safeRugTrim = SolidMaterial("SafeRoomRugTrim", new Color(0.14f, 0.13f, 0.12f), 0.14f);
            Material storageRunnerMat = SolidMaterial("StorageUtilityCanvas", new Color(0.21f, 0.21f, 0.20f), 0.08f);
            Material[] bookMaterials =
            {
                SolidMaterial("StudyBookLeatherOxblood", new Color(0.28f, 0.10f, 0.10f), 0.24f),
                SolidMaterial("StudyBookClothSlate", new Color(0.15f, 0.20f, 0.26f), 0.18f),
                SolidMaterial("StudyBookLeatherWalnut", new Color(0.22f, 0.15f, 0.10f), 0.26f),
                SolidMaterial("StudyBookParchment", new Color(0.46f, 0.40f, 0.30f), 0.14f),
            };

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
                parquet, darkWood, trim, plaster, marble, fabric, deskBlotter, bookMaterials);
            BuildStorageRoom(archRoot, propsRoot, lightsRoot, markersRoot, storage, corridorStorageDoor, storageSafeDoor,
                darkWood, plaster, trim, crateWood, storageRunnerMat, bookMaterials);
            BuildSafeRoom(archRoot, propsRoot, lightsRoot, markersRoot, safeRoom, storageSafeDoor,
                marbleTiles, plaster, trim, safeRugMat, safeRugTrim, safeIron, safeBrass, bookMaterials);
            ProgressionController progression = UnityEngine.Object.FindAnyObjectByType<ProgressionController>();
            if (progression != null)
                BuildOpeningChapter(propsRoot, progression, trim, safeBrass, bookMaterials[2]);

            Debug.Log("BLACKWOOD_MANSION_EXPANSION_BUILT");
        }

        private static void BuildOpeningChapter(Transform parent, ProgressionController progression,
            Material wood, Material brass, Material leather)
        {
            Transform root = ProgressionPoint("ServiceBellOpening", parent, Vector3.zero);
            Material paper = SolidMaterial("ServiceLedgerPaper", new Color(0.68f, 0.56f, 0.39f), 0.12f);
            Material dust = SolidMaterial("ServiceDeskDustOutline", new Color(0.48f, 0.38f, 0.26f), 0.06f);
            Material lamp = EmissiveMaterial("ServiceBellAmber", new Color(1f, 0.55f, 0.18f), 2.1f);
            Material clockGlow = EmissiveMaterial("ServiceClockAnswer", new Color(1f, 0.76f, 0.39f), 1.8f);

            Transform register = ProgressionPoint("HallServiceRegister", root, new Vector3(5.76f, 1.45f, 2.98f));
            register.localRotation = Quaternion.Euler(0f, 90f, 0f);
            Cube("RegisterBoard", register, Vector3.zero, new Vector3(0.61f, 0.34f, 0.06f), wood, false);
            Cube("RegisterNameplate", register, new Vector3(0f, -0.13f, -0.04f),
                new Vector3(0.49f, 0.025f, 0.012f), brass, false);
            TextMesh registerPlate = ChapterLabel(register, "RegisterInscription", "SERVICE 03 SEALED",
                new Vector3(0f, -0.035f, -0.057f), 0.03f, new Color(1f, 0.9f, 0.72f));
            Cylinder("ServiceBell", register, new Vector3(0f, 0.105f, -0.072f),
                new Vector3(0.11f, 0.075f, 0.11f), brass, collision: false);
            GameObject registerLamp = Cube("Service03Signal", register, new Vector3(0.18f, 0.08f, -0.045f),
                new Vector3(0.065f, 0.045f, 0.026f), lamp, false);
            Light registerFill = PointLight("RegisterHousingFill", register.TransformPoint(new Vector3(0f, 0.08f, -0.55f)),
                new Color(1f, 0.76f, 0.48f), 0.55f, 2f);
            registerFill.transform.SetParent(register, true);
            registerFill.shadows = LightShadows.None;

            Transform ledger = ProgressionPoint("DisplacedStudyLedger", root, new Vector3(-10.05f, 3.8f, 2.68f));
            Cube("CleanDustOutline", ledger, Vector3.zero, new Vector3(0.39f, 0.004f, 0.43f), dust, false);
            Transform displaced = ProgressionPoint("LedgerBinding", ledger, new Vector3(0.26f, 0.026f, -0.025f));
            displaced.localRotation = Quaternion.Euler(0f, -19f, 0f);
            Cube("LedgerBackCover", displaced, Vector3.zero, new Vector3(0.34f, 0.032f, 0.38f), leather, false);
            Cube("LedgerPages", displaced, new Vector3(0f, 0.022f, 0f),
                new Vector3(0.322f, 0.013f, 0.354f), paper, false);
            Cube("LedgerForeEdgeTab", displaced, new Vector3(0.168f, 0.027f, 0f),
                new Vector3(0.065f, 0.01f, 0.086f), brass, false);
            TextMesh ledgerTab = ChapterLabel(displaced, "LedgerScheduleIII", "LINE III",
                new Vector3(0f, 0.036f, -0.035f), 0.04f, new Color(0.17f, 0.11f, 0.06f));
            ledgerTab.transform.localRotation = Quaternion.Euler(90f, 0f, 0f);

            Transform lines = ProgressionPoint("WestShelfServiceLines", root, new Vector3(-3.12f, 1.14f, 16f));
            lines.localRotation = Quaternion.Euler(0f, -90f, 0f);
            Cube("ServiceLineMount", lines, new Vector3(0f, 0.26f, 0f), new Vector3(0.84f, 0.10f, 0.08f), wood, false);
            ChapterLabel(lines, "ServiceLineHeader", "SERVICE", new Vector3(0f, 0.37f, -0.031f),
                0.032f, new Color(1f, 0.9f, 0.72f));
            Light lineFill = PointLight("ServiceLineInspection", lines.TransformPoint(new Vector3(0f, 0.05f, -0.45f)),
                new Color(1f, 0.78f, 0.5f), 0.25f, 1.6f);
            lineFill.transform.SetParent(lines, true);
            lineFill.shadows = LightShadows.None;
            Transform lineHandle = null;
            MeshRenderer lineMarker = null;
            string[] numerals = { "I", "II", "III" };
            for (int i = 0; i < numerals.Length; i++)
            {
                Transform line = ProgressionPoint("ServiceLine" + numerals[i], lines, new Vector3((i - 1) * 0.24f, 0f, -0.06f));
                Cube("BellWire", line, new Vector3(0f, 0.005f, 0f), new Vector3(0.016f, 0.53f, 0.016f), brass, false);
                Transform handle = ProgressionPoint("PullHandle", line, Vector3.zero);
                Cube("PullGrip", handle, new Vector3(0f, -0.05f, -0.016f), new Vector3(0.071f, 0.065f, 0.045f), wood, false);
                MeshRenderer marker = Cube("LineNumberPlate", line, new Vector3(0f, 0.263f, -0.02f),
                    new Vector3(0.16f, 0.08f, 0.013f), brass, false).GetComponent<MeshRenderer>();
                ChapterLabel(line, "Numeral", numerals[i], new Vector3(0f, 0.266f, -0.031f),
                    0.04f, new Color(1f, 0.9f, 0.72f));
                if (i == 2)
                {
                    lineHandle = handle;
                    lineMarker = marker;
                }
            }

            GameObject clock = GameObject.Find("SafeRoomMantelClock");
            Bounds bounds = WorldBounds(clock);
            Transform dial = ProgressionPoint("SafeRoomClockDial", root,
                new Vector3(bounds.center.x, bounds.min.y + bounds.size.y * 0.66f, bounds.min.z - 0.012f));
            MeshRenderer face = Cylinder("ClockFace", dial, Vector3.zero, new Vector3(0.22f, 0.009f, 0.22f),
                paper, Quaternion.Euler(90f, 0f, 0f), false).GetComponent<MeshRenderer>();
            Transform hourHand = ProgressionPoint("ClockHourHand", dial, new Vector3(0f, 0f, -0.011f));
            Cube("HourNeedle", hourHand, new Vector3(0f, 0.026f, 0f), new Vector3(0.014f, 0.06f, 0.008f), leather, false);
            Transform minuteHand = ProgressionPoint("ClockMinuteHand", dial, new Vector3(0f, 0f, -0.012f));
            Cube("MinuteNeedle", minuteHand, new Vector3(0f, 0.041f, 0f), new Vector3(0.009f, 0.088f, 0.008f), leather, false);
            Transform hand = ProgressionPoint("ClockSecondHand", dial, new Vector3(0f, 0f, -0.013f));
            Cube("ClockNeedle", hand, new Vector3(0f, 0.036f, 0f), new Vector3(0.012f, 0.086f, 0.008f), lamp, false);
            for (int i = 0; i < 12; i++)
            {
                Quaternion rotation = Quaternion.Euler(0f, 0f, 30f * i);
                Cube("HourMark", dial, rotation * new Vector3(0f, 0.092f, -0.008f),
                    new Vector3(0.007f, 0.016f, 0.003f), leather, false, rotation);
            }
            Light flash = PointLight("ClockAnswerFlash", dial.position - Vector3.forward * 0.17f,
                new Color(1f, 0.69f, 0.34f), 2.6f, 3f);
            flash.transform.SetParent(dial, true);
            flash.shadows = LightShadows.None;
            foreach (Transform part in root.GetComponentsInChildren<Transform>(true))
                GameObjectUtility.SetStaticEditorFlags(part.gameObject, 0);

            var chapter = root.gameObject.AddComponent<OpeningChapterController>();
            chapter.Configure(registerPlate, registerLamp, ledgerTab, lineHandle, lineMarker, brass,
                lamp, hand, hourHand, minuteHand, flash, face, paper, clockGlow);
            progression.ConfigureOpeningChapter(chapter);
        }

        private static TextMesh ChapterLabel(Transform parent, string name, string text, Vector3 position,
            float letterHeight, Color color)
        {
            Transform plate = ProgressionPoint(name, parent, position);
            var label = plate.gameObject.AddComponent<TextMesh>();
            label.font = Resources.GetBuiltinResource<Font>("LegacyRuntime.ttf");
            plate.GetComponent<MeshRenderer>().sharedMaterial = label.font.material;
            label.text = text;
            label.characterSize = letterHeight;
            label.fontSize = 32;
            label.anchor = TextAnchor.MiddleCenter;
            label.alignment = TextAlignment.Center;
            label.color = color;
            return label;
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
            Material deskBlotter,
            Material[] bookMaterials)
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
            GameObject northCaseWest = PlaceModel("wooden_bookshelf_worn", new Vector3(-11.4f, y, 4.95f), 180f, 2.35f, propsRoot);
            GameObject northCaseMid = PlaceModel("wooden_bookshelf_worn", new Vector3(-9.5f, y, 4.95f), 180f, 2.35f, propsRoot);
            GameObject northCaseEast = PlaceModel("wooden_bookshelf_worn", new Vector3(-7.6f, y, 4.95f), 180f, 2.35f, propsRoot);
            GameObject southCase = PlaceModel("wooden_bookshelf_worn", new Vector3(-11.2f, y, -0.95f), 0f, 2.35f, propsRoot);

            PopulateBookshelfWithClusters(propsRoot, northCaseWest, 101, bookMaterials, sparse: false);
            PopulateBookshelfWithClusters(propsRoot, northCaseMid, 202, bookMaterials, sparse: false);
            PopulateBookshelfWithClusters(propsRoot, northCaseEast, 303, bookMaterials, sparse: false);
            PopulateBookshelfWithClusters(propsRoot, southCase, 404, bookMaterials, sparse: false);

            var studyDesk = PlaceModel("dining_table", new Vector3(-10.5f, y, 2.0f), 90f, 0.78f, propsRoot);
            Bounds studyDeskBounds = WorldBounds(studyDesk);
            if (studyDeskBounds.size.x > studyDeskBounds.size.z)
            {
                studyDesk.transform.rotation = Quaternion.AngleAxis(90f, Vector3.up) * studyDesk.transform.rotation;
                studyDeskBounds = WorldBounds(studyDesk);
                Vector3 correction = new Vector3(-10.5f, y, 2.0f)
                    - new Vector3(studyDeskBounds.center.x, studyDeskBounds.min.y, studyDeskBounds.center.z);
                studyDesk.transform.position += correction;
                studyDeskBounds = WorldBounds(studyDesk);
            }
            Cube("StudyDeskBlotter", propsRoot, new Vector3(-10.4f, y + 0.785f, 2.0f), new Vector3(0.55f, 0.012f, 0.85f), deskBlotter, false);
            PlaceModel("dining_chair_02", new Vector3(-11.55f, y, 2.0f), 90f, 1.0f, propsRoot);
            PlaceModel("vintage_oil_lamp", new Vector3(-10.35f, y + 0.78f, 1.42f), 0f, 0.42f, propsRoot, collision: false);
            PlaceCompactBookCluster(propsRoot, "StudyDeskBookCluster",
                new Vector3(studyDeskBounds.center.x - 0.1f, studyDeskBounds.max.y, studyDeskBounds.center.z + 0.15f),
                -18f, 0.18f, 0.28f, 0.55f, bookMaterials, bookMaterials[0]);
            BuildBookStack(propsRoot, "StudyDeskBookStack",
                new Vector3(studyDeskBounds.center.x + 0.28f, studyDeskBounds.max.y, studyDeskBounds.center.z - 0.2f),
                22f, bookMaterials, 2);
            PlaceModel("brass_candleholders", new Vector3(-10.65f, y + 0.78f, 2.0f), 0f, 0.36f, propsRoot, collision: false);

            PlaceModel("gothic_coffee_table", new Vector3(-8.2f, y, -0.35f), 0f, 0.55f, propsRoot);
            PlaceCompactBookCluster(propsRoot, "StudyCoffeeTableBooks", new Vector3(-8.2f, y + 0.55f, -0.35f), 25f, 0.16f, 0.26f, 0.52f, bookMaterials, null);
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
                new Color(1f, 0.70f, 0.36f), 5.8f, 10.0f, shadows: true);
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
            Material crateWood,
            Material storageRunnerMat,
            Material[] bookMaterials)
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

            // Sparse utilitarian canvas runner along west shelving
            Cube("StorageUtilityRunner", finishRoot, new Vector3(-2.35f, 0.008f, 16.0f),
                new Vector3(0.95f, 0.014f, 3.6f), storageRunnerMat, false);

            // Props along perimeter walls keeping center path (0,0,13) -> (3.5,0,16) completely clear
            GameObject storageCaseSouth = PlaceModel("wooden_bookshelf_worn", new Vector3(-3.45f, 0f, 14.8f), 90f, 2.2f, propsRoot);
            GameObject storageCaseNorth = PlaceModel("wooden_bookshelf_worn", new Vector3(-3.45f, 0f, 17.2f), 90f, 2.2f, propsRoot);
            PopulateBookshelfWithClusters(propsRoot, storageCaseSouth, 505, bookMaterials, sparse: true);
            PopulateBookshelfWithClusters(propsRoot, storageCaseNorth, 606, bookMaterials, sparse: true);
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
            PlaceCompactBookCluster(propsRoot, "StorageCabinetLedger", new Vector3(-2.75f, 1.4f, 13.68f), 14f, 0.16f, 0.25f, 0.50f, bookMaterials, bookMaterials[2]);

            // Hanging overhead lantern (high enough for clear walk-under)
            PlaceModel("lantern_chandelier_01", new Vector3(-0.25f, 2.38f, 16.0f), 0f, 0.72f, propsRoot, collision: false);

            // Interaction placeholder for future supply/item pickup
            CreatePlaceholderMarker(markersRoot, "StorageSupplyShelfPoint", new Vector3(-3.05f, 1.0f, 16.0f));

            // Lighting: cool utilitarian palette
            AddTrackedLight(lightsRoot, "StorageLanternMain", new Vector3(-0.25f, 2.35f, 16.0f),
                new Color(0.86f, 0.89f, 0.92f), 4.8f, 8.5f, shadows: true);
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
            Material safeRugMat,
            Material safeRugTrim,
            Material safeIron,
            Material safeBrass,
            Material[] bookMaterials)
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

            // Sanctuary area rug (subdued muted textile + subtle border, distinct from study check)
            Cube("SafeRoomRugBorder", westFinish, new Vector3(6.4f, 0.011f, 16.25f),
                new Vector3(3.36f, 0.02f, 2.96f), safeRugTrim, false);
            Cube("SafeRoomWovenRug", westFinish, new Vector3(6.4f, 0.017f, 16.25f),
                new Vector3(3.16f, 0.026f, 2.76f), safeRugMat, false);

            // Sanctuary desk, chair, ledger, oil lamp, storage cabinet, iron lockbox
            PlaceModel("dining_table", new Vector3(8.35f, 0f, 16.25f), -90f, 0.76f, propsRoot);
            PlaceModel("dining_chair_02", new Vector3(7.35f, 0f, 16.25f), 90f, 1.0f, propsRoot);
            PlaceModel("vintage_oil_lamp", new Vector3(8.35f, 0.76f, 15.72f), 0f, 0.42f, propsRoot, collision: false);
            PlaceCompactBookCluster(propsRoot, "SafeDeskBookCluster", new Vector3(8.35f, 0.76f, 16.72f), 8f, 0.17f, 0.25f, 0.50f, bookMaterials, bookMaterials[1]);
            PlaceModel("wooden_candlestick", new Vector3(8.52f, 0.76f, 16.18f), 0f, 0.34f, propsRoot, collision: false);

            PlaceModel("vintage_cabinet_01", new Vector3(6.2f, 0f, 18.42f), 180f, 1.4f, propsRoot);
            PlaceModel("mantel_clock_01", new Vector3(6.2f, 1.4f, 18.36f), 180f, 0.38f, propsRoot, collision: false)
                .name = "SafeRoomMantelClock";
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

        private static void PopulateBookshelfWithClusters(
            Transform propsRoot, GameObject bookshelf, int seed, Material[] bookMaterials, bool sparse)
        {
            if (bookshelf == null)
                return;

            Bounds caseBounds = WorldBounds(bookshelf);
            List<float> shelfYs = DiscoverShelfSurfaceYs(bookshelf, caseBounds);
            BuildShelfSupportPlanes(propsRoot, bookshelf, caseBounds, shelfYs, seed, bookMaterials[0]);
            bool alongX = caseBounds.size.x >= caseBounds.size.z;
            float innerSpan = (alongX ? caseBounds.size.x : caseBounds.size.z) - 0.26f;
            float baseYaw = bookshelf.transform.eulerAngles.y;
            var rng = new System.Random(seed);

            for (int s = 0; s < shelfYs.Count; s++)
            {
                if (sparse && s % 2 == 1)
                    continue;
                if (!sparse && s == shelfYs.Count - 1 && rng.NextDouble() < 0.35)
                    continue;

                float shelfY = shelfYs[s];
                int clusters = sparse ? 1 : (s % 2 == 0 ? 3 : 2);
                for (int c = 0; c < clusters; c++)
                {
                    float t = clusters == 1 ? 0f : Mathf.Lerp(-0.34f, 0.34f, c / (float)(clusters - 1));
                    float jitter = (float)(rng.NextDouble() - 0.5) * 0.08f;
                    float lateral = (t + jitter) * innerSpan;
                    Vector3 offset = alongX ? new Vector3(lateral, 0f, 0f) : new Vector3(0f, 0f, lateral);
                    Vector3 pos = new Vector3(caseBounds.center.x, shelfY, caseBounds.center.z) + offset;

                    float yawOffset = (float)(rng.NextDouble() - 0.5) * 14f;
                    if (!sparse && (s + c) % 4 == 2)
                    {
                        BuildBookStack(propsRoot, $"ShelfBookStack_{seed}_{s}_{c}", pos, baseYaw + yawOffset, bookMaterials, 2 + (c % 2));
                    }
                    else
                    {
                        float h = Mathf.Lerp(0.14f, 0.19f, (float)rng.NextDouble());
                        float xScale = Mathf.Lerp(0.20f, 0.30f, (float)rng.NextDouble());
                        float zScale = Mathf.Lerp(0.45f, 0.58f, (float)rng.NextDouble());
                        Material mat = (s + c) % 3 == 0 ? null : bookMaterials[(s + c) % bookMaterials.Length];
                        PlaceCompactBookCluster(propsRoot, $"ShelfBookCluster_{seed}_{s}_{c}", pos, baseYaw + yawOffset, h, xScale, zScale, bookMaterials, mat);
                    }
                }
            }
        }

        private static void BuildShelfSupportPlanes(
            Transform propsRoot, GameObject bookshelf, Bounds caseBounds, List<float> shelfYs, int seed, Material material)
        {
            for (int i = 0; i < shelfYs.Count; i++)
            {
                float shelfY = shelfYs[i];
                var support = Cube($"ShelfSupport_{seed}_{i}", propsRoot,
                    new Vector3(caseBounds.center.x, shelfY - 0.01f, caseBounds.center.z),
                    new Vector3(caseBounds.size.x - 0.12f, 0.02f, caseBounds.size.z - 0.12f), material);
                UnityEngine.Object.DestroyImmediate(support.GetComponent<BoxCollider>());
                var collider = support.AddComponent<MeshCollider>();
                collider.sharedMesh = support.GetComponent<MeshFilter>().sharedMesh;
                support.GetComponent<MeshRenderer>().enabled = false;
                support.transform.SetParent(bookshelf.transform, true);
            }
        }

        private static List<float> DiscoverShelfSurfaceYs(GameObject bookshelf, Bounds caseBounds)
        {
            var ys = new List<float>();
            MeshCollider[] colliders = bookshelf.GetComponentsInChildren<MeshCollider>();
            if (colliders.Length > 0)
            {
                float probeY = caseBounds.max.y - 0.10f;
                float minY = caseBounds.min.y + 0.05f;
                Vector3 probeXZ = new Vector3(caseBounds.center.x, 0f, caseBounds.center.z);
                while (probeY > minY)
                {
                    var ray = new Ray(new Vector3(probeXZ.x, probeY, probeXZ.z), Vector3.down);
                    bool hitAny = false;
                    float bestY = float.MinValue;
                    foreach (MeshCollider col in colliders)
                    {
                        if (col.Raycast(ray, out RaycastHit hit, probeY - minY) && hit.point.y > bestY)
                        {
                            bestY = hit.point.y;
                            hitAny = true;
                        }
                    }
                    if (!hitAny)
                        break;
                    if (bestY < caseBounds.max.y - 0.16f && (ys.Count == 0 || ys[ys.Count - 1] - bestY > 0.22f))
                        ys.Add(bestY);
                    probeY = bestY - 0.08f;
                }
            }

            if (ys.Count < 3)
            {
                ys.Clear();
                float h = caseBounds.size.y;
                foreach (float frac in new[] { 0.055f, 0.235f, 0.415f, 0.595f, 0.775f })
                    ys.Add(caseBounds.min.y + h * frac);
            }
            ys.Sort();
            return ys;
        }

        private static GameObject PlaceCompactBookCluster(
            Transform parent, string name, Vector3 bottomCenter, float yaw, float height,
            float widthScale, float depthScale, Material[] bookMaterials, Material overrideMaterial)
        {
            var cluster = new GameObject(name);
            cluster.transform.SetParent(parent, false);
            cluster.transform.position = bottomCenter;
            cluster.transform.rotation = Quaternion.Euler(0f, yaw, 0f);

            // Approximate the original row's width/height and depth/height before caller scaling.
            float width = height * 8.71f * widthScale;
            float depth = height * 1.07f * depthScale;
            float[] widths = { 0.13f, 0.17f, 0.12f, 0.15f, 0.16f, 0.11f, 0.16f };
            float[] heights = { 0.94f, 1f, 0.82f, 0.88f, 0.97f, 0.79f, 0.91f };
            int offset = Mathf.Abs(Mathf.RoundToInt(yaw * 10f)) % widths.Length;
            float x = -width * 0.5f;
            for (int i = 0; i < widths.Length; i++)
            {
                int index = (i + offset) % widths.Length;
                float pitch = width * widths[index];
                float h = height * heights[index];
                float d = depth * (i == 0 || i == widths.Length - 1 ? 1f : heights[index]);
                Material cover = overrideMaterial != null && i % 2 == 0
                    ? overrideMaterial : bookMaterials[index % bookMaterials.Length];
                Cube($"{name}_Vol{i}", cluster.transform, new Vector3(x + pitch * 0.5f, h * 0.5f, 0f),
                    new Vector3(pitch - 0.002f, h, d), cover, collision: false);
                x += pitch;
            }
            Bounds b = WorldBounds(cluster);
            Vector3 correction = bottomCenter - new Vector3(b.center.x, b.min.y, b.center.z);
            cluster.transform.position += correction;
            SnapToSupport(parent, cluster);
            DisableBookShadowCasting(cluster);
            return cluster;
        }

        private static GameObject BuildBookStack(
            Transform parent, string name, Vector3 bottomCenter, float yaw, Material[] bookMaterials, int count)
        {
            var stack = new GameObject(name).transform;
            stack.SetParent(parent, false);
            stack.position = bottomCenter;
            stack.rotation = Quaternion.Euler(0f, yaw, 0f);
            float y = 0f;
            for (int i = 0; i < count; i++)
            {
                float thickness = 0.036f - i * 0.003f;
                float w = 0.22f - i * 0.02f;
                float d = 0.16f - i * 0.01f;
                Quaternion rot = Quaternion.Euler(0f, (i - 1) * 9f, 0f);
                Cube($"{name}_Vol{i}", stack, new Vector3(0f, y + thickness * 0.5f, 0f),
                    new Vector3(w, thickness, d), bookMaterials[i % bookMaterials.Length], collision: false, rotation: rot);
                y += thickness;
            }
            SnapToSupport(parent, stack.gameObject);
            DisableBookShadowCasting(stack.gameObject);
            return stack.gameObject;
        }

        private static void SnapToSupport(Transform parent, GameObject books)
        {
            if (parent == null)
                return;
            Physics.SyncTransforms();
            Bounds bounds = WorldBounds(books);
            MeshCollider[] supports = parent.GetComponentsInChildren<MeshCollider>();
            Vector3 adjustment = Vector3.zero;
            float bestScore = float.MaxValue;
            for (float dx = -0.06f; dx <= 0.061f; dx += 0.03f)
            for (float dz = -0.06f; dz <= 0.061f; dz += 0.03f)
            {
                var origin = new Vector3(bounds.center.x + dx, bounds.min.y + 0.03f, bounds.center.z + dz);
                var ray = new Ray(origin, Vector3.down);
                foreach (MeshCollider support in supports)
                {
                    if (!support.Raycast(ray, out RaycastHit hit, 0.06f))
                        continue;
                    float delta = hit.point.y - bounds.min.y;
                    float score = Mathf.Abs(dx) + Mathf.Abs(dz) + Mathf.Abs(delta) * 0.01f;
                    if (score >= bestScore)
                        continue;
                    bestScore = score;
                    adjustment = new Vector3(dx, delta, dz);
                }
            }
            if (bestScore < float.MaxValue)
                books.transform.position += adjustment;
        }

        private static void DisableBookShadowCasting(GameObject books)
        {
            foreach (Renderer renderer in books.GetComponentsInChildren<Renderer>(true))
            {
                renderer.shadowCastingMode = UnityEngine.Rendering.ShadowCastingMode.Off;
                if (PrefabUtility.IsPartOfPrefabInstance(renderer))
                    PrefabUtility.RecordPrefabInstancePropertyModifications(renderer);
            }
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

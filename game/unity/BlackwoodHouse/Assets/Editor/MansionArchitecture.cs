using System;
using UnityEngine;

namespace BlackwoodHouse.Editor
{
    public static partial class VisualSliceBuilder
    {
        private static void BuildArchitecture()
        {
            Material parquet = ArchitectureMaterial("herringbone_parquet");
            Tile(parquet, new Vector2(4f, 5f));
            Material wallpaper = ArchitectureMaterial("decrepit_wallpaper");
            Tile(wallpaper, new Vector2(3f, 2f));
            Material darkWood = ArchitectureMaterial("dark_paneled_wood");
            Tile(darkWood, new Vector2(2f, 1f));
            Material trim = ArchitectureMaterial("lacquered_cherry_wood");
            Material marble = ArchitectureMaterial("marble_01");
            Tile(marble, new Vector2(2f, 2f));
            Material ceiling = ArchitectureMaterial("patterned_plaster_wall");
            Tile(ceiling, new Vector2(4f, 4f));
            Material fabric = ArchitectureMaterial("fabric_pattern_07");
            Tile(fabric, new Vector2(2f, 2f));

            RoomFloor("EntranceHall", new Vector3(0f, 0f, 0f), 12f, 14f, 5f, parquet, ceiling);
            CreateWall("HallSouth", new Vector3(0f, 0f, -7f), 12f, 5f, 0f, wallpaper, darkWood, trim, 3f, 3.2f, 1f);
            CreateWall("HallNorth", new Vector3(0f, 0f, 7f), 12f, 5f, 0f, wallpaper, darkWood, trim, 2.4f, 2.8f, -1f);
            CreateWall("HallEast", new Vector3(6f, 0f, 0f), 14f, 5f, 90f, wallpaper, darkWood, trim, 2.4f, 2.8f, -1f);
            CreateWall("HallWest", new Vector3(-6f, 0f, 0f), 14f, 5f, 90f, wallpaper, darkWood, trim, 0f, 0f, 1f);

            RoomFloor("DiningRoom", new Vector3(11f, 0f, 2f), 10f, 12f, 3.8f, parquet, ceiling);
            CreateWall("DiningNorth", new Vector3(11f, 0f, 8f), 10f, 3.8f, 0f, wallpaper, darkWood, trim, 0f, 0f, -1f);
            CreateWall("DiningSouth", new Vector3(11f, 0f, -4f), 10f, 3.8f, 0f, wallpaper, darkWood, trim, 0f, 0f, 1f);
            CreateWall("DiningEast", new Vector3(16f, 0f, 2f), 12f, 3.8f, 90f, wallpaper, darkWood, trim, 0f, 0f, -1f);
            CreateWall("DiningWestReturn", new Vector3(6f, 0f, 7.5f), 1f, 3.8f, 90f, wallpaper, darkWood, trim, 0f, 0f, 1f);

            RoomFloor("NorthCorridor", new Vector3(0f, 0f, 10f), 3f, 6f, 3.2f, parquet, ceiling);
            CreateWall("CorridorWest", new Vector3(-1.5f, 0f, 10f), 6f, 3.2f, 90f, wallpaper, darkWood, trim, 0f, 0f, 1f);
            CreateWall("CorridorEast", new Vector3(1.5f, 0f, 10f), 6f, 3.2f, 90f, wallpaper, darkWood, trim, 0f, 0f, -1f);
            CreateWall("CorridorNorth", new Vector3(0f, 0f, 13f), 3f, 3.2f, 0f, wallpaper, darkWood, trim, 1.6f, 2.4f, -1f);

            BuildStaircase(trim, marble);
            BuildHallCeiling(trim);
            BuildColumns(marble, trim);
            BuildFireplace(marble, trim);

            Cube("HallWovenRug", null, new Vector3(0.6f, 0.016f, -1.1f), new Vector3(4.4f, 0.028f, 5.2f), fabric, false);
            Cube("DiningWovenRug", null, new Vector3(11f, 0.016f, 2f), new Vector3(6f, 0.028f, 5.5f), fabric, false);
        }

        private static void Tile(Material material, Vector2 scale)
        {
            string[] properties = { "_BaseMap", "_BumpMap", "_MetallicGlossMap", "_OcclusionMap", "_ParallaxMap" };
            foreach (string property in properties)
                material.SetTextureScale(property, scale);
        }

        private static void RoomFloor(string name, Vector3 center, float width, float depth, float height,
            Material floor, Material ceiling)
        {
            var root = new GameObject(name).transform;
            root.position = center;
            Cube(name + "Floor", root, new Vector3(0f, -0.1f, 0f), new Vector3(width, 0.2f, depth), floor);
            Cube(name + "Ceiling", root, new Vector3(0f, height + 0.1f, 0f), new Vector3(width, 0.2f, depth), ceiling);
        }

        private static void CreateWall(string name, Vector3 center, float length, float height, float yaw,
            Material plaster, Material panelling, Material trim, float doorwayWidth, float doorwayHeight, float interiorSide)
        {
            var root = new GameObject(name).transform;
            root.position = center;
            root.rotation = Quaternion.Euler(0f, yaw, 0f);
            if (doorwayWidth > 0f)
            {
                foreach (BoxSpec part in ArchitecturalWall.WithDoorway(length, height, 0.2f, doorwayWidth, doorwayHeight))
                    Cube(name + "Structure", root, part.Center, part.Size, plaster);
            }
            else
            {
                Cube(name + "Structure", root, new Vector3(0f, height * 0.5f, 0f), new Vector3(length, height, 0.2f), plaster);
            }
            AddWallFinish(root, length, height, doorwayWidth, interiorSide, panelling, trim);
        }

        private static void AddWallFinish(Transform root, float length, float height, float doorwayWidth,
            float interiorSide, Material panelling, Material trim)
        {
            float front = interiorSide * 0.135f;
            if (doorwayWidth > 0f)
            {
                float pier = (length - doorwayWidth) * 0.5f;
                float offset = doorwayWidth * 0.5f + pier * 0.5f;
                AddPanelledSegment(root, -offset, pier, front, panelling, trim);
                AddPanelledSegment(root, offset, pier, front, panelling, trim);
            }
            else
            {
                AddPanelledSegment(root, 0f, length, front, panelling, trim);
            }
            Cube("CrownMouldingUpper", root, new Vector3(0f, height - 0.11f, front), new Vector3(length, 0.16f, 0.15f), trim, false);
            Cube("CrownMouldingLower", root, new Vector3(0f, height - 0.27f, front), new Vector3(length, 0.09f, 0.1f), trim, false);
        }

        private static void AddPanelledSegment(Transform root, float centerX, float length, float front,
            Material panelling, Material trim)
        {
            Cube("Wainscot", root, new Vector3(centerX, 0.62f, front), new Vector3(length, 1.24f, 0.07f), panelling, false);
            Cube("SkirtingBoard", root, new Vector3(centerX, 0.1f, front * 1.18f), new Vector3(length, 0.2f, 0.1f), trim, false);
            Cube("DadoRail", root, new Vector3(centerX, 1.22f, front * 1.18f), new Vector3(length, 0.11f, 0.1f), trim, false);
            int panels = Mathf.Max(1, Mathf.RoundToInt(length / 1.25f));
            for (int i = 0; i <= panels; i++)
            {
                float x = centerX - length * 0.5f + length * i / panels;
                Cube("PanelStile", root, new Vector3(x, 0.66f, front * 1.25f), new Vector3(0.065f, 1.0f, 0.055f), trim, false);
            }
        }

        private static void BuildStaircase(Material wood, Material marble)
        {
            const int count = 16;
            const float rise = 0.1875f;
            const float run = 0.32f;
            const float width = 1.9f;
            Vector3 origin = new Vector3(-4.5f, 0f, -3.8f);
            for (int i = 0; i < count; i++)
            {
                float stepHeight = (i + 1) * rise;
                Cube("OakStair" + (i + 1), null,
                    new Vector3(origin.x, stepHeight * 0.5f, origin.z + i * run),
                    new Vector3(width, stepHeight, run + 0.012f), wood);
            }
            Cube("UpperLanding", null, new Vector3(-4.5f, 2.9f, 2.183f), new Vector3(3f, 0.2f, 2.034f), wood);

            float railX = -3.46f;
            for (int i = 0; i < count; i += 3)
            {
                float top = (i + 1) * rise;
                Cylinder("StairBaluster", null, new Vector3(railX, top + 0.52f, origin.z + i * run),
                    new Vector3(0.075f, 1.04f, 0.075f), wood);
            }
            Beam("StairHandrail", new Vector3(railX, 1.15f, origin.z - 0.1f),
                new Vector3(railX, 4f, origin.z + (count - 1) * run + 0.15f), 0.1f, wood);
            for (int i = 0; i < 5; i++)
            {
                float z = 1.1f + i * 0.5f;
                Cylinder("LandingBaluster", null, new Vector3(-3.03f, 3.52f, z), new Vector3(0.075f, 1.04f, 0.075f), wood);
            }
            Beam("LandingHandrail", new Vector3(-3.03f, 4.04f, 1.05f), new Vector3(-3.03f, 4.04f, 3.2f), 0.1f, wood);
            Cube("StairNewelBase", null, new Vector3(railX, 0.15f, origin.z - 0.2f), new Vector3(0.24f, 0.3f, 0.24f), marble);
        }

        private static void Beam(string name, Vector3 start, Vector3 end, float thickness, Material material)
        {
            Vector3 delta = end - start;
            Cube(name, null, (start + end) * 0.5f, new Vector3(thickness, thickness, delta.magnitude), material,
                true, Quaternion.LookRotation(delta.normalized, Vector3.up));
        }

        private static void BuildHallCeiling(Material wood)
        {
            for (int x = -4; x <= 4; x += 2)
                Cube("CofferLongitudinal", null, new Vector3(x, 4.82f, 0f), new Vector3(0.14f, 0.2f, 13.6f), wood, false);
            for (int z = -5; z <= 5; z += 2)
                Cube("CofferCrossbeam", null, new Vector3(0f, 4.82f, z), new Vector3(11.6f, 0.2f, 0.14f), wood, false);
        }

        private static void BuildColumns(Material marble, Material trim)
        {
            foreach (float x in new[] { -5.35f, 5.35f })
            foreach (float z in new[] { -5.9f, 5.9f })
            {
                Cylinder("HallStoneColumn", null, new Vector3(x, 2.35f, z), new Vector3(0.42f, 4.5f, 0.42f), marble);
                Cube("ColumnBase", null, new Vector3(x, 0.16f, z), new Vector3(0.72f, 0.32f, 0.72f), trim);
                Cube("ColumnCapital", null, new Vector3(x, 4.55f, z), new Vector3(0.72f, 0.28f, 0.72f), trim);
            }
        }

        private static void BuildFireplace(Material marble, Material wood)
        {
            var root = new GameObject("DiningFireplace").transform;
            root.position = new Vector3(15.6f, 0f, 2f);
            root.rotation = Quaternion.Euler(0f, 90f, 0f);
            Cube("FireplaceHearth", root, new Vector3(0f, 0.08f, -0.35f), new Vector3(3f, 0.16f, 1.1f), marble);
            Cube("FireplaceLeftPier", root, new Vector3(-1.15f, 0.85f, 0f), new Vector3(0.45f, 1.7f, 0.55f), marble);
            Cube("FireplaceRightPier", root, new Vector3(1.15f, 0.85f, 0f), new Vector3(0.45f, 1.7f, 0.55f), marble);
            Cube("FireplaceLintel", root, new Vector3(0f, 1.55f, 0f), new Vector3(2.75f, 0.35f, 0.6f), marble);
            Cube("FireplaceMantel", root, new Vector3(0f, 1.82f, -0.05f), new Vector3(3.1f, 0.18f, 0.85f), marble);
            Material recess = SolidMaterial("FireplaceRecess", new Color(0.012f, 0.009f, 0.007f), 0.05f);
            Cube("FireboxRecess", root, new Vector3(0f, 0.77f, 0.25f), new Vector3(1.85f, 1.35f, 0.08f), recess);
            for (int i = 0; i < 3; i++)
                Cylinder("CharredLog", root, new Vector3(0f, 0.28f + i * 0.11f, -0.28f + i * 0.08f),
                    new Vector3(0.16f, 1.15f - i * 0.15f, 0.16f), wood, Quaternion.Euler(0f, 0f, 90f), false);
        }

        private static void BuildProps()
        {
            Material trim = ArchitectureMaterial("lacquered_cherry_wood");
            PlaceModel("large_castle_door", new Vector3(0f, 0f, -6.87f), 0f, 3.05f);
            PlaceModel("large_castle_door", new Vector3(0f, 0f, 12.87f), 180f, 2.35f);
            PlaceModel("vintage_grandfather_clock_01", new Vector3(-5.45f, 0f, 5.45f), 90f, 2.25f);
            PlaceModel("gothic_statue", new Vector3(4.7f, 0f, 5.35f), 180f, 1.75f);
            PlaceModel("gothic_coffee_table", new Vector3(3.8f, 0f, -3.6f), 0f, 0.55f);
            PlaceModel("brass_candleholders", new Vector3(3.8f, 0.55f, -3.6f), 0f, 0.44f, collision: false);
            PlaceModel("decorative_book_set_01", new Vector3(3.45f, 0.55f, -3.35f), 18f, 0.18f, collision: false);
            PlaceModel("wooden_bookshelf_worn", new Vector3(5.48f, 0f, 4.35f), -90f, 2.2f);
            PlaceModel("fancy_picture_frame_01", new Vector3(-3.3f, 1.45f, -6.84f), 0f, 1.3f, collision: false);
            PlaceModel("fancy_picture_frame_01", new Vector3(3.3f, 1.45f, -6.84f), 0f, 1.25f, collision: false);
            PlaceModel("fancy_picture_frame_01", new Vector3(-5.84f, 1.5f, 0.2f), 90f, 1.35f, collision: false);
            PlaceModel("brass_candleholders", new Vector3(0f, 3.55f, 0f), 0f, 0.65f, collision: false);
            Cylinder("HallChandelierChain", null, new Vector3(0f, 4.55f, 0f), new Vector3(0.045f, 0.7f, 0.045f), trim, collision: false);

            PlaceModel("dining_table", new Vector3(11f, 0f, 2f), 90f, 0.82f);
            Vector3 tableCenter = new Vector3(11f, 0f, 2f);
            Vector3[] chairs =
            {
                new Vector3(9.75f, 0f, 0.85f), new Vector3(9.75f, 0f, 3.15f),
                new Vector3(12.25f, 0f, 0.85f), new Vector3(12.25f, 0f, 3.15f),
                new Vector3(11f, 0f, 0.25f), new Vector3(11f, 0f, 3.75f),
            };
            foreach (Vector3 position in chairs)
            {
                Vector3 direction = tableCenter - position;
                float yaw = Quaternion.LookRotation(new Vector3(direction.x, 0f, direction.z)).eulerAngles.y;
                PlaceModel("dining_chair_02", position, yaw, 1.02f);
            }
            PlaceModel("wooden_candlestick", new Vector3(10.55f, 0.82f, 1.45f), 0f, 0.34f, collision: false);
            PlaceModel("wooden_candlestick", new Vector3(11.45f, 0.82f, 2.55f), 0f, 0.34f, collision: false);
            PlaceModel("vintage_cabinet_01", new Vector3(14.6f, 0f, 6.65f), 180f, 1.4f);
            PlaceModel("painted_wooden_cabinet", new Vector3(7f, 0f, -2.75f), 90f, 1.25f);
            PlaceModel("decorative_book_set_01", new Vector3(14.5f, 1.4f, 6.55f), -12f, 0.2f, collision: false);
            PlaceModel("mantel_clock_01", new Vector3(15.12f, 1.91f, 2f), -90f, 0.38f, collision: false);
            PlaceModel("fancy_picture_frame_01", new Vector3(10.2f, 1.45f, 7.84f), 180f, 1.25f, collision: false);
            PlaceModel("fancy_picture_frame_01", new Vector3(12.6f, 1.45f, 7.84f), 180f, 1.25f, collision: false);
            PlaceModel("brass_candleholders", new Vector3(11f, 2.55f, 2f), 0f, 0.5f, collision: false);
            Cylinder("DiningChandelierChain", null, new Vector3(11f, 3.35f, 2f), new Vector3(0.04f, 0.65f, 0.04f), trim, collision: false);

            Cube("CorridorShelfWest", null, new Vector3(-1.28f, 1.12f, 9.2f), new Vector3(0.42f, 0.08f, 0.65f), trim);
            Cube("CorridorShelfEast", null, new Vector3(1.28f, 1.12f, 11.4f), new Vector3(0.42f, 0.08f, 0.65f), trim);
            PlaceModel("vintage_oil_lamp", new Vector3(-1.23f, 1.16f, 9.2f), 90f, 0.42f, collision: false);
            PlaceModel("vintage_oil_lamp", new Vector3(1.23f, 1.16f, 11.4f), -90f, 0.42f, collision: false);
            PlaceModel("fancy_picture_frame_01", new Vector3(-1.38f, 1.45f, 10.7f), 90f, 0.9f, collision: false);
            PlaceModel("fancy_picture_frame_01", new Vector3(1.38f, 1.45f, 8.6f), -90f, 0.9f, collision: false);

            PointLight("DiningCandleLeft", new Vector3(10.55f, 1.25f, 1.45f), new Color(1f, 0.58f, 0.22f), 0.35f, 1.6f);
            PointLight("DiningCandleRight", new Vector3(11.45f, 1.25f, 2.55f), new Color(1f, 0.58f, 0.22f), 0.35f, 1.6f);
        }
    }
}

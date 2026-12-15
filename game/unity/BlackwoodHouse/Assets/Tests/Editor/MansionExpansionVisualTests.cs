using System;
using System.Collections.Generic;
using System.Linq;
using NUnit.Framework;
using UnityEditor.SceneManagement;
using UnityEngine;
using UnityEngine.Rendering;
using UnityEngine.SceneManagement;

namespace BlackwoodHouse.Tests
{
    public sealed class MansionExpansionVisualTests
    {
        private Scene scene;
        private GameObject expansionRoot;
        private ExpansionLayout layout;

        [SetUp]
        public void SetUp()
        {
            scene = EditorSceneManager.OpenPreviewScene("Assets/Scenes/VisualSlice.unity");
            expansionRoot = scene.GetRootGameObjects().FirstOrDefault(o => o.name == "MansionExpansion");
            Assert.That(expansionRoot, Is.Not.Null, "MansionExpansion root not found in VisualSlice.unity.");
            layout = ExpansionLayout.CreateMansionLayout();
        }

        [TearDown]
        public void TearDown()
        {
            if (scene.IsValid())
                EditorSceneManager.ClosePreviewScene(scene);
        }

        [Test]
        public void PopulatedShelfClustersFitSmallBookRendererBudget()
        {
            Transform props = expansionRoot.transform.Find("Props");
            var books = props.Cast<Transform>().Where(t => IsBookProp(t.gameObject)).ToArray();
            var shelves = books.Where(t => t.name.StartsWith("ShelfBookCluster_", StringComparison.Ordinal)).ToArray();
            int total = books.Sum(t => t.GetComponentsInChildren<Renderer>(true).Length);
            TestContext.Out.WriteLine($"Shelf clusters={shelves.Length}, small-book renderers={total}");
            foreach (var book in books.Where(t => !t.name.Contains("Stack")))
            {
                Bounds b = ComputeWorldBounds(book.gameObject);
                TestContext.Out.WriteLine($"{book.name} center={b.center.ToString("F5")} size={b.size.ToString("F5")} yaw={book.eulerAngles.y:F4}");
            }
            Assert.That(total, Is.LessThanOrEqualTo(400));
            Assert.That(shelves.Length, Is.GreaterThanOrEqualTo(44));
            Assert.That(shelves.Select(t => Mathf.RoundToInt(t.eulerAngles.y)).Distinct().Count(), Is.AtLeast(3));
            var cases = FindDirectChildrenByName(props, "wooden_bookshelf_worn");
            foreach (var shelf in shelves)
            {
                var volumes = shelf.GetComponentsInChildren<MeshRenderer>();
                Assert.That(volumes.Length, Is.InRange(5, 7), shelf.name);
                Assert.That(volumes.Select(v => v.sharedMaterial).Distinct().Count(), Is.AtLeast(2), shelf.name);
                Bounds bounds = ComputeWorldBounds(shelf.gameObject);
                foreach (var volume in volumes)
                {
                    Assert.That(volume.enabled, Is.True, shelf.name);
                    Assert.That(volume.bounds.min.y, Is.EqualTo(bounds.min.y).Within(0.001f), shelf.name);
                }
                Assert.That(cases.Any(bookcase =>
                {
                    Bounds frame = ComputeWorldBounds(bookcase);
                    if (!frame.Contains(bounds.center)) return false;
                    var probe = new Ray(new Vector3(bounds.center.x, bounds.min.y + 0.03f, bounds.center.z), Vector3.down);
                    return bookcase.GetComponentsInChildren<MeshCollider>().Any(c =>
                        c.Raycast(probe, out RaycastHit hit, 0.06f) && Mathf.Abs(hit.point.y - bounds.min.y) < 0.005f);
                }), Is.True, $"{shelf.name} must rest on a shelf");
            }
        }

        [Test]
        public void SmallBooksReceiveShadowsWhileLargeFormsKeepCasting()
        {
            Transform props = expansionRoot.transform.Find("Props");
            var books = props.Cast<Transform>().Where(t => IsBookProp(t.gameObject)).ToArray();
            var clusters = books.Where(t => !t.name.Contains("Stack")).ToArray();
            var stacks = books.Where(t => t.name.Contains("Stack")).ToArray();
            Assert.That(clusters, Is.Not.Empty);
            Assert.That(stacks, Is.Not.Empty);

            CheckRenderers("Bookcases", FindDirectChildrenByName(props, "wooden_bookshelf_worn")
                .SelectMany(go => go.GetComponentsInChildren<Renderer>(true)), ShadowCastingMode.On);
            CheckRenderers("Desks", FindDirectChildrenByName(props, "dining_table")
                .SelectMany(go => go.GetComponentsInChildren<Renderer>(true)), ShadowCastingMode.On);
            CheckRenderers("Architecture", expansionRoot.transform.Find("Architecture")
                .GetComponentsInChildren<Renderer>(true), ShadowCastingMode.On);
            TestContext.Out.WriteLine($"Cluster roots={clusters.Length}, stack roots={stacks.Length}");
            CheckRenderers("Books", books.SelectMany(t => t.GetComponentsInChildren<Renderer>(true)), ShadowCastingMode.Off);
        }

        private static void CheckRenderers(string label, IEnumerable<Renderer> source, ShadowCastingMode expected)
        {
            Renderer[] renderers = source.ToArray();
            Assert.That(renderers, Is.Not.Empty, label);
            TestContext.Out.WriteLine($"{label} renderers={renderers.Length}, casting={renderers.Count(r => r.shadowCastingMode != ShadowCastingMode.Off)}, receiving={renderers.Count(r => r.receiveShadows)}");
            foreach (Renderer renderer in renderers)
            {
                Assert.That(renderer.receiveShadows, Is.True, renderer.name);
                Assert.That(renderer.shadowCastingMode, Is.EqualTo(expected), renderer.name);
            }
        }

        [Test]
        public void StudyTallBookcasesContainVariedPopulatedBooks()
        {
            RoomDefinition study = layout.GetRoom(ExpansionLayout.StudyRoomId);
            Transform propsRoot = expansionRoot.transform.Find("Props");
            Assert.That(propsRoot, Is.Not.Null);

            List<GameObject> northBookcases = FindDirectChildrenByName(propsRoot, "wooden_bookshelf_worn")
                .Where(go => study.ContainsPoint(go.transform.position, -0.5f) && go.transform.position.z > 4.0f)
                .OrderBy(go => go.transform.position.x)
                .ToList();

            Assert.That(northBookcases.Count, Is.EqualTo(3), "Expected 3 tall north-wall bookcases in Study.");

            List<GameObject> studyBooks = FindPropsInRoom(propsRoot, study, IsBookProp);

            // Log bounds for support-surface verification during test runs.
            for (int i = 0; i < northBookcases.Count; i++)
            {
                Bounds b = ComputeWorldBounds(northBookcases[i]);
                TestContext.Out.WriteLine($"NorthBookcase[{i}] pos={northBookcases[i].transform.position} boundsCenter={b.center} boundsSize={b.size} minY={b.min.y:F3} maxY={b.max.y:F3}");
            }
            foreach (GameObject book in studyBooks)
            {
                Bounds b = ComputeWorldBounds(book);
                TestContext.Out.WriteLine($"StudyBook '{book.name}' pos={book.transform.position} rotY={book.transform.eulerAngles.y:F1} scale={book.transform.localScale} boundsSize={b.size} minY={b.min.y:F3} maxY={b.max.y:F3}");
            }

            var populatedYLevels = new HashSet<int>();
            var distinctYaws = new HashSet<int>();
            var distinctMaterials = new HashSet<Material>();
            int totalShelfBookClusters = 0;

            foreach (GameObject bookcase in northBookcases)
            {
                Bounds caseBounds = ComputeWorldBounds(bookcase);
                int countOnThisCase = 0;

                foreach (GameObject book in studyBooks)
                {
                    Bounds bookBounds = ComputeWorldBounds(book);
                    bool overlapsXZ =
                        bookBounds.max.x >= caseBounds.min.x - 0.05f &&
                        bookBounds.min.x <= caseBounds.max.x + 0.05f &&
                        bookBounds.max.z >= caseBounds.min.z - 0.05f &&
                        bookBounds.min.z <= caseBounds.max.z + 0.05f;
                    bool withinHeight =
                        bookBounds.min.y >= caseBounds.min.y + 0.04f &&
                        bookBounds.max.y <= caseBounds.max.y - 0.04f;

                    if (overlapsXZ && withinHeight)
                    {
                        countOnThisCase++;
                        totalShelfBookClusters++;
                        populatedYLevels.Add(Mathf.RoundToInt(bookBounds.min.y * 20f));
                        distinctYaws.Add(Mathf.RoundToInt(Mathf.Repeat(book.transform.eulerAngles.y, 360f)));
                        foreach (Renderer r in book.GetComponentsInChildren<Renderer>())
                        {
                            foreach (Material m in r.sharedMaterials)
                            {
                                if (m != null)
                                    distinctMaterials.Add(m);
                            }
                        }
                    }
                }

                Assert.That(countOnThisCase, Is.GreaterThanOrEqualTo(2),
                    $"Study bookcase at {bookcase.transform.position} is bare or under-populated ({countOnThisCase} book clusters).");
            }

            Assert.That(totalShelfBookClusters, Is.GreaterThanOrEqualTo(6), "Expected at least 6 book clusters across the 3 north-wall study bookcases.");
            Assert.That(populatedYLevels.Count, Is.GreaterThanOrEqualTo(3), "Expected books distributed across at least 3 distinct shelf elevations.");
            Assert.That(distinctYaws.Count, Is.GreaterThanOrEqualTo(2), "Expected varied book cluster orientations.");
            Assert.That(distinctMaterials.Count, Is.GreaterThanOrEqualTo(2), "Expected varied book materials across shelf clusters.");
        }

        [Test]
        public void StudyAndSafeRoomTextilesUseDistinctMaterials()
        {
            GameObject studyRug = FindChildRecursive(expansionRoot.transform, "StudyWovenRug");
            GameObject safeRug = FindChildRecursive(expansionRoot.transform, "SafeRoomWovenRug");

            Assert.That(studyRug, Is.Not.Null, "StudyWovenRug not found.");
            Assert.That(safeRug, Is.Not.Null, "SafeRoomWovenRug not found.");

            Material studyMat = studyRug.GetComponent<MeshRenderer>()?.sharedMaterial;
            Material safeMat = safeRug.GetComponent<MeshRenderer>()?.sharedMaterial;

            Assert.That(studyMat, Is.Not.Null, "StudyWovenRug has no material.");
            Assert.That(safeMat, Is.Not.Null, "SafeRoomWovenRug has no material.");
            Assert.That(studyMat, Is.Not.SameAs(safeMat),
                $"StudyWovenRug and SafeRoomWovenRug share the same material '{studyMat.name}'.");
        }

        [Test]
        public void StudyAndSafeRoomDeskBooksFitWithinTableSurface()
        {
            Transform propsRoot = expansionRoot.transform.Find("Props");
            Assert.That(propsRoot, Is.Not.Null);

            VerifyDeskBooksContained(propsRoot, layout.GetRoom(ExpansionLayout.StudyRoomId), "Study");
            VerifyDeskBooksContained(propsRoot, layout.GetRoom(ExpansionLayout.SafeRoomId), "SafeRoom");
        }

        [Test]
        public void ExpansionDoorwaysAndInteractionRoutesAreClearOfPropColliders()
        {
            Transform propsRoot = expansionRoot.transform.Find("Props");
            Assert.That(propsRoot, Is.Not.Null);

            Collider[] propColliders = propsRoot.GetComponentsInChildren<Collider>();

            // Check doorway thresholds remain clear of prop colliders.
            foreach (string doorId in new[] { "door_hall_study", "door_corridor_storage", "door_storage_safe" })
            {
                DoorDefinition door = layout.GetDoor(doorId);
                Bounds doorClearance = new Bounds(
                    door.Position + Vector3.up * 0.9f,
                    new Vector3(1.0f, 1.6f, 1.0f));

                foreach (Collider col in propColliders)
                {
                    Assert.That(col.bounds.Intersects(doorClearance), Is.False,
                        $"Prop collider '{col.gameObject.name}' blocks doorway '{doorId}' at {door.Position}.");
                }
            }

            // Check central walkable corridors in Study, Storage, and Safe Room.
            CheckCorridorClear(propColliders, "Study doorway-to-desk route",
                new Vector3(-6.4f, 3.9f, 2.2f), new Vector3(-9.4f, 3.9f, 2.0f), 0.35f);
            CheckCorridorClear(propColliders, "Storage doorway-to-safe route",
                new Vector3(0.0f, 0.9f, 13.6f), new Vector3(2.8f, 0.9f, 16.0f), 0.35f);
            CheckCorridorClear(propColliders, "SafeRoom entry-to-sanctuary route",
                new Vector3(4.1f, 0.9f, 16.0f), new Vector3(5.8f, 0.9f, 16.25f), 0.35f);
        }

        [Test]
        public void RoomLightingPreservesCoolStorageAndWarmSanctuaryContrast()
        {
            Transform lightsRoot = expansionRoot.transform.Find("Lights");
            Assert.That(lightsRoot, Is.Not.Null);

            Light studyMain = FindChildRecursive(lightsRoot, "StudyChandelierWarm")?.GetComponent<Light>();
            Light storageMain = FindChildRecursive(lightsRoot, "StorageLanternMain")?.GetComponent<Light>();
            Light storageMoon = FindChildRecursive(lightsRoot, "StorageWestMoonBounce")?.GetComponent<Light>();
            Light safeMain = FindChildRecursive(lightsRoot, "SafeRoomChandelierWarm")?.GetComponent<Light>();

            Assert.That(studyMain, Is.Not.Null);
            Assert.That(storageMain, Is.Not.Null);
            Assert.That(storageMoon, Is.Not.Null);
            Assert.That(safeMain, Is.Not.Null);

            // Storage moon bounce stays cooler (blue >= red) while Study & Safe Room stay warm (red > blue).
            Assert.That(storageMoon.color.b, Is.GreaterThan(storageMoon.color.r));
            Assert.That(studyMain.color.r, Is.GreaterThan(studyMain.color.b));
            Assert.That(safeMain.color.r, Is.GreaterThan(safeMain.color.b));
        }

        private static void VerifyDeskBooksContained(Transform propsRoot, RoomDefinition room, string label)
        {
            GameObject desk = FindDirectChildrenByName(propsRoot, "dining_table")
                .FirstOrDefault(go => room.ContainsPoint(go.transform.position, -0.5f));
            Assert.That(desk, Is.Not.Null, $"{label} desk not found.");

            Bounds deskBounds = ComputeWorldBounds(desk);
            TestContext.Out.WriteLine($"{label}Desk boundsCenter={deskBounds.center} boundsSize={deskBounds.size} maxY={deskBounds.max.y:F3}");

            foreach (GameObject book in FindPropsInRoom(propsRoot, room, IsBookProp))
            {
                Bounds bookBounds = ComputeWorldBounds(book);
                bool onDeskHeight = Mathf.Abs(bookBounds.min.y - deskBounds.max.y) < 0.08f;
                bool overlapsDesk =
                    bookBounds.max.x >= deskBounds.min.x &&
                    bookBounds.min.x <= deskBounds.max.x &&
                    bookBounds.max.z >= deskBounds.min.z &&
                    bookBounds.min.z <= deskBounds.max.z;

                if (onDeskHeight && overlapsDesk)
                {
                    Assert.That(bookBounds.min.x, Is.GreaterThanOrEqualTo(deskBounds.min.x - 0.02f),
                        $"{label} desk book '{book.name}' overhangs desk -X edge.");
                    Assert.That(bookBounds.max.x, Is.LessThanOrEqualTo(deskBounds.max.x + 0.02f),
                        $"{label} desk book '{book.name}' overhangs desk +X edge.");
                    Assert.That(bookBounds.min.z, Is.GreaterThanOrEqualTo(deskBounds.min.z - 0.02f),
                        $"{label} desk book '{book.name}' overhangs desk -Z edge.");
                    Assert.That(bookBounds.max.z, Is.LessThanOrEqualTo(deskBounds.max.z + 0.02f),
                        $"{label} desk book '{book.name}' overhangs desk +Z edge.");
                }
            }
        }

        private static void CheckCorridorClear(Collider[] colliders, string label, Vector3 start, Vector3 end, float halfWidth)
        {
            const int samples = 6;
            for (int i = 0; i <= samples; i++)
            {
                Vector3 p = Vector3.Lerp(start, end, i / (float)samples);
                var box = new Bounds(p, new Vector3(halfWidth * 2f, 1.4f, halfWidth * 2f));
                foreach (Collider col in colliders)
                {
                    Assert.That(col.bounds.Intersects(box), Is.False,
                        $"{label} obstructed at {p} by '{col.gameObject.name}'.");
                }
            }
        }

        private static bool IsBookProp(GameObject go)
        {
            string n = go.name;
            return (n.IndexOf("book", StringComparison.OrdinalIgnoreCase) >= 0 &&
                    n.IndexOf("bookshelf", StringComparison.OrdinalIgnoreCase) < 0) ||
                   n.IndexOf("ledger", StringComparison.OrdinalIgnoreCase) >= 0 ||
                   n.IndexOf("tome", StringComparison.OrdinalIgnoreCase) >= 0;
        }

        private static List<GameObject> FindDirectChildrenByName(Transform parent, string name)
        {
            var result = new List<GameObject>();
            for (int i = 0; i < parent.childCount; i++)
            {
                Transform child = parent.GetChild(i);
                if (string.Equals(child.name, name, StringComparison.Ordinal))
                    result.Add(child.gameObject);
            }
            return result;
        }

        private static List<GameObject> FindPropsInRoom(Transform propsRoot, RoomDefinition room, Func<GameObject, bool> predicate)
        {
            var result = new List<GameObject>();
            for (int i = 0; i < propsRoot.childCount; i++)
            {
                GameObject child = propsRoot.GetChild(i).gameObject;
                if (predicate(child) && room.ContainsPoint(child.transform.position, -0.5f))
                    result.Add(child);
            }
            return result;
        }

        private static GameObject FindChildRecursive(Transform root, string name)
        {
            if (root == null)
                return null;
            if (string.Equals(root.name, name, StringComparison.Ordinal))
                return root.gameObject;
            for (int i = 0; i < root.childCount; i++)
            {
                GameObject found = FindChildRecursive(root.GetChild(i), name);
                if (found != null)
                    return found;
            }
            return null;
        }

        private static Bounds ComputeWorldBounds(GameObject go)
        {
            Renderer[] renderers = go.GetComponentsInChildren<Renderer>();
            if (renderers.Length == 0)
                return new Bounds(go.transform.position, Vector3.zero);
            Bounds b = renderers[0].bounds;
            for (int i = 1; i < renderers.Length; i++)
                b.Encapsulate(renderers[i].bounds);
            return b;
        }
    }
}

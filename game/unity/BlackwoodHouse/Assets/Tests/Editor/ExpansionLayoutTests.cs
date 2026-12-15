using System;
using System.Collections.Generic;
using NUnit.Framework;
using UnityEngine;

namespace BlackwoodHouse.Tests
{
    public sealed class ExpansionLayoutTests
    {
        [Test]
        public void MansionLayoutPassesFullValidation()
        {
            ExpansionLayout layout = ExpansionLayout.CreateMansionLayout();
            IReadOnlyList<string> errors = layout.Validate();
            Assert.That(errors, Is.Empty, string.Join("\n", errors));
        }

        [Test]
        public void MansionLayoutContainsAllRequiredRoomIdsAndDistinctThemes()
        {
            ExpansionLayout layout = ExpansionLayout.CreateMansionLayout();

            foreach (string requiredId in ExpansionLayout.RequiredRoomIds)
            {
                Assert.That(layout.TryGetRoom(requiredId, out RoomDefinition room), Is.True, $"Missing room '{requiredId}'.");
                Assert.That(room.DisplayName, Is.Not.Empty);
                Assert.That(room.Theme, Is.Not.Empty);
            }

            RoomDefinition study = layout.GetRoom(ExpansionLayout.StudyRoomId);
            RoomDefinition storage = layout.GetRoom(ExpansionLayout.StorageRoomId);
            RoomDefinition safeRoom = layout.GetRoom(ExpansionLayout.SafeRoomId);

            Assert.That(study.IsExpansion, Is.True);
            Assert.That(storage.IsExpansion, Is.True);
            Assert.That(safeRoom.IsExpansion, Is.True);

            var themes = new HashSet<string>(StringComparer.Ordinal) { study.Theme, storage.Theme, safeRoom.Theme };
            Assert.That(themes.Count, Is.EqualTo(3));
        }

        [Test]
        public void RoomAndDoorIdsAreUniqueAndNonEmpty()
        {
            ExpansionLayout layout = ExpansionLayout.CreateMansionLayout();

            var roomIds = new HashSet<string>(StringComparer.Ordinal);
            foreach (RoomDefinition room in layout.Rooms)
            {
                Assert.That(room.Id, Is.Not.Null.And.Not.Empty);
                Assert.That(roomIds.Add(room.Id), Is.True, $"Duplicate room ID '{room.Id}'.");
            }

            var doorIds = new HashSet<string>(StringComparer.Ordinal);
            foreach (DoorDefinition door in layout.Doors)
            {
                Assert.That(door.Id, Is.Not.Null.And.Not.Empty);
                Assert.That(doorIds.Add(door.Id), Is.True, $"Duplicate door ID '{door.Id}'.");
            }
        }

        [Test]
        public void AllConnectionsAreReciprocalAndReachableFromEntranceHall()
        {
            ExpansionLayout layout = ExpansionLayout.CreateMansionLayout();

            foreach (DoorDefinition door in layout.Doors)
            {
                Assert.That(door.FromRoomId, Is.Not.EqualTo(door.ToRoomId));
                RoomDefinition from = layout.GetRoom(door.FromRoomId);
                RoomDefinition to = layout.GetRoom(door.ToRoomId);

                Assert.That(from.Connections, Does.Contain(new RoomConnection(door.Id, to.Id)));
                Assert.That(to.Connections, Does.Contain(new RoomConnection(door.Id, from.Id)));
            }

            foreach (RoomDefinition room in layout.Rooms)
            {
                Assert.That(room.Connections.Count, Is.GreaterThanOrEqualTo(1), $"Room '{room.Id}' has no doors.");
                foreach (RoomConnection conn in room.Connections)
                {
                    RoomDefinition neighbor = layout.GetRoom(conn.TargetRoomId);
                    Assert.That(neighbor.Connections, Does.Contain(new RoomConnection(conn.DoorId, room.Id)),
                        $"Missing reciprocal connection from '{neighbor.Id}' to '{room.Id}' via '{conn.DoorId}'.");
                }
            }

            var visited = new HashSet<string>(StringComparer.Ordinal) { ExpansionLayout.EntranceHallId };
            var queue = new Queue<string>();
            queue.Enqueue(ExpansionLayout.EntranceHallId);
            while (queue.Count > 0)
            {
                RoomDefinition current = layout.GetRoom(queue.Dequeue());
                foreach (RoomConnection conn in current.Connections)
                {
                    if (visited.Add(conn.TargetRoomId))
                        queue.Enqueue(conn.TargetRoomId);
                }
            }

            Assert.That(visited.Count, Is.EqualTo(layout.Rooms.Count));
        }

        [Test]
        public void RoomsHaveValidDimensionsAndUpperLandingConnectionElevation()
        {
            ExpansionLayout layout = ExpansionLayout.CreateMansionLayout();

            foreach (RoomDefinition room in layout.Rooms)
            {
                Assert.That(room.Width, Is.GreaterThanOrEqualTo(ExpansionLayout.MinimumRoomSpan), room.Id);
                Assert.That(room.Depth, Is.GreaterThanOrEqualTo(ExpansionLayout.MinimumRoomSpan), room.Id);
                Assert.That(room.Height, Is.GreaterThanOrEqualTo(ExpansionLayout.MinimumRoomHeight), room.Id);
            }

            RoomDefinition study = layout.GetRoom(ExpansionLayout.StudyRoomId);
            Assert.That(study.FloorLevel, Is.EqualTo(RoomFloorLevel.Upper));
            Assert.That(study.MinY, Is.EqualTo(3f).Within(0.001f));

            DoorDefinition upperDoor = layout.GetDoor("door_hall_study");
            Assert.That(upperDoor.Position.y, Is.EqualTo(3f).Within(0.001f));
            Assert.That(upperDoor.Connects(ExpansionLayout.EntranceHallId), Is.True);
            Assert.That(upperDoor.Connects(ExpansionLayout.StudyRoomId), Is.True);
        }

        [Test]
        public void DoorwaysHaveUsableClearanceForPlayerController()
        {
            ExpansionLayout layout = ExpansionLayout.CreateMansionLayout();
            const float playerDiameter = 0.64f;
            const float playerHeight = 1.8f;

            foreach (DoorDefinition door in layout.Doors)
            {
                Assert.That(door.Width, Is.GreaterThanOrEqualTo(ExpansionLayout.MinimumDoorWidth), door.Id);
                Assert.That(door.Width, Is.GreaterThan(playerDiameter * 2f), door.Id);
                Assert.That(door.Height, Is.GreaterThanOrEqualTo(ExpansionLayout.MinimumDoorHeight), door.Id);
                Assert.That(door.Height, Is.GreaterThan(playerHeight + 0.15f), door.Id);
            }
        }

        [Test]
        public void NoUnintendedRoomOverlapsExist()
        {
            ExpansionLayout layout = ExpansionLayout.CreateMansionLayout();
            for (int i = 0; i < layout.Rooms.Count; i++)
            {
                for (int j = i + 1; j < layout.Rooms.Count; j++)
                {
                    Assert.That(layout.Rooms[i].OverlapsInterior(layout.Rooms[j]), Is.False,
                        $"Unexpected overlap between '{layout.Rooms[i].Id}' and '{layout.Rooms[j].Id}'.");
                }
            }
        }

        [Test]
        public void FindRoomAtDistinguishesExpansionSpacesAndUpperFloor()
        {
            ExpansionLayout layout = ExpansionLayout.CreateMansionLayout();

            Assert.That(layout.FindRoomAt(new Vector3(-9.5f, 3.5f, 2.0f)), Is.EqualTo(ExpansionLayout.StudyRoomId));
            Assert.That(layout.FindRoomAt(new Vector3(-9.5f, 1.0f, 2.0f)), Is.Null);
            Assert.That(layout.FindRoomAt(new Vector3(0.0f, 1.0f, 16.0f)), Is.EqualTo(ExpansionLayout.StorageRoomId));
            Assert.That(layout.FindRoomAt(new Vector3(6.5f, 1.0f, 16.25f)), Is.EqualTo(ExpansionLayout.SafeRoomId));
        }

        [Test]
        public void ValidatorRejectsAsymmetricConnectionsOverlapsAndUndersizedDoorways()
        {
            var hall = new RoomDefinition(ExpansionLayout.EntranceHallId, "Hall", -6f, 6f, 0f, 5f, -7f, 7f, RoomFloorLevel.Ground, false, "a");
            var dining = new RoomDefinition(ExpansionLayout.DiningRoomId, "Dining", 6f, 16f, 0f, 3.8f, -4f, 8f, RoomFloorLevel.Ground, false, "b");
            var corridor = new RoomDefinition(ExpansionLayout.NorthCorridorId, "Corridor", -1.5f, 1.5f, 0f, 3.2f, 7f, 13f, RoomFloorLevel.Ground, false, "c");
            var study = new RoomDefinition(ExpansionLayout.StudyRoomId, "Study", -13f, -6f, 3f, 6.4f, -1.5f, 5.5f, RoomFloorLevel.Upper, true, "d");
            var storage = new RoomDefinition(ExpansionLayout.StorageRoomId, "Storage", -4f, 3.5f, 0f, 3.2f, 13f, 19f, RoomFloorLevel.Ground, true, "e");
            // Intentionally overlaps storage along X in [2.5, 3.5]
            var safe = new RoomDefinition(ExpansionLayout.SafeRoomId, "Safe", 2.5f, 9.5f, 0f, 3f, 13.5f, 19f, RoomFloorLevel.Ground, true, "f");

            // One-way connection only (missing reciprocal on study) and undersized doorway
            hall.AddConnection("door_hall_dining", ExpansionLayout.DiningRoomId);
            dining.AddConnection("door_hall_dining", ExpansionLayout.EntranceHallId);
            hall.AddConnection("door_hall_corridor", ExpansionLayout.NorthCorridorId);
            corridor.AddConnection("door_hall_corridor", ExpansionLayout.EntranceHallId);
            hall.AddConnection("door_hall_study", ExpansionLayout.StudyRoomId);
            corridor.AddConnection("door_corridor_storage", ExpansionLayout.StorageRoomId);
            storage.AddConnection("door_corridor_storage", ExpansionLayout.NorthCorridorId);
            storage.AddConnection("door_storage_safe", ExpansionLayout.SafeRoomId);
            safe.AddConnection("door_storage_safe", ExpansionLayout.StorageRoomId);

            var doors = new[]
            {
                new DoorDefinition("door_hall_dining", ExpansionLayout.EntranceHallId, ExpansionLayout.DiningRoomId, new Vector3(6f, 0f, 0f), 90f, 2.4f, 2.8f),
                new DoorDefinition("door_hall_corridor", ExpansionLayout.EntranceHallId, ExpansionLayout.NorthCorridorId, new Vector3(0f, 0f, 7f), 0f, 2.4f, 2.8f),
                new DoorDefinition("door_hall_study", ExpansionLayout.EntranceHallId, ExpansionLayout.StudyRoomId, new Vector3(-6f, 3f, 2.2f), 90f, 0.8f, 1.7f),
                new DoorDefinition("door_corridor_storage", ExpansionLayout.NorthCorridorId, ExpansionLayout.StorageRoomId, new Vector3(0f, 0f, 13f), 0f, 1.6f, 2.4f),
                new DoorDefinition("door_storage_safe", ExpansionLayout.StorageRoomId, ExpansionLayout.SafeRoomId, new Vector3(3.5f, 0f, 16f), 90f, 1.6f, 2.4f),
            };

            var invalidLayout = new ExpansionLayout(new[] { hall, dining, corridor, study, storage, safe }, doors, autoWireConnections: false);
            IReadOnlyList<string> errors = invalidLayout.Validate();

            Assert.That(errors, Has.Some.Contains("overlap"));
            Assert.That(errors, Has.Some.Contains("width"));
            Assert.That(errors, Has.Some.Contains("height"));
            Assert.That(errors, Has.Some.Contains("reciprocal"));
        }
    }
}

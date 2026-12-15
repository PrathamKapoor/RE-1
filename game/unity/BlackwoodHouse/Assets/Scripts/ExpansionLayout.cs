using System;
using System.Collections.Generic;
using UnityEngine;

namespace BlackwoodHouse
{
    public enum RoomFloorLevel
    {
        Ground = 0,
        Upper = 1
    }

    public enum DoorLockKind
    {
        Open = 0,
        FuseRelay = 1,
        KeyLocked = 2,
        LatchFromInside = 3,
        ExitLocked = 4
    }

    public readonly struct RoomConnection : IEquatable<RoomConnection>
    {
        public RoomConnection(string doorId, string targetRoomId)
        {
            DoorId = doorId ?? "";
            TargetRoomId = targetRoomId ?? "";
        }

        public string DoorId { get; }
        public string TargetRoomId { get; }

        public bool Equals(RoomConnection other)
        {
            return string.Equals(DoorId, other.DoorId, StringComparison.Ordinal)
                && string.Equals(TargetRoomId, other.TargetRoomId, StringComparison.Ordinal);
        }

        public override bool Equals(object obj) => obj is RoomConnection other && Equals(other);

        public override int GetHashCode() => HashCode.Combine(DoorId, TargetRoomId);
    }

    public sealed class RoomDefinition
    {
        private readonly List<RoomConnection> connections = new List<RoomConnection>();

        public RoomDefinition(
            string id,
            string displayName,
            float minX,
            float maxX,
            float minY,
            float maxY,
            float minZ,
            float maxZ,
            RoomFloorLevel floorLevel,
            bool isExpansion,
            string theme)
        {
            Id = id ?? "";
            DisplayName = displayName ?? "";
            MinX = minX;
            MaxX = maxX;
            MinY = minY;
            MaxY = maxY;
            MinZ = minZ;
            MaxZ = maxZ;
            FloorLevel = floorLevel;
            IsExpansion = isExpansion;
            Theme = theme ?? "";
        }

        public string Id { get; }
        public string DisplayName { get; }
        public float MinX { get; }
        public float MaxX { get; }
        public float MinY { get; }
        public float MaxY { get; }
        public float MinZ { get; }
        public float MaxZ { get; }
        public RoomFloorLevel FloorLevel { get; }
        public bool IsExpansion { get; }
        public string Theme { get; }

        public float Width => MaxX - MinX;
        public float Height => MaxY - MinY;
        public float Depth => MaxZ - MinZ;
        public Vector3 Min => new Vector3(MinX, MinY, MinZ);
        public Vector3 Max => new Vector3(MaxX, MaxY, MaxZ);
        public Vector3 Size => new Vector3(Width, Height, Depth);
        public Vector3 FloorCenter => new Vector3((MinX + MaxX) * 0.5f, MinY, (MinZ + MaxZ) * 0.5f);
        public Vector3 Center => new Vector3((MinX + MaxX) * 0.5f, (MinY + MaxY) * 0.5f, (MinZ + MaxZ) * 0.5f);
        public Bounds Bounds => new Bounds(Center, Size);
        public IReadOnlyList<RoomConnection> Connections => connections;

        public void AddConnection(string doorId, string targetRoomId)
        {
            connections.Add(new RoomConnection(doorId, targetRoomId));
        }

        public bool ContainsPoint(Vector3 point, float margin = 0f)
        {
            return point.x >= MinX + margin && point.x <= MaxX - margin
                && point.y >= MinY + margin && point.y <= MaxY - margin
                && point.z >= MinZ + margin && point.z <= MaxZ - margin;
        }

        public bool OverlapsInterior(RoomDefinition other, float epsilon = 0.001f)
        {
            if (other == null)
                return false;
            return MinX + epsilon < other.MaxX && MaxX - epsilon > other.MinX
                && MinY + epsilon < other.MaxY && MaxY - epsilon > other.MinY
                && MinZ + epsilon < other.MaxZ && MaxZ - epsilon > other.MinZ;
        }
    }

    public sealed class DoorDefinition
    {
        public DoorDefinition(
            string id,
            string fromRoomId,
            string toRoomId,
            Vector3 position,
            float yaw,
            float width,
            float height,
            DoorLockKind initialLock = DoorLockKind.Open,
            string requiredKeyId = "")
        {
            Id = id ?? "";
            FromRoomId = fromRoomId ?? "";
            ToRoomId = toRoomId ?? "";
            Position = position;
            Yaw = yaw;
            Width = width;
            Height = height;
            InitialLock = initialLock;
            RequiredKeyId = requiredKeyId ?? "";
        }

        public string Id { get; }
        public string FromRoomId { get; }
        public string ToRoomId { get; }
        public Vector3 Position { get; }
        public float Yaw { get; }
        public float Width { get; }
        public float Height { get; }
        public DoorLockKind InitialLock { get; }
        public string RequiredKeyId { get; }

        public bool Connects(string roomId)
        {
            return string.Equals(FromRoomId, roomId, StringComparison.Ordinal)
                || string.Equals(ToRoomId, roomId, StringComparison.Ordinal);
        }

        public string OtherRoomId(string roomId)
        {
            if (string.Equals(FromRoomId, roomId, StringComparison.Ordinal))
                return ToRoomId;
            if (string.Equals(ToRoomId, roomId, StringComparison.Ordinal))
                return FromRoomId;
            return null;
        }
    }

    /// <summary>
    /// Data-driven architectural graph describing Blackwood House's baseline and expansion rooms,
    /// their 3D volumes, and reciprocal doorway connections for navigation and future progression.
    /// </summary>
    public sealed class ExpansionLayout
    {
        public const float MinimumRoomSpan = 2.5f;
        public const float MinimumRoomHeight = 2.6f;
        public const float MinimumDoorWidth = 1.2f;
        public const float MinimumDoorHeight = 1.95f;
        public const float BoundaryTolerance = 0.02f;

        public const string EntranceHallId = "entrance_hall";
        public const string DiningRoomId = "dining_room";
        public const string NorthCorridorId = "north_corridor";
        public const string StudyRoomId = "study";
        public const string StorageRoomId = "storage_room";
        public const string SafeRoomId = "safe_room";

        public static readonly string[] RequiredRoomIds =
        {
            EntranceHallId,
            DiningRoomId,
            NorthCorridorId,
            StudyRoomId,
            StorageRoomId,
            SafeRoomId
        };

        private readonly List<RoomDefinition> rooms;
        private readonly List<DoorDefinition> doors;
        private readonly Dictionary<string, RoomDefinition> roomById = new Dictionary<string, RoomDefinition>(StringComparer.Ordinal);
        private readonly Dictionary<string, DoorDefinition> doorById = new Dictionary<string, DoorDefinition>(StringComparer.Ordinal);

        public ExpansionLayout(IEnumerable<RoomDefinition> roomDefinitions, IEnumerable<DoorDefinition> doorDefinitions, bool autoWireConnections = true)
        {
            rooms = new List<RoomDefinition>(roomDefinitions ?? Array.Empty<RoomDefinition>());
            doors = new List<DoorDefinition>(doorDefinitions ?? Array.Empty<DoorDefinition>());

            foreach (RoomDefinition room in rooms)
            {
                if (room != null && !string.IsNullOrWhiteSpace(room.Id) && !roomById.ContainsKey(room.Id))
                    roomById.Add(room.Id, room);
            }

            foreach (DoorDefinition door in doors)
            {
                if (door == null)
                    continue;
                if (!string.IsNullOrWhiteSpace(door.Id) && !doorById.ContainsKey(door.Id))
                    doorById.Add(door.Id, door);
                if (autoWireConnections
                    && roomById.TryGetValue(door.FromRoomId, out RoomDefinition fromRoom)
                    && roomById.TryGetValue(door.ToRoomId, out RoomDefinition toRoom)
                    && !string.Equals(fromRoom.Id, toRoom.Id, StringComparison.Ordinal))
                {
                    fromRoom.AddConnection(door.Id, toRoom.Id);
                    toRoom.AddConnection(door.Id, fromRoom.Id);
                }
            }
        }

        public IReadOnlyList<RoomDefinition> Rooms => rooms;
        public IReadOnlyList<DoorDefinition> Doors => doors;

        public bool TryGetRoom(string id, out RoomDefinition room)
        {
            if (string.IsNullOrEmpty(id))
            {
                room = null;
                return false;
            }
            return roomById.TryGetValue(id, out room);
        }

        public RoomDefinition GetRoom(string id)
        {
            if (!TryGetRoom(id, out RoomDefinition room))
                throw new KeyNotFoundException($"Room '{id}' is not defined in layout.");
            return room;
        }

        public bool TryGetDoor(string id, out DoorDefinition door)
        {
            if (string.IsNullOrEmpty(id))
            {
                door = null;
                return false;
            }
            return doorById.TryGetValue(id, out door);
        }

        public DoorDefinition GetDoor(string id)
        {
            if (!TryGetDoor(id, out DoorDefinition door))
                throw new KeyNotFoundException($"Door '{id}' is not defined in layout.");
            return door;
        }

        public IReadOnlyList<DoorDefinition> GetDoorsForRoom(string roomId)
        {
            var matches = new List<DoorDefinition>();
            foreach (DoorDefinition door in doors)
            {
                if (door.Connects(roomId))
                    matches.Add(door);
            }
            return matches;
        }

        public string FindRoomAt(Vector3 point)
        {
            foreach (RoomDefinition room in rooms)
            {
                if (room.ContainsPoint(point))
                    return room.Id;
            }
            return null;
        }

        public IReadOnlyList<string> Validate()
        {
            var errors = new List<string>();
            var seenRooms = new HashSet<string>(StringComparer.Ordinal);
            var seenDoors = new HashSet<string>(StringComparer.Ordinal);

            foreach (RoomDefinition room in rooms)
            {
                if (room == null)
                {
                    errors.Add("Null room definition.");
                    continue;
                }
                if (string.IsNullOrWhiteSpace(room.Id))
                    errors.Add("Room has empty ID.");
                else if (!seenRooms.Add(room.Id))
                    errors.Add($"Duplicate room ID '{room.Id}'.");

                if (room.Width < MinimumRoomSpan || room.Depth < MinimumRoomSpan)
                    errors.Add($"Room '{room.Id}' horizontal span ({room.Width:0.##}m x {room.Depth:0.##}m) is below {MinimumRoomSpan:0.##}m.");
                if (room.Height < MinimumRoomHeight)
                    errors.Add($"Room '{room.Id}' height ({room.Height:0.##}m) is below {MinimumRoomHeight:0.##}m.");
            }

            foreach (string requiredId in RequiredRoomIds)
            {
                if (!seenRooms.Contains(requiredId))
                    errors.Add($"Missing required room ID '{requiredId}'.");
            }

            for (int i = 0; i < rooms.Count; i++)
            {
                RoomDefinition a = rooms[i];
                if (a == null)
                    continue;
                for (int j = i + 1; j < rooms.Count; j++)
                {
                    RoomDefinition b = rooms[j];
                    if (b != null && a.OverlapsInterior(b))
                        errors.Add($"Rooms '{a.Id}' and '{b.Id}' overlap in 3D space.");
                }
            }

            foreach (DoorDefinition door in doors)
            {
                if (door == null)
                {
                    errors.Add("Null door definition.");
                    continue;
                }
                if (string.IsNullOrWhiteSpace(door.Id))
                    errors.Add("Door has empty ID.");
                else if (!seenDoors.Add(door.Id))
                    errors.Add($"Duplicate door ID '{door.Id}'.");

                if (door.Width < MinimumDoorWidth)
                    errors.Add($"Door '{door.Id}' width ({door.Width:0.##}m) is below {MinimumDoorWidth:0.##}m.");
                if (door.Height < MinimumDoorHeight)
                    errors.Add($"Door '{door.Id}' height ({door.Height:0.##}m) is below {MinimumDoorHeight:0.##}m.");

                if (string.Equals(door.FromRoomId, door.ToRoomId, StringComparison.Ordinal))
                    errors.Add($"Door '{door.Id}' connects room '{door.FromRoomId}' to itself.");

                if (!TryGetRoom(door.FromRoomId, out RoomDefinition fromRoom))
                    errors.Add($"Door '{door.Id}' references unknown FromRoomId '{door.FromRoomId}'.");
                if (!TryGetRoom(door.ToRoomId, out RoomDefinition toRoom))
                    errors.Add($"Door '{door.Id}' references unknown ToRoomId '{door.ToRoomId}'.");

                if (fromRoom != null && toRoom != null)
                {
                    ValidateReciprocalEndpoints(door, fromRoom, toRoom, errors);
                    ValidateDoorBoundaryAlignment(door, fromRoom, toRoom, errors);
                }
            }

            foreach (RoomDefinition room in rooms)
            {
                if (room == null)
                    continue;
                foreach (RoomConnection conn in room.Connections)
                {
                    if (!TryGetDoor(conn.DoorId, out DoorDefinition door))
                    {
                        errors.Add($"Room '{room.Id}' connection references missing door '{conn.DoorId}'.");
                        continue;
                    }
                    if (!TryGetRoom(conn.TargetRoomId, out RoomDefinition target))
                    {
                        errors.Add($"Room '{room.Id}' connection references missing room '{conn.TargetRoomId}'.");
                        continue;
                    }
                    if (!ContainsConnection(target.Connections, conn.DoorId, room.Id))
                        errors.Add($"Connection from '{room.Id}' to '{target.Id}' via '{conn.DoorId}' lacks a reciprocal entry.");
                    if (!string.Equals(door.OtherRoomId(room.Id), target.Id, StringComparison.Ordinal))
                        errors.Add($"Connection from '{room.Id}' to '{target.Id}' disagrees with door '{door.Id}' endpoints.");
                }
            }

            if (TryGetRoom(EntranceHallId, out _))
                ValidateGraphReachability(errors);

            return errors;
        }

        private static void ValidateReciprocalEndpoints(
            DoorDefinition door, RoomDefinition fromRoom, RoomDefinition toRoom, List<string> errors)
        {
            if (!ContainsConnection(fromRoom.Connections, door.Id, toRoom.Id))
                errors.Add($"Room '{fromRoom.Id}' is missing connection to '{toRoom.Id}' for door '{door.Id}'.");
            if (!ContainsConnection(toRoom.Connections, door.Id, fromRoom.Id))
                errors.Add($"Room '{toRoom.Id}' is missing reciprocal connection to '{fromRoom.Id}' for door '{door.Id}'.");
        }

        private static bool ContainsConnection(IReadOnlyList<RoomConnection> list, string doorId, string targetRoomId)
        {
            var expected = new RoomConnection(doorId, targetRoomId);
            for (int i = 0; i < list.Count; i++)
            {
                if (list[i].Equals(expected))
                    return true;
            }
            return false;
        }

        private static void ValidateDoorBoundaryAlignment(
            DoorDefinition door, RoomDefinition a, RoomDefinition b, List<string> errors)
        {
            float normalizedYaw = ((door.Yaw % 180f) + 180f) % 180f;
            bool wallAlongX = Mathf.Abs(normalizedYaw) < 1f;
            bool wallAlongZ = Mathf.Abs(normalizedYaw - 90f) < 1f;

            if (!wallAlongX && !wallAlongZ)
            {
                errors.Add($"Door '{door.Id}' uses unsupported yaw {door.Yaw:0.##} (expected 0 or 90).");
                return;
            }

            float doorMinY = door.Position.y;
            float doorMaxY = door.Position.y + door.Height;
            if (doorMinY < a.MinY - BoundaryTolerance || doorMaxY > a.MaxY + BoundaryTolerance ||
                doorMinY < b.MinY - BoundaryTolerance || doorMaxY > b.MaxY + BoundaryTolerance)
            {
                errors.Add($"Door '{door.Id}' vertical span [{doorMinY:0.##}, {doorMaxY:0.##}] exceeds room '{a.Id}' or '{b.Id}' height.");
            }

            if (wallAlongX)
            {
                bool touchesZ = (Mathf.Abs(a.MaxZ - door.Position.z) <= BoundaryTolerance && Mathf.Abs(b.MinZ - door.Position.z) <= BoundaryTolerance)
                    || (Mathf.Abs(b.MaxZ - door.Position.z) <= BoundaryTolerance && Mathf.Abs(a.MinZ - door.Position.z) <= BoundaryTolerance);
                if (!touchesZ)
                    errors.Add($"Door '{door.Id}' at z={door.Position.z:0.##} does not lie on shared boundary between '{a.Id}' and '{b.Id}'.");

                float minX = door.Position.x - door.Width * 0.5f;
                float maxX = door.Position.x + door.Width * 0.5f;
                if (minX < a.MinX - BoundaryTolerance || maxX > a.MaxX + BoundaryTolerance ||
                    minX < b.MinX - BoundaryTolerance || maxX > b.MaxX + BoundaryTolerance)
                    errors.Add($"Door '{door.Id}' X span [{minX:0.##}, {maxX:0.##}] exceeds shared wall between '{a.Id}' and '{b.Id}'.");
            }
            else
            {
                bool touchesX = (Mathf.Abs(a.MaxX - door.Position.x) <= BoundaryTolerance && Mathf.Abs(b.MinX - door.Position.x) <= BoundaryTolerance)
                    || (Mathf.Abs(b.MaxX - door.Position.x) <= BoundaryTolerance && Mathf.Abs(a.MinX - door.Position.x) <= BoundaryTolerance);
                if (!touchesX)
                    errors.Add($"Door '{door.Id}' at x={door.Position.x:0.##} does not lie on shared boundary between '{a.Id}' and '{b.Id}'.");

                float minZ = door.Position.z - door.Width * 0.5f;
                float maxZ = door.Position.z + door.Width * 0.5f;
                if (minZ < a.MinZ - BoundaryTolerance || maxZ > a.MaxZ + BoundaryTolerance ||
                    minZ < b.MinZ - BoundaryTolerance || maxZ > b.MaxZ + BoundaryTolerance)
                    errors.Add($"Door '{door.Id}' Z span [{minZ:0.##}, {maxZ:0.##}] exceeds shared wall between '{a.Id}' and '{b.Id}'.");
            }
        }

        private void ValidateGraphReachability(List<string> errors)
        {
            var visited = new HashSet<string>(StringComparer.Ordinal);
            var queue = new Queue<string>();
            visited.Add(EntranceHallId);
            queue.Enqueue(EntranceHallId);

            while (queue.Count > 0)
            {
                string currentId = queue.Dequeue();
                RoomDefinition room = GetRoom(currentId);
                foreach (RoomConnection conn in room.Connections)
                {
                    if (roomById.ContainsKey(conn.TargetRoomId) && visited.Add(conn.TargetRoomId))
                        queue.Enqueue(conn.TargetRoomId);
                }
            }

            foreach (RoomDefinition room in rooms)
            {
                if (room != null && !visited.Contains(room.Id))
                    errors.Add($"Room '{room.Id}' is unreachable from '{EntranceHallId}'.");
            }
        }

        public static ExpansionLayout CreateMansionLayout()
        {
            var rooms = new[]
            {
                new RoomDefinition(
                    EntranceHallId, "Entrance Hall",
                    -6f, 6f, 0f, 5f, -7f, 7f,
                    RoomFloorLevel.Ground, isExpansion: false, theme: "grand_hall_parquet"),
                new RoomDefinition(
                    DiningRoomId, "Dining Room",
                    6f, 16f, 0f, 3.8f, -4f, 8f,
                    RoomFloorLevel.Ground, isExpansion: false, theme: "dining_hearth_parquet"),
                new RoomDefinition(
                    NorthCorridorId, "North Corridor",
                    -1.5f, 1.5f, 0f, 3.2f, 7f, 13f,
                    RoomFloorLevel.Ground, isExpansion: false, theme: "corridor_wainscot"),
                new RoomDefinition(
                    StudyRoomId, "Residential Study",
                    -13f, -6f, 3f, 6.4f, -1.5f, 5.5f,
                    RoomFloorLevel.Upper, isExpansion: true, theme: "study_mahogany_amber"),
                new RoomDefinition(
                    StorageRoomId, "Storage Room",
                    -4f, 3.5f, 0f, 3.2f, 13f, 19f,
                    RoomFloorLevel.Ground, isExpansion: true, theme: "storage_timber_slate"),
                new RoomDefinition(
                    SafeRoomId, "Safe Room",
                    3.5f, 9.5f, 0f, 3f, 13.5f, 19f,
                    RoomFloorLevel.Ground, isExpansion: true, theme: "safe_sanctuary_marble")
            };

            var doors = new[]
            {
                new DoorDefinition(
                    "door_hall_dining", EntranceHallId, DiningRoomId,
                    new Vector3(6f, 0f, 0f), 90f, 2.4f, 2.8f,
                    DoorLockKind.FuseRelay, "hall_fuse"),
                new DoorDefinition(
                    "door_hall_corridor", EntranceHallId, NorthCorridorId,
                    new Vector3(0f, 0f, 7f), 0f, 2.4f, 2.8f,
                    DoorLockKind.Open),
                new DoorDefinition(
                    "door_hall_study", EntranceHallId, StudyRoomId,
                    new Vector3(-6f, 3f, 2.2f), 90f, 1.8f, 2f,
                    DoorLockKind.Open),
                new DoorDefinition(
                    "door_corridor_storage", NorthCorridorId, StorageRoomId,
                    new Vector3(0f, 0f, 13f), 0f, 1.6f, 2.4f,
                    DoorLockKind.Open),
                new DoorDefinition(
                    "door_storage_safe", StorageRoomId, SafeRoomId,
                    new Vector3(3.5f, 0f, 16f), 90f, 1.6f, 2.4f,
                    DoorLockKind.Open)
            };

            return new ExpansionLayout(rooms, doors, autoWireConnections: true);
        }
    }
}

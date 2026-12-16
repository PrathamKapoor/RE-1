using System;
using System.IO;
using System.Security.Cryptography;
using UnityEngine;

namespace BlackwoodHouse
{
    public readonly struct PlayerPose
    {
        private static readonly ExpansionLayout Layout = ExpansionLayout.CreateMansionLayout();
        public readonly float X, Y, Z, Yaw;

        public PlayerPose(float x, float y, float z, float yaw)
        {
            X = x;
            Y = y;
            Z = z;
            Yaw = (yaw % 360f + 360f) % 360f;
        }

        internal byte RoomCode
        {
            get
            {
                switch (Layout.FindRoomAt(new Vector3(X, Y, Z)))
                {
                    case ExpansionLayout.DiningRoomId: return 2;
                    case ExpansionLayout.NorthCorridorId: return 3;
                    case ExpansionLayout.StudyRoomId: return 4;
                    case ExpansionLayout.StorageRoomId: return 5;
                    case ExpansionLayout.SafeRoomId: return 6;
                    default: return 1;
                }
            }
        }

        public string Room
        {
            get
            {
                switch (RoomCode)
                {
                    case 2: return "dining";
                    case 3: return "corridor";
                    case 4: return "study";
                    case 5: return "storage_room";
                    case 6: return "safe_room";
                    default: return "hall";
                }
            }
        }

        internal bool IsValid(bool unlocked)
        {
            if (!(Y >= -0.25f && Y <= 4f && Yaw >= 0f && Yaw <= 360f))
                return false;
            var position = new Vector3(X, Y, Z);
            switch (RoomCode)
            {
                case 2: return unlocked && X <= 16f && Z >= -4f && Z <= 8f;
                case 3: return Z <= 13f;
                case 4: return Layout.GetRoom(ExpansionLayout.StudyRoomId).ContainsPoint(position, -0.05f);
                case 5: return Layout.GetRoom(ExpansionLayout.StorageRoomId).ContainsPoint(position, -0.05f);
                case 6: return Layout.GetRoom(ExpansionLayout.SafeRoomId).ContainsPoint(position, -0.05f);
                default: return X >= -6f && X <= 6.05f && Z >= -7f && Z <= 7.05f;
            }
        }
    }

    public sealed class ProgressionSave
    {
        public PlayerPose Pose { get; }
        public FuseProgression Progression { get; }
        public int Health { get; }
        public int Ammo { get; }
        public int ReserveAmmo { get; }
        public int Shots { get; }
        public int Generation { get; }
        public OpeningChapterFlags ChapterFlags { get; }
        public StewardSnapshot Enemy { get; }
        public bool SafeRoomAccessible => Progression != null && OpeningChapterState.CanAccessSafeRoom(Progression, ChapterFlags);

        public ProgressionSave(PlayerPose pose, FuseProgression progression, int health, int ammo, int shots,
            int generation = 0, int reserveAmmo = 0)
            : this(pose, progression, health, ammo, shots, generation, reserveAmmo,
                OpeningChapterFlags.None, StewardSnapshot.Baseline)
        {
        }

        public ProgressionSave(PlayerPose pose, FuseProgression progression, int health, int ammo, int shots,
            int generation, int reserveAmmo, OpeningChapterFlags chapterFlags, StewardSnapshot enemy)
        {
            Pose = pose;
            Progression = progression;
            Health = health;
            Ammo = ammo;
            ReserveAmmo = reserveAmmo;
            Shots = shots;
            Generation = generation;
            ChapterFlags = chapterFlags;
            Enemy = enemy;
        }

        internal bool IsValid => Progression != null && Progression.IsConsistent && Pose.IsValid(Progression.DiningDoorUnlocked)
            && OpeningChapterState.IsValid(ChapterFlags, Progression.Powered)
            && (Pose.RoomCode != 6 || SafeRoomAccessible)
            && Enemy.IsValid((ChapterFlags & OpeningChapterFlags.ServiceRouteOpen) != 0)
            && Health > 0 && Health <= InventoryState.MaximumHealth
            && Ammo >= 0 && Ammo <= WeaponState.Capacity && ReserveAmmo >= 0 && ReserveAmmo <= WeaponState.MaxReserve && Shots >= 0;
    }

    public sealed class ProgressionSaveStore
    {
        private const int Magic = 0x31574842; // BHW1
        private const int Version = 4;
        private const int VersionOnePayloadSize = 44;
        private const int VersionThreePayloadSize = 45;
        private const int PayloadSize = 70;
        private const int FileSize = PayloadSize + 32;
        public string FilePath { get; }

        public ProgressionSaveStore(string directory)
        {
            FilePath = Path.Combine(Path.GetFullPath(directory), "progression.sav");
        }

        public static string ResolveDirectory(string[] args, string persistentDataPath)
        {
            int index = Array.IndexOf(args, "-blackwood-save-dir");
            if (index < 0)
                return Path.Combine(persistentDataPath, "BlackwoodSaves");
            if (index + 1 >= args.Length || string.IsNullOrWhiteSpace(args[index + 1])
                || args[index + 1].StartsWith("-", StringComparison.Ordinal))
                throw new ArgumentException("-blackwood-save-dir requires a directory.");
            return args[index + 1];
        }

        public bool TryRead(out ProgressionSave save, out string error)
        {
            save = null;
            try
            {
                using (var reader = new BinaryReader(File.Open(FilePath, FileMode.Open, FileAccess.Read,
                    FileShare.Read | FileShare.Delete)))
                    save = Decode(reader.ReadBytes(FileSize + 1));
                error = save == null ? "Save is corrupt or unsupported." : "";
            }
            catch (Exception ex) when (ex is FileNotFoundException || ex is DirectoryNotFoundException)
            {
                error = "No save found.";
            }
            catch (Exception ex) when (ex is IOException || ex is UnauthorizedAccessException
                || ex is ArgumentException || ex is NotSupportedException)
            {
                error = "Could not read save.";
            }
            return save != null;
        }

        public bool TryWrite(ProgressionSave save, out int generation, out string error)
        {
            generation = 0;
            if (save == null || !save.IsValid)
            {
                error = "Current state cannot be saved.";
                return false;
            }
            string temporary = FilePath + "." + Guid.NewGuid().ToString("N") + ".tmp";
            try
            {
                Directory.CreateDirectory(Path.GetDirectoryName(FilePath));
                // Serialize writes across game instances sharing a save directory.
                using (File.Open(FilePath + ".lock", FileMode.OpenOrCreate, FileAccess.Write, FileShare.None))
                {
                    TryRead(out ProgressionSave previous, out _);
                    int next = checked((previous?.Generation ?? 0) + 1);
                    byte[] bytes = Encode(save, next);
                    using (var stream = new FileStream(temporary, FileMode.CreateNew, FileAccess.Write, FileShare.None))
                    {
                        stream.Write(bytes, 0, bytes.Length);
                        stream.Flush(true);
                    }
                    if (File.Exists(FilePath))
                        File.Replace(temporary, FilePath, null);
                    else
                        File.Move(temporary, FilePath);
                    generation = next;
                }
                error = "";
                return true;
            }
            catch (Exception ex) when (ex is IOException || ex is UnauthorizedAccessException || ex is OverflowException
                || ex is ArgumentException || ex is NotSupportedException)
            {
                error = "Could not write save.";
                try { File.Delete(temporary); }
                catch (IOException) { }
                catch (UnauthorizedAccessException) { }
                catch (ArgumentException) { }
                catch (NotSupportedException) { }
                return false;
            }
        }

        private static byte[] Encode(ProgressionSave save, int generation)
        {
            using (var stream = new MemoryStream(FileSize))
            using (var writer = new BinaryWriter(stream))
            using (var sha = SHA256.Create())
            {
                writer.Write(Magic);
                writer.Write(Version);
                writer.Write(generation);
                writer.Write(save.Pose.X);
                writer.Write(save.Pose.Y);
                writer.Write(save.Pose.Z);
                writer.Write(save.Pose.Yaw);
                writer.Write(save.Pose.RoomCode);
                writer.Write((byte)save.Health);
                writer.Write((byte)save.Ammo);
                writer.Write((byte)save.ReserveAmmo);
                writer.Write(save.Progression.Powered);
                writer.Write(save.Shots);
                InventoryState inventory = save.Progression.Inventory;
                writer.Write((byte)inventory.CollectedMask);
                writer.Write((sbyte)inventory.SelectedSlot);
                for (int i = 0; i < InventoryState.Capacity; i++)
                    writer.Write((byte)inventory.GetPickup(i));
                writer.Write((byte)save.ChapterFlags);
                StewardSnapshot enemy = save.Enemy;
                writer.Write((byte)enemy.Health);
                writer.Write(enemy.Alive);
                writer.Write(enemy.Position.x);
                writer.Write(enemy.Position.y);
                writer.Write(enemy.Position.z);
                writer.Write(enemy.Yaw);
                writer.Write((byte)enemy.Mode);
                writer.Write((byte)enemy.InvestigationStep);
                writer.Write(enemy.StateSecondsLeft);
                writer.Write(sha.ComputeHash(stream.GetBuffer(), 0, PayloadSize));
                return stream.ToArray();
            }
        }

        private static ProgressionSave Decode(byte[] bytes)
        {
            int payloadSize = bytes.Length - 32;
            if (payloadSize != PayloadSize && payloadSize != VersionThreePayloadSize && payloadSize != VersionOnePayloadSize)
                return null;
            using (var sha = SHA256.Create())
            {
                byte[] hash = sha.ComputeHash(bytes, 0, payloadSize);
                for (int i = 0; i < hash.Length; i++)
                    if (bytes[payloadSize + i] != hash[i])
                        return null;
            }
            using (var reader = new BinaryReader(new MemoryStream(bytes)))
            {
                if (reader.ReadInt32() != Magic)
                    return null;
                int version = reader.ReadInt32();
                int expectedPayloadSize = version == 1 ? VersionOnePayloadSize
                    : version <= 3 ? VersionThreePayloadSize : PayloadSize;
                if (version < 1 || version > Version || payloadSize != expectedPayloadSize)
                    return null;
                int generation = reader.ReadInt32();
                var pose = new PlayerPose(reader.ReadSingle(), reader.ReadSingle(), reader.ReadSingle(), reader.ReadSingle());
                byte savedRoomCode = reader.ReadByte();
                if (generation <= 0)
                    return null;
                if (version <= 2)
                {
                    byte legacyRoomCode = pose.X > 6.05f ? (byte)2 : pose.Z > 7.05f && Math.Abs(pose.X) < 1.6f ? (byte)3 : (byte)1;
                    if (savedRoomCode != legacyRoomCode)
                        return null;
                }
                else if (savedRoomCode != pose.RoomCode)
                    return null;
                int health = reader.ReadByte();
                int ammo = reader.ReadByte();
                int reserveAmmo = version >= 2 ? reader.ReadByte() : WeaponState.DefaultReserve;
                byte powered = reader.ReadByte();
                int shots = reader.ReadInt32();
                int collected = reader.ReadByte();
                int selected = reader.ReadSByte();
                var items = new PickupId[InventoryState.Capacity];
                for (int i = 0; i < items.Length; i++)
                    items[i] = (PickupId)reader.ReadByte();
                var progression = FuseProgression.Restore(InventoryState.Restore(items, collected, selected), powered == 1);
                OpeningChapterFlags flags = OpeningChapterFlags.None;
                StewardSnapshot enemy = StewardSnapshot.Baseline;
                if (version >= 4)
                {
                    flags = (OpeningChapterFlags)reader.ReadByte();
                    int enemyHealth = reader.ReadByte();
                    byte alive = reader.ReadByte();
                    if (alive > 1)
                        return null;
                    var position = new Vector3(reader.ReadSingle(), reader.ReadSingle(), reader.ReadSingle());
                    float yaw = reader.ReadSingle();
                    var mode = (StewardMode)reader.ReadByte();
                    int investigationStep = reader.ReadByte();
                    enemy = new StewardSnapshot(enemyHealth, alive == 1, position, yaw, mode,
                        investigationStep, reader.ReadSingle());
                }
                var save = new ProgressionSave(pose, progression, health, ammo, shots, generation, reserveAmmo, flags, enemy);
                return powered <= 1 && save.IsValid ? save : null;
            }
        }
    }
}

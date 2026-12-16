using System;
using System.IO;
using System.Security.Cryptography;
using NUnit.Framework;

namespace BlackwoodHouse.Tests
{
    public sealed class ProgressionTests
    {
        [Test]
        public void FullInventoryRejectsPickupWithoutMarkingItCollected()
        {
            var progression = new FuseProgression();
            var inventory = progression.Inventory;
            for (int id = 1; id <= 6; id++)
                Assert.That(inventory.TryCollect((PickupId)id), Is.True);

            Assert.That(inventory.Count, Is.EqualTo(6));
            Assert.That(inventory.TryCollect(PickupId.CorridorAmmo), Is.False);
            Assert.That(inventory.IsCollected(PickupId.CorridorAmmo), Is.False);
            Assert.That(progression.TryInstallFuse(), Is.True);
            Assert.That(inventory.TryCollect(PickupId.CorridorAmmo), Is.True);
            Assert.That(inventory.GetSlot(0), Is.EqualTo(ItemKind.Ammunition));
            Assert.That(inventory.TryCollect(PickupId.HallFuse), Is.False);
        }

        [Test]
        public void SelectionIsExplicitAndMedkitOnlyHealsALivingInjuredPlayer()
        {
            var inventory = new InventoryState();
            inventory.TryCollect(PickupId.HallMedkit);
            Assert.That(inventory.SelectedSlot, Is.EqualTo(-1));
            Assert.That(inventory.TryUseMedkit(80, out _), Is.False);
            inventory.Select(0);
            Assert.That(inventory.TryUseMedkit(100, out _), Is.False);
            Assert.That(inventory.TryUseMedkit(0, out _), Is.False);
            Assert.That(inventory.GetSlot(0), Is.EqualTo(ItemKind.Medkit));
            Assert.That(inventory.TryUseMedkit(80, out int health), Is.True);
            Assert.That(health, Is.EqualTo(100));
            Assert.That(inventory.SelectedSlot, Is.EqualTo(-1));
            Assert.That(inventory.IsCollected(PickupId.HallMedkit), Is.True);
        }

        [Test]
        public void RelayRequiresFuseAndConsumesItExactlyOnce()
        {
            var progression = new FuseProgression();
            Assert.That(progression.TryInstallFuse(), Is.False);
            Assert.That(progression.DiningDoorUnlocked, Is.False);
            progression.Inventory.TryCollect(PickupId.HallFuse);
            Assert.That(progression.DiningDoorUnlocked, Is.False);
            Assert.That(progression.TryInstallFuse(), Is.True);
            Assert.That(progression.Powered, Is.True);
            Assert.That(progression.DiningDoorUnlocked, Is.True);
            Assert.That(progression.FuseOwned, Is.False);
            Assert.That(progression.TryInstallFuse(), Is.False);
            Assert.That(progression.Inventory.TryCollect(PickupId.HallFuse), Is.False);
        }

        [Test]
        public void SelectedAmmunitionCanBeBankedWithAFullMagazine()
        {
            var inventory = new InventoryState();
            inventory.TryCollect(PickupId.HallAmmo);
            inventory.Select(0);
            Assert.That(inventory.TryUseAmmunition(), Is.True);
            Assert.That(inventory.Count, Is.Zero);
            Assert.That(inventory.SelectedSlot, Is.EqualTo(-1));
            Assert.That(inventory.IsCollected(PickupId.HallAmmo), Is.True);
        }

        [Test]
        public void AmmunitionBoxesAddReserveWithoutChangingTheMagazine()
        {
            var weapon = new WeaponState(8, 0, 3);
            Assert.That(weapon.AddReserve(8), Is.EqualTo(8));
            Assert.That(weapon.Ammo, Is.EqualTo(8));
            Assert.That(weapon.ReserveAmmo, Is.EqualTo(11));
            Assert.That(weapon.TryFire(0f), Is.True);
            Assert.That(weapon.StartReload(0.1f), Is.True);
            Assert.That(weapon.CompleteReload(1.4f), Is.True);
            Assert.That(weapon.Ammo, Is.EqualTo(8));
            Assert.That(weapon.ReserveAmmo, Is.EqualTo(10));
        }

        [Test]
        public void ReserveIsCappedAtTheSerializableMaximum()
        {
            var weapon = new WeaponState(8, 0, 254);
            Assert.That(weapon.AddReserve(8), Is.EqualTo(1));
            Assert.That(weapon.ReserveAmmo, Is.EqualTo(255));
        }

        [TestCase(false)]
        [TestCase(true)]
        public void SaveRoundTripRestoresPoseResourcesSelectionAndProgression(bool installed)
        {
            WithSave(store =>
            {
                var progression = new FuseProgression();
                progression.Inventory.TryCollect(PickupId.HallFuse);
                progression.Inventory.TryCollect(PickupId.HallMedkit);
                progression.Inventory.Select(1);
                if (installed)
                    progression.TryInstallFuse();
                var original = new ProgressionSave(new PlayerPose(installed ? 8f : 4f, 0.08f, 0.5f, 112f),
                    progression, 70, 3, 2, reserveAmmo: 7);

                Assert.That(store.TryWrite(original, out int generation, out string error), Is.True, error);
                Assert.That(generation, Is.EqualTo(1));
                Assert.That(store.TryWrite(original, out generation, out error), Is.True, error);
                Assert.That(generation, Is.EqualTo(2));
                Assert.That(store.TryRead(out ProgressionSave loaded, out error), Is.True, error);
                Assert.That(loaded.Generation, Is.EqualTo(2));
                Assert.That(loaded.Pose.Room, Is.EqualTo(installed ? "dining" : "hall"));
                Assert.That(loaded.Pose.X, Is.EqualTo(original.Pose.X));
                Assert.That(loaded.Pose.Y, Is.EqualTo(0.08f));
                Assert.That(loaded.Pose.Z, Is.EqualTo(0.5f));
                Assert.That(loaded.Pose.Yaw, Is.EqualTo(112f));
                Assert.That(loaded.Health, Is.EqualTo(70));
                Assert.That(loaded.Ammo, Is.EqualTo(3));
                Assert.That(loaded.ReserveAmmo, Is.EqualTo(7));
                Assert.That(loaded.Shots, Is.EqualTo(2));
                Assert.That(loaded.Progression.Powered, Is.EqualTo(installed));
                Assert.That(loaded.Progression.DiningDoorUnlocked, Is.EqualTo(installed));
                Assert.That(loaded.Progression.FuseOwned, Is.EqualTo(!installed));
                Assert.That(loaded.Progression.Inventory.IsCollected(PickupId.HallFuse), Is.True);
                Assert.That(loaded.Progression.Inventory.GetSlot(1), Is.EqualTo(ItemKind.Medkit));
                Assert.That(loaded.Progression.Inventory.SelectedSlot, Is.EqualTo(1));
            });
        }

        [Test]
        public void SmallNegativeEulerYawDoesNotRejectValidDiningCheckpoint()
        {
            WithSave(store =>
            {
                var progression = new FuseProgression();
                progression.Inventory.TryCollect(PickupId.HallFuse);
                Assert.That(progression.TryInstallFuse(), Is.True);
                progression.Inventory.TryCollect(PickupId.DiningKey);
                var save = new ProgressionSave(new PlayerPose(8.0363846f, 0.03999986f, 2.197763f, -0.00550518f),
                    progression, 40, 8, 3, reserveAmmo: 21);

                Assert.That(store.TryWrite(save, out _, out string error), Is.True, error);
                Assert.That(store.TryRead(out ProgressionSave loaded, out error), Is.True, error);
                Assert.That(loaded.Pose.Yaw, Is.InRange(0f, 360f));
            });
        }

        [Test]
        public void MissingAndCorruptFilesReturnNoSnapshot()
        {
            WithSave(store =>
            {
                Assert.That(store.TryRead(out ProgressionSave loaded, out string error), Is.False);
                Assert.That(loaded, Is.Null);
                Assert.That(error, Does.Contain("No save"));
                var save = new ProgressionSave(new PlayerPose(0f, 0f, 0f, 0f), new FuseProgression(), 100, 8, 0);
                Assert.That(store.TryWrite(save, out _, out error), Is.True, error);
                byte[] data = File.ReadAllBytes(store.FilePath);
                data[12] ^= 1;
                File.WriteAllBytes(store.FilePath, data);
                Assert.That(store.TryRead(out loaded, out error), Is.False);
                Assert.That(loaded, Is.Null);
                Assert.That(error, Does.Contain("corrupt"));
            });
        }

        [Test]
        public void LegacyV1SaveLoadsWithUsableReserve()
        {
            WithSave(store =>
            {
                WriteLegacyV1(store.FilePath);
                Assert.That(store.TryRead(out ProgressionSave loaded, out string error), Is.True, error);
                Assert.That(loaded.Ammo, Is.EqualTo(3));
                Assert.That(loaded.ReserveAmmo, Is.EqualTo(WeaponState.DefaultReserve));
                AssertMigratedChapter(loaded);
                var weapon = new WeaponState(loaded.Ammo, loaded.Shots, loaded.ReserveAmmo);
                Assert.That(weapon.StartReload(0f), Is.True);
            });
        }

        [Test]
        public void InvalidSnapshotCannotOverwriteAValidSave()
        {
            WithSave(store =>
            {
                var progression = new FuseProgression();
                var pose = new PlayerPose(4f, 0f, 0f, 0f);
                Assert.That(store.TryWrite(new ProgressionSave(pose, progression, 60, 5, 0),
                    out _, out string error), Is.True, error);
                Assert.That(store.TryWrite(new ProgressionSave(pose, progression, 101, 5, 0),
                    out _, out error), Is.False);
                progression.Inventory.TryCollect(PickupId.DiningKey);
                Assert.That(store.TryWrite(new ProgressionSave(pose, progression, 60, 5, 0),
                    out _, out error), Is.False);
                Assert.That(store.TryRead(out ProgressionSave loaded, out error), Is.True, error);
                Assert.That(loaded.Health, Is.EqualTo(60));
                Assert.That(loaded.Generation, Is.EqualTo(1));
            });
        }

        [Test]
        public void VersionTwoDoorwayCheckpointUsesLegacyRoomCode()
        {
            WithSave(store =>
            {
                WriteVersionTwoDoorway(store.FilePath);
                Assert.That(store.TryRead(out ProgressionSave loaded, out string error), Is.True, error);
                Assert.That(loaded.Progression.DiningDoorUnlocked, Is.True);
                Assert.That(loaded.ReserveAmmo, Is.EqualTo(7));
                AssertMigratedChapter(loaded);
            });
        }

        [Test]
        public void VersionThreeSafeRoomCheckpointRetainsTheKeyRouteAndStoredReserve()
        {
            WithSave(store =>
            {
                Directory.CreateDirectory(Path.GetDirectoryName(store.FilePath));
                // BHW1 v3 checkpoint, safe room at (6.5, .08, 16.25), generation 9, consumed key.
                File.WriteAllBytes(store.FilePath, Convert.FromBase64String(
                    "QkhXMQMAAAAJAAAAAADQQArXoz0AAIJBAAC0QgZGAwsBAgAAAAb/AAAAAAAAidzii+ztxhInLpRDmh+yByiSCa9Qileuzu67m0JSAgg="));
                Assert.That(store.TryRead(out ProgressionSave loaded, out string error), Is.True, error);
                Assert.That(loaded.Pose.Room, Is.EqualTo("safe_room"));
                Assert.That(loaded.Progression.SafeRoomUnlocked, Is.True);
                Assert.That(loaded.ReserveAmmo, Is.EqualTo(11));
                Assert.That(loaded.Generation, Is.EqualTo(9));
                AssertMigratedChapter(loaded);
            });
        }

        private static void AssertMigratedChapter(ProgressionSave loaded)
        {
            var flags = typeof(ProgressionSave).GetProperty("ChapterFlags");
            var enemy = typeof(ProgressionSave).GetProperty("Enemy");
            Assert.That(flags, Is.Not.Null, "Legacy saves need an empty chapter state.");
            Assert.That(enemy, Is.Not.Null, "Legacy saves need a baseline steward.");
            Assert.That(flags.GetValue(loaded).ToString(), Is.EqualTo("None"));
            object snapshot = enemy.GetValue(loaded);
            Assert.That(snapshot.GetType().GetProperty("Health").GetValue(snapshot), Is.EqualTo(90));
            Assert.That(snapshot.GetType().GetProperty("Mode").GetValue(snapshot).ToString(), Is.EqualTo("Patrol"));
        }

        [Test]
        public void ZeroHealthCheckpointIsRejected()
        {
            WithSave(store =>
            {
                var save = new ProgressionSave(new PlayerPose(4f, 0f, 0f, 0f), new FuseProgression(), 0, 8, 0);
                Assert.That(store.TryWrite(save, out _, out _), Is.False);
                Assert.That(store.TryRead(out ProgressionSave loaded, out _), Is.False);
                Assert.That(loaded, Is.Null);
            });
        }

        [Test]
        public void MissingExplicitSaveDirectoryDoesNotFallBackToTheDefault()
        {
            Assert.That(ProgressionSaveStore.ResolveDirectory(Array.Empty<string>(), "profile"),
                Is.EqualTo(Path.Combine("profile", "BlackwoodSaves")));
            Assert.That(ProgressionSaveStore.ResolveDirectory(new[] { "-blackwood-save-dir", "isolated" }, "profile"),
                Is.EqualTo("isolated"));
            Assert.Throws<ArgumentException>(() =>
                ProgressionSaveStore.ResolveDirectory(new[] { "-blackwood-save-dir", "-another-flag" }, "profile"));
        }

        [Test]
        public void PauseAndInventoryBothBlockGameplayAndEscapeClosesTheActiveMenu()
        {
            var menu = new GameplayMenuState();
            Assert.That(menu.BlocksGameplay, Is.False);
            menu.Escape();
            Assert.That(menu.Paused, Is.True);
            Assert.That(menu.BlocksGameplay, Is.True);
            menu.ToggleInventory();
            Assert.That(menu.InventoryOpen, Is.False);
            menu.Escape();
            menu.ToggleInventory();
            Assert.That(menu.InventoryOpen, Is.True);
            Assert.That(menu.BlocksGameplay, Is.True);
            menu.Escape();
            Assert.That(menu.BlocksGameplay, Is.False);
            Assert.That(menu.Paused, Is.False);
        }

        [Test]
        public void RestoredMagazineRetainsRealShotCountAndResumesStandardReload()
        {
            var weapon = new WeaponState(3, 9, 5);
            Assert.That(weapon.TryFire(0f), Is.True);
            Assert.That(weapon.Ammo, Is.EqualTo(2));
            Assert.That(weapon.Shots, Is.EqualTo(10));
            Assert.That(weapon.TryFire(0.1f), Is.False);
            Assert.That(weapon.StartReload(0.1f), Is.True);
            Assert.That(weapon.CompleteReload(0.5f), Is.False);
            Assert.That(weapon.CompleteReload(1.4f), Is.True);
            Assert.That(weapon.Ammo, Is.EqualTo(7));
            Assert.That(weapon.ReserveAmmo, Is.EqualTo(0));
            Assert.That(weapon.Shots, Is.EqualTo(10));
        }

        [Test]
        public void SafeRoomKeyUnlockPersistsThroughConsumptionAndSave()
        {
            WithSave(store =>
            {
                var progression = new FuseProgression();
                progression.Inventory.TryCollect(PickupId.HallFuse);
                Assert.That(progression.TryInstallFuse(), Is.True);
                progression.Inventory.TryCollect(PickupId.DiningKey);
                Assert.That(progression.SafeRoomUnlocked, Is.False);
                Assert.That(progression.TryUnlockSafeRoom(), Is.True);
                Assert.That(progression.SafeRoomUnlocked, Is.True);
                Assert.That(progression.Inventory.Contains(ItemKind.Key), Is.False);
                Assert.That(progression.TryUnlockSafeRoom(), Is.False);
                var save = new ProgressionSave(new PlayerPose(6.5f, 0f, 16.25f, 0f), progression, 100, 8, 0, reserveAmmo: 16);
                Assert.That(store.TryWrite(save, out _, out string error), Is.True, error);
                Assert.That(store.TryRead(out ProgressionSave loaded, out error), Is.True, error);
                Assert.That(loaded.Pose.Room, Is.EqualTo("safe_room"));
                Assert.That(loaded.Progression.SafeRoomUnlocked, Is.True);
                Assert.That(loaded.Progression.Inventory.Contains(ItemKind.Key), Is.False);
            });
        }

        [TestCase(-9.5f, 3f, 2f, "study")]
        [TestCase(0f, 0f, 16f, "storage_room")]
        public void ExpandedRoomsAcceptFloorLevelCheckpoints(float x, float y, float z, string expectedRoom)
        {
            WithSave(store =>
            {
                var progression = new FuseProgression();
                progression.Inventory.TryCollect(PickupId.HallFuse);
                progression.TryInstallFuse();
                var save = new ProgressionSave(new PlayerPose(x, y, z, 0f), progression, 100, 8, 0);
                Assert.That(store.TryWrite(save, out _, out string error), Is.True, error);
                Assert.That(store.TryRead(out ProgressionSave loaded, out error), Is.True, error);
                Assert.That(loaded.Pose.Room, Is.EqualTo(expectedRoom));
            });
        }

        [Test]
        public void DefaultReserveEventuallyRejectsAnotherReload()
        {
            var weapon = new WeaponState(0, 0);
            float now = 0f;
            for (int reload = 0; reload < 2; reload++)
            {
                Assert.That(weapon.StartReload(now), Is.True);
                now += 1.3f;
                Assert.That(weapon.CompleteReload(now), Is.True);
                for (int shot = 0; shot < 8; shot++)
                {
                    now += 0.22f;
                    Assert.That(weapon.TryFire(now), Is.True);
                }
            }
            Assert.That(weapon.StartReload(now), Is.False);
        }

        [Test]
        public void ReloadTransfersOnlyTheRemainingReserve()
        {
            var weapon = new WeaponState(0, 0, 3);
            Assert.That(weapon.StartReload(0f), Is.True);
            Assert.That(weapon.CompleteReload(1.3f), Is.True);
            Assert.That(weapon.Ammo, Is.EqualTo(3));
            Assert.That(weapon.ReserveAmmo, Is.EqualTo(0));
            Assert.That(weapon.StartReload(1.4f), Is.False);
        }

        private static void WriteVersionTwoDoorway(string path)
        {
            Directory.CreateDirectory(Path.GetDirectoryName(path));
            using (var stream = new MemoryStream())
            using (var writer = new BinaryWriter(stream))
            {
                writer.Write(0x31574842);
                writer.Write(2);
                writer.Write(1);
                writer.Write(6.03f);
                writer.Write(0.08f);
                writer.Write(0f);
                writer.Write(0f);
                writer.Write((byte)1);
                writer.Write((byte)70);
                writer.Write((byte)3);
                writer.Write((byte)7);
                writer.Write(true);
                writer.Write(2);
                writer.Write((byte)2);
                writer.Write((sbyte)-1);
                for (int i = 0; i < InventoryState.Capacity; i++)
                    writer.Write((byte)0);
                byte[] payload = stream.ToArray();
                Assert.That(payload.Length, Is.EqualTo(45));
                using (var sha = SHA256.Create())
                using (var output = File.Create(path))
                {
                    output.Write(payload, 0, payload.Length);
                    byte[] hash = sha.ComputeHash(payload);
                    output.Write(hash, 0, hash.Length);
                }
            }
        }

        private static void WriteLegacyV1(string path)
        {
            Directory.CreateDirectory(Path.GetDirectoryName(path));
            using (var stream = new MemoryStream())
            using (var writer = new BinaryWriter(stream))
            {
                writer.Write(0x31574842);
                writer.Write(1);
                writer.Write(1);
                writer.Write(4f);
                writer.Write(0.08f);
                writer.Write(0.5f);
                writer.Write(0f);
                writer.Write((byte)1);
                writer.Write((byte)70);
                writer.Write((byte)3);
                writer.Write(false);
                writer.Write(2);
                writer.Write((byte)0);
                writer.Write((sbyte)-1);
                for (int i = 0; i < InventoryState.Capacity; i++)
                    writer.Write((byte)0);
                byte[] payload = stream.ToArray();
                Assert.That(payload.Length, Is.EqualTo(44));
                using (var sha = SHA256.Create())
                using (var output = File.Create(path))
                {
                    output.Write(payload, 0, payload.Length);
                    byte[] hash = sha.ComputeHash(payload);
                    output.Write(hash, 0, hash.Length);
                }
            }
        }

        private static void WithSave(Action<ProgressionSaveStore> test)
        {
            string directory = Path.Combine(Path.GetTempPath(), "blackwood-test-" + Guid.NewGuid().ToString("N"));
            try
            {
                test(new ProgressionSaveStore(directory));
            }
            finally
            {
                if (Directory.Exists(directory))
                    Directory.Delete(directory, true);
            }
        }
    }
}

using System;
using System.IO;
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
        public void SelectedAmmunitionIsKeptWhenMagazineIsFull()
        {
            var inventory = new InventoryState();
            inventory.TryCollect(PickupId.HallAmmo);
            inventory.Select(0);
            Assert.That(inventory.TryUseAmmunition(8), Is.False);
            Assert.That(inventory.TryUseAmmunition(2), Is.True);
            Assert.That(inventory.Count, Is.Zero);
            Assert.That(inventory.SelectedSlot, Is.EqualTo(-1));
            Assert.That(inventory.IsCollected(PickupId.HallAmmo), Is.True);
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
                    progression, 70, 3, 2);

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
            var weapon = new WeaponState(3, 9);
            Assert.That(weapon.TryFire(0f), Is.True);
            Assert.That(weapon.Ammo, Is.EqualTo(2));
            Assert.That(weapon.Shots, Is.EqualTo(10));
            Assert.That(weapon.TryFire(0.1f), Is.False);
            Assert.That(weapon.StartReload(0.1f), Is.True);
            Assert.That(weapon.CompleteReload(0.5f), Is.False);
            Assert.That(weapon.CompleteReload(1.4f), Is.True);
            Assert.That(weapon.Ammo, Is.EqualTo(8));
            Assert.That(weapon.Shots, Is.EqualTo(10));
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

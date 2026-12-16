using System;
using System.IO;
using System.Reflection;
using NUnit.Framework;
using UnityEngine;
using UnityEngine.InputSystem;
using UnityEngine.InputSystem.Controls;
using UnityEngine.SceneManagement;
using UnityEngine.TestTools;

namespace BlackwoodHouse.Tests
{
    public sealed class OpeningChapterPlayTests : InputTestFixture
    {
        [UnityTest]
        public System.Collections.IEnumerator ChapterSurvivesClockSkipDeathRetryAndContinue()
        {
            string saveDirectory = SaveDirectory();
            Assert.That(saveDirectory, Is.Not.Null.And.Not.Empty,
                "Run PlayMode tests with an isolated -blackwood-save-dir");
            if (Directory.Exists(saveDirectory))
                Directory.Delete(saveDirectory, true);

            Time.timeScale = 1f;
            BlackwoodAudio.SetPaused(false);
            Keyboard keyboard = InputSystem.AddDevice<Keyboard>();
            yield return SceneManager.LoadSceneAsync("VisualSlice", LoadSceneMode.Single);
            yield return WaitFor(() => MainMenuController.Active != null && MainMenuController.Active.MainMenuOpen,
                "title after scene load");
            yield return Tap(keyboard.enterKey);
            yield return WaitFor(() => MainMenuController.Active != null && !MainMenuController.Active.MainMenuOpen,
                "New Game");

            var progression = UnityEngine.Object.FindAnyObjectByType<ProgressionController>();
            var combat = UnityEngine.Object.FindAnyObjectByType<PlayerCombat>();
            var motor = UnityEngine.Object.FindAnyObjectByType<ThirdPersonMotor>();
            var chapter = UnityEngine.Object.FindAnyObjectByType<OpeningChapterController>();
            var enemy = UnityEngine.Object.FindAnyObjectByType<EnemyController>();
            Assert.That(progression, Is.Not.Null);
            Assert.That(combat, Is.Not.Null);
            Assert.That(motor, Is.Not.Null);
            Assert.That(chapter, Is.Not.Null);
            Assert.That(enemy, Is.Not.Null);

            Assert.That(progression.Progression.Inventory.TryCollect(PickupId.HallFuse), Is.True);
            Assert.That(progression.Progression.TryInstallFuse(), Is.True);
            chapter.State.ReadRegister(true);
            chapter.State.ReadLedger();
            Assert.That(chapter.State.TryOpenServiceRoute(true), Is.True);
            enemy.BeginInvestigation();
            typeof(ProgressionController).GetMethod("ApplyWorldState", BindingFlags.Instance | BindingFlags.NonPublic)
                .Invoke(progression, null);
            Assert.That(progression.SafeRoomAccessible, Is.True);

            typeof(ThirdPersonMotor).GetMethod("RestorePose", BindingFlags.Instance | BindingFlags.NonPublic)
                .Invoke(motor, new object[] { new Vector3(6f, 0.08f, 16f), 0f });
            Physics.SyncTransforms();
            yield return WaitFor(() => progression.ClockPlaying && progression.SaveGeneration > 0,
                "automatic safe-room checkpoint and clock");
            yield return Tap(keyboard.eKey);
            yield return WaitFor(() => chapter.State.ClockAnswered && !progression.ClockPlaying,
                "clock skip and saved answer");

            int savedGeneration = progression.SaveGeneration;
            OpeningChapterFlags savedFlags = progression.ChapterFlags;
            int savedHealth = combat.Vitality.Health;
            int savedAmmo = combat.Weapon.Ammo;
            int savedReserve = combat.Weapon.ReserveAmmo;
            int savedEnemyHealth = enemy.Vitality.Health;
            int savedEnemyStep = enemy.InvestigationStep;
            Assert.That(savedFlags, Is.EqualTo(OpeningChapterFlags.RegisterRead | OpeningChapterFlags.LedgerRead
                | OpeningChapterFlags.ServiceRouteOpen | OpeningChapterFlags.ClockAnswered));
            string saveFile = Path.Combine(saveDirectory, "progression.sav");
            Assert.That(File.Exists(saveFile), Is.True);
            Assert.That(BitConverter.ToInt32(File.ReadAllBytes(saveFile), 4), Is.EqualTo(4));

            yield return null;
            yield return null;
            combat.TakeDamage(InventoryState.MaximumHealth);
            Assert.That(combat.Vitality.IsDead, Is.True);
            yield return WaitFor(() => MainMenuController.Active.DeathScreenOpen, "death screen");
            yield return Tap(keyboard.rKey);
            yield return WaitFor(() => !MainMenuController.Active.DeathScreenOpen
                && !MainMenuController.Active.MainMenuOpen && combat.Vitality.Health > 0, "checkpoint retry");
            AssertChapterRestore(progression, combat, chapter, enemy, savedGeneration, savedFlags,
                savedHealth, savedAmmo, savedReserve, savedEnemyHealth, savedEnemyStep);

            MainMenuController.Active.ReturnToMenu();
            yield return WaitFor(() => MainMenuController.Active.MainMenuOpen, "title after retry");
            Assert.That(MainMenuController.Active.CanContinue, Is.True);
            var model = (MainMenuModel)typeof(MainMenuController).GetField("model", BindingFlags.Instance | BindingFlags.NonPublic)
                .GetValue(MainMenuController.Active);
            model.Select(1);
            yield return Tap(keyboard.enterKey);
            yield return WaitFor(() => !MainMenuController.Active.MainMenuOpen, "Continue");
            AssertChapterRestore(progression, combat, chapter, enemy, savedGeneration, savedFlags,
                savedHealth, savedAmmo, savedReserve, savedEnemyHealth, savedEnemyStep);
            TestContext.Out.WriteLine($"Chapter retry/Continue verified: flags={savedFlags}; generation={savedGeneration}; save={saveFile}");
        }

        [UnityTearDown]
        public System.Collections.IEnumerator TeardownScene()
        {
            Time.timeScale = 1f;
            BlackwoodAudio.SetPaused(false);
            Scene empty = SceneManager.CreateScene("ChapterPlayTeardown");
            SceneManager.SetActiveScene(empty);
            Scene visual = SceneManager.GetSceneByName("VisualSlice");
            if (visual.IsValid() && visual.isLoaded)
                yield return SceneManager.UnloadSceneAsync(visual);
        }

        private static void AssertChapterRestore(ProgressionController progression, PlayerCombat combat,
            OpeningChapterController chapter, EnemyController enemy, int generation, OpeningChapterFlags flags,
            int health, int ammo, int reserve, int enemyHealth, int enemyStep)
        {
            Assert.That(progression.SaveGeneration, Is.EqualTo(generation));
            Assert.That(progression.ChapterFlags, Is.EqualTo(flags));
            Assert.That(chapter.State.ClockAnswered, Is.True);
            Assert.That(progression.ClockPlaying, Is.False);
            Assert.That(combat.Vitality.Health, Is.EqualTo(health));
            Assert.That(combat.Weapon.Ammo, Is.EqualTo(ammo));
            Assert.That(combat.Weapon.ReserveAmmo, Is.EqualTo(reserve));
            Assert.That(enemy.Vitality.Health, Is.EqualTo(enemyHealth));
            Assert.That(enemy.InvestigationStep, Is.EqualTo(enemyStep));
            Vector3 position = progression.transform.position;
            Assert.That(new PlayerPose(position.x, position.y, position.z, 0f).Room, Is.EqualTo("safe_room"));
            Assert.That(position.x, Is.EqualTo(6f).Within(0.2f));
            Assert.That(position.z, Is.EqualTo(16f).Within(0.2f));
        }

        private System.Collections.IEnumerator Tap(ButtonControl control)
        {
            Press(control);
            yield return null;
            Release(control);
            yield return null;
        }

        private static System.Collections.IEnumerator WaitFor(Func<bool> condition, string description)
        {
            float deadline = Time.realtimeSinceStartup + 15f;
            while (!condition())
            {
                if (Time.realtimeSinceStartup >= deadline)
                    Assert.Fail("Timed out waiting for " + description);
                yield return null;
            }
        }

        private static string SaveDirectory()
        {
            string[] args = Environment.GetCommandLineArgs();
            int index = Array.IndexOf(args, "-blackwood-save-dir");
            return index >= 0 && index + 1 < args.Length ? args[index + 1] : null;
        }
    }
}

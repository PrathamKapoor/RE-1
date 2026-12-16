using System;
using System.IO;
using System.Reflection;
using NUnit.Framework;
using UnityEngine;
using Object = UnityEngine.Object;

namespace BlackwoodHouse.Tests
{
    public sealed class OpeningChapterTests
    {
        // Reflection lets the RED suite run against the previous runtime assembly.
        private static Type RuntimeType(string name)
        {
            Type type = typeof(ProgressionSave).Assembly.GetType("BlackwoodHouse." + name);
            Assert.That(type, Is.Not.Null, name + " must be present in gameplay");
            return type;
        }

        private static object Read(object target, string property)
        {
            PropertyInfo info = target.GetType().GetProperty(property);
            Assert.That(info, Is.Not.Null, property);
            return info.GetValue(target);
        }

        private static object Call(object target, string method, params object[] args)
        {
            MethodInfo info = target.GetType().GetMethod(method);
            Assert.That(info, Is.Not.Null, method);
            return info.Invoke(target, args);
        }

        private static FuseProgression Powered()
        {
            var fuses = new FuseProgression();
            fuses.Inventory.TryCollect(PickupId.HallFuse);
            Assert.That(fuses.TryInstallFuse(), Is.True);
            return fuses;
        }

        [Test]
        public void RegisterIsOptionalButLineRequiresLedgerAndPower()
        {
            object chapter = Activator.CreateInstance(RuntimeType("OpeningChapterState"));
            var fuses = Powered();
            Assert.That(Call(chapter, "TryOpenServiceRoute", fuses.Powered), Is.False);
            Assert.That(Call(chapter, "TryStartClock"), Is.False);
            Call(chapter, "ReadLedger");
            Assert.That(Call(chapter, "TryOpenServiceRoute", false), Is.False);
            Assert.That(Call(chapter, "TryOpenServiceRoute", fuses.Powered), Is.True);
            Assert.That(Read(chapter, "Flags").ToString(), Is.EqualTo("LedgerRead, ServiceRouteOpen"));
            Assert.That(Call(chapter, "TryOpenServiceRoute", fuses.Powered), Is.False);
        }

        [TestCase(false)]
        [TestCase(true)]
        public void EitherRouteIndependentlyAllowsSafeRoomCheckpoint(bool useKey)
        {
            var fuses = Powered();
            int flags = useKey ? 0 : 6;
            if (useKey)
            {
                fuses.Inventory.TryCollect(PickupId.DiningKey);
                Assert.That(fuses.TryUnlockSafeRoom(), Is.True);
            }
            var pose = new PlayerPose(6f, 0.08f, 16f, 20f);
            InStore(store =>
            {
                var save = NewSave(pose, fuses, flags, EnemySnapshot(0, false, "Dead", new Vector3(8.2f, 0.08f, 6.5f), 0));
                Assert.That(store.TryWrite(save, out _, out string error), Is.True, error);
                Assert.That(store.TryRead(out var restored, out error), Is.True, error);
                Assert.That(restored.Pose.Room, Is.EqualTo("safe_room"));
                Assert.That(restored.Progression.SafeRoomUnlocked, Is.EqualTo(useKey));
                Assert.That(Read(restored, "SafeRoomAccessible"), Is.True);
            });
        }

        [Test]
        public void V4PreservesEnemyAndRejectsInvalidSnapshotsWithoutReplacingSave()
        {
            var position = new Vector3(0.2f, 0.08f, 10f);
            var pose = new PlayerPose(0f, 0.08f, 0f, 0f);
            var fuses = Powered();
            InStore(store =>
            {
                var save = NewSave(pose, fuses, 6, EnemySnapshot(37, true, "Investigate", position, 5));
                Assert.That(store.TryWrite(save, out _, out string error), Is.True, error);
                byte[] original = File.ReadAllBytes(store.FilePath);
                Assert.That(BitConverter.ToInt32(original, 4), Is.EqualTo(4));
                Assert.That(store.TryRead(out var loaded, out error), Is.True, error);
                object enemy = Read(loaded, "Enemy");
                Assert.That(Read(enemy, "Health"), Is.EqualTo(37));
                Assert.That(Read(enemy, "Alive"), Is.True);
                Assert.That(Read(enemy, "Position"), Is.EqualTo(position));
                Assert.That(Read(enemy, "Yaw"), Is.EqualTo(120f));
                Assert.That(Read(enemy, "Mode").ToString(), Is.EqualTo("Investigate"));
                Assert.That(Read(enemy, "InvestigationStep"), Is.EqualTo(5));
                Assert.That(loaded.ReserveAmmo, Is.EqualTo(7));
                var invalidPosition = EnemySnapshot(37, true, "Investigate", new Vector3(50f, 0f, 10f), 5);
                Assert.That(store.TryWrite(NewSave(pose, fuses, 6, invalidPosition), out _, out _), Is.False);
                Assert.That(store.TryWrite(NewSave(pose, fuses, 8, enemy), out _, out _), Is.False);
                Assert.That(File.ReadAllBytes(store.FilePath), Is.EqualTo(original));
            });
        }

        [Test]
        public void DeadStewardRestoresWithoutCollisionOrInvestigation()
        {
            var root = new GameObject("Steward");
            try
            {
                var enemy = root.AddComponent<EnemyController>();
                var position = new Vector3(8.2f, 0.08f, 5f);
                Call(enemy, "RestoreSnapshot", EnemySnapshot(0, false, "Dead", position, 0));
                Call(enemy, "BeginInvestigation");
                Assert.That(enemy.CurrentState, Is.EqualTo("dead"));
                Assert.That(enemy.Vitality.IsDead, Is.True);
                Assert.That(root.GetComponent<CharacterController>().enabled, Is.False);
                Assert.That(root.transform.position, Is.EqualTo(position));
            }
            finally
            {
                Object.DestroyImmediate(root);
            }
        }

        [Test]
        public void ServiceBellInvestigationLeavesEscapeLaneOpen()
        {
            var method = typeof(BlackwoodHouse.Editor.VisualSliceBuilder).GetMethod(
                "CreateStewardInvestigationRoute", BindingFlags.Static | BindingFlags.NonPublic);
            Assert.That(method, Is.Not.Null);
            var route = (Vector3[])method.Invoke(null, null);
            Vector3 finish = route[route.Length - 1];
            Assert.That(route, Has.Length.EqualTo(9));
            Assert.That(finish.z, Is.LessThan(15f), "The steward must stop near the storage entrance, not beside line III");
            Assert.That(Vector3.Distance(finish, new Vector3(-1.9f, 0f, 16.4f)), Is.GreaterThan(2.5f),
                "The investigation must leave the player room to escape toward the safe-room gate");
        }

        [TestCase("complete", true)]
        [TestCase("skip", true)]
        [TestCase("cancel", false)]
        public void ClockOnlyPersistsCompletionOrExplicitSkip(string action, bool answered)
        {
            object chapter = Activator.CreateInstance(RuntimeType("OpeningChapterState"));
            Call(chapter, "ReadLedger");
            Call(chapter, "TryOpenServiceRoute", true);
            Assert.That(Call(chapter, "TryStartClock"), Is.True);
            Assert.That(Read(chapter, "Flags").ToString(), Does.Not.Contain("ClockAnswered"));
            Call(chapter, "TickClock", 0f, false);
            Call(chapter, "TickClock", 4f, false);
            Assert.That(Read(chapter, "ClockPlaying"), Is.True);
            if (action == "cancel")
                Call(chapter, "CancelClock");
            else
                Call(chapter, "TickClock", action == "complete" ? 4f : 0f, action == "skip");
            Assert.That(Read(chapter, "ClockPlaying"), Is.False);
            Assert.That(Read(chapter, "Flags").ToString().Contains("ClockAnswered"), Is.EqualTo(answered));
            Assert.That(Call(chapter, "TryStartClock"), Is.EqualTo(!answered));
        }

        [TestCase(false, true, true, true)]
        [TestCase(true, true, false, true)]
        [TestCase(true, true, true, false)]
        [TestCase(true, false, true, false)]
        public void CompletedRelayDoesNotSuppressPoweredRegister(bool powered, bool nearRelay,
            bool nearRegister, bool expectedRelayPriority)
        {
            var method = typeof(ProgressionController).GetMethod("RelayHasPriority",
                BindingFlags.Static | BindingFlags.NonPublic);
            Assert.That(method, Is.Not.Null, "Relay priority policy is required");
            Assert.That(method.Invoke(null, new object[] { powered, nearRelay, nearRegister }),
                Is.EqualTo(expectedRelayPriority));
        }

        private static ProgressionSave NewSave(PlayerPose pose, FuseProgression fuses, int flags, object enemy)
        {
            object chapterFlags = Enum.ToObject(RuntimeType("OpeningChapterFlags"), flags);
            return (ProgressionSave)Activator.CreateInstance(typeof(ProgressionSave),
                pose, fuses, 70, 3, 2, 0, 7, chapterFlags, enemy);
        }

        private static object EnemySnapshot(int health, bool alive, string mode, Vector3 position, int step)
        {
            object enemyMode = Enum.Parse(RuntimeType("StewardMode"), mode);
            return Activator.CreateInstance(RuntimeType("StewardSnapshot"), health, alive, position, 120f, enemyMode, step, 0f);
        }

        private static void InStore(Action<ProgressionSaveStore> test)
        {
            string directory = Path.Combine(Path.GetTempPath(), "blackwood-chapter-" + Guid.NewGuid());
            try { test(new ProgressionSaveStore(directory)); }
            finally
            {
                if (Directory.Exists(directory))
                    Directory.Delete(directory, true);
            }
        }
    }
}

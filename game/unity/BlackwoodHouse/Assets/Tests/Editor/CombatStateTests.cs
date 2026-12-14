using NUnit.Framework;

namespace BlackwoodHouse.Tests
{
    public sealed class CombatStateTests
    {
        [Test]
        public void FireConsumesOneChargeAndIncrementsShots()
        {
            var weapon = new WeaponState(8);
            Assert.IsTrue(weapon.TryFire(1f));
            Assert.AreEqual(7, weapon.Ammo);
            Assert.AreEqual(1, weapon.Shots);
        }

        [Test]
        public void CooldownRejectsImmediateSecondShot()
        {
            var weapon = new WeaponState(8);
            weapon.TryFire(1f);
            Assert.IsFalse(weapon.TryFire(1.1f));
            Assert.AreEqual(7, weapon.Ammo);
            Assert.IsTrue(weapon.TryFire(1.22f));
            Assert.AreEqual(6, weapon.Ammo);
        }

        [Test]
        public void EmptyWeaponRejectsShot()
        {
            var weapon = new WeaponState(0);
            Assert.IsFalse(weapon.TryFire(1f));
            Assert.AreEqual(0, weapon.Shots);
        }

        [Test]
        public void FullWeaponDoesNotReload()
        {
            var weapon = new WeaponState(8);
            Assert.IsFalse(weapon.StartReload(1f));
        }

        [Test]
        public void ReloadRestoresChargesOnlyAfterDuration()
        {
            var weapon = new WeaponState(8);
            weapon.TryFire(1f);
            Assert.IsTrue(weapon.StartReload(2f));
            Assert.IsFalse(weapon.TryFire(2.1f));
            Assert.IsFalse(weapon.CompleteReload(3f));
            Assert.IsTrue(weapon.CompleteReload(3.3f));
            Assert.AreEqual(8, weapon.Ammo);
            Assert.IsFalse(weapon.IsReloading);
        }

        [Test]
        public void DamageIsClampedAtZeroAndLethalOnlyOnce()
        {
            var health = new DamageableState(90);
            Assert.IsTrue(health.ApplyDamage(30, 1f));
            Assert.IsTrue(health.ApplyDamage(30, 2f));
            Assert.IsTrue(health.ApplyDamage(30, 3f));
            Assert.AreEqual(0, health.Health);
            Assert.IsTrue(health.IsDead);
            Assert.IsFalse(health.ApplyDamage(30, 4f));
            Assert.AreEqual(3f, health.LastDamageTime, 0.001f);
        }

        [Test]
        public void DamageRejectsNonPositiveAmount()
        {
            var health = new DamageableState(90);
            Assert.IsFalse(health.ApplyDamage(0, 1f));
            Assert.AreEqual(90, health.Health);
        }

        [Test]
        public void AimFovInterpolates()
        {
            Assert.AreEqual(51.5f, ThirdPersonCameraRig.ResolveAimFov(58f, 45f, 0.5f), 0.001f);
        }

        [Test]
        public void AimTransitionMovesTowardTargetWithoutOvershoot()
        {
            Assert.Greater(ThirdPersonCameraRig.ResolveAimWeight(true, 0f, 0.1f, 8f), 0f);
            Assert.AreEqual(0f, ThirdPersonCameraRig.ResolveAimWeight(false, 0.8f, 0.1f, 8f), 0.001f);
            Assert.AreEqual(1f, ThirdPersonCameraRig.ResolveAimWeight(true, 0.8f, 0.1f, 8f), 0.001f);
        }
    }
}

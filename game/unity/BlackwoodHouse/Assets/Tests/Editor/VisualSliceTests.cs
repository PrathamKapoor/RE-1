using System;
using BlackwoodHouse.Editor;
using NUnit.Framework;
using UnityEngine;

namespace BlackwoodHouse.Tests
{
    public sealed class VisualSliceTests
    {
        [Test]
        public void DoorwayLeavesTwoPiersAndOpenPassage()
        {
            var parts = ArchitecturalWall.WithDoorway(12f, 5f, 0.2f, 2.4f, 2.8f);
            Assert.AreEqual(3, parts.Count);
            Assert.AreEqual(4.8f, parts[0].Size.x, 0.001f);
            Assert.AreEqual(4.8f, parts[1].Size.x, 0.001f);
            Assert.AreEqual(2.4f, parts[2].Size.x, 0.001f);
            Assert.AreEqual(2.2f, parts[2].Size.y, 0.001f);
            Assert.Less(parts[0].Center.x, -1.2f);
            Assert.Greater(parts[1].Center.x, 1.2f);
            Assert.Greater(parts[2].Center.y, 2.8f);
        }

        [Test]
        public void DoorwayRejectsOpeningWiderThanWall()
        {
            Assert.Throws<ArgumentException>(() => ArchitecturalWall.WithDoorway(2f, 3f, 0.2f, 2.4f, 2.8f));
        }

        [Test]
        public void MovementUsesCameraYawWithoutCameraPitch()
        {
            Vector3 direction = ThirdPersonMotor.CameraRelativeDirection(new Vector2(0f, 1f), 90f);
            Assert.AreEqual(1f, direction.x, 0.001f);
            Assert.AreEqual(0f, direction.y, 0.001f);
            Assert.AreEqual(0f, direction.z, 0.001f);
        }

        [Test]
        public void DiagonalMovementIsNormalized()
        {
            Vector3 direction = ThirdPersonMotor.CameraRelativeDirection(Vector2.one, 0f);
            Assert.AreEqual(1f, direction.magnitude, 0.001f);
        }

        [Test]
        public void ObstructedCameraStopsBeforeWall()
        {
            Assert.AreEqual(1.75f, ThirdPersonCameraRig.ResolveBoomDistance(3f, 2f, 0.25f), 0.001f);
        }

        [Test]
        public void UnobstructedCameraUsesDesiredDistance()
        {
            Assert.AreEqual(3f, ThirdPersonCameraRig.ResolveBoomDistance(3f, null, 0.25f), 0.001f);
        }

        [Test]
        public void CameraNeverForcesTravelIntoZeroClearanceWall()
        {
            Assert.AreEqual(0f, ThirdPersonCameraRig.ResolveBoomDistance(0.55f, 0.04f, 0.08f), 0.001f);
        }
    }
}

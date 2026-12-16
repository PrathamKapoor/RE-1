using System;
using System.Reflection;
using NUnit.Framework;
using UnityEngine;

namespace BlackwoodHouse.Tests
{
    public sealed class BlackwoodAudioTests
    {
        [TestCase("room_tone")]
        [TestCase("storm_landing")]
        [TestCase("step_wood")]
        [TestCase("step_rug")]
        [TestCase("relay")]
        [TestCase("service_bell")]
        [TestCase("steward_cue")]
        [TestCase("ui_confirm")]
        [TestCase("door_unlock")]
        [TestCase("pickup")]
        [TestCase("clock_answer")]
        public void OriginalClipsAreMonoAndLoadable(string name)
        {
            AudioClip clip = Resources.Load<AudioClip>("Audio/" + name);
            Assert.That(clip, Is.Not.Null, name);
            Assert.That(clip.channels, Is.EqualTo(1), name);
            Assert.That(clip.length, Is.GreaterThan(0f), name);
        }

        [TestCase("hall", 3.2f, 0.55f)]
        [TestCase("hall", 0.4f, 0.12f)]
        [TestCase("study", 3.0f, 0.04f)]
        [TestCase("safe_room", 0f, 0.025f)]
        public void StormGainDistinguishesLandingAndClosedRooms(string room, float playerY, float expected)
        {
            var method = AudioMethod("ResolveStormGain");
            Assert.That(method.Invoke(null, new object[] { room, playerY }), Is.EqualTo(expected).Within(0.0001f));
        }

        [TestCase("safe_room", 6.4f, 16.25f, "step_rug")]
        [TestCase("safe_room", 4.2f, 16.25f, "step_wood")]
        [TestCase("hall", 0.6f, -1.1f, "step_rug")]
        [TestCase("hall", 4f, 0f, "step_wood")]
        [TestCase("dining", 11f, 2f, "step_rug")]
        [TestCase("dining", 15f, 2f, "step_wood")]
        [TestCase("study", -9.2f, 2f, "step_rug")]
        [TestCase("study", -6.5f, 2f, "step_wood")]
        [TestCase("storage_room", 0f, 16f, "step_wood")]
        public void FootstepClipMatchesActualSurface(string room, float x, float z, string expected)
        {
            var method = AudioMethod("FootstepClipAt");
            Assert.That(method.Invoke(null, new object[] { room, new Vector3(x, 0f, z) }), Is.EqualTo(expected));
        }

        private static MethodInfo AudioMethod(string name)
        {
            var type = Type.GetType("BlackwoodHouse.BlackwoodAudio, BlackwoodHouse");
            Assert.That(type, Is.Not.Null, "BlackwoodAudio is required");
            var method = type.GetMethod(name, BindingFlags.Static | BindingFlags.NonPublic);
            Assert.That(method, Is.Not.Null, name + " is required");
            return method;
        }
    }
}

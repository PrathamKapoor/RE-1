using System;
using System.Collections.Generic;
using System.IO;
using System.Reflection;
using NUnit.Framework;
using UnityEngine;
using UnityEngine.InputSystem;
using UnityEngine.TestTools;

namespace BlackwoodHouse.Tests
{
    public sealed class BlackwoodAudioPlayTests
    {
        [UnityTest]
        public System.Collections.IEnumerator ServiceBellProducesCapturableSpatialMix()
        {
            var audioType = Type.GetType("BlackwoodHouse.BlackwoodAudio, BlackwoodHouse");
            Assert.That(audioType, Is.Not.Null, "BlackwoodAudio is required");
            var active = audioType.GetProperty("Active")?.GetValue(null) as Component;
            if (active != null)
                UnityEngine.Object.DestroyImmediate(active.gameObject);
            foreach (AudioListener existing in UnityEngine.Object.FindObjectsByType<AudioListener>(FindObjectsSortMode.None))
                existing.enabled = false;
            var host = new GameObject("AudioSystemUnderTest");
            Component audio = host.AddComponent(audioType);
            var listenerObject = new GameObject("AudioCaptureListener");
            AudioListener[] existingListeners = UnityEngine.Object.FindObjectsByType<AudioListener>(FindObjectsSortMode.None);
            listenerObject.AddComponent<AudioListener>();
            var capture = listenerObject.AddComponent<PcmCapture>();

            var play = audioType.GetMethod("Play", BindingFlags.Public | BindingFlags.Instance);
            Assert.That(play, Is.Not.Null, "Spatial Play is required");
            play.Invoke(audio, new object[] { "service_bell", Vector3.zero });
            var sources = host.GetComponentsInChildren<AudioSource>();
            Assert.That(sources, Is.Not.Empty);
            bool spatial = false;
            foreach (AudioSource source in sources)
                spatial |= source.clip != null && source.clip.name == "service_bell" && source.isPlaying && source.spatialBlend > 0.9f;
            Assert.That(spatial, Is.True, "The bell must play through a spatial AudioSource");

            yield return new WaitForSecondsRealtime(0.25f);
            capture.WriteEvidence();

            var setPaused = audioType.GetMethod("SetPaused", BindingFlags.Public | BindingFlags.Static);
            var play2D = audioType.GetMethod("Play2D", BindingFlags.Public | BindingFlags.Instance);
            Assert.That(setPaused, Is.Not.Null);
            Assert.That(play2D, Is.Not.Null);
            capture.Clear();
            setPaused.Invoke(null, new object[] { true });
            play2D.Invoke(audio, new object[] { "ui_confirm" });
            yield return new WaitForSecondsRealtime(0.25f);
            setPaused.Invoke(null, new object[] { false });
            Assert.That(AudioListener.pause, Is.False);
            capture.WriteEvidence("unity-paused-menu.wav");
            UnityEngine.Object.DestroyImmediate(listenerObject);
            foreach (AudioListener existing in existingListeners)
                if (existing != null)
                    existing.enabled = true;
            UnityEngine.Object.DestroyImmediate(host);
        }

        [UnityTest]
        public System.Collections.IEnumerator MenuCueIgnoresListenerPauseAndVolumeChangesUpdateActiveVoices()
        {
            if (BlackwoodAudio.Active != null)
                UnityEngine.Object.DestroyImmediate(BlackwoodAudio.Active.gameObject);
            var host = new GameObject("AudioSystemUnderTest");
            try
            {
                var audio = host.AddComponent<BlackwoodAudio>();
                audio.Play2D("ui_confirm");
                AudioSource voice = FindClip(host, "ui_confirm");
                Assert.That(voice.ignoreListenerPause, Is.True);
                audio.SetVolumes(0f, 0f);
                Assert.That(voice.volume, Is.EqualTo(0f));

                audio.Play("service_bell", Vector3.zero);
                voice = FindClip(host, "service_bell");
                Assert.That(voice.ignoreListenerPause, Is.False);
                audio.SetVolumes(0.5f, 0f);
                Assert.That(voice.volume, Is.EqualTo(0.4f).Within(0.0001f));
                yield return null;
            }
            finally
            {
                UnityEngine.Object.DestroyImmediate(host);
            }
        }

        private static AudioSource FindClip(GameObject host, string clipName)
        {
            foreach (AudioSource source in host.GetComponentsInChildren<AudioSource>())
                if (source.clip != null && source.clip.name == clipName)
                    return source;
            Assert.Fail("No active voice for " + clipName);
            return null;
        }

        private sealed class PcmCapture : MonoBehaviour
        {
            private readonly List<float> samples = new List<float>();
            private readonly object sync = new object();
            private int channels;

            private void OnAudioFilterRead(float[] data, int channelCount)
            {
                lock (sync)
                {
                    channels = channelCount;
                    samples.AddRange(data);
                }
            }

            internal void Clear()
            {
                lock (sync)
                    samples.Clear();
            }

            internal void WriteEvidence(string fileName = "unity-mixed-bell.wav")
            {
                string directory = EvidenceDirectory();
                Directory.CreateDirectory(directory);
                string path = Path.Combine(directory, fileName);
                float[] values;
                lock (sync)
                    values = samples.ToArray();
                Assert.That(values.Length, Is.GreaterThan(0), "No Unity-mixed PCM was captured");
                float peak = 0f;
                foreach (float value in values)
                    peak = Mathf.Max(peak, Mathf.Abs(value));
                Assert.That(peak, Is.GreaterThan(0.001f), "Unity-mixed PCM is silent");
                WriteWav(path, values, Math.Max(1, channels), AudioSettings.outputSampleRate);
                TestContext.Out.WriteLine($"Audio evidence={path}; samples={values.Length}; peak={peak:F5}");
            }

            private static string EvidenceDirectory()
            {
                string[] args = Environment.GetCommandLineArgs();
                for (int i = 0; i < args.Length - 1; i++)
                    if (args[i] == "-blackwood-audio-evidence")
                        return args[i + 1];
                return Path.Combine(Application.temporaryCachePath, "BlackwoodAudioEvidence");
            }

            private static void WriteWav(string path, float[] values, int channels, int sampleRate)
            {
                using (var writer = new BinaryWriter(File.Create(path)))
                {
                    int bytes = values.Length * 2;
                    writer.Write(new[] { 'R', 'I', 'F', 'F' });
                    writer.Write(36 + bytes);
                    writer.Write(new[] { 'W', 'A', 'V', 'E', 'f', 'm', 't', ' ' });
                    writer.Write(16);
                    writer.Write((short)1);
                    writer.Write((short)channels);
                    writer.Write(sampleRate);
                    writer.Write(sampleRate * channels * 2);
                    writer.Write((short)(channels * 2));
                    writer.Write((short)16);
                    writer.Write(new[] { 'd', 'a', 't', 'a' });
                    writer.Write(bytes);
                    foreach (float value in values)
                        writer.Write((short)(Mathf.Clamp(value, -1f, 1f) * 32767));
                }
            }
        }
    }

    public sealed class ThirdPersonMotorPlayTests : InputTestFixture
    {
        [UnityTest]
        public System.Collections.IEnumerator StationaryAgainstWallHasZeroActualFootstepSpeed()
        {
            var floor = GameObject.CreatePrimitive(PrimitiveType.Cube);
            floor.name = "TestFloor";
            floor.transform.position = new Vector3(0f, -0.5f, 0f);
            floor.transform.localScale = new Vector3(5f, 1f, 5f);
            var wall = GameObject.CreatePrimitive(PrimitiveType.Cube);
            wall.name = "TestWall";
            wall.transform.position = new Vector3(0f, 1f, 1.25f);
            wall.transform.localScale = new Vector3(4f, 2f, 0.5f);
            var root = new GameObject("MotorUnderTest");
            var controller = root.AddComponent<CharacterController>();
            controller.center = new Vector3(0f, 0.9f, 0f);
            controller.height = 1.8f;
            controller.radius = 0.35f;
            root.transform.position = new Vector3(0f, 0.08f, 0.65f);
            var motor = root.AddComponent<ThirdPersonMotor>();
            Keyboard keyboard = InputSystem.AddDevice<Keyboard>();
            float previousTimeScale = Time.timeScale;
            Time.timeScale = 1f;
            try
            {
                yield return new WaitForFixedUpdate();
                yield return null;
                controller.Move(Vector3.forward * 0.5f);
                yield return null;
                Time.timeScale = 50f;
                Press(keyboard.wKey);
                for (int frame = 0; frame < 8; frame++)
                    yield return null;
                Assert.That(motor.Velocity.z, Is.GreaterThan(1f), "Requested movement should point into the wall");
                Assert.That(motor.LastCollisionName, Is.EqualTo("TestWall"), "The capsule must be blocked by the test wall");
                var speedProperty = typeof(ThirdPersonMotor).GetProperty("ActualHorizontalSpeed", BindingFlags.Instance | BindingFlags.NonPublic);
                Assert.That(speedProperty, Is.Not.Null);
                Assert.That((float)speedProperty.GetValue(motor), Is.LessThan(0.05f), "Blocked displacement must not produce footsteps");
            }
            finally
            {
                Release(keyboard.wKey);
                Time.timeScale = previousTimeScale;
                UnityEngine.Object.DestroyImmediate(root);
                UnityEngine.Object.DestroyImmediate(wall);
                UnityEngine.Object.DestroyImmediate(floor);
            }
        }
    }
}

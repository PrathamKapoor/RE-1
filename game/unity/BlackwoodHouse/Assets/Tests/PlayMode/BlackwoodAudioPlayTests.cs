using System;
using System.Collections.Generic;
using System.IO;
using System.Reflection;
using NUnit.Framework;
using UnityEngine;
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

            var setPaused = audioType.GetMethod("SetPaused", BindingFlags.Public | BindingFlags.Static);
            Assert.That(setPaused, Is.Not.Null);
            setPaused.Invoke(null, new object[] { true });
            Assert.That(AudioListener.pause, Is.True);
            setPaused.Invoke(null, new object[] { false });
            Assert.That(AudioListener.pause, Is.False);
            yield return new WaitForSecondsRealtime(0.25f);
            capture.WriteEvidence();
            UnityEngine.Object.DestroyImmediate(listenerObject);
            foreach (AudioListener existing in existingListeners)
                if (existing != null)
                    existing.enabled = true;
            UnityEngine.Object.DestroyImmediate(host);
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

            internal void WriteEvidence()
            {
                string directory = EvidenceDirectory();
                Directory.CreateDirectory(directory);
                string path = Path.Combine(directory, "unity-mixed-bell.wav");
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
}

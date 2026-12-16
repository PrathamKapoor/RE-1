using System;
using System.Collections;
using System.Collections.Generic;
using System.IO;
using UnityEngine;
using UnityEngine.SceneManagement;

namespace BlackwoodHouse
{
    public sealed class VisualSliceCapture : MonoBehaviour
    {
        [Serializable]
        private sealed class FrameRecord
        {
            public string file;
            public string feature;
            public Vector3 position;
            public Vector3 lookAt;
        }

        [Serializable]
        private sealed class CaptureRecord
        {
            public string unityVersion;
            public string productName;
            public string scene;
            public string capturedAtUtc;
            public int width;
            public int height;
            public List<FrameRecord> frames;
        }

        private void Start()
        {
            string[] args = Environment.GetCommandLineArgs();
            string directory = null;
            bool menuOnly = false;
            for (int i = 0; i < args.Length; i++)
            {
                if (args[i] == "-blackwood-menu")
                    menuOnly = true;
                else if (args[i] == "-blackwood-capture" && i + 1 < args.Length)
                    directory = args[i + 1];
            }
            if (directory != null)
                StartCoroutine(menuOnly ? CaptureMenu(directory) : Capture(directory));
        }

        private IEnumerator CaptureMenu(string directory)
        {
            Directory.CreateDirectory(directory);
            Debug.Log("BLACKWOOD_MENU_CAPTURE_BEGIN " + directory);
            yield return new WaitForSecondsRealtime(1.5f);
            yield return new WaitForEndOfFrame();
            Texture2D image = ScreenCapture.CaptureScreenshotAsTexture();
            try
            {
                string path = Path.Combine(directory, $"00-title-{image.width}x{image.height}.png");
                File.WriteAllBytes(path, image.EncodeToPNG());
                Debug.Log("BLACKWOOD_MENU_CAPTURE_COMPLETE " + path);
            }
            finally
            {
                UnityEngine.Object.Destroy(image);
            }
#if UNITY_EDITOR
            UnityEditor.EditorApplication.isPlaying = false;
#else
            Application.Quit(0);
#endif
        }

        private IEnumerator Capture(string directory)
        {
            _captureDirectory = directory;
            Directory.CreateDirectory(directory);
            Debug.Log("BLACKWOOD_CAPTURE_BEGIN " + directory);
            yield return new WaitForSecondsRealtime(1.5f);
            var camera = GetComponent<Camera>();
            var rig = GetComponent<ThirdPersonCameraRig>();
            GameObject player = GameObject.Find("Player");
            var records = new List<FrameRecord>();

            yield return null;
            CaptureFrame(camera, Path.Combine(directory, "01-entrance-gameplay.png"));
            records.Add(Record("01-entrance-gameplay.png", "Actual third-person gameplay camera", camera.transform.position, player.transform.position + Vector3.up * 1.4f));

            rig.enabled = false;
            camera.fieldOfView = 65f;
            yield return Survey(camera, records, "02-entrance-hall-wide.png", "Entrance hall and architectural detail",
                new Vector3(3.8f, 2.3f, -4.8f), new Vector3(-1.4f, 2.3f, 1.8f));
            yield return Survey(camera, records, "03-staircase-landing.png", "Oak staircase and upper landing",
                new Vector3(-1.3f, 1.7f, -4.8f), new Vector3(-4.5f, 1.5f, 0f));
            yield return Survey(camera, records, "04-dining-room.png", "Dining furniture, fireplace and PBR materials",
                new Vector3(7.8f, 1.7f, -2.7f), new Vector3(12f, 1.35f, 2.5f));
            camera.fieldOfView = 55f;
            yield return Survey(camera, records, "05-dark-corridor.png", "Connecting corridor and practical lamps",
                new Vector3(0f, 1.55f, 7.55f), new Vector3(0f, 1.55f, 12.1f));
            camera.fieldOfView = 50f;
            yield return Survey(camera, records, "05-service-register.png", "Service 03 register and relay bell",
                new Vector3(4.15f, 1.55f, 4f), new Vector3(5.76f, 1.45f, 2.98f));
            var steward = FindAnyObjectByType<EnemyController>();
            if (steward != null)
                yield return Survey(camera, records, "05-steward.png", "Steward coat and character silhouette",
                    steward.transform.position + new Vector3(2.4f, 1.25f, 1.8f), steward.transform.position + Vector3.up);
            yield return Survey(camera, records, "05-displaced-ledger.png", "Displaced study ledger and clean dust outline",
                new Vector3(-8.55f, 4.35f, 3.65f), new Vector3(-9.79f, 3.84f, 2.66f));
            yield return Survey(camera, records, "05-service-lines.png", "Three storage service lines and line III",
                new Vector3(-0.9f, 1.35f, 15.3f), new Vector3(-3.12f, 1.2f, 16f));
            camera.fieldOfView = 62f;
            yield return Survey(camera, records, "05-safe-clock.png", "Safe-room clock payoff location",
                new Vector3(6.2f, 1.35f, 15.2f), new Vector3(6.2f, 1.2f, 18.2f));

            Vector3 playerBase = player.transform.position;
            Vector3 front = player.transform.forward;
            camera.fieldOfView = 50f;
            yield return Survey(camera, records, "06-character-front.png", "Realistic human full-body front view",
                playerBase + front * 3f + Vector3.up * 1.05f, playerBase + Vector3.up * 0.9f);
            camera.fieldOfView = 45f;
            yield return Survey(camera, records, "07-character-face.png", "Human face, eyes, skin and hair detail",
                playerBase + front * 0.95f + Vector3.up * 1.57f, playerBase + Vector3.up * 1.53f);
            camera.fieldOfView = 55f;
            yield return Survey(camera, records, "08-material-detail.png", "Close-up dining surface and wood grain",
                new Vector3(11f, 2.25f, 0.9f), new Vector3(11f, 0.8f, 2f));
            camera.fieldOfView = 58f;

            rig.enabled = true;
            rig.Configure(player.transform);
            yield return null;
            CaptureFrame(camera, Path.Combine(directory, "09-character-rear-gameplay.png"));
            records.Add(Record("09-character-rear-gameplay.png", "Actual rear third-person gameplay composition", camera.transform.position, playerBase + Vector3.up * 1.4f));

            foreach (FrameRecord frame in records)
            {
                string expected = Path.Combine(directory, frame.file);
                if (!File.Exists(expected) || new FileInfo(expected).Length == 0)
                    throw new FileNotFoundException("Declared capture is missing or empty", expected);
            }

            var capture = new CaptureRecord
            {
                unityVersion = Application.unityVersion,
                productName = Application.productName,
                scene = SceneManager.GetActiveScene().name,
                capturedAtUtc = DateTime.UtcNow.ToString("O"),
                width = 1280,
                height = 720,
                frames = records,
            };
            File.WriteAllText(Path.Combine(directory, "capture-manifest.json"), JsonUtility.ToJson(capture, true));
            Debug.Log("BLACKWOOD_CAPTURE_COMPLETE " + records.Count);
#if UNITY_EDITOR
            UnityEditor.EditorApplication.isPlaying = false;
#else
            Application.Quit(0);
#endif
        }

        private IEnumerator Survey(Camera camera, List<FrameRecord> records, string file, string feature,
            Vector3 position, Vector3 lookAt)
        {
            camera.transform.position = position;
            camera.transform.rotation = Quaternion.LookRotation(lookAt - position, Vector3.up);
            yield return null;
            CaptureFrame(camera, Path.Combine(_captureDirectory, file));
            records.Add(Record(file, feature, position, lookAt));
        }

        private string _captureDirectory;

        private FrameRecord Record(string file, string feature, Vector3 position, Vector3 lookAt)
        {
            return new FrameRecord { file = file, feature = feature, position = position, lookAt = lookAt };
        }

        private static void CaptureFrame(Camera camera, string path)
        {
            var renderTexture = new RenderTexture(1280, 720, 24, RenderTextureFormat.ARGB32, RenderTextureReadWrite.sRGB);
            RenderTexture previousTarget = camera.targetTexture;
            RenderTexture previousActive = RenderTexture.active;
            Texture2D image = null;
            try
            {
                camera.targetTexture = renderTexture;
                camera.Render();
                RenderTexture.active = renderTexture;
                image = new Texture2D(1280, 720, TextureFormat.RGBA32, false, false);
                image.ReadPixels(new Rect(0f, 0f, 1280f, 720f), 0, 0);
                image.Apply();
                File.WriteAllBytes(path, image.EncodeToPNG());
            }
            finally
            {
                camera.targetTexture = previousTarget;
                RenderTexture.active = previousActive;
                renderTexture.Release();
                UnityEngine.Object.Destroy(renderTexture);
                if (image != null)
                    UnityEngine.Object.Destroy(image);
            }
        }
    }
}

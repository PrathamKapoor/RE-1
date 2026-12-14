using System;
using System.IO;
using UnityEngine;

namespace BlackwoodHouse
{
    public sealed class GameplayTelemetry : MonoBehaviour
    {
        [Serializable]
        private sealed class Snapshot
        {
            public string utc;
            public int frame;
            public float fps;
            public Vector3 playerPosition;
            public float playerYaw;
            public Vector3 cameraPosition;
            public float cameraYaw;
            public float cameraPitch;
            public float locomotionSpeed;
            public bool grounded;
            public bool cursorLocked;
            public string room;
        }

        private CharacterController controller;
        private Animator animator;
        private ThirdPersonCameraRig cameraRig;
        private string path;
        private float nextWrite;

        private void Awake()
        {
            controller = GetComponent<CharacterController>();
            animator = GetComponentInChildren<Animator>();
            string[] args = Environment.GetCommandLineArgs();
            for (int i = 0; i < args.Length - 1; i++)
            {
                if (args[i] == "-blackwood-telemetry")
                {
                    path = args[i + 1];
                    Directory.CreateDirectory(Path.GetDirectoryName(path));
                    break;
                }
            }
            if (string.IsNullOrEmpty(path))
                enabled = false;
        }

        private void Update()
        {
            if (Time.unscaledTime < nextWrite)
                return;
            nextWrite = Time.unscaledTime + 0.2f;
            if (cameraRig == null)
                cameraRig = FindAnyObjectByType<ThirdPersonCameraRig>();
            Vector3 position = transform.position;
            string room = position.x > 6.05f ? "dining" : position.z > 7.05f && Mathf.Abs(position.x) < 1.6f ? "corridor" : "hall";
            var snapshot = new Snapshot
            {
                utc = DateTime.UtcNow.ToString("O"),
                frame = Time.frameCount,
                fps = 1f / Mathf.Max(Time.unscaledDeltaTime, 0.0001f),
                playerPosition = position,
                playerYaw = transform.eulerAngles.y,
                cameraPosition = cameraRig != null ? cameraRig.transform.position : Vector3.zero,
                cameraYaw = cameraRig != null ? cameraRig.Yaw : 0f,
                cameraPitch = cameraRig != null ? cameraRig.Pitch : 0f,
                locomotionSpeed = animator != null ? animator.GetFloat("Speed") : 0f,
                grounded = controller != null && controller.isGrounded,
                cursorLocked = Cursor.lockState == CursorLockMode.Locked,
                room = room,
            };
            string temporary = path + ".tmp";
            File.WriteAllText(temporary, JsonUtility.ToJson(snapshot));
            if (File.Exists(path))
                File.Replace(temporary, path, null);
            else
                File.Move(temporary, path);
        }
    }
}

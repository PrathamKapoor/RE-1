using System.Collections.Generic;
using UnityEngine;

namespace BlackwoodHouse
{
    [DefaultExecutionOrder(-50)]
    public sealed class BlackwoodAudio : MonoBehaviour
    {
        private const int VoiceCount = 12;
        private static readonly string[] ClipNames =
        {
            "room_tone", "storm_landing", "step_wood", "step_rug", "relay", "service_bell",
            "steward_cue", "ui_confirm", "door_unlock", "pickup", "clock_answer"
        };

        private readonly Dictionary<string, AudioClip> clips = new Dictionary<string, AudioClip>();
        private AudioSource[] voices;
        private AudioSource roomTone;
        private AudioSource storm;
        private ThirdPersonMotor motor;
        private CharacterController controller;
        private ProgressionController progression;
        private int voiceIndex;
        private float nextStepTime;
        private float sfxVolume = 0.8f;
        private float ambientVolume = 0.55f;

        public static BlackwoodAudio Active { get; private set; }

        [RuntimeInitializeOnLoadMethod(RuntimeInitializeLoadType.SubsystemRegistration)]
        private static void ResetActive() => Active = null;

        [RuntimeInitializeOnLoadMethod(RuntimeInitializeLoadType.AfterSceneLoad)]
        private static void Bootstrap()
        {
            if (Active != null)
                return;
            var host = new GameObject("BlackwoodAudio");
            host.AddComponent<BlackwoodAudio>();
        }

        private void Awake()
        {
            if (Active != null && Active != this)
            {
                Destroy(gameObject);
                return;
            }
            Active = this;
            sfxVolume = PlayerPrefs.GetFloat("BlackwoodHouse.Menu.SfxVolume", sfxVolume);
            ambientVolume = PlayerPrefs.GetFloat("BlackwoodHouse.Menu.AmbientVolume", ambientVolume);
            foreach (string name in ClipNames)
            {
                AudioClip clip = Resources.Load<AudioClip>("Audio/" + name);
                if (clip != null)
                    clips.Add(name, clip);
            }
            motor = FindAnyObjectByType<ThirdPersonMotor>();
            if (motor != null)
            {
                controller = motor.GetComponent<CharacterController>();
                progression = motor.GetComponent<ProgressionController>();
            }
            roomTone = CreateLoop("RoomTone", "room_tone", 0.35f);
            storm = CreateLoop("LandingStorm", "storm_landing", 1f);
            storm.transform.position = new Vector3(-3.5f, 4f, 3.4f);
            voices = new AudioSource[VoiceCount];
            for (int i = 0; i < voices.Length; i++)
            {
                var child = new GameObject("Voice" + i);
                child.transform.SetParent(transform, false);
                var source = child.AddComponent<AudioSource>();
                source.playOnAwake = false;
                source.rolloffMode = AudioRolloffMode.Linear;
                source.minDistance = 1.5f;
                source.maxDistance = 18f;
                source.spatialBlend = 1f;
                voices[i] = source;
            }
        }

        private AudioSource CreateLoop(string name, string clipName, float spatialBlend)
        {
            var child = new GameObject(name);
            child.transform.SetParent(transform, false);
            var source = child.AddComponent<AudioSource>();
            source.clip = clips[clipName];
            source.loop = true;
            source.spatialBlend = spatialBlend;
            source.rolloffMode = AudioRolloffMode.Linear;
            source.minDistance = 2f;
            source.maxDistance = 24f;
            source.volume = 0f;
            source.Play();
            return source;
        }

        private void OnDestroy()
        {
            if (Active == this)
                Active = null;
        }

        private void Update()
        {
            if (motor == null)
            {
                motor = FindAnyObjectByType<ThirdPersonMotor>();
                if (motor != null)
                {
                    controller = motor.GetComponent<CharacterController>();
                    progression = motor.GetComponent<ProgressionController>();
                }
            }
            if (motor == null || roomTone == null || storm == null)
                return;

            Vector3 position = motor.transform.position;
            string room = new PlayerPose(position.x, position.y, position.z, 0f).Room;
            roomTone.transform.position = RoomCenter(room, position);
            roomTone.volume = RoomToneGain(room) * ambientVolume;
            storm.volume = ResolveStormGain(room, position.y) * ambientVolume;

            if (controller == null || progression == null || progression.BlocksGameplay)
                return;
            float speed = motor.ActualHorizontalSpeed;
            if (!controller.isGrounded || speed < 0.25f || Time.time < nextStepTime)
                return;
            Play(FootstepClipAt(room, position), position);
            nextStepTime = Time.time + Mathf.Lerp(0.55f, 0.34f, Mathf.InverseLerp(0.5f, 4.4f, speed));
        }

        public void Play(string clipName, Vector3 position)
        {
            if (voices == null || voices.Length == 0 || !clips.TryGetValue(clipName, out AudioClip clip))
                return;
            AudioSource voice = voices[voiceIndex];
            voiceIndex = (voiceIndex + 1) % voices.Length;
            if (voice.isPlaying)
                voice.Stop();
            voice.transform.position = position;
            voice.clip = clip;
            voice.spatialBlend = 1f;
            voice.ignoreListenerPause = false;
            voice.volume = EffectGain(clipName) * sfxVolume;
            voice.pitch = 1f;
            voice.Play();
        }

        public void Play2D(string clipName)
        {
            if (voices == null || voices.Length == 0 || !clips.TryGetValue(clipName, out AudioClip clip))
                return;
            AudioSource voice = voices[voiceIndex];
            voiceIndex = (voiceIndex + 1) % voices.Length;
            if (voice.isPlaying)
                voice.Stop();
            voice.clip = clip;
            voice.spatialBlend = 0f;
            voice.ignoreListenerPause = true;
            voice.volume = EffectGain(clipName) * sfxVolume;
            voice.pitch = 1f;
            voice.Play();
        }

        public static void SetPaused(bool paused) => AudioListener.pause = paused;

        public void SetVolumes(float sfx, float ambient)
        {
            sfxVolume = Mathf.Clamp01(sfx);
            ambientVolume = Mathf.Clamp01(ambient);
            if (voices == null)
                return;
            foreach (AudioSource voice in voices)
                if (voice != null && voice.clip != null)
                    voice.volume = EffectGain(voice.clip.name) * sfxVolume;
        }

        internal static float ResolveStormGain(string room, float playerY)
        {
            if (room == "hall")
                return playerY >= 2.5f ? 0.55f : 0.12f;
            if (room == "study")
                return 0.04f;
            if (room == "safe_room")
                return 0.025f;
            return 0.06f;
        }

        internal static string FootstepClipAt(string room, Vector3 position)
        {
            bool rug;
            switch (room)
            {
                case "hall":
                    rug = InsideRug(position, 0.6f, -1.1f, 4.4f, 5.2f);
                    break;
                case "dining":
                    rug = InsideRug(position, 11f, 2f, 6f, 5.5f);
                    break;
                case "study":
                    rug = InsideRug(position, -9.2f, 2f, 4.2f, 4.2f);
                    break;
                case "safe_room":
                    rug = InsideRug(position, 6.4f, 16.25f, 3.16f, 2.76f);
                    break;
                default:
                    rug = false;
                    break;
            }
            return rug ? "step_rug" : "step_wood";
        }

        private static bool InsideRug(Vector3 position, float centerX, float centerZ, float width, float depth)
        {
            return Mathf.Abs(position.x - centerX) <= width * 0.5f
                && Mathf.Abs(position.z - centerZ) <= depth * 0.5f;
        }

        private static float RoomToneGain(string room)
        {
            switch (room)
            {
                case "safe_room": return 0.08f;
                case "study": return 0.06f;
                case "storage_room": return 0.07f;
                case "hall": return 0.09f;
                case "dining": return 0.08f;
                default: return 0.05f;
            }
        }

        private static float EffectGain(string clipName)
        {
            switch (clipName)
            {
                case "step_wood":
                case "step_rug": return 0.5f;
                case "ui_confirm": return 0.45f;
                case "service_bell": return 0.8f;
                case "steward_cue": return 0.75f;
                default: return 0.65f;
            }
        }

        private static Vector3 RoomCenter(string room, Vector3 fallback)
        {
            switch (room)
            {
                case "hall": return new Vector3(0f, 2f, 0f);
                case "dining": return new Vector3(11f, 1.5f, 2f);
                case "corridor": return new Vector3(0f, 1.5f, 10f);
                case "study": return new Vector3(-9.5f, 4.5f, 2f);
                case "storage_room": return new Vector3(0f, 1.5f, 16f);
                case "safe_room": return new Vector3(6.5f, 1.5f, 16.25f);
                default: return fallback;
            }
        }
    }
}

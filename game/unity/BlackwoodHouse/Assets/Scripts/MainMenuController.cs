using System;
using UnityEngine;
using UnityEngine.InputSystem;
using UnityEngine.SceneManagement;

namespace BlackwoodHouse
{
    /// <summary>
    /// Production title/settings menu for the Blackwood House build. It is added
    /// to the scene by the editor builder, or bootstrapped at runtime so every
    /// scene has a menu. Only engine-rendered capture launches bypass the title.
    /// </summary>
    [DefaultExecutionOrder(-200)]
    public sealed class MainMenuController : MonoBehaviour
    {
        private const string SettingsPrefix = "BlackwoodHouse.Menu.";

        private static bool startInGame;

        public static MainMenuController Active { get; private set; }

        private readonly MainMenuModel model = new MainMenuModel();
        private readonly DeathMenuState death = new DeathMenuState();
        public bool MainMenuOpen => open && !death.Open;
        public bool SettingsOpen => open && !death.Open && model.Screen == MainMenuScreen.Settings;
        public bool DeathScreenOpen => death.Open;
        public bool CanContinue => model.ContinueAvailable;
        private ProgressionController progression;
        private ThirdPersonCameraRig cameraRig;
        private bool open;
        private GUIStyle panelStyle;
        private GUIStyle titleStyle;
        private GUIStyle subtitleStyle;
        private GUIStyle optionStyle;
        private GUIStyle selectedStyle;
        private GUIStyle disabledOptionStyle;
        private GUIStyle hintStyle;
        private Texture2D panelTexture;

        [RuntimeInitializeOnLoadMethod(RuntimeInitializeLoadType.AfterSceneLoad)]
        private static void Bootstrap()
        {
            if (FindFirstObjectByType<MainMenuController>() != null)
                return;
            var host = new GameObject("ProductionUI");
            host.AddComponent<MainMenuController>();
        }

        private void Awake()
        {
            Active = this;
            progression = FindFirstObjectByType<ProgressionController>();
            cameraRig = FindFirstObjectByType<ThirdPersonCameraRig>();
            LoadSettings();
        }

        private void Start()
        {
            // All Awake methods have run by now, so the save store is available.
            model.ContinueAvailable = progression != null && progression.HasSave();
            if (startInGame)
            {
                startInGame = false;
                EnterGameplay();
                return;
            }
            if (IsAutomated())
            {
                EnterGameplay();
                return;
            }
            ShowTitle();
        }

        private static bool IsAutomated()
        {
            bool automated = false;
            bool forced = false;
            foreach (string argument in Environment.GetCommandLineArgs())
            {
                if (argument == "-blackwood-menu")
                    forced = true;
                else if (argument == "-blackwood-capture")
                    automated = true;
            }
            return automated && !forced;
        }

        private void Update()
        {
            if (progression != null && progression.PlayerDead && !open && !death.Open)
                ShowDeath();
            if (!open || Keyboard.current == null)
                return;

            Keyboard keyboard = Keyboard.current;
            if (death.Open)
            {
                if (keyboard.rKey.wasPressedThisFrame || keyboard.enterKey.wasPressedThisFrame
                    || keyboard.numpadEnterKey.wasPressedThisFrame)
                    Dispatch(death.Retry());
                else if (keyboard.escapeKey.wasPressedThisFrame)
                {
                    death.Close();
                    ShowTitle();
                }
                return;
            }
            if (keyboard.wKey.wasPressedThisFrame || keyboard.upArrowKey.wasPressedThisFrame)
                model.Move(-1);
            else if (keyboard.sKey.wasPressedThisFrame || keyboard.downArrowKey.wasPressedThisFrame)
                model.Move(1);

            int adjust = (keyboard.dKey.wasPressedThisFrame || keyboard.rightArrowKey.wasPressedThisFrame) ? 1
                : (keyboard.aKey.wasPressedThisFrame || keyboard.leftArrowKey.wasPressedThisFrame) ? -1 : 0;
            if (adjust != 0 && model.Adjust(adjust))
            {
                ApplySettings();
                SaveSettings();
            }

            if (keyboard.enterKey.wasPressedThisFrame || keyboard.numpadEnterKey.wasPressedThisFrame
                || keyboard.eKey.wasPressedThisFrame || keyboard.spaceKey.wasPressedThisFrame)
                Dispatch(model.Confirm());
            else if (keyboard.escapeKey.wasPressedThisFrame || keyboard.backspaceKey.wasPressedThisFrame)
                model.Cancel();
        }

        private void OnGUI()
        {
            if (!open)
                return;
            EnsureStyles();
            if (death.Open)
            {
                DrawDeath();
                return;
            }

            float width = Mathf.Min(560f, Screen.width - 60f);
            float height = model.Screen == MainMenuScreen.Settings ? 504f : 376f;
            Rect panel = new Rect((Screen.width - width) * 0.5f, (Screen.height - height) * 0.5f, width, height);
            GUI.Box(panel, GUIContent.none, panelStyle);

            GUI.Label(new Rect(panel.x + 30f, panel.y + 26f, width - 60f, 46f), "BLACKWOOD HOUSE", titleStyle);
            GUI.Label(new Rect(panel.x + 30f, panel.y + 70f, width - 60f, 24f),
                model.Screen == MainMenuScreen.Settings ? "SETTINGS" : "A SURVIVAL-HORROR TECHNICAL SLICE", subtitleStyle);

            for (int i = 0; i < model.OptionCount; i++)
            {
                Rect row = new Rect(panel.x + 30f, panel.y + 112f + i * 48f, width - 60f, 42f);
                bool selected = model.Selection == i;
                string label = (selected ? ">  " : "   ") + model.OptionLabel(i);
                string value = model.OptionValue(i);
                if (selected && !string.IsNullOrEmpty(value))
                    label += "   < " + value + " >";
                else if (!string.IsNullOrEmpty(value))
                    label += "   " + value;

                bool enabled = GUI.enabled;
                bool optionEnabled = model.IsOptionEnabled(i);
                if (!optionEnabled)
                {
                    GUI.Label(row, label, disabledOptionStyle);
                    continue;
                }
                if (GUI.Button(row, label, selected ? selectedStyle : optionStyle))
                    OnOptionClicked(i);
                GUI.enabled = enabled;
            }

            string hint = model.Screen == MainMenuScreen.Settings
                ? "W / S  Move     A / D  Adjust     Enter  Select     Esc  Back"
                : "W / S  Move     Enter  Select     Esc  Back";
            GUI.Label(new Rect(panel.x + 30f, panel.y + height - 76f, width - 60f, 24f), hint, hintStyle);
            if (!string.IsNullOrEmpty(model.Status))
                GUI.Label(new Rect(panel.x + 30f, panel.y + height - 46f, width - 60f, 24f), model.Status, hintStyle);
        }

        private void OnOptionClicked(int index)
        {
            model.Select(index);
            Dispatch(model.Confirm());
        }

        private void Dispatch(MainMenuCommand command)
        {
            if (command != MainMenuCommand.None && BlackwoodAudio.Active != null)
                BlackwoodAudio.Active.Play2D("ui_confirm");
            switch (command)
            {
                case MainMenuCommand.NewGame:
                    death.Close();
                    startInGame = true;
                    Time.timeScale = 1f;
                    if (progression != null)
                        progression.SetMenuVisible(false);
                    open = false;
                    string scene = SceneManager.GetActiveScene().name;
                    if (!string.IsNullOrEmpty(scene))
                        SceneManager.LoadScene(scene);
                    break;
                case MainMenuCommand.Continue:
                    string error = "";
                    bool continued = progression != null && progression.TryLoadFromMenu(out error);
                    if (continued)
                    {
                        model.Status = "";
                        EnterGameplay();
                    }
                    else
                    {
                        model.Status = string.IsNullOrEmpty(error) ? "No compatible save found." : error;
                    }
                    break;
                case MainMenuCommand.OpenSettings:
                    model.OpenSettings();
                    break;
                case MainMenuCommand.Quit:
                    Application.Quit(0);
#if UNITY_EDITOR
                    UnityEditor.EditorApplication.isPlaying = false;
#endif
                    break;
            }
        }

        private void ShowDeath()
        {
            open = true;
            bool canRetry = progression != null && progression.HasSave();
            death.Show(canRetry);
            model.ContinueAvailable = canRetry;
            if (progression != null)
                progression.SetMenuVisible(true);
            Time.timeScale = 0f;
            Cursor.lockState = CursorLockMode.None;
            Cursor.visible = true;
        }

        private void DrawDeath()
        {
            const float width = 480f;
            const float height = 250f;
            var panel = new Rect((Screen.width - width) * 0.5f, (Screen.height - height) * 0.5f, width, height);
            GUI.Box(panel, GUIContent.none, panelStyle);
            GUI.Label(new Rect(panel.x + 30f, panel.y + 24f, width - 60f, 46f), "YOU DIED", titleStyle);
            GUI.Label(new Rect(panel.x + 30f, panel.y + 72f, width - 60f, 24f),
                death.CanRetry ? "Retry from your last checkpoint." : "No checkpoint is available.", subtitleStyle);
            if (GUI.Button(new Rect(panel.x + 30f, panel.y + 112f, width - 60f, 40f),
                death.CanRetry ? ">  Retry (R)" : ">  New Game (R)", selectedStyle))
                Dispatch(death.Retry());
            if (GUI.Button(new Rect(panel.x + 30f, panel.y + 160f, width - 60f, 40f), "Main Menu", optionStyle))
            {
                death.Close();
                ShowTitle();
            }
            GUI.Label(new Rect(panel.x + 30f, panel.y + 210f, width - 60f, 24f),
                "R / Enter  Retry     Esc  Main Menu", hintStyle);
        }

        public void ShowTitle()
        {
            death.Close();
            open = true;
            if (progression != null)
            {
                model.ContinueAvailable = progression.HasSave();
                progression.SetMenuVisible(true);
            }
            Time.timeScale = 0f;
            model.Status = "";
            model.ShowTitle();
            Cursor.lockState = CursorLockMode.None;
            Cursor.visible = true;
        }

        /// <summary>Returns from the in-game pause overlay to the title screen.</summary>
        public void ReturnToMenu() => ShowTitle();

        private void EnterGameplay()
        {
            death.Close();
            open = false;
            if (progression != null)
                progression.SetMenuVisible(false);
            Time.timeScale = 1f;
            Cursor.lockState = CursorLockMode.Locked;
            Cursor.visible = false;
        }

        private void ApplySettings()
        {
            if (cameraRig != null)
                cameraRig.ApplyMenuSettings(model.Settings);
            if (BlackwoodAudio.Active != null)
                BlackwoodAudio.Active.SetVolumes(model.Settings.SfxVolume, model.Settings.AmbientVolume);
        }

        private void LoadSettings()
        {
            if (PlayerPrefs.HasKey(SettingsPrefix + "HipFov") && PlayerPrefs.HasKey(SettingsPrefix + "AimFov")
                && PlayerPrefs.HasKey(SettingsPrefix + "MouseSensitivity"))
            {
                model.Settings.TrySetHipFov(PlayerPrefs.GetFloat(SettingsPrefix + "HipFov", MainMenuSettings.DefaultHipFov));
                model.Settings.TrySetAimFov(PlayerPrefs.GetFloat(SettingsPrefix + "AimFov", MainMenuSettings.DefaultAimFov));
                model.Settings.TrySetMouseSensitivity(PlayerPrefs.GetFloat(
                    SettingsPrefix + "MouseSensitivity", MainMenuSettings.DefaultMouseSensitivity));
            }
            if (PlayerPrefs.HasKey(SettingsPrefix + "SfxVolume"))
                model.Settings.TrySetSfxVolume(PlayerPrefs.GetFloat(SettingsPrefix + "SfxVolume", MainMenuSettings.DefaultSfxVolume));
            if (PlayerPrefs.HasKey(SettingsPrefix + "AmbientVolume"))
                model.Settings.TrySetAmbientVolume(PlayerPrefs.GetFloat(
                    SettingsPrefix + "AmbientVolume", MainMenuSettings.DefaultAmbientVolume));
            ApplySettings();
        }

        private void SaveSettings()
        {
            PlayerPrefs.SetFloat(SettingsPrefix + "MouseSensitivity", model.Settings.MouseSensitivity);
            PlayerPrefs.SetFloat(SettingsPrefix + "HipFov", model.Settings.HipFov);
            PlayerPrefs.SetFloat(SettingsPrefix + "AimFov", model.Settings.AimFov);
            PlayerPrefs.SetFloat(SettingsPrefix + "SfxVolume", model.Settings.SfxVolume);
            PlayerPrefs.SetFloat(SettingsPrefix + "AmbientVolume", model.Settings.AmbientVolume);
            PlayerPrefs.Save();
        }

        private void OnDisable()
        {
            if (open)
                Time.timeScale = 1f;
            if (Active == this)
                Active = null;
        }

        private void OnDestroy()
        {
            if (panelTexture != null)
                Destroy(panelTexture);
        }

        private void EnsureStyles()
        {
            if (panelStyle != null)
                return;
            panelTexture = new Texture2D(1, 1, TextureFormat.RGBA32, false);
            panelTexture.SetPixel(0, 0, new Color(0.035f, 0.04f, 0.05f, 0.96f));
            panelTexture.Apply();
            panelStyle = new GUIStyle(GUI.skin.box) { normal = { background = panelTexture } };
            titleStyle = new GUIStyle(GUI.skin.label)
            {
                fontSize = 34,
                fontStyle = FontStyle.Bold,
                alignment = TextAnchor.MiddleLeft,
                normal = { textColor = new Color(0.89f, 0.84f, 0.74f) }
            };
            subtitleStyle = new GUIStyle(GUI.skin.label)
            {
                fontSize = 13,
                alignment = TextAnchor.MiddleLeft,
                normal = { textColor = new Color(0.74f, 0.75f, 0.77f) }
            };
            optionStyle = new GUIStyle(GUI.skin.button)
            {
                fontSize = 18,
                alignment = TextAnchor.MiddleLeft,
                normal = { textColor = new Color(0.88f, 0.88f, 0.89f) },
                hover = { textColor = new Color(0.98f, 0.91f, 0.78f) },
                focused = { textColor = new Color(0.98f, 0.91f, 0.78f) }
            };
            selectedStyle = new GUIStyle(optionStyle)
            {
                normal = { textColor = new Color(1f, 0.78f, 0.42f) }
            };
            disabledOptionStyle = new GUIStyle(optionStyle)
            {
                normal = { textColor = new Color(0.56f, 0.57f, 0.60f) }
            };
            hintStyle = new GUIStyle(GUI.skin.label)
            {
                fontSize = 12,
                alignment = TextAnchor.MiddleLeft,
                normal = { textColor = new Color(0.72f, 0.73f, 0.75f) }
            };
        }
    }
}

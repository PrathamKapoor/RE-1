using System;
using System.Collections.Generic;
using System.Globalization;

namespace BlackwoodHouse
{
    public enum MainMenuScreen { Title, Settings }

    public enum MainMenuCommand { None, NewGame, Continue, OpenSettings, Back, Quit }

    /// <summary>
    /// Settings shared by the title menu and the third-person camera. Values are
    /// clamped here so runtime code can apply them without re-validating.
    /// </summary>
    public sealed class MainMenuSettings
    {
        public const float DefaultMouseSensitivity = 0.11f;
        public const float DefaultHipFov = 58f;
        public const float DefaultAimFov = 45f;

        public const float MinMouseSensitivity = 0.02f;
        public const float MaxMouseSensitivity = 0.4f;
        public const float MinHipFov = 50f;
        public const float MaxHipFov = 95f;
        public const float MinAimFov = 28f;
        public const float MaxAimFov = 65f;
        public const float DefaultSfxVolume = 0.8f;
        public const float DefaultAmbientVolume = 0.55f;

        public const float SensitivityStep = 0.01f;
        public const float FovStep = 1f;
        public const float VolumeStep = 0.05f;

        public float MouseSensitivity { get; private set; } = DefaultMouseSensitivity;
        public float HipFov { get; private set; } = DefaultHipFov;
        public float AimFov { get; private set; } = DefaultAimFov;
        public float SfxVolume { get; private set; } = DefaultSfxVolume;
        public float AmbientVolume { get; private set; } = DefaultAmbientVolume;

        public bool TrySetMouseSensitivity(float value)
        {
            if (!IsFinite(value) || value < MinMouseSensitivity || value > MaxMouseSensitivity)
                return false;
            MouseSensitivity = value;
            return true;
        }

        public bool TrySetHipFov(float value)
        {
            if (!IsFinite(value) || value < MinHipFov || value > MaxHipFov)
                return false;
            HipFov = value;
            if (AimFov > value)
                AimFov = value;
            return true;
        }

        public bool TrySetAimFov(float value)
        {
            if (!IsFinite(value) || value < MinAimFov || value > MaxAimFov)
                return false;
            AimFov = Math.Min(value, HipFov);
            return true;
        }

        public bool AdjustMouseSensitivity(float steps)
        {
            float value = MouseSensitivity + steps * SensitivityStep;
            value = (float)Math.Round(Math.Max(MinMouseSensitivity, Math.Min(MaxMouseSensitivity, value)), 3);
            float previous = MouseSensitivity;
            bool applied = TrySetMouseSensitivity(value);
            return applied && Math.Abs(previous - MouseSensitivity) > 0.0001f;
        }

        public bool AdjustHipFov(float steps)
        {
            float value = HipFov + steps * FovStep;
            value = (float)Math.Round(Math.Max(MinHipFov, Math.Min(MaxHipFov, value)), 1);
            float previous = HipFov;
            bool applied = TrySetHipFov(value);
            return applied && Math.Abs(previous - value) > 0.0001f;
        }

        public bool AdjustAimFov(float steps)
        {
            float value = AimFov + steps * FovStep;
            value = (float)Math.Round(Math.Max(MinAimFov, Math.Min(MaxAimFov, value)), 1);
            float previous = AimFov;
            bool applied = TrySetAimFov(value);
            return applied && Math.Abs(previous - AimFov) > 0.0001f;
        }

        public bool TrySetSfxVolume(float value)
        {
            if (!IsFinite(value) || value < 0f || value > 1f)
                return false;
            SfxVolume = value;
            return true;
        }

        public bool TrySetAmbientVolume(float value)
        {
            if (!IsFinite(value) || value < 0f || value > 1f)
                return false;
            AmbientVolume = value;
            return true;
        }

        public bool AdjustSfxVolume(float steps)
        {
            float value = (float)Math.Round(Math.Max(0f, Math.Min(1f, SfxVolume + steps * VolumeStep)), 2);
            float previous = SfxVolume;
            bool applied = TrySetSfxVolume(value);
            return applied && Math.Abs(previous - SfxVolume) > 0.0001f;
        }

        public bool AdjustAmbientVolume(float steps)
        {
            float value = (float)Math.Round(Math.Max(0f, Math.Min(1f, AmbientVolume + steps * VolumeStep)), 2);
            float previous = AmbientVolume;
            bool applied = TrySetAmbientVolume(value);
            return applied && Math.Abs(previous - AmbientVolume) > 0.0001f;
        }

        private static bool IsFinite(float value) => !float.IsNaN(value) && !float.IsInfinity(value);
    }

    /// <summary>
    /// Immediate-mode menu state. Pure C# so every navigation and settings rule
    /// is verifiable in an EditMode test without launching the player.
    /// </summary>
    public sealed class MainMenuModel
    {
        private int titleSelection;
        private int settingsSelection;

        public MainMenuSettings Settings { get; } = new MainMenuSettings();
        public MainMenuScreen Screen { get; private set; } = MainMenuScreen.Title;
        public bool ContinueAvailable { get; set; }
        public string Status { get; set; } = "";
        public int OptionCount => Screen == MainMenuScreen.Settings ? 6 : 4;
        public int Selection => Screen == MainMenuScreen.Title ? titleSelection : settingsSelection;

        public bool IsOptionEnabled(int index) =>
            !(Screen == MainMenuScreen.Title && index == 1 && !ContinueAvailable);

        public string OptionLabel(int index)
        {
            if (Screen == MainMenuScreen.Settings)
            {
                switch (index)
                {
                    case 0: return "Mouse sensitivity";
                    case 1: return "Hip field of view";
                    case 2: return "Aim field of view";
                    case 3: return "SFX volume";
                    case 4: return "Ambient volume";
                    case 5: return "Back";
                    default: return "";
                }
            }
            switch (index)
            {
                case 0: return "New Game";
                case 1: return ContinueAvailable ? "Continue" : "Continue (no save)";
                case 2: return "Settings";
                case 3: return "Quit";
                default: return "";
            }
        }

        public string OptionValue(int index)
        {
            if (Screen != MainMenuScreen.Settings)
                return "";
            switch (index)
            {
                case 0: return Settings.MouseSensitivity.ToString("0.00", CultureInfo.InvariantCulture);
                case 1: return Settings.HipFov.ToString("0", CultureInfo.InvariantCulture);
                case 2: return Settings.AimFov.ToString("0", CultureInfo.InvariantCulture);
                case 3: return FormatPercent(Settings.SfxVolume);
                case 4: return FormatPercent(Settings.AmbientVolume);
                default: return "";
            }
        }

        public void Move(int delta)
        {
            if (delta == 0)
                return;
            var enabled = new List<int>();
            for (int i = 0; i < OptionCount; i++)
                if (IsOptionEnabled(i))
                    enabled.Add(i);
            if (enabled.Count == 0)
                return;
            int position = enabled.IndexOf(Selection);
            if (position < 0)
                position = 0;
            position = (position + delta % enabled.Count + enabled.Count) % enabled.Count;
            SetSelection(enabled[position]);
        }

        private static string FormatPercent(float value) =>
            ((int)Math.Round(value * 100f)).ToString("0", CultureInfo.InvariantCulture) + "%";

        public MainMenuCommand Confirm()
        {
            if (Screen == MainMenuScreen.Settings)
            {
                if (Selection != OptionCount - 1)
                    return MainMenuCommand.None;
                Screen = MainMenuScreen.Title;
                titleSelection = 2;
                return MainMenuCommand.Back;
            }

            switch (Selection)
            {
                case 0: return MainMenuCommand.NewGame;
                case 1: return ContinueAvailable ? MainMenuCommand.Continue : MainMenuCommand.None;
                case 2:
                    Screen = MainMenuScreen.Settings;
                    settingsSelection = 0;
                    return MainMenuCommand.OpenSettings;
                case 3: return MainMenuCommand.Quit;
                default: return MainMenuCommand.None;
            }
        }

        public bool Cancel()
        {
            if (Screen != MainMenuScreen.Settings)
                return false;
            Screen = MainMenuScreen.Title;
            titleSelection = 2;
            return true;
        }

        public bool Adjust(int steps)
        {
            if (Screen != MainMenuScreen.Settings || steps == 0)
                return false;
            switch (Selection)
            {
                case 0: return Settings.AdjustMouseSensitivity(steps);
                case 1: return Settings.AdjustHipFov(steps);
                case 2: return Settings.AdjustAimFov(steps);
                case 3: return Settings.AdjustSfxVolume(steps);
                case 4: return Settings.AdjustAmbientVolume(steps);
                default: return false;
            }
        }

        public void OpenSettings()
        {
            Screen = MainMenuScreen.Settings;
            settingsSelection = 0;
        }

        public void ShowTitle()
        {
            Screen = MainMenuScreen.Title;
            titleSelection = 0;
        }

        public void Select(int index)
        {
            if (index < 0 || index >= OptionCount || !IsOptionEnabled(index))
                return;
            SetSelection(index);
        }

        private void SetSelection(int index)
        {
            if (Screen == MainMenuScreen.Title)
                titleSelection = index;
            else
                settingsSelection = index;
        }
    }

    public sealed class DeathMenuState
    {
        public bool Open { get; private set; }
        public bool CanRetry { get; private set; }

        public void Show(bool canRetry)
        {
            Open = true;
            CanRetry = canRetry;
        }

        public MainMenuCommand Retry()
        {
            Open = false;
            return CanRetry ? MainMenuCommand.Continue : MainMenuCommand.NewGame;
        }

        public void Close()
        {
            Open = false;
        }
    }
}

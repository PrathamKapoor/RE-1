using System;
using NUnit.Framework;

namespace BlackwoodHouse.Tests
{
    public sealed class MainMenuTests
    {
        [Test]
        public void SettingsDefaultsMatchTheShippedCameraValues()
        {
            var settings = new MainMenuSettings();
            Assert.That(settings.MouseSensitivity, Is.EqualTo(MainMenuSettings.DefaultMouseSensitivity));
            Assert.That(settings.HipFov, Is.EqualTo(MainMenuSettings.DefaultHipFov));
            Assert.That(settings.AimFov, Is.EqualTo(MainMenuSettings.DefaultAimFov));
        }

        [Test]
        public void SettingsRejectNonFiniteAndOutOfRangeValuesWithoutMutation()
        {
            var settings = new MainMenuSettings();
            Assert.That(settings.TrySetMouseSensitivity(float.NaN), Is.False);
            Assert.That(settings.TrySetMouseSensitivity(float.PositiveInfinity), Is.False);
            Assert.That(settings.TrySetMouseSensitivity(MainMenuSettings.MaxMouseSensitivity + 0.01f), Is.False);
            Assert.That(settings.TrySetHipFov(MainMenuSettings.MinHipFov - 1f), Is.False);
            Assert.That(settings.TrySetAimFov(MainMenuSettings.MaxAimFov + 1f), Is.False);
            Assert.That(settings.MouseSensitivity, Is.EqualTo(MainMenuSettings.DefaultMouseSensitivity));
            Assert.That(settings.HipFov, Is.EqualTo(MainMenuSettings.DefaultHipFov));
            Assert.That(settings.AimFov, Is.EqualTo(MainMenuSettings.DefaultAimFov));
        }

        [Test]
        public void AimFovNeverExceedsHipFov()
        {
            var settings = new MainMenuSettings();
            Assert.That(settings.TrySetAimFov(60f), Is.True);
            Assert.That(settings.AimFov, Is.EqualTo(58f));
            Assert.That(settings.TrySetHipFov(55f), Is.True);
            Assert.That(settings.AimFov, Is.EqualTo(55f));
            Assert.That(settings.TrySetHipFov(52f), Is.True);
            Assert.That(settings.HipFov, Is.EqualTo(52f));
            Assert.That(settings.AimFov, Is.EqualTo(52f));
        }

        [Test]
        public void AdjustmentsUseStableStepsAndStopAtBounds()
        {
            var settings = new MainMenuSettings();
            Assert.That(settings.AdjustMouseSensitivity(1f), Is.True);
            Assert.That(settings.MouseSensitivity, Is.EqualTo(0.12f));
            Assert.That(settings.AdjustMouseSensitivity(-100f), Is.True);
            Assert.That(settings.MouseSensitivity, Is.EqualTo(MainMenuSettings.MinMouseSensitivity));
            Assert.That(settings.AdjustHipFov(100f), Is.True);
            Assert.That(settings.HipFov, Is.EqualTo(MainMenuSettings.MaxHipFov));
            Assert.That(settings.AdjustAimFov(-100f), Is.True);
            Assert.That(settings.AimFov, Is.EqualTo(MainMenuSettings.MinAimFov));
        }

        [Test]
        public void SelectionSkipsDisabledContinueAndWraps()
        {
            var menu = new MainMenuModel { ContinueAvailable = false };
            Assert.That(menu.IsOptionEnabled(1), Is.False);
            menu.Move(1);
            Assert.That(menu.Selection, Is.EqualTo(2));
            menu.Move(-1);
            Assert.That(menu.Selection, Is.EqualTo(0));
            menu.Move(-1);
            Assert.That(menu.Selection, Is.EqualTo(3));
            menu.Move(1);
            Assert.That(menu.Selection, Is.EqualTo(0));
        }

        [Test]
        public void ContinueCannotBeConfirmedWithoutASave()
        {
            var menu = new MainMenuModel { ContinueAvailable = false };
            menu.Move(1);
            Assert.That(menu.Selection, Is.EqualTo(2));
            menu.Move(-1);
            Assert.That(menu.Selection, Is.EqualTo(0));
            Assert.That(menu.Confirm(), Is.EqualTo(MainMenuCommand.NewGame));
        }

        [Test]
        public void AvailableContinueIsReachableAndConfirmable()
        {
            var menu = new MainMenuModel { ContinueAvailable = true };
            Assert.That(menu.IsOptionEnabled(1), Is.True);
            menu.Move(1);
            Assert.That(menu.Selection, Is.EqualTo(1));
            Assert.That(menu.Confirm(), Is.EqualTo(MainMenuCommand.Continue));
        }

        [Test]
        public void SettingsScreenNavigationCancelAndValueDisplay()
        {
            var menu = new MainMenuModel { ContinueAvailable = true };
            menu.Move(2);
            Assert.That(menu.Confirm(), Is.EqualTo(MainMenuCommand.OpenSettings));
            Assert.That(menu.Screen, Is.EqualTo(MainMenuScreen.Settings));
            Assert.That(menu.Selection, Is.EqualTo(0));
            Assert.That(menu.OptionValue(0), Is.EqualTo("0.11"));
            Assert.That(menu.Adjust(1), Is.True);
            Assert.That(menu.OptionValue(0), Is.EqualTo("0.12"));
            Assert.That(menu.OptionValue(1), Is.EqualTo("58"));
            Assert.That(menu.OptionValue(2), Is.EqualTo("45"));

            menu.Move(5);
            Assert.That(menu.Confirm(), Is.EqualTo(MainMenuCommand.Back));
            Assert.That(menu.Screen, Is.EqualTo(MainMenuScreen.Title));
            Assert.That(menu.Selection, Is.EqualTo(2));
        }

        [Test]
        public void CancelReturnsFromSettingsAndDoesNothingOnTitle()
        {
            var menu = new MainMenuModel { ContinueAvailable = true };
            Assert.That(menu.Cancel(), Is.False);
            menu.Move(2);
            menu.Confirm();
            Assert.That(menu.Screen, Is.EqualTo(MainMenuScreen.Settings));
            Assert.That(menu.Cancel(), Is.True);
            Assert.That(menu.Screen, Is.EqualTo(MainMenuScreen.Title));
        }

        [Test]
        public void AdjustmentsOnlyChangeTheFocusedSetting()
        {
            var menu = new MainMenuModel { ContinueAvailable = true };
            menu.Move(2);
            menu.Confirm();
            menu.Move(1);
            menu.Adjust(2);
            Assert.That(menu.Settings.HipFov, Is.EqualTo(60f));
            Assert.That(menu.Settings.MouseSensitivity, Is.EqualTo(MainMenuSettings.DefaultMouseSensitivity));
            Assert.That(menu.Settings.AimFov, Is.EqualTo(MainMenuSettings.DefaultAimFov));
        }

        [Test]
        public void ReturningToTheMenuClearsPauseAndInventory()
        {
            var state = new GameplayMenuState();
            state.Escape();
            state.ToggleInventory();
            Assert.That(state.BlocksGameplay, Is.True);
            state.CloseAll();
            Assert.That(state.Paused, Is.False);
            Assert.That(state.InventoryOpen, Is.False);
            Assert.That(state.BlocksGameplay, Is.False);
        }

        [Test]
        public void MouseSelectionCanOpenSettingsWhenContinueIsDisabled()
        {
            var menu = new MainMenuModel { ContinueAvailable = false };
            menu.Select(2);
            Assert.That(menu.Selection, Is.EqualTo(2));
            Assert.That(menu.Confirm(), Is.EqualTo(MainMenuCommand.OpenSettings));
        }

        [Test]
        public void AudioSettingsExposeIndependentLevelsAndBackRow()
        {
            var menu = new MainMenuModel { ContinueAvailable = true };
            menu.Move(2);
            menu.Confirm();
            Assert.That(menu.OptionCount, Is.EqualTo(6));
            Assert.That(menu.OptionLabel(3), Is.EqualTo("SFX volume"));
            Assert.That(menu.OptionLabel(4), Is.EqualTo("Ambient volume"));
            Assert.That(menu.OptionLabel(5), Is.EqualTo("Back"));
            Assert.That(menu.OptionValue(3), Is.EqualTo("80%"));
            Assert.That(menu.OptionValue(4), Is.EqualTo("55%"));

            menu.Move(3);
            Assert.That(menu.Adjust(1), Is.True);
            Assert.That(menu.OptionValue(3), Is.EqualTo("85%"));
            Assert.That(menu.OptionValue(4), Is.EqualTo("55%"));
            menu.Move(1);
            Assert.That(menu.Adjust(-1), Is.True);
            Assert.That(menu.OptionValue(4), Is.EqualTo("50%"));
            menu.Move(1);
            Assert.That(menu.Confirm(), Is.EqualTo(MainMenuCommand.Back));
        }

        [Test]
        public void UnavailableContinueIsLabelledWithoutSave()
        {
            var menu = new MainMenuModel { ContinueAvailable = false };
            Assert.That(menu.OptionLabel(1), Is.EqualTo("Continue (no save)"));
        }

        [Test]
        public void DeathWithoutCheckpointRetriesWithNewGame()
        {
            var state = new DeathMenuState();
            Assert.That(state.Open, Is.False);
            state.Show(false);
            Assert.That(state.Open, Is.True);
            Assert.That(state.CanRetry, Is.False);
            Assert.That(state.Retry(), Is.EqualTo(MainMenuCommand.NewGame));
            Assert.That(state.Open, Is.False);
        }

        [Test]
        public void DeathWithCheckpointRetriesWithContinue()
        {
            var state = new DeathMenuState();
            state.Show(true);
            Assert.That(state.CanRetry, Is.True);
            Assert.That(state.Retry(), Is.EqualTo(MainMenuCommand.Continue));
            Assert.That(state.Open, Is.False);
        }

        [Test]
        public void DeathScreenCanReturnToTitle()
        {
            var state = new DeathMenuState();
            state.Show(true);
            state.Close();
            Assert.That(state.Open, Is.False);
        }
    }
}

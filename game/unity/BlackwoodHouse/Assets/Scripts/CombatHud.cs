using UnityEngine;

namespace BlackwoodHouse
{
    public sealed class CombatHud : MonoBehaviour
    {
        private PlayerCombat combat;
        private ProgressionController progression;
        private GUIStyle labelStyle;

        private void Awake()
        {
            combat = GetComponent<PlayerCombat>();
            progression = GetComponent<ProgressionController>();
        }

        private static bool ShouldDrawGameplay(bool mainMenuOpen, bool deathScreenOpen)
        {
            return !mainMenuOpen && !deathScreenOpen;
        }

        private void OnGUI()
        {
            if (combat == null)
                return;
            MainMenuController mainMenu = MainMenuController.Active;
            if (!ShouldDrawGameplay(mainMenu != null && mainMenu.MainMenuOpen,
                mainMenu != null && mainMenu.DeathScreenOpen))
                return;
            if (labelStyle == null)
            {
                labelStyle = new GUIStyle(GUI.skin.label) { fontSize = 16, alignment = TextAnchor.MiddleLeft };
                labelStyle.normal.textColor = Color.white;
            }
            Color previous = GUI.color;
            GUI.color = combat.Vitality.Health <= 30 ? new Color(1f, 0.35f, 0.3f) : Color.white;
            GUI.Label(new Rect(24f, Screen.height - 54f, 240f, 28f), $"HEALTH {combat.Vitality.Health}", labelStyle);
            GUI.color = Color.white;
            GUI.Label(new Rect(Screen.width - 190f, Screen.height - 54f, 166f, 28f),
                combat.Weapon.IsReloading ? "RELOADING" : $"AMMO {combat.Weapon.Ammo} | RES {combat.Weapon.ReserveAmmo}", labelStyle);
            if (combat.Aiming)
            {
                float x = Screen.width * 0.5f;
                float y = Screen.height * 0.5f;
                GUI.DrawTexture(new Rect(x - 1f, y - 10f, 2f, 8f), Texture2D.whiteTexture);
                GUI.DrawTexture(new Rect(x - 1f, y + 2f, 2f, 8f), Texture2D.whiteTexture);
                GUI.DrawTexture(new Rect(x - 10f, y - 1f, 8f, 2f), Texture2D.whiteTexture);
                GUI.DrawTexture(new Rect(x + 2f, y - 1f, 8f, 2f), Texture2D.whiteTexture);
            }
            if (progression != null)
                DrawProgression();
            GUI.color = previous;
        }

        private void DrawProgression()
        {
            if (!string.IsNullOrEmpty(progression.Prompt))
                GUI.Label(new Rect(24f, Screen.height - 100f, Screen.width - 48f, 28f), progression.Prompt, labelStyle);
            if (!string.IsNullOrEmpty(progression.Status))
                GUI.Label(new Rect(24f, 20f, Screen.width - 48f, 28f), progression.Status, labelStyle);

            if (progression.Paused)
            {
                float left = (Screen.width - 260f) * 0.5f;
                float top = (Screen.height - 190f) * 0.5f;
                GUI.Box(new Rect(left, top, 260f, 190f), "Paused");
                if (GUI.Button(new Rect(left + 20f, top + 44f, 220f, 38f), "Resume (Esc)"))
                    progression.Resume();
                if (GUI.Button(new Rect(left + 20f, top + 92f, 220f, 38f), "Main Menu")
                    && MainMenuController.Active != null)
                    MainMenuController.Active.ReturnToMenu();
                GUI.Label(new Rect(left + 20f, top + 140f, 220f, 40f),
                    "Tab / I  Inventory\nF5  Save     F9  Load", labelStyle);
            }
            else if (progression.InventoryOpen)
            {
                DrawInventory();
            }
        }

        private void DrawInventory()
        {
            InventoryState inventory = progression.Progression.Inventory;
            float left = (Screen.width - 342f) * 0.5f;
            float top = (Screen.height - 324f) * 0.5f;
            GUI.Box(new Rect(left, top, 342f, 324f), $"Inventory  {inventory.Count} / {InventoryState.Capacity}");
            for (int i = 0; i < InventoryState.Capacity; i++)
            {
                ItemKind item = inventory.GetSlot(i);
                Rect row = new Rect(left + 18f, top + 34f + i * 36f, 306f, 30f);
                bool selected = inventory.SelectedSlot == i;
                if (GUI.Toggle(row, selected, $"{i + 1}   {InventoryState.DisplayName(item)}", GUI.skin.button) && !selected)
                    progression.SelectSlot(i);
            }
            ItemKind selectedItem = inventory.SelectedItem;
            bool wasEnabled = GUI.enabled;
            GUI.enabled = wasEnabled && (selectedItem == ItemKind.Medkit || selectedItem == ItemKind.Ammunition)
                && !combat.Vitality.IsDead;
            if (GUI.Button(new Rect(left + 18f, top + 256f, 306f, 30f), "Use selected (E / Enter)"))
                progression.UseSelectedItem();
            GUI.enabled = wasEnabled;
            GUI.Label(new Rect(left + 18f, top + 290f, 306f, 26f), "Tab / I / Esc  Close", labelStyle);
        }
    }
}

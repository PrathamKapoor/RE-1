using UnityEngine;

namespace BlackwoodHouse
{
    public sealed class CombatHud : MonoBehaviour
    {
        private PlayerCombat combat;
        private GUIStyle labelStyle;

        private void Awake()
        {
            combat = GetComponent<PlayerCombat>();
        }

        private void OnGUI()
        {
            if (combat == null)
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
                combat.Weapon.IsReloading ? "RELOADING" : $"AMMO {combat.Weapon.Ammo} / 8", labelStyle);
            if (combat.Aiming)
            {
                float x = Screen.width * 0.5f;
                float y = Screen.height * 0.5f;
                GUI.DrawTexture(new Rect(x - 1f, y - 10f, 2f, 8f), Texture2D.whiteTexture);
                GUI.DrawTexture(new Rect(x - 1f, y + 2f, 2f, 8f), Texture2D.whiteTexture);
                GUI.DrawTexture(new Rect(x - 10f, y - 1f, 8f, 2f), Texture2D.whiteTexture);
                GUI.DrawTexture(new Rect(x + 2f, y - 1f, 8f, 2f), Texture2D.whiteTexture);
            }
            GUI.color = previous;
        }
    }
}

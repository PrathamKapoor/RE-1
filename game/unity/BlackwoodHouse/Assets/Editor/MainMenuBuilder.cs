using UnityEditor;
using UnityEngine;

namespace BlackwoodHouse.Editor
{
    /// <summary>Adds the production UI host to the authored scene.</summary>
    public static class MainMenuBuilder
    {
        private const string HostName = "ProductionUI";

        [MenuItem("Blackwood House/Add Production UI")]
        public static void Add() => Build();

        public static void Build()
        {
            GameObject existing = GameObject.Find(HostName);
            if (existing != null)
                Object.DestroyImmediate(existing);
            var host = new GameObject(HostName);
            host.AddComponent<MainMenuController>();
            host.AddComponent<GraphicsQualityController>();
            Debug.Log("BLACKWOOD_PRODUCTION_UI_BUILT " + HostName);
        }
    }
}

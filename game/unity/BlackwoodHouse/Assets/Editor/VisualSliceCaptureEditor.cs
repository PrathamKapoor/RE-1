using UnityEditor;
using UnityEditor.SceneManagement;

namespace BlackwoodHouse.Editor
{
    public static class VisualSliceCaptureEditor
    {
        public static void Capture()
        {
            EditorSceneManager.OpenScene("Assets/Scenes/VisualSlice.unity");
            EditorApplication.playModeStateChanged += OnPlayModeChanged;
            EditorApplication.EnterPlaymode();
        }

        private static void OnPlayModeChanged(PlayModeStateChange state)
        {
            if (state == PlayModeStateChange.EnteredEditMode)
                EditorApplication.Exit(0);
        }
    }
}

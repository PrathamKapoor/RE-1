using System;
using UnityEngine;
using UnityEngine.InputSystem;
using UnityEngine.Rendering;
using UnityEngine.Rendering.Universal;

namespace BlackwoodHouse
{
    public interface IGraphicsProfileApplier
    {
        void Apply(GraphicsProfile profile);
    }

    public sealed class GraphicsQualityController : MonoBehaviour, IGraphicsProfileApplier
    {
        public const string PreferenceKey = "BlackwoodHouse.Graphics.Quality";
        public static GraphicsQualityController Active { get; private set; }
        public GraphicsQualityLevel CurrentLevel { get; private set; } = GraphicsProfiles.Default;
        public GraphicsProfile CurrentProfile => GraphicsProfiles.Resolve(CurrentLevel);

        private void Awake()
        {
            Active = this;
            GraphicsQualityLevel level = GraphicsProfiles.Default;
            if (!TryReadCommandLine(Environment.GetCommandLineArgs(), out level)
                && !TryDecode(PlayerPrefs.GetString(PreferenceKey, GraphicsProfiles.Default.ToString()), out level))
                level = GraphicsProfiles.Default;
            Apply(GraphicsProfiles.Resolve(level));
        }

        private void OnDestroy()
        {
            if (Active == this)
                Active = null;
        }

        private void Update()
        {
            if (Keyboard.current == null)
                return;
            if (Keyboard.current.f1Key.wasPressedThisFrame)
                SetLevel(GraphicsQualityLevel.Low);
            else if (Keyboard.current.f2Key.wasPressedThisFrame)
                SetLevel(GraphicsQualityLevel.Medium);
            else if (Keyboard.current.f3Key.wasPressedThisFrame)
                SetLevel(GraphicsQualityLevel.High);
        }

        public void SetLevel(GraphicsQualityLevel level)
        {
            if (CurrentLevel == level)
                return;
            Apply(GraphicsProfiles.Resolve(level));
            PlayerPrefs.SetString(PreferenceKey, Encode(level));
            PlayerPrefs.Save();
        }

        public void Apply(GraphicsProfile profile)
        {
            CurrentLevel = profile.Level;
            QualitySettings.pixelLightCount = profile.PixelLightCount;
            QualitySettings.shadowResolution = (UnityEngine.ShadowResolution)profile.ShadowResolution;
            QualitySettings.shadowCascades = profile.ShadowCascades;
            QualitySettings.shadowDistance = profile.ShadowDistance;
            QualitySettings.anisotropicFiltering = (AnisotropicFiltering)profile.AnisotropicFiltering;
            QualitySettings.antiAliasing = profile.AntiAliasing;
            QualitySettings.lodBias = profile.LodBias;
            if (GraphicsSettings.currentRenderPipeline is UniversalRenderPipelineAsset pipeline)
            {
                pipeline.renderScale = profile.RenderScale;
                pipeline.msaaSampleCount = profile.MsaaSampleCount;
                pipeline.shadowDistance = profile.ShadowDistance;
                pipeline.shadowCascadeCount = profile.ShadowCascades;
                pipeline.mainLightShadowmapResolution = profile.MainLightShadowmapResolution;
            }
        }

        public static void ApplyTo(IGraphicsProfileApplier applier, GraphicsQualityLevel level)
        {
            if (applier == null)
                throw new ArgumentNullException(nameof(applier));
            applier.Apply(GraphicsProfiles.Resolve(level));
        }

        public static string Encode(GraphicsQualityLevel level) => level.ToString();

        public static bool TryDecode(string token, out GraphicsQualityLevel level)
        {
            return GraphicsProfiles.TryParse(token, out level);
        }

        public static bool TryReadCommandLine(string[] args, out GraphicsQualityLevel level)
        {
            level = GraphicsProfiles.Default;
            if (args == null)
                return false;
            int index = Array.IndexOf(args, "-blackwood-quality");
            return index >= 0 && index + 1 < args.Length && TryDecode(args[index + 1], out level);
        }
    }
}

using System;

namespace BlackwoodHouse
{
    /// <summary>The three selectable graphics profiles.</summary>
    public enum GraphicsQualityLevel
    {
        Low = 0,
        Medium = 1,
        High = 2,
    }

    /// <summary>
    /// Immutable graphics settings for one profile. Kept free of Unity types so the
    /// profile definitions can be resolved and tested without touching engine state.
    /// </summary>
    public sealed class GraphicsProfile
    {
        public GraphicsProfile(
            GraphicsQualityLevel level,
            int qualityLevelIndex,
            int pixelLightCount,
            int shadowResolution,
            int shadowCascades,
            float shadowDistance,
            int anisotropicFiltering,
            int antiAliasing,
            float lodBias,
            float renderScale,
            int msaaSampleCount,
            int mainLightShadowmapResolution,
            bool additionalLightShadows)
        {
            Level = level;
            QualityLevelIndex = qualityLevelIndex;
            PixelLightCount = pixelLightCount;
            ShadowResolution = shadowResolution;
            ShadowCascades = shadowCascades;
            ShadowDistance = shadowDistance;
            AnisotropicFiltering = anisotropicFiltering;
            AntiAliasing = antiAliasing;
            LodBias = lodBias;
            RenderScale = renderScale;
            MsaaSampleCount = msaaSampleCount;
            MainLightShadowmapResolution = mainLightShadowmapResolution;
            AdditionalLightShadows = additionalLightShadows;
        }

        public GraphicsQualityLevel Level { get; }
        public int QualityLevelIndex { get; }
        public int PixelLightCount { get; }
        public int ShadowResolution { get; }
        public int ShadowCascades { get; }
        public float ShadowDistance { get; }
        public int AnisotropicFiltering { get; }
        public int AntiAliasing { get; }
        public float LodBias { get; }
        public float RenderScale { get; }
        public int MsaaSampleCount { get; }
        public int MainLightShadowmapResolution { get; }
        public bool AdditionalLightShadows { get; }
    }

    /// <summary>Authoritative definitions of the Low/Medium/High graphics profiles.</summary>
    public static class GraphicsProfiles
    {
        public static readonly GraphicsProfile Low = new GraphicsProfile(
            GraphicsQualityLevel.Low, 0,
            pixelLightCount: 1,
            shadowResolution: 0,
            shadowCascades: 2,
            shadowDistance: 25f,
            anisotropicFiltering: 0,
            antiAliasing: 0,
            lodBias: 0.7f,
            renderScale: 0.75f,
            msaaSampleCount: 1,
            mainLightShadowmapResolution: 512,
            additionalLightShadows: true);

        public static readonly GraphicsProfile Medium = new GraphicsProfile(
            GraphicsQualityLevel.Medium, 1,
            pixelLightCount: 2,
            shadowResolution: 2,
            shadowCascades: 2,
            shadowDistance: 50f,
            anisotropicFiltering: 1,
            antiAliasing: 0,
            lodBias: 1.5f,
            renderScale: 1f,
            msaaSampleCount: 2,
            mainLightShadowmapResolution: 2048,
            additionalLightShadows: true);

        public static readonly GraphicsProfile High = new GraphicsProfile(
            GraphicsQualityLevel.High, 2,
            pixelLightCount: 4,
            shadowResolution: 2,
            shadowCascades: 4,
            shadowDistance: 70f,
            anisotropicFiltering: 2,
            antiAliasing: 2,
            lodBias: 2f,
            renderScale: 1f,
            msaaSampleCount: 2,
            mainLightShadowmapResolution: 2048,
            additionalLightShadows: true);

        public static GraphicsQualityLevel Default
        {
            get { return GraphicsQualityLevel.Medium; }
        }

        public static GraphicsProfile Resolve(GraphicsQualityLevel level)
        {
            switch (level)
            {
                case GraphicsQualityLevel.Low:
                    return Low;
                case GraphicsQualityLevel.Medium:
                    return Medium;
                case GraphicsQualityLevel.High:
                    return High;
                default:
                    return High;
            }
        }

        public static bool TryParse(string token, out GraphicsQualityLevel level)
        {
            level = Default;
            if (string.IsNullOrWhiteSpace(token))
                return false;
            string normalized = token.Trim();
            if (string.Equals(normalized, "Low", StringComparison.OrdinalIgnoreCase))
            {
                level = GraphicsQualityLevel.Low;
                return true;
            }
            if (string.Equals(normalized, "Medium", StringComparison.OrdinalIgnoreCase))
            {
                level = GraphicsQualityLevel.Medium;
                return true;
            }
            if (string.Equals(normalized, "High", StringComparison.OrdinalIgnoreCase))
            {
                level = GraphicsQualityLevel.High;
                return true;
            }
            return false;
        }
    }
}

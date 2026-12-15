using NUnit.Framework;

namespace BlackwoodHouse.Tests
{
    public sealed class GraphicsProfileTests
    {
        [Test]
        public void ResolveReturnsMonotonicLowMediumHighProfiles()
        {
            GraphicsProfile low = GraphicsProfiles.Resolve(GraphicsQualityLevel.Low);
            GraphicsProfile medium = GraphicsProfiles.Resolve(GraphicsQualityLevel.Medium);
            GraphicsProfile high = GraphicsProfiles.Resolve(GraphicsQualityLevel.High);

            Assert.Less(low.RenderScale, medium.RenderScale);
            Assert.LessOrEqual(medium.RenderScale, high.RenderScale);
            Assert.Less(low.ShadowDistance, medium.ShadowDistance);
            Assert.Less(medium.ShadowDistance, high.ShadowDistance);
            Assert.Less(low.MsaaSampleCount, medium.MsaaSampleCount);
            Assert.LessOrEqual(medium.MsaaSampleCount, high.MsaaSampleCount);
        }

        [Test]
        public void QualityLevelIndexMatchesLowMediumHighOrdering()
        {
            Assert.AreEqual(0, GraphicsProfiles.Resolve(GraphicsQualityLevel.Low).QualityLevelIndex);
            Assert.AreEqual(1, GraphicsProfiles.Resolve(GraphicsQualityLevel.Medium).QualityLevelIndex);
            Assert.AreEqual(2, GraphicsProfiles.Resolve(GraphicsQualityLevel.High).QualityLevelIndex);
        }

        [Test]
        public void TryParseIsCaseInsensitiveAndRejectsUnknown()
        {
            Assert.IsTrue(GraphicsProfiles.TryParse("  HigH ", out GraphicsQualityLevel high));
            Assert.AreEqual(GraphicsQualityLevel.High, high);
            Assert.IsTrue(GraphicsProfiles.TryParse("low", out GraphicsQualityLevel low));
            Assert.AreEqual(GraphicsQualityLevel.Low, low);
            Assert.IsFalse(GraphicsProfiles.TryParse("ultra", out _));
            Assert.AreEqual(GraphicsQualityLevel.Medium, GraphicsProfiles.Default);
        }

        [Test]
        public void SavedValueRoundTripsThroughAllLevels()
        {
            Assert.AreEqual("BlackwoodHouse.Graphics.Quality", GraphicsQualityController.PreferenceKey);
            foreach (GraphicsQualityLevel level in new[]
            {
                GraphicsQualityLevel.Low, GraphicsQualityLevel.Medium, GraphicsQualityLevel.High,
            })
            {
                Assert.IsTrue(GraphicsQualityController.TryDecode(
                    GraphicsQualityController.Encode(level), out GraphicsQualityLevel decoded));
                Assert.AreEqual(level, decoded);
            }
            Assert.IsFalse(GraphicsQualityController.TryDecode("ultra", out _));
            Assert.IsFalse(GraphicsQualityController.TryDecode(string.Empty, out _));
        }

        [Test]
        public void CommandLineOverrideRequiresFlagAndValidLevel()
        {
            Assert.IsTrue(GraphicsQualityController.TryReadCommandLine(
                new[] { "-blackwood-quality", "Medium" }, out GraphicsQualityLevel level));
            Assert.AreEqual(GraphicsQualityLevel.Medium, level);
            Assert.IsFalse(GraphicsQualityController.TryReadCommandLine(
                new[] { "-blackwood-quality" }, out _));
            Assert.IsFalse(GraphicsQualityController.TryReadCommandLine(
                new[] { "-blackwood-quality", "ultra" }, out _));
            Assert.IsFalse(GraphicsQualityController.TryReadCommandLine(new string[0], out _));
        }

        [Test]
        public void ApplyToPassesResolvedProfileToApplier()
        {
            var applier = new RecordingApplier();
            GraphicsQualityController.ApplyTo(applier, GraphicsQualityLevel.Low);

            Assert.IsNotNull(applier.Last);
            Assert.AreEqual(GraphicsQualityLevel.Low, applier.Last.Level);
            Assert.AreEqual(0.75f, applier.Last.RenderScale, 0.0001f);
            Assert.AreEqual(25f, applier.Last.ShadowDistance, 0.0001f);
            Assert.AreEqual(1, applier.Last.MsaaSampleCount);
        }

        private sealed class RecordingApplier : IGraphicsProfileApplier
        {
            public GraphicsProfile Last { get; private set; }

            public void Apply(GraphicsProfile profile)
            {
                Last = profile;
            }
        }
    }
}

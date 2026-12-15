using System.Reflection;
using NUnit.Framework;

namespace BlackwoodHouse.Tests
{
    public sealed class HudPresentationTests
    {
        [TestCase(true, false, false)]
        [TestCase(false, true, false)]
        [TestCase(false, false, true)]
        public void GameplayHudVisibilityMatchesMenuState(bool mainMenuOpen, bool deathScreenOpen, bool expected)
        {
            var method = typeof(CombatHud).GetMethod("ShouldDrawGameplay",
                BindingFlags.Static | BindingFlags.NonPublic);
            Assert.That(method, Is.Not.Null, "CombatHud needs an explicit title/death visibility gate");
            Assert.That(method.Invoke(null, new object[] { mainMenuOpen, deathScreenOpen }), Is.EqualTo(expected));
        }
    }
}

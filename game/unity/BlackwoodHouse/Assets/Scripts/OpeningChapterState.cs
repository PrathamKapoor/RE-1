using System;
using UnityEngine;

namespace BlackwoodHouse
{
    [Flags]
    public enum OpeningChapterFlags : byte
    {
        None = 0,
        RegisterRead = 1,
        LedgerRead = 2,
        ServiceRouteOpen = 4,
        ClockAnswered = 8
    }

    public sealed class OpeningChapterState
    {
        private const float ClockDuration = 6f;
        private const OpeningChapterFlags KnownFlags = OpeningChapterFlags.RegisterRead | OpeningChapterFlags.LedgerRead
            | OpeningChapterFlags.ServiceRouteOpen | OpeningChapterFlags.ClockAnswered;

        public OpeningChapterFlags Flags { get; private set; }
        public bool ClockPlaying { get; private set; }
        public float ClockElapsed { get; private set; }
        public bool RegisterRead => Has(Flags, OpeningChapterFlags.RegisterRead);
        public bool LedgerRead => Has(Flags, OpeningChapterFlags.LedgerRead);
        public bool ServiceRouteOpen => Has(Flags, OpeningChapterFlags.ServiceRouteOpen);
        public bool ClockAnswered => Has(Flags, OpeningChapterFlags.ClockAnswered);

        private static bool Has(OpeningChapterFlags flags, OpeningChapterFlags flag) => (flags & flag) != 0;

        internal static bool IsValid(OpeningChapterFlags flags, bool powered)
        {
            bool serviceOpen = Has(flags, OpeningChapterFlags.ServiceRouteOpen);
            return (flags & ~KnownFlags) == 0
                && (powered || (!Has(flags, OpeningChapterFlags.RegisterRead) && !serviceOpen))
                && (!serviceOpen || Has(flags, OpeningChapterFlags.LedgerRead))
                && (!Has(flags, OpeningChapterFlags.ClockAnswered) || serviceOpen);
        }

        internal static bool CanAccessSafeRoom(FuseProgression progression, OpeningChapterFlags flags)
            => progression.SafeRoomUnlocked || Has(flags, OpeningChapterFlags.ServiceRouteOpen);

        internal void Restore(OpeningChapterFlags flags)
        {
            CancelClock();
            Flags = flags;
        }

        public void ReadRegister(bool powered)
        {
            if (powered)
                Flags |= OpeningChapterFlags.RegisterRead;
        }

        public void ReadLedger() => Flags |= OpeningChapterFlags.LedgerRead;

        public bool TryOpenServiceRoute(bool powered)
        {
            if (!powered || !LedgerRead || ServiceRouteOpen)
                return false;
            Flags |= OpeningChapterFlags.ServiceRouteOpen;
            return true;
        }

        public bool TryStartClock()
        {
            if (!ServiceRouteOpen || ClockPlaying || ClockAnswered)
                return false;
            ClockPlaying = true;
            return true;
        }

        public bool TickClock(float gameplaySeconds, bool skip)
        {
            if (!ClockPlaying)
                return false;
            ClockElapsed += Mathf.Max(0f, gameplaySeconds);
            if (!skip && ClockElapsed < ClockDuration)
                return false;
            Flags |= OpeningChapterFlags.ClockAnswered;
            CancelClock();
            return true;
        }

        public void CancelClock()
        {
            ClockPlaying = false;
            ClockElapsed = 0f;
        }
    }
}

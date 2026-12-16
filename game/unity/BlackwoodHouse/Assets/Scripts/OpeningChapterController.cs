using UnityEngine;

namespace BlackwoodHouse
{
    public sealed class OpeningChapterController : MonoBehaviour
    {
        [SerializeField] private TextMesh registerPlate;
        [SerializeField] private GameObject registerLamp;
        [SerializeField] private TextMesh ledgerTab;
        [SerializeField] private Transform lineHandle;
        [SerializeField] private MeshRenderer lineMarker;
        [SerializeField] private Material lineBrass;
        [SerializeField] private Material lineEmissive;
        [SerializeField] private Transform clockHand;
        [SerializeField] private Transform clockHourHand;
        [SerializeField] private Transform clockMinuteHand;
        [SerializeField] private Light clockLight;
        [SerializeField] private MeshRenderer clockFace;
        [SerializeField] private Material clockIdle;
        [SerializeField] private Material clockEmissive;
        private bool wasInside;
        private int strikes;

        public OpeningChapterState State { get; } = new OpeningChapterState();
        public Transform RegisterPoint => registerPlate.transform;
        public Transform LedgerPoint => ledgerTab.transform;
        public Transform LinePoint => lineMarker.transform;

        public void Configure(TextMesh register, GameObject lamp, TextMesh ledger, Transform handle,
            MeshRenderer marker, Material brass, Material litBrass, Transform hand, Transform hour, Transform minute,
            Light flash, MeshRenderer face, Material idleFace, Material litFace)
        {
            registerPlate = register;
            registerLamp = lamp;
            ledgerTab = ledger;
            lineHandle = handle;
            lineMarker = marker;
            lineBrass = brass;
            lineEmissive = litBrass;
            clockHand = hand;
            clockHourHand = hour;
            clockMinuteHand = minute;
            clockLight = flash;
            clockFace = face;
            clockIdle = idleFace;
            clockEmissive = litFace;
            ApplyWorldState(false);
        }

        private void Update()
        {
            if (registerPlate == null)
                return;
            Camera viewer = Camera.main;
            if (viewer == null)
                return;
            bool frontFacing = Vector3.Dot(registerPlate.transform.forward,
                viewer.transform.position - registerPlate.transform.position) < 0f;
            if (registerPlate.gameObject.activeSelf != frontFacing)
                registerPlate.gameObject.SetActive(frontFacing);
        }

        internal void ApplyWorldState(bool powered)
        {
            registerPlate.text = State.ServiceRouteOpen ? "SERVICE 03 OPEN" : "SERVICE 03 SEALED";
            registerLamp.SetActive(powered);
            ledgerTab.text = State.ServiceRouteOpen ? "III  /  OPEN" : "LINE III";
            lineHandle.localPosition = Vector3.down * (State.ServiceRouteOpen ? 0.17f : 0f);
            lineMarker.sharedMaterial = powered && State.LedgerRead ? lineEmissive : lineBrass;
            RenderClock();
        }

        internal void RingBell(Transform origin) => BlackwoodAudio.Active?.Play("service_bell", origin.position);

        internal bool EnterSafeRoom(bool inside)
        {
            bool entered = inside && !wasInside;
            wasInside = inside;
            if (!entered || !State.TryStartClock())
                return false;
            strikes = 0;
            return true;
        }

        internal bool PlayClock(float deltaTime, bool skip)
        {
            bool completed = State.TickClock(deltaTime, skip);
            if (State.ClockPlaying)
            {
                int newStrikes = State.ClockElapsed >= 2f ? 2 : State.ClockElapsed >= 0.15f ? 1 : 0;
                if (newStrikes > strikes)
                    BlackwoodAudio.Active?.Play("clock_answer", clockHand.position);
                strikes = newStrikes;
            }
            RenderClock();
            return completed;
        }

        internal void CancelClock()
        {
            State.CancelClock();
            if (clockFace != null)
                RenderClock();
        }

        internal void Restore(OpeningChapterFlags flags)
        {
            State.Restore(flags);
            wasInside = false;
        }

        private void OnDisable() => CancelClock();

        private void RenderClock()
        {
            float elapsed = State.ClockElapsed;
            bool flashing = State.ClockPlaying && (elapsed >= 0.15f && elapsed < 0.55f
                || elapsed >= 2f && elapsed < 2.4f);
            clockLight.enabled = flashing;
            clockFace.sharedMaterial = flashing || State.ClockAnswered ? clockEmissive : clockIdle;
            clockHand.localRotation = Quaternion.Euler(0f, 0f, State.ClockPlaying
                ? 22f + Mathf.Min(elapsed * 60f, 288f) : State.ClockAnswered ? 310f : 0f);
            clockHourHand.localRotation = Quaternion.Euler(0f, 0f, State.ClockAnswered ? -90f : 60f);
            clockMinuteHand.localRotation = Quaternion.Euler(0f, 0f, State.ClockAnswered ? 0f : -60f);
        }
    }
}

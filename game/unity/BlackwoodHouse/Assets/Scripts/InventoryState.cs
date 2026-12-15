using System;

namespace BlackwoodHouse
{
    public enum ItemKind { Empty, Fuse, Key, Medkit, Ammunition }

    public enum PickupId : byte
    {
        None, HallFuse, DiningKey, HallMedkit, HallAmmo, HallSpareAmmo, CorridorMedkit, CorridorAmmo
    }

    public sealed class InventoryState
    {
        public const int Capacity = 6;
        public const int MaximumHealth = 100;
        private const int KnownPickups = 0xfe;
        private readonly PickupId[] slots = new PickupId[Capacity];
        internal int CollectedMask { get; private set; }
        public int SelectedSlot { get; private set; } = -1;
        public int Count
        {
            get
            {
                int count = 0;
                foreach (PickupId id in slots)
                    if (id != PickupId.None)
                        count++;
                return count;
            }
        }
        public ItemKind SelectedItem => SelectedSlot >= 0 ? GetSlot(SelectedSlot) : ItemKind.Empty;

        public ItemKind GetSlot(int index) => KindOf(slots[index]);
        internal PickupId GetPickup(int index) => slots[index];

        public static ItemKind KindOf(PickupId id)
        {
            switch (id)
            {
                case PickupId.HallFuse: return ItemKind.Fuse;
                case PickupId.DiningKey: return ItemKind.Key;
                case PickupId.HallMedkit:
                case PickupId.CorridorMedkit: return ItemKind.Medkit;
                case PickupId.HallAmmo:
                case PickupId.HallSpareAmmo:
                case PickupId.CorridorAmmo: return ItemKind.Ammunition;
                default: return ItemKind.Empty;
            }
        }

        public static string DisplayName(ItemKind kind) => kind == ItemKind.Ammunition ? "Ammo" : kind.ToString();

        public bool IsCollected(PickupId id) => KindOf(id) != ItemKind.Empty && (CollectedMask & (1 << (int)id)) != 0;

        public bool Contains(ItemKind kind) => kind != ItemKind.Empty && Find(kind) >= 0;

        private int Find(ItemKind kind) => Array.FindIndex(slots, id => KindOf(id) == kind);

        public bool TryCollect(PickupId id)
        {
            if (KindOf(id) == ItemKind.Empty || IsCollected(id))
                return false;
            int slot = Find(ItemKind.Empty);
            if (slot < 0)
                return false;
            slots[slot] = id;
            CollectedMask |= 1 << (int)id;
            return true;
        }

        public void Select(int index)
        {
            SelectedSlot = index >= 0 && index < Capacity && GetSlot(index) != ItemKind.Empty ? index : -1;
        }

        public bool TryUseMedkit(int health, out int healedHealth)
        {
            healedHealth = health;
            if (SelectedItem != ItemKind.Medkit || health <= 0 || health >= MaximumHealth)
                return false;
            RemoveAt(SelectedSlot);
            healedHealth = Math.Min(MaximumHealth, health + 35);
            return true;
        }

        public bool TryUseAmmunition()
        {
            if (SelectedItem != ItemKind.Ammunition)
                return false;
            RemoveAt(SelectedSlot);
            return true;
        }

        internal bool TryConsume(ItemKind kind)
        {
            int slot = Find(kind);
            if (kind == ItemKind.Empty || slot < 0)
                return false;
            RemoveAt(slot);
            return true;
        }

        private void RemoveAt(int index)
        {
            slots[index] = PickupId.None;
            if (SelectedSlot == index)
                SelectedSlot = -1;
        }

        internal static InventoryState Restore(PickupId[] items, int collected, int selected)
        {
            if ((collected & ~KnownPickups) != 0 || selected < -1 || selected >= Capacity)
                return null;
            var inventory = new InventoryState { CollectedMask = collected };
            int seen = 0;
            for (int i = 0; i < Capacity; i++)
            {
                PickupId id = items[i];
                if (id == PickupId.None)
                    continue;
                if (!inventory.IsCollected(id) || (seen & (1 << (int)id)) != 0)
                    return null;
                inventory.slots[i] = id;
                seen |= 1 << (int)id;
            }
            inventory.Select(selected);
            return inventory.SelectedSlot == selected ? inventory : null;
        }
    }

    public sealed class FuseProgression
    {
        public InventoryState Inventory { get; }
        public bool Powered { get; private set; }
        public bool FuseOwned => Inventory.Contains(ItemKind.Fuse);
        public bool DiningDoorUnlocked => Powered;
        public bool SafeRoomUnlocked => Powered && Inventory.IsCollected(PickupId.DiningKey) && !Inventory.Contains(ItemKind.Key);
        internal bool IsConsistent => Inventory.IsCollected(PickupId.HallFuse) == (Powered || FuseOwned)
            && !(Powered && FuseOwned) && (Powered || !Inventory.IsCollected(PickupId.DiningKey));

        public FuseProgression() : this(new InventoryState(), false) { }

        private FuseProgression(InventoryState inventory, bool powered)
        {
            Inventory = inventory;
            Powered = powered;
        }

        public bool TryInstallFuse()
        {
            if (Powered || !Inventory.TryConsume(ItemKind.Fuse))
                return false;
            Powered = true;
            return true;
        }

        public bool TryUnlockSafeRoom()
        {
            return !SafeRoomUnlocked && Inventory.TryConsume(ItemKind.Key);
        }

        internal static FuseProgression Restore(InventoryState inventory, bool powered)
        {
            if (inventory == null)
                return null;
            var progression = new FuseProgression(inventory, powered);
            return progression.IsConsistent ? progression : null;
        }
    }

    public sealed class GameplayMenuState
    {
        public bool Paused { get; private set; }
        public bool InventoryOpen { get; private set; }
        public bool BlocksGameplay => Paused || InventoryOpen;

        public void Escape()
        {
            if (InventoryOpen)
                InventoryOpen = false;
            else
                Paused = !Paused;
        }

        public void ToggleInventory()
        {
            if (!Paused)
                InventoryOpen = !InventoryOpen;
        }

        /// <summary>Clears every in-game overlay when the production menu takes over.</summary>
        public void CloseAll()
        {
            Paused = false;
            InventoryOpen = false;
        }
    }
}

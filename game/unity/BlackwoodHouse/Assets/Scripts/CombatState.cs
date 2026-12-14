using System;
using UnityEngine;

namespace BlackwoodHouse
{
    [Serializable]
    public sealed class WeaponState
    {
        public const int Capacity = 8;
        public const int DefaultReserve = 16;
        public const int MaxReserve = 255;
        private readonly int capacity;
        private readonly float shotInterval;
        private readonly float reloadDuration;
        private float reloadCompleteTime;

        public int Ammo { get; private set; }
        public int Shots { get; private set; }
        public int ReserveAmmo { get; private set; }
        public float NextFireTime { get; private set; }
        public bool IsReloading { get; private set; }
        public float ReloadCompleteTime => reloadCompleteTime;

        public WeaponState() : this(Capacity, Capacity, 0, DefaultReserve, 0.21f, 1.2f) { }
        public WeaponState(int ammo, int shots) : this(Capacity, ammo, shots, DefaultReserve, 0.21f, 1.2f) { }
        public WeaponState(int ammo, int shots, int reserveAmmo)
            : this(Capacity, ammo, shots, reserveAmmo, 0.21f, 1.2f) { }
        public WeaponState(int capacity, float shotInterval = 0.21f, float reloadDuration = 1.2f)
            : this(capacity, capacity, 0, Math.Min(MaxReserve, capacity * 2), shotInterval, reloadDuration) { }

        private WeaponState(int capacity, int ammo, int shots, int reserveAmmo, float shotInterval, float reloadDuration)
        {
            if (capacity < 0)
                throw new ArgumentOutOfRangeException(nameof(capacity));
            if (ammo < 0 || ammo > capacity)
                throw new ArgumentOutOfRangeException(nameof(ammo));
            if (shots < 0)
                throw new ArgumentOutOfRangeException(nameof(shots));
            if (reserveAmmo < 0 || reserveAmmo > MaxReserve)
                throw new ArgumentOutOfRangeException(nameof(reserveAmmo));
            this.capacity = capacity;
            this.shotInterval = shotInterval;
            this.reloadDuration = reloadDuration;
            Ammo = ammo;
            Shots = shots;
            ReserveAmmo = reserveAmmo;
        }

        public bool TryFire(float now)
        {
            if (IsReloading || Ammo == 0 || now < NextFireTime)
                return false;
            Ammo--;
            if (Shots < int.MaxValue)
                Shots++;
            NextFireTime = now + shotInterval;
            return true;
        }

        public bool StartReload(float now)
        {
            if (IsReloading || Ammo == capacity || ReserveAmmo == 0)
                return false;
            IsReloading = true;
            reloadCompleteTime = now + reloadDuration;
            return true;
        }

        public bool CompleteReload(float now)
        {
            if (!IsReloading || now < reloadCompleteTime)
                return false;
            int transferred = Math.Min(capacity - Ammo, ReserveAmmo);
            Ammo += transferred;
            ReserveAmmo -= transferred;
            IsReloading = false;
            NextFireTime = now + shotInterval;
            return true;
        }

        public int AddReserve(int rounds)
        {
            if (rounds <= 0)
                throw new ArgumentOutOfRangeException(nameof(rounds));
            int added = Math.Min(rounds, MaxReserve - ReserveAmmo);
            ReserveAmmo += added;
            return added;
        }
    }

    [Serializable]
    public sealed class DamageableState
    {
        public int Health { get; private set; }
        public bool IsDead => Health == 0;
        public float LastDamageTime { get; private set; } = float.NegativeInfinity;

        public DamageableState(int health)
        {
            if (health <= 0)
                throw new ArgumentOutOfRangeException(nameof(health));
            Health = health;
        }

        public bool ApplyDamage(int amount, float now)
        {
            if (amount <= 0 || IsDead)
                return false;
            Health = Mathf.Max(0, Health - amount);
            LastDamageTime = now;
            return true;
        }
    }
}

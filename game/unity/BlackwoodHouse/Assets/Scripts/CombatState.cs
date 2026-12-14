using System;
using UnityEngine;

namespace BlackwoodHouse
{
    [Serializable]
    public sealed class WeaponState
    {
        private readonly int capacity;
        private readonly float shotInterval;
        private readonly float reloadDuration;
        private float reloadCompleteTime;

        public int Ammo { get; private set; }
        public int Shots { get; private set; }
        public float NextFireTime { get; private set; }
        public bool IsReloading { get; private set; }
        public float ReloadCompleteTime => reloadCompleteTime;

        public WeaponState(int capacity, float shotInterval = 0.21f, float reloadDuration = 1.2f)
        {
            if (capacity < 0)
                throw new ArgumentOutOfRangeException(nameof(capacity));
            this.capacity = capacity;
            this.shotInterval = shotInterval;
            this.reloadDuration = reloadDuration;
            Ammo = capacity;
        }

        public bool TryFire(float now)
        {
            if (IsReloading || Ammo == 0 || now < NextFireTime)
                return false;
            Ammo--;
            Shots++;
            NextFireTime = now + shotInterval;
            return true;
        }

        public bool StartReload(float now)
        {
            if (IsReloading || Ammo == capacity)
                return false;
            IsReloading = true;
            reloadCompleteTime = now + reloadDuration;
            return true;
        }

        public bool CompleteReload(float now)
        {
            if (!IsReloading || now < reloadCompleteTime)
                return false;
            Ammo = capacity;
            IsReloading = false;
            NextFireTime = now + shotInterval;
            return true;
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

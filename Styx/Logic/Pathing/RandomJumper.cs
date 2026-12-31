using System;
using Styx.Helpers;
using Styx.WoWInternals;
using Styx.WoWInternals.WoWObjects;

namespace Styx.Logic.Pathing
{
    internal static class RandomJumper
    {
        private const int KeyDownTime = 80;
        private const float MeleeDistance = 8f;

        private static bool _keyDown;
        private static long _keyDownAt;
        private static long _nextRunJump;
        private static long _nextFightJump;

        internal static void Pulse()
        {
            long now = Environment.TickCount64;
            if (_keyDown)
            {
                if (now - _keyDownAt >= KeyDownTime)
                    ReleaseKey();
                return;
            }

            if (!StyxSettings.Instance.RandomJumps)
                return;

            if (_nextRunJump == 0)
            {
                _nextRunJump = now + Random.Shared.Next(3000, 15000);
                _nextFightJump = now + Random.Shared.Next(3000, 10000);
            }

            if (now < _nextRunJump && now < _nextFightJump)
                return;

            LocalPlayer me = ObjectManager.Me;
            if (me == null || !CanJump(me))
                return;

            bool jump = me.IsMoving
                ? now >= _nextRunJump && IsRunJumpSafe(me)
                : now >= _nextFightJump && IsInMeleeFight(me);
            if (!jump || me.InVehicle)
                return;

            _keyDown = true;
            _keyDownAt = now;
            WoWMovement.Jump();

            bool again = Random.Shared.Next(100) < 15;
            _nextRunJump = now + (again ? Random.Shared.Next(950, 1600) : Random.Shared.Next(4000, 20000));
            _nextFightJump = now + (again ? Random.Shared.Next(950, 1600) : Random.Shared.Next(3000, 12000));
        }

        internal static void ReleaseKey()
        {
            if (!_keyDown)
                return;

            _keyDown = false;
            Lua.DoString("AscendStop()");
        }

        private static bool CanJump(LocalPlayer me)
        {
            WoWMovementInfo info = me.MovementInfo;
            return !me.Dead && !me.IsCasting && !me.IsChanneling
                && !me.Stunned && !me.Rooted && !me.Fleeing
                && !me.OnTaxi && !me.IsOnTransport
                && !info.IsFalling && !info.IsSwimming && !info.IsFlying && !info.CanFly;
        }

        private static bool IsRunJumpSafe(LocalPlayer me)
        {
            if (!me.IsMelee && (me.Combat || me.CurrentTargetGuid != 0))
                return false;

            if (SmoothMover.Instance.IsRunningStraight(1200))
                return true;

            WoWMovement.ClickToMoveInfoStruct click = WoWMovement.ClickToMoveInfo;
            float speed = Math.Max(me.MovementInfo.CurrentSpeed, 7f);
            return click.IsClickMoving && me.Location.Distance2D(click.ClickPos) > speed * 1.2f;
        }

        private static bool IsInMeleeFight(LocalPlayer me)
        {
            if (!me.Combat || !me.IsMelee)
                return false;

            WoWUnit target = me.CurrentTarget;
            return target != null && !target.Dead && me.Location.Distance2D(target.Location) <= MeleeDistance;
        }
    }
}

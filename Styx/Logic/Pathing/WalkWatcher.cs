using System;
using System.Linq;
using Styx.Helpers;
using Styx.WoWInternals;
using Styx.WoWInternals.WoWObjects;

namespace Styx.Logic.Pathing
{
    /// <summary>
    /// Switches the character back to running when it was set to walk, and logs every change of its run speed.
    /// </summary>
    internal static class WalkWatcher
    {
        private const uint WalkFlag = (uint)MoveFlags.Walk;
        private const int RetryDelay = 3000;
        private const int GiveUpDelay = 60000;

        private static long _nextToggle;
        private static bool _toggled;
        private static float _runSpeed;

        internal static void Pulse()
        {
            LocalPlayer me = ObjectManager.Me;
            if (me == null || me.Dead || me.OnTaxi || me.InVehicle)
                return;

            WoWMovementInfo info = me.MovementInfo;
            if (!info.IsValid)
                return;

            float runSpeed = info.RunSpeed;
            if (Math.Abs(runSpeed - _runSpeed) > 0.1f)
            {
                if (_runSpeed > 0f)
                    Logging.WriteDebug("[WalkWatcher] Run speed changed from {0:F1} to {1:F1}. {2}", _runSpeed, runSpeed, Describe(me));
                _runSpeed = runSpeed;
            }

            if ((info.MovementFlags & WalkFlag) == 0)
            {
                _toggled = false;
                return;
            }

            long now = Environment.TickCount64;
            if (now < _nextToggle)
                return;

            if (_toggled)
            {
                Logging.WriteDebug("[WalkWatcher] Still walking after switching to run. {0}", Describe(me));
                _toggled = false;
                _nextToggle = now + GiveUpDelay;
                return;
            }

            Logging.Write("The character was set to walk, switching back to run.");
            Logging.WriteDebug("[WalkWatcher] Flags 0x{0:X}, keys {1}, run speed {2:F1}. {3}",
                info.MovementFlags, WoWMovement.ActiveInputControl.Flags, runSpeed, Describe(me));
            _toggled = true;
            _nextToggle = now + RetryDelay;
            Lua.DoString("if ToggleRun then ToggleRun() else RunBinding('TOGGLERUN') end");
        }

        private static string Describe(LocalPlayer me)
        {
            return string.Format("Combat: {0}, debuffs: {1}", me.Combat, string.Join(", ", me.Debuffs.Values.Select(a => a.Name)));
        }
    }
}

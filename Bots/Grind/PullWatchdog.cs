using System;
using Styx;
using Styx.Helpers;
using Styx.Logic;
using Styx.Logic.Combat;
using Styx.Logic.Pathing;
using Styx.Logic.POI;
using Styx.WoWInternals;
using Styx.WoWInternals.WoWObjects;

namespace Bots.Grind
{
    /// <summary>
    /// Gives up on a kill target the combat routine neither attacks nor walks to.
    /// </summary>
    internal static class PullWatchdog
    {
        private const int Timeout = 20000;
        private const int MaxGap = 5000;

        private static ulong _guid;
        private static long _start;
        private static long _lastCheck;
        private static WoWPoint _location;

        public static bool IsStuck()
        {
            LocalPlayer me = StyxWoW.Me;
            long now = Environment.TickCount64;
            // A gap means that something else, like resting, kept the bot busy.
            if (BotPoi.Current.Guid != _guid || now - _lastCheck > MaxGap || me.IsCasting ||
                me.Location.DistanceSqr(_location) > 25f || me.GotAlivePet && me.Pet.Combat)
            {
                _guid = BotPoi.Current.Guid;
                _start = now;
                _location = me.Location;
            }
            _lastCheck = now;
            return now - _start > Timeout;
        }

        public static void GiveUp()
        {
            LocalPlayer me = StyxWoW.Me;
            BotPoi poi = BotPoi.Current;
            WoWUnit unit = poi.AsObject as WoWUnit;
            Logging.Write("{0} was not attacked for {1} seconds, leaving it alone for a while.", poi.Name, Timeout / 1000);
            if (unit != null)
            {
                Logging.WriteDebug("[PullWatchdog] Distance: {0:F1}, height: {1:F1}, sight: {2}, facing: {3}, targeted: {4}, moving: {5} (0x{6:X}), cooldown: {7}, mana: {8:F0}%",
                    unit.Distance, unit.Location.Z - me.Location.Z, unit.InLineOfSpellSight, me.IsSafelyFacing(unit, 70f),
                    me.CurrentTargetGuid == unit.Guid, me.IsMoving, me.MovementInfo.MovementFlags, SpellManager.GlobalCooldown, me.ManaPercent);
            }

            Blacklist.Add(poi.Guid, unit is WoWPlayer ? TimeSpan.FromSeconds(45) : TimeSpan.FromMinutes(5));
            _guid = 0;
            Navigator.PlayerMover.MoveStop();
            me.ClearTarget();
            BotPoi.Clear("Target was not attacked");
        }
    }
}

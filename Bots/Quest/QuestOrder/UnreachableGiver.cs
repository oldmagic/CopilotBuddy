using System;
using Styx;
using Styx.Logic.POI;
using Styx.WoWInternals.WoWObjects;

namespace Bots.Quest.QuestOrder;

/// <summary>
/// Tells when the bot is near a quest giver for too long without a way to get to it, for example on the floor below.
/// </summary>
internal class UnreachableGiver
{
    private const float NearDistance = 20f;
    private const int Timeout = 90000;
    private const int MaxGap = 5000;

    private long _start;
    private long _lastCheck;

    /// <summary>Call it on every tick of the way. A gap means that the bot was away or busy, like in a fight.</summary>
    public bool IsUp()
    {
        WoWObject giver = BotPoi.Current.AsObject;
        if (giver == null || StyxWoW.Me.Location.Distance2D(giver.Location) > NearDistance)
            return false;

        long now = Environment.TickCount64;
        if (now - _lastCheck > MaxGap)
            _start = now;
        _lastCheck = now;
        return now - _start > Timeout;
    }
}
